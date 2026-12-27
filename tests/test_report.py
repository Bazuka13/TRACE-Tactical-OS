# tests/test_report.py  the AI match report: tools over the match, the number guard, the agent loop, the client
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tracecore.insights import llm, match_findings
from tracecore.insights.report import MatchTools, check, write_report
from tracecore.parse import store

MATCH = 'Match14_last-bullet-vs-fengda-m2-mirage'
HAVE_STORE = (store.match_dir(MATCH) / 'meta.json').exists()
FILLER = 'The team kept its structure, traded its entries and played the late rounds with patience. ' * 6


def _tools():
    from tracecore import analytics
    data = {'map_name': 'de_mirage', 'team_names': None,
            **{n: analytics.load(MATCH, n) for n in ('players', 'rounds', 'teams', 'player_rounds')}}
    return MatchTools(data, match_findings(data)), data


def _call(name, args, i=1):
    return {'id': 'call_%d' % i, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}


class Scripted:
    """A model that follows a script: each step is a list of tool calls, or a function (messages) -> text."""
    provider, model = 'fake', 'scripted'

    def __init__(self, *steps):
        self.steps, self.seen = list(steps), []

    def chat(self, messages, tools=None, tool_choice='auto', **kw):
        self.seen.append({'n_messages': len(messages), 'tool_choice': tool_choice, 'tools': [t['function']['name'] for t in tools or []]})
        step = self.steps.pop(0)
        if isinstance(step, list):
            return {'content': None, 'tool_calls': step, 'usage': {'prompt_tokens': 100, 'completion_tokens': 10}}
        return {'content': step(messages), 'tool_calls': [], 'usage': {'prompt_tokens': 100, 'completion_tokens': 50}}


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_tools_read_the_match_tables():
    tools, data = _tools()
    teams = data['teams'].set_index('team_id')
    ts = tools.call('team_stats', {'team': 'fengda'})  # part of the name is enough
    assert ts['team'] == 'FengDa Gaming' and ts['T_side'] == {'rounds': 12, 'won': 0}
    assert ts['opening_duels']['won'] == teams.loc[tools._team('FengDa'), 'opening_kills']
    star = data['players'].sort_values('adr').iloc[-1]
    ps = tools.call('player_stats', {'player': star['name'].upper()})
    assert ps['kills'] == star.kills and ps['adr'] == round(star.adr)
    rd = tools.call('round_detail', {'round': 3})
    r3 = data['rounds'].set_index('round_num').loc[3]
    assert rd['winner'] == tools.c.tn(r3.winner_team_id) and len(rd['players']) >= int(r3.kills)
    # bad arguments come back as an error the model can act on, never as an exception
    assert 'rounds are 1 to 17' in tools.call('round_detail', {'round': 40})['error']
    assert 'the players are' in tools.call('player_stats', {'player': 'nobody'})['error']
    assert tools.call('team_history', {'team': 'x'}) == {'error': 'unknown tool team_history'}  # no history given
    assert 'team_history' not in [s['function']['name'] for s in tools.schemas()]
    ctx = tools.context()
    assert ctx.startswith('Match: FengDa Gaming vs Lastbullet on Mirage.') and 'Lastbullet beat FengDa Gaming 13-4' in ctx


def test_guard_needs_the_datas_numbers_real_rounds_and_citations():
    src = ['Lastbullet won 13 rounds; FengDa won 4 of 17. kills: 20']
    ok = 'Lastbullet won 13 rounds [R3] [R12]. ' + FILLER
    assert check(ok, src, 17) == []
    assert check(ok.replace('13 rounds', '14 rounds'), src, 17) == ['these numbers are not in the data: 14']
    assert check(ok.replace('[R12]', '[R25]'), src, 17) == ['these rounds do not exist: 25']
    assert check(ok.replace(' [R3] [R12]', ''), src, 17) == ['no round is cited as [R<round>]']
    assert check('Too short [R3].', src, 17)[0].startswith('the report is empty or shorter')


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_agent_reads_with_tools_and_writes_a_checked_report():
    tools, _ = _tools()

    def final(messages):
        ts = json.loads(messages[-1]['content'])  # the tool result it just got
        return ('## What decided the match\n%s won %d of %d rounds on CT [R14] [R15].\n## Key players\n## What to work on\n'
                % (ts['team'], ts['CT_side']['won'], ts['CT_side']['rounds'])) + FILLER
    chat = Scripted([_call('team_stats', {'team': 'FengDa Gaming'})], final)
    rep = write_report(tools, chat)
    assert rep['source'] == 'llm' and rep['requests'] == 2 and not rep['retried']
    assert rep['text'].startswith('## What decided the match\nFengDa Gaming won 4 of 5 rounds on CT')
    assert rep['rounds_cited'] == [14, 15] and rep['tool_calls'] == [{'tool': 'team_stats', 'args': {'team': 'FengDa Gaming'}}]
    assert rep['tokens'] == {'prompt_tokens': 200, 'completion_tokens': 60}
    assert chat.seen[0]['tool_choice'] == 'auto' and 'round_detail' in chat.seen[0]['tools']
    assert chat.seen[1]['n_messages'] == 4  # system, match, the tool call, its result


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_invented_numbers_get_one_retry_then_the_template():
    tools, _ = _tools()
    invented = lambda m: '## What decided the match\nLastbullet won 92% of their duels [R3].\n' + FILLER
    fixed = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n' + FILLER
    rep = write_report(tools, Scripted(invented, fixed))
    assert rep['source'] == 'llm' and rep['retried'] and rep['requests'] == 2 and '13-4' in rep['text']
    chat = Scripted(invented, invented)
    rep = write_report(tools, chat)
    assert rep['source'] == 'template' and '92' in rep['error'] and rep['text'].startswith('Lastbullet beat FengDa Gaming 13-4')
    assert chat.seen[1]['tool_choice'] == 'none'  # the retry must answer, not call more tools


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_agent_stops_calling_tools_after_its_budget():
    tools, _ = _tools()
    loop = [[_call('round_detail', {'round': n}, n)] for n in (1, 2, 3)]
    answer = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n' + FILLER
    chat = Scripted(*loop, answer)
    rep = write_report(tools, chat)
    assert rep['source'] == 'llm' and rep['requests'] == 4 and len(rep['tool_calls']) == 3
    assert [s['tool_choice'] for s in chat.seen] == ['auto', 'auto', 'auto', 'none']


