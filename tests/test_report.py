# tests/test_report.py  the AI match report: tools over the match, the number guard, the agent loop, the client
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tracecore.insights import llm, match_findings
from tracecore.insights.report import VERIFY, MatchTools, check, tidy, write_report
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
    """A model that follows a script: each step is a list of tool calls, or a function (messages) -> text.
    The fact check (a request with the VERIFY prompt) answers from `verdicts`, by default that every claim holds."""
    provider, model = 'fake', 'scripted'

    def __init__(self, *steps, verdicts=()):
        self.steps, self.seen, self.verdicts, self.checked = list(steps), [], list(verdicts), []

    def chat(self, messages, tools=None, tool_choice='auto', **kw):
        if messages[0]['content'] == VERIFY:
            self.checked.append(messages[-1]['content'])
            return {'content': self.verdicts.pop(0) if self.verdicts else '{"problems": []}', 'tool_calls': [], 'usage': {}}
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
    assert tools.call('biggest_swings', {'': {}}) == tools.call('biggest_swings', {})  # stray arguments are ignored
    assert 'team_history' not in [s['function']['name'] for s in tools.schemas()]
    ctx = tools.context()
    assert ctx.startswith('Match: FengDa Gaming vs Lastbullet on Mirage.') and 'Lastbullet beat FengDa Gaming 13-4' in ctx
    # without a win model there are no moments to offer
    assert 'moments' not in [s['function']['name'] for s in tools.schemas()]
    assert tools.call('moments', {})['note'] == 'no win-probability model for this match'


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_tools_give_impact_and_the_moments():
    from tracecore.insights.__main__ import match_data
    from tracecore.models import winprob
    if winprob.load() is None:
        pytest.skip('no win probability model')
    data = match_data(MATCH)
    tools = MatchTools(data, match_findings(data))
    assert 'moments' in [s['function']['name'] for s in tools.schemas()]
    mo = tools.call('moments', {})
    assert mo['highlights'] and mo['mistakes'] and all(h['what'] and h['round'] >= 1 for h in mo['highlights'])
    top = data['impact'].sort_values('impact').iloc[-1]
    name = tools.c.pname[int(top.slot)]
    assert tools.call('player_stats', {'player': name})['impact_per_round'] == round(float(top.impact), 1)
    assert all(h['player'] == name for h in tools.call('moments', {'player': name})['highlights'])
    ctx = tools.context()
    assert 'impact: percentage points of round win chance' in ctx and 'impact %s' % round(float(top.impact), 1) in ctx


def test_guard_needs_the_datas_numbers_real_rounds_and_citations():
    src = ['Lastbullet won 13 rounds; FengDa won 4 of 17. kills: 20']
    ok = 'Lastbullet won 13 rounds [R3] [R12]. ' + FILLER
    assert check(ok, src, 17) == []
    assert check(ok.replace('13 rounds', '14 rounds'), src, 17) == ['these numbers are not in the data: 14']
    assert check(ok.replace('[R12]', '[R25]'), src, 17) == ['these rounds do not exist: 25']
    assert check(ok.replace(' [R3] [R12]', ''), src, 17) == ['no round is cited as [R<round>]']
    assert check('Too short [R3].', src, 17)[0].startswith('the report is empty or shorter')


def test_tidy_keeps_only_round_citations_and_shortens_runs():
    assert tidy('Won [R1, R13] and [R2] [R3] [R4] [R5] [R6].') == 'Won [R1] [R13] and [R2]\u2013[R6].'
    assert tidy('Lost [R3] [R7] [R9] [R12] [R15] in a row.') == 'Lost [R3] [R7] [R9] in a row.'
    assert tidy('Strong T side [findings] [Miami stats] [R4], see [the replay](/match/1).') == 'Strong T side [R4], see [the replay](/match/1).'
    assert tidy('Plants won [ R14 ][R 15] and retakes lost [R3\u20118].') == 'Plants won [R14][R15] and retakes lost [R3]\u2013[R8].'


