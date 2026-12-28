# tracecore/insights/llm.py
"""The LLM connection: one client for any provider with an OpenAI-compatible chat API (Groq, Gemini, OpenRouter,
a local Ollama, or any other base URL). Off unless TRACE_LLM_PROVIDER is set; nothing leaves the server before.

  TRACE_LLM_PROVIDER   groq | nvidia | openrouter | gemini | ollama | openai_compatible
  TRACE_LLM_MODEL      model name (groq and openrouter have defaults; the others need one)
  TRACE_LLM_API_KEY    the key; or the provider's own variable (GROQ_API_KEY, NVIDIA_API_KEY, OPENROUTER_API_KEY,
                       GEMINI_API_KEY)
  TRACE_LLM_BASE_URL   only for openai_compatible (or to override a preset)

Free tiers (December 2026; they change, check the provider's console):
- groq: open-weights models such as openai/gpt-oss-120b with tool calling, about 100 requests a day.
- nvidia: build.nvidia.com, many open models, about 40 requests a minute, for prototyping.
- openrouter: the openrouter/free router picks a free model that supports the request's tools; about 50 requests a
  day without a top-up.
- gemini: the free tier may use prompts to improve Google's products, and was overloaded when tested.
A report takes 2-5 requests.

Two uses: `narrator()` rephrases the template summary in one request; `client()` is what the report agent
(tracecore.insights.report) talks to.
"""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

log = logging.getLogger('trace.insights')

PRESETS = {
    # groq's free plan allows 8000 tokens a minute and counts the requested output cap in it
    'groq': {'base_url': 'https://api.groq.com/openai/v1', 'key_env': 'GROQ_API_KEY', 'model': 'openai/gpt-oss-120b', 'max_tokens': 3000},
    'nvidia': {'base_url': 'https://integrate.api.nvidia.com/v1', 'key_env': 'NVIDIA_API_KEY', 'model': None},
    'openrouter': {'base_url': 'https://openrouter.ai/api/v1', 'key_env': 'OPENROUTER_API_KEY', 'model': 'openrouter/free'},
    'gemini': {'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai', 'key_env': 'GEMINI_API_KEY', 'model': None},
    'ollama': {'base_url': 'http://localhost:11434/v1', 'key_env': None, 'model': None},
    'openai_compatible': {'base_url': None, 'key_env': None, 'model': None},
}


class LLMError(RuntimeError):
    """The provider could not answer (network, bad key, bad request)."""


