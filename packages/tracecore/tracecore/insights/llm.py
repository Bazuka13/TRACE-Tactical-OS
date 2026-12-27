# tracecore/insights/llm.py
"""Optional LLM narration of the summary. Off unless TRACE_LLM_PROVIDER names a registered provider.

The model is given only the headline and the key findings (their text and facts) and asked to rewrite
them as a short paragraph. tracecore.insights.summary keeps its text only if every number in it is one the
findings state; otherwise the plain template is used. Nothing leaves the server while no provider is set.

A provider is a function (prompt: str, model: str | None) -> str registered in PROVIDERS.
"""
import json
import logging
import os

log = logging.getLogger('trace.insights')

INSTRUCTIONS = (
    'You write the summary of a Counter-Strike 2 match for the team\'s coach. Rewrite the findings below as one '
    'short paragraph (at most 120 words) in plain, neutral English. Use only the facts given: do not add numbers, '
    'players, rounds or claims that are not in the findings, and keep every number exactly as written. Start with '
    'the result. No headings, no lists, no emojis.'
)

PROVIDERS = {}


def build_prompt(headline, points):
    findings = [{'title': p['title'], 'text': p['text'], 'facts': p['facts']} for p in points]
    return '%s\n\nResult: %s\n\nFindings:\n%s' % (INSTRUCTIONS, headline, json.dumps(findings, indent=1, ensure_ascii=False))


def narrator():
    """A function (headline, points) -> text for the configured provider, or None (template only)."""
    name = os.environ.get('TRACE_LLM_PROVIDER', '').strip().lower()
    if not name:
        return None
    provider = PROVIDERS.get(name)
    if provider is None:
        log.warning('TRACE_LLM_PROVIDER=%s is not a known provider (%s); using the template', name, ', '.join(PROVIDERS) or 'none')
        return None
    model = os.environ.get('TRACE_LLM_MODEL') or None
    return lambda headline, points: provider(build_prompt(headline, points), model)