def test_guard_catches_comparisons_the_data_does_not_make():
    src = ['Lastbullet won 13 rounds; FengDa won 4 of 17. kills: 20']
    ok = 'Lastbullet won 13 rounds [R3]. ' + FILLER
    assert check(ok.replace('won 13', 'won more than twice as many, 13,'), src, 17) == ['comparisons the data does not make: twice as']
    assert check(ok.replace('won 13', 'doubled up and won 13'), src, 17) == ['comparisons the data does not make: doubled']
    assert check(ok.replace('won 13', 'won twice in a row, then 13'), src, 17) == []  # twice: two times, not a comparison
    assert check(ok.replace('won 13', 'won twice as many, 13,'), src + ['he won twice as many'], 17) == []  # the data's own words


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_guard_catches_numbers_given_to_the_wrong_team():
    tools, _ = _tools()
    src = [tools.context()]
    under = lambda team: '## What to work on\n**%s**\n- They won 12 of 17 opening duels [R3].\n' % team + FILLER
    assert check(under('FengDa Gaming'), src, 17, tools) == [
        'numbers given to the wrong team or player: "12 of 17" belongs to Lastbullet, not FengDa Gaming']
    assert check(under('Lastbullet'), src, 17, tools) == []
    assert check(under('FengDa Gaming').replace('12 of 17', 'twelve of seventeen'), src, 17, tools) == [
        'numbers given to the wrong team or player: "12 of 17" belongs to Lastbullet, not FengDa Gaming']
    # a line under one team that names the other can be about either: no false alarm
    both = '## What to work on\n**FengDa Gaming**\n- Lastbullet won 12 of 17 opening duels; win more of them [R3].\n' + FILLER
    assert check(both, src, 17, tools) == []
    assert check(under('FengDa Gaming'), src, 17) == []  # without the tools only the numbers themselves are checked
    # a team is checked against its own lines, not one of its players': FengDa did 150 utility damage, Trash 121
    team = '## What to work on\n**FengDa Gaming**\n- Their utility damage was %s [R3].\n' + FILLER
    assert check(team % 121, src, 17, tools) == ['numbers given to the wrong team or player: 121 belongs to Trash, not FengDa Gaming']
    assert check(team % 150, src, 17, tools) == []
    assert check(team % '150 vs 136', src, 17, tools) == []  # a comparison carries the other team's number
    assert check(team % '150 [R1] [R5]; in rounds (8, 10, 12) and the streak (7\u201112) it was 150', src, 17, tools) == []
    assert 'Lastbullet: won 13 of 17 rounds' in src[0] and 'won the opening duel in 12 rounds and won 12 of those rounds' in src[0]
    # a player is checked against his own numbers, not a teammate's: Miami had 114 ADR, Lan 101
    line = '## Key players\n- **Lan (Lastbullet)** - 17 kills and 114 ADR [R3].\n' + FILLER
    assert check(line, src, 17, tools) == ['numbers given to the wrong team or player: 114 belongs to Miami, not Lan']
    assert check(line.replace('114', '101'), src, 17, tools) == []


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_agent_reads_with_tools_and_writes_a_checked_report():
    tools, _ = _tools()

    def final(messages):
        ts = json.loads(messages[-1]['content'])  # the tool result it just got
        return ('## What decided the match\n%s won %d of %d rounds on CT [R14] [R15].\n## Key players\n## What to work on\n'
                % (ts['team'], ts['CT_side']['won'], ts['CT_side']['rounds'])) + FILLER
    chat = Scripted([_call('team_stats', {'team': 'FengDa Gaming'})], final)
    rep = write_report(tools, chat)
    assert rep['source'] == 'llm' and rep['requests'] == 2 and not rep['retried'] and rep['dropped'] == []
    assert rep['text'].startswith('## What decided the match\nFengDa Gaming won 4 of 5 rounds on CT')
    assert rep['rounds_cited'] == [14, 15] and rep['tool_calls'] == [{'tool': 'team_stats', 'args': {'team': 'FengDa Gaming'}}]
    assert rep['tokens'] == {'prompt_tokens': 200, 'completion_tokens': 60}
    assert chat.seen[0]['tool_choice'] == 'auto' and 'round_detail' in chat.seen[0]['tools']
    assert chat.seen[1]['n_messages'] == 4  # system, match, the tool call, its result
    assert rep['verified'] is None and not chat.checked  # the model's fact check is off unless asked for
    # the same call twice gets a pointer to the first result, which is not counted twice
    seen = []
    answer = lambda m: seen.append(m[-1]['content']) or '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n' + FILLER
    rep = write_report(tools, Scripted([_call('threat_report', {}, 1)], [_call('threat_report', {}, 2)], answer))
    assert len(rep['tool_calls']) == 2 and 'already called threat_report' in seen[0]


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_invented_numbers_get_one_retry_then_the_template():
    tools, _ = _tools()
    invented = lambda m: '## What decided the match\nLastbullet won 92% of their duels [R3].\n' + FILLER
    fixed = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n' + FILLER
    rep = write_report(tools, Scripted(invented, fixed))
    assert rep['source'] == 'llm' and rep['retried'] and rep['requests'] == 2 and '13-4' in rep['text']  # nothing left to cite
    chat = Scripted(invented, invented)
    rep = write_report(tools, chat)
    assert rep['source'] == 'template' and '92' in rep['error'] and rep['text'].startswith('Lastbullet beat FengDa Gaming 13-4')
    assert chat.seen[1]['tools'] == []  # the retry must answer: no tools on offer
    assert rep['requests'] == 2 and rep['verified'] is None and not chat.checked  # a failed report is not fact-checked


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_a_sentence_that_fails_is_dropped():
    tools, _ = _tools()
    wrong = '- FengDa Gaming won 12 of 17 opening duels.'  # Lastbullet's
    draft = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n## What to work on\n%s\n' % wrong + FILLER
    rep = write_report(tools, Scripted(draft))
    assert rep['source'] == 'llm' and rep['requests'] == 1 and not rep['retried'] and rep['dropped'] == [wrong]
    assert wrong not in rep['text'] and rep['text'].startswith('## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].')


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_the_fact_check_drops_what_the_data_shows_wrong():
    tools, _ = _tools()
    claim = 'FengDa Gaming won every round on T.'
    first = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3]. %s\n' % claim + FILLER
    problem = {'quote': claim, 'evidence': 'T side won 0 of 12', 'why': 'they won none'}
    chat = Scripted(first, verdicts=['Here is my check:\n' + json.dumps({'problems': [problem]})])
    rep = write_report(tools, chat, verify=True)
    assert rep['source'] == 'llm' and rep['requests'] == 2 and claim not in rep['text']
    assert rep['verified'] == {'problems': [problem], 'kept': [problem], 'dropped': [claim]}
    assert chat.checked[0].startswith('MATCH DATA\nMatch: FengDa Gaming vs Lastbullet') and claim in chat.checked[0]
    # evidence that is not in the data, word for word, does not count: the report stays as written
    made_up = dict(problem, evidence='FengDa lost all their rounds')
    rep = write_report(tools, Scripted(first, verdicts=[json.dumps({'problems': [made_up]})]), verify=True)
    assert claim in rep['text'] and rep['verified']['kept'] == [] and rep['verified']['problems'] == [made_up]
    # an answer the check cannot read keeps the report as written; by default the check is the client's choice
    rep = write_report(tools, Scripted(first, verdicts=['Looks fine to me.']), verify=True)
    assert rep['requests'] == 2 and rep['verified']['problems'] is None and rep['verified']['unread']['content'] == 'Looks fine to me.'
    assert write_report(tools, Scripted(first))['verified'] is None
    on = Scripted(first)
    on.verify = True
    assert write_report(tools, on)['requests'] == 2

    class Busy(Scripted):  # the provider fails on the fact check: the report already passed, so it stays
        def chat(self, messages, *a, **kw):
            if messages[0]['content'] == VERIFY:
                raise llm.LLMError('groq answered 413: request too large')
            return super().chat(messages, *a, **kw)
    rep = write_report(tools, Busy(first), verify=True)
    assert rep['source'] == 'llm' and rep['verified']['problems'] is None and '413' in rep['verified']['error']


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_agent_stops_calling_tools_after_its_budget():
    tools, _ = _tools()
    loop = [[_call('round_detail', {'round': n}, n)] for n in (1, 2, 3)]
    answer = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n' + FILLER
    chat = Scripted(*loop, answer)
    rep = write_report(tools, chat)
    assert rep['source'] == 'llm' and rep['requests'] == 4 and len(rep['tool_calls']) == 3
    assert [bool(s['tools']) for s in chat.seen] == [True, True, True, False]  # the last one may only answer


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
    assert c.max_tokens == 3000  # fits the free plan's 8000 tokens a minute
    monkeypatch.setenv('TRACE_LLM_MAX_TOKENS', '1500')
    assert llm.client().max_tokens == 1500
    assert 'test-key' not in repr(c) and not c.verify
    monkeypatch.setenv('TRACE_LLM_VERIFY', '1')
    assert llm.client().verify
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
                   (429, {'error': 'rate limit'}, {'retry-after': '120'}),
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
        assert e.value.retry_after == 120.0 and 'tools' not in srv.requests[1]['body']  # too long to wait for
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