class RateLimited(LLMError):
    """The provider's quota is used up for now; `retry_after` seconds if it said."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class ChatClient:
    """Chat completions over HTTP in the OpenAI format, with tool calling. No SDK needed."""

    OVERLOADED = (500, 502, 503, 504)  # temporary on the provider's side: worth a short wait and another try

    def __init__(self, provider, base_url, model, api_key=None, timeout=90, retry_waits=(2, 6), max_tokens=None,
                 rate_wait_max=60, rate_retries=3, verify=False):
        self.provider, self.base_url, self.model = provider, base_url.rstrip('/'), model
        self._key, self.timeout, self.retry_waits = api_key, timeout, tuple(retry_waits)
        self.max_tokens = max_tokens  # this provider's cap on output per request (None: the caller's)
        # a per-minute limit says when to come back: wait for it if that is soon, instead of failing the report
        self.rate_wait_max, self.rate_retries = rate_wait_max, rate_retries
        self.verify = verify  # the AI report's optional fact-check request (TRACE_LLM_VERIFY)

    def __repr__(self):  # never shows the key
        return 'ChatClient(%s, %s)' % (self.provider, self.model)

    def chat(self, messages, tools=None, tool_choice='auto', max_tokens=None, temperature=0.2):
        """One request. Returns the assistant message: {'content': str | None, 'tool_calls': [...]} plus 'usage'."""
        cap = min(x for x in (max_tokens, self.max_tokens, None if max_tokens or self.max_tokens else 1200) if x)
        body = {'model': self.model, 'messages': messages, 'max_tokens': cap, 'temperature': temperature}
        if tools:
            body['tools'] = tools
            body['tool_choice'] = tool_choice
        req = urllib.request.Request(self.base_url + '/chat/completions', data=json.dumps(body).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', 'User-Agent': 'trace-insights'})
        if self._key:
            req.add_header('Authorization', 'Bearer ' + self._key)
        overloaded, limited = list(self.retry_waits), self.rate_retries
        while True:
            try:
                out = self._send(req)
                break
            except urllib.error.HTTPError as e:
                if e.code in self.OVERLOADED and overloaded:
                    wait = overloaded.pop(0)
                    log.info('%s answered %d (overloaded); trying again in %s s', self.provider, e.code, wait)
                    time.sleep(wait)
                    continue
                wait = retry_after(e.headers)
                if e.code == 429 and limited and wait is not None and wait <= self.rate_wait_max:
                    limited -= 1
                    log.info('%s rate limit; waiting %.1f s as it asked', self.provider, wait)
                    time.sleep(wait + 0.5)
                    continue
                self._raise(e)
        try:
            msg = out['choices'][0]['message']
        except (KeyError, IndexError, TypeError):
            raise LLMError('%s gave no answer: %s' % (self.provider, str(out)[:300]))
        return {'content': msg.get('content'), 'tool_calls': msg.get('tool_calls') or [], 'usage': out.get('usage') or {},
                'finish_reason': out['choices'][0].get('finish_reason')}

    def _send(self, req):
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMError('%s unreachable: %s' % (self.provider, e))

    def _raise(self, e):
        detail = e.read().decode(errors='replace')[:300]
        if e.code == 429:
            raise RateLimited('%s rate limit: %s' % (self.provider, detail), retry_after(e.headers))
        raise LLMError('%s answered %d: %s' % (self.provider, e.code, detail))


def retry_after(headers):
    """Seconds until a rate limit lifts: the Retry-After header, else a reset header like '3.21s' or '1m2.5s'."""
    ra = (headers.get('retry-after') or '').strip()
    try:
        if ra:
            return float(ra)
    except ValueError:
        pass
    for h in ('x-ratelimit-reset-tokens', 'x-ratelimit-reset-requests'):
        m = re.fullmatch(r'(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?', (headers.get(h) or '').strip())
        if m and any(m.groups()):
            h_, m_, s_ = m.groups()
            return int(h_ or 0) * 3600 + int(m_ or 0) * 60 + float(s_ or 0)
    return None


def settings():
    """(provider, base_url, model, api_key) from the environment, or None when no provider is set or it is incomplete."""
    name = os.environ.get('TRACE_LLM_PROVIDER', '').strip().lower()
    if not name:
        return None
    preset = PRESETS.get(name)
    if preset is None:
        log.warning('TRACE_LLM_PROVIDER=%s is not one of %s; the AI report is off', name, ', '.join(PRESETS))
        return None
    base = os.environ.get('TRACE_LLM_BASE_URL', '').strip() or preset['base_url']
    model = os.environ.get('TRACE_LLM_MODEL', '').strip() or preset['model']
    key = os.environ.get('TRACE_LLM_API_KEY', '').strip() or (os.environ.get(preset['key_env'], '').strip() if preset['key_env'] else '')
    missing = [w for w, v in (('TRACE_LLM_BASE_URL', base), ('TRACE_LLM_MODEL', model)) if not v]
    if preset['key_env'] and not key:
        missing.append('TRACE_LLM_API_KEY or %s' % preset['key_env'])
    if missing:
        log.warning('the AI report is off: %s needs %s', name, ', '.join(missing))
        return None
    return name, base, model, key or None


def client():
    """The configured ChatClient, or None (AI report off, template summary only)."""
    s = settings()
    if not s:
        return None
    cap = os.environ.get('TRACE_LLM_MAX_TOKENS', '').strip()
    return ChatClient(*s[:3], api_key=s[3], max_tokens=int(cap) if cap.isdigit() else PRESETS[s[0]].get('max_tokens'),
                      verify=os.environ.get('TRACE_LLM_VERIFY', '').strip().lower() in ('1', 'true', 'yes', 'on'))


INSTRUCTIONS = (
    'You write the summary of a Counter-Strike 2 match for the team\'s coach. Rewrite the findings below as one '
    'short paragraph (at most 120 words) in plain, neutral English. Use only the facts given: do not add numbers, '
    'players, rounds or claims that are not in the findings, and keep every number exactly as written. Start with '
    'the result. No headings, no lists, no emojis.'
)


def build_prompt(headline, points):
    findings = [{'title': p['title'], 'text': p['text'], 'facts': p['facts']} for p in points]
    return '%s\n\nResult: %s\n\nFindings:\n%s' % (INSTRUCTIONS, headline, json.dumps(findings, indent=1, ensure_ascii=False))


def narrator(chat_client=None):
    """A function (headline, points) -> paragraph for the configured provider, or None (template only)."""
    c = chat_client or client()
    if c is None:
        return None

    def narrate(headline, points):
        t0 = time.perf_counter()
        out = c.chat([{'role': 'user', 'content': build_prompt(headline, points)}], max_tokens=400)
        log.info('summary narrated by %r in %.1fs', c, time.perf_counter() - t0)
        return (out['content'] or '').strip()
    return narrate