def test_provider_settings(monkeypatch):
    for k in ('TRACE_LLM_PROVIDER', 'TRACE_LLM_MODEL', 'TRACE_LLM_API_KEY', 'TRACE_LLM_BASE_URL', 'GROQ_API_KEY', 'GEMINI_API_KEY',
              'OPENROUTER_API_KEY', 'NVIDIA_API_KEY'):
        monkeypatch.delenv(k, raising=False)
    assert llm.client() is None and llm.narrator() is None  # off: nothing leaves the server
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'groq')
    assert llm.client() is None  # no key yet
    monkeypatch.setenv('GROQ_API_KEY', 'test-key-not-real')
    c = llm.client()
    assert (c.provider, c.base_url, c.model) == ('groq', 'https://api.groq.com/openai/v1', 'openai/gpt-oss-120b')
    assert 'test-key' not in repr(c)
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'gemini')
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key-not-real')
    assert llm.client() is None  # gemini needs TRACE_LLM_MODEL
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'openrouter')
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key-not-real')
    assert llm.client().model == 'openrouter/free'  # the router picks a free model that can call tools
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'nvidia')
    monkeypatch.setenv('NVIDIA_API_KEY', 'test-key-not-real')
    assert llm.client() is None  # nvidia needs TRACE_LLM_MODEL
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('TRACE_LLM_MODEL', 'qwen3:8b')
    assert llm.client().base_url == 'http://localhost:11434/v1'  # local: no key needed
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'nope')
    assert llm.client() is None


class _Server:
    """A local stand-in for a provider: records requests, answers from a queue of (status, body, headers)."""

    def __init__(self, answers):
        self.answers, self.requests = list(answers), []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers['content-length'])
                outer.requests.append({'path': self.path, 'auth': self.headers.get('authorization'),
                                       'body': json.loads(self.rfile.read(n))})
                status, body, headers = outer.answers.pop(0)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *a):
                pass
        self.httpd = HTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d/v1' % self.httpd.server_port

    def close(self):
        self.httpd.shutdown()


def test_client_speaks_the_openai_format():
    tool_call = {'id': 'c1', 'type': 'function', 'function': {'name': 'team_stats', 'arguments': '{"team": "A"}'}}
    srv = _Server([(200, {'choices': [{'message': {'content': None, 'tool_calls': [tool_call]}}], 'usage': {'prompt_tokens': 7}}, {}),
                   (429, {'error': 'rate limit'}, {'retry-after': '12'}),
                   (401, {'error': 'bad key'}, {})])
    try:
        c = llm.ChatClient('test', srv.url, 'some-model', api_key='test-key-not-real')
        out = c.chat([{'role': 'user', 'content': 'hi'}], tools=[{'type': 'function', 'function': {'name': 'team_stats'}}])
        assert out['tool_calls'] == [tool_call] and out['usage'] == {'prompt_tokens': 7}
        req = srv.requests[0]
        assert req['path'] == '/v1/chat/completions' and req['auth'] == 'Bearer test-key-not-real'
        assert req['body']['model'] == 'some-model' and req['body']['tool_choice'] == 'auto'
        with pytest.raises(llm.RateLimited) as e:
            c.chat([{'role': 'user', 'content': 'hi'}])
        assert e.value.retry_after == 12.0 and 'tools' not in srv.requests[1]['body']
        with pytest.raises(llm.LLMError, match='answered 401'):
            c.chat([{'role': 'user', 'content': 'hi'}])
    finally:
        srv.close()
    with pytest.raises(llm.LLMError, match='unreachable'):
        llm.ChatClient('test', srv.url, 'm', timeout=2).chat([{'role': 'user', 'content': 'hi'}])


def test_client_waits_out_an_overloaded_provider():
    ok = {'choices': [{'message': {'content': 'ready'}, 'finish_reason': 'stop'}]}
    srv = _Server([(503, {'error': 'high demand'}, {}), (200, ok, {}), (503, {'error': 'high demand'}, {}), (503, {'error': 'high demand'}, {})])
    try:
        c = llm.ChatClient('test', srv.url, 'm', retry_waits=(0,))
        out = c.chat([{'role': 'user', 'content': 'hi'}])
        assert out['content'] == 'ready' and out['finish_reason'] == 'stop' and len(srv.requests) == 2
        with pytest.raises(llm.LLMError, match='answered 503'):  # still overloaded after the retry: a clean error
            c.chat([{'role': 'user', 'content': 'hi'}])
        assert len(srv.requests) == 4
    finally:
        srv.close()