def test_client_waits_for_a_short_rate_limit():
    ok = {'choices': [{'message': {'content': 'ready'}, 'finish_reason': 'stop'}]}
    srv = _Server([(429, {'error': 'tokens per minute'}, {'x-ratelimit-reset-tokens': '0.05s'}), (200, ok, {})])
    try:
        c = llm.ChatClient('test', srv.url, 'm', max_tokens=3000)
        assert c.chat([{'role': 'user', 'content': 'hi'}], max_tokens=8192)['content'] == 'ready'
        assert len(srv.requests) == 2 and srv.requests[1]['body']['max_tokens'] == 3000  # the provider's cap wins
    finally:
        srv.close()
    assert llm.retry_after({'x-ratelimit-reset-requests': '14m24s'}) == 864.0
    assert llm.retry_after({'retry-after': '7'}) == 7.0 and llm.retry_after({}) is None


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_a_rejected_tool_call_turns_into_the_answer():
    tools, _ = _tools()

    class Chat(Scripted):
        def chat(self, messages, tools=None, tool_choice='auto', **kw):
            if tools:  # what Groq answers when gpt-oss makes a tool call it cannot parse
                self.seen.append({'tools': [t['function']['name'] for t in tools]})
                raise llm.LLMError('groq answered 400: {"error":{"code":"tool_use_failed"}}')
            return super().chat(messages, tools, tool_choice, **kw)
    answer = lambda m: '## What decided the match\nLastbullet beat FengDa Gaming 13-4 [R3].\n' + FILLER
    chat = Chat(answer)
    rep = write_report(tools, chat)
    assert rep['source'] == 'llm' and rep['requests'] == 1 and len(chat.seen) == 2
    with pytest.raises(llm.LLMError, match='answered 401'):  # any other provider error still stops the report
        write_report(tools, type('C', (Scripted,), {'chat': lambda self, *a, **k: (_ for _ in ()).throw(llm.LLMError('x answered 401'))})())
