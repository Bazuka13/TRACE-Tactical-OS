import sys
from pathlib import Path

import pytest
from sqlalchemy import select

from tracecore.config import DEMOS
from traceplatform import migrate
from traceplatform.config import get_settings
from traceplatform.db import session_scope
from traceplatform.models import Job, Match
from traceplatform.storage import LocalStorage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services' / 'api'))

migrate.upgrade()


def test_settings_are_isolated_for_tests():
    s = get_settings()
    assert s.database_url.startswith('sqlite') and s.storage_backend == 'local' and s.inline_jobs


def test_local_storage_roundtrip_and_key_safety(tmp_path):
    st = LocalStorage(tmp_path)
    st.put_bytes('a/b.txt', b'x')
    assert st.exists('a/b.txt') and st.get_bytes('a/b.txt') == b'x' and st.list('a/') == ['a/b.txt']
    st.delete('a/b.txt')
    assert not st.exists('a/b.txt')
    with pytest.raises(ValueError):
        st.put_bytes('../escape.txt', b'x')


def test_broken_demo_fails_cleanly_and_can_be_retried(tmp_path):
    from traceplatform.ingest import register_demo
    from traceplatform.jobs import enqueue
    f = tmp_path / 'broken.dem'
    f.write_bytes(b'PBDEMS2\x00' + b'\x00' * 64)
    r = register_demo(f)
    assert not r['deduplicated'] and r['job_id']
    enqueue(r['job_id'])
    with session_scope() as s:
        job = s.get(Job, __import__('uuid').UUID(r['job_id']))
        match = s.get(Match, job.match_id)
        assert job.status == 'failed' and job.error and job.attempts == 1
        assert match.status == 'failed' and match.error
    again = register_demo(f)  # same file: deduplicated, but a failed match is queued again
    assert again['deduplicated'] and again['job_id'] and again['match_id'] == r['match_id']


def _signed_in_client(org_id=None, role='owner'):
    """A test client signed in as a new account with `role` in org_id (or a new organisation)."""
    import uuid
    from fastapi.testclient import TestClient
    from traceplatform import auth
    import main
    email = 'p-%s@example.com' % uuid.uuid4().hex[:10]
    with session_scope() as s:
        u = auth.create_user(s, email, 'platform test password')
        if org_id is None:
            org_id = auth.create_org(s, 'Platform tests').id
        auth.set_member(s, org_id, u, role)
    c = TestClient(main.app)
    assert c.post('/api/v1/auth/login', json={'email': email, 'password': 'platform test password'}).status_code == 200
    return c


def test_api_rejects_non_demo_uploads():
    c = _signed_in_client()
    assert c.post('/api/v1/demos', content=b'hello', headers={'X-Filename': 'x.txt'}).status_code == 415
    assert c.post('/api/v1/demos', content=b'hello', headers={'X-Filename': 'x.dem'}).status_code == 415
    assert c.get('/api/v1/jobs/not-a-uuid').status_code == 404
    assert c.get('/api/v1/matches').status_code == 200


SMALL_DEMO = DEMOS / 'Match14_last-bullet-vs-fengda-m2-mirage.dem'


@pytest.mark.skipif(not SMALL_DEMO.exists(), reason='demo file not available locally')
def test_real_demo_ingest_end_to_end(monkeypatch):
    from traceplatform.ingest import register_demo
    from traceplatform.jobs import enqueue
    from traceplatform.storage import get_storage
    r = register_demo(SMALL_DEMO)
    enqueue(r['job_id'])
    with session_scope() as s:
        m = s.scalar(select(Match).where(Match.id == __import__('uuid').UUID(r['match_id'])))
        assert m.status == 'ready', m.error
        assert m.n_rounds == len(m.rounds) == 17 and len(m.players) == 10
        assert {m.score0, m.score1} == {4, 13}
        keys = get_storage().list(m.store_prefix)
    names = {k.rsplit('/', 1)[-1] for k in keys}
    assert {'meta.json', 'frames.parquet', 'rounds.parquet', 'visibility.parquet', 'scoreboard.parquet',
            'players.parquet', 'player_rounds.parquet', 'teams.parquet'} <= names
    assert register_demo(SMALL_DEMO)['deduplicated']

    # the stats and heatmap endpoints read the store back from object storage (no local copy kept)
    with session_scope() as s:
        org_id = s.get(Match, __import__('uuid').UUID(r['match_id'])).org_id
    c = _signed_in_client(org_id, role='player')
    st = c.get('/api/v1/matches/%s/stats' % r['match_id'])
    assert st.status_code == 200, st.text
    body = st.json()
    assert len(body['players']) == 10 and len(body['rounds']) == 17 and len(body['teams_stats']) == 2
    assert sum(p['kills'] for p in body['players']) > 0
    assert all(p['damage_game'] is not None for p in body['players'])  # the game's own figures ride along
    hm = c.get('/api/v1/matches/%s/heatmap?side=1&phase=early&bins=32' % r['match_id'])
    assert hm.status_code == 200 and hm.json()['frames'] > 0 and len(hm.json()['levels']['0']) == 32
    assert c.get('/api/v1/matches/%s/heatmap?phase=nope' % r['match_id']).status_code == 422

    # match detail: times carry their UTC offset; nothing in progress once ready
    d = c.get('/api/v1/matches/%s' % r['match_id']).json()
    assert d['progress'] is None and d['created_at'].endswith('+00:00')
    # 2D replay of one round, read from object storage
    rp = c.get('/api/v1/matches/%s/rounds/2/replay' % r['match_id'])
    assert rp.status_code == 200, rp.text
    rb = rp.json()
    assert rb['round'] == 2 and len(rb['frames']['x']) == 10 * len(rb['ticks']) and rb['map'] == 'de_mirage'
    assert c.get('/api/v1/matches/%s/rounds/99/replay' % r['match_id']).status_code == 404
    # radar info and image (public game data)
    import main
    from fastapi.testclient import TestClient
    assert TestClient(main.app).get('/api/v1/maps/de_mirage').json()['levels'] == [0]
    assert TestClient(main.app).get('/api/v1/maps/de_nope').status_code == 404
    img = TestClient(main.app).get('/api/v1/maps/de_mirage/radar/0')
    assert img.status_code in (200, 404) and (img.status_code == 404 or img.content[:4] == b'\x89PNG')
    # teams that can be scouted in this organisation
    teams = c.get('/api/v1/scouting/teams?source=org').json()['teams']
    assert {t['team'] for t in teams} >= {d['teams'][0], d['teams'][1]}
    # round win probability: saved during processing when a model is installed, else 404
    from tracecore.models import winprob
    wp = c.get('/api/v1/matches/%s/winprob' % r['match_id'])
    if winprob.load() is None:
        assert wp.status_code == 404
    else:
        assert wp.status_code == 200, wp.text
        w = wp.json()
        assert sorted(map(int, w['rounds'])) == list(range(1, 18))
        r1 = w['rounds']['1']
        assert len(r1['t']) == len(r1['p']) > 20 and all(0 <= p <= 1 for p in r1['p'])
        assert w['swings'] and len(w['top_swings']) <= 10 and w['model']['version'] == winprob.model_id(winprob.load())
        # win probability added: per player impact and the parts of every round; highlights and mistakes
        im = c.get('/api/v1/matches/%s/impact' % r['match_id'])
        assert im.status_code == 200, im.text
        im = im.json()
        assert len(im['players']) == 10 and all(p['name'] and 'impact' in p for p in im['players'])
        assert {x['round_num'] for x in im['rounds']} == set(range(1, 18))
        assert [p['impact'] for p in im['players']] == sorted((p['impact'] for p in im['players']), reverse=True)
        mo = c.get('/api/v1/matches/%s/moments' % r['match_id'])
        assert mo.status_code == 200, mo.text
        mo = mo.json()
        assert 1 <= len(mo['highlights']) <= 10 and all(h['text'] and 1 <= h['round_num'] <= 17 for h in mo['highlights'])
        assert mo['mistakes'] and all(x['text'] and x['cost'] >= 0.03 for x in mo['mistakes'])
    # the written summary: headline with the score, key points linked to rounds, every finding behind it
    sm = c.get('/api/v1/matches/%s/summary' % r['match_id'])
    assert sm.status_code == 200, sm.text
    sj = sm.json()
    assert sj['summary']['source'] == 'template' and '13-4' in sj['summary']['headline']
    assert 1 <= len(sj['summary']['points']) <= 6 and sj['findings'][0]['id'] == 'result'
    assert all(set(f['rounds']) <= set(range(1, 18)) for f in sj['findings'])
    # the AI report: off without a provider; with one (a scripted model here) the agent reads the match through
    # its tools, the numbers are checked, and the report is saved with the match so it is written once
    import json
    from tracecore.insights import llm
    for k in ('TRACE_LLM_PROVIDER', 'TRACE_LLM_API_KEY', 'GROQ_API_KEY'):
        monkeypatch.delenv(k, raising=False)
    url = '/api/v1/matches/%s/report' % r['match_id']
    assert c.get(url).json() == {'available': False, 'provider': None, 'model': None, 'report': None}
    analyst = _signed_in_client(org_id, role='analyst')
    assert analyst.post(url).status_code == 409
    assert c.post(url).status_code == 403  # a player cannot spend the provider's quota

    class Scripted:
        provider, model, calls = 'fake', 'scripted', 0  # calls: requests over all runs

        def __init__(self):
            self.n = 0

        def chat(self, messages, tools=None, tool_choice='auto', **kw):
            Scripted.calls += 1
            self.n += 1
            if tool_choice == 'auto' and self.n == 1:
                call = {'id': 'c1', 'type': 'function', 'function': {'name': 'team_stats', 'arguments': json.dumps({'team': d['teams'][0]})}}
                return {'content': None, 'tool_calls': [call], 'usage': {}}
            ts = json.loads(messages[-1]['content'])
            text = '## What decided the match\n%s won %d rounds [R1] [R2].\n' % (ts['team'], ts['rounds_won'])
            return {'content': text + 'They traded well and kept their structure in the late rounds. ' * 9, 'tool_calls': [], 'usage': {}}
    monkeypatch.setenv('TRACE_LLM_PROVIDER', 'groq')
    monkeypatch.setenv('GROQ_API_KEY', 'test-key-not-real')
    monkeypatch.setattr(llm, 'client', lambda: Scripted())
    w = analyst.post(url)
    assert w.status_code == 200, w.text
    rep = w.json()['report']
    assert rep['source'] == 'llm' and rep['rounds_cited'] == [1, 2] and rep['requests'] == 2
    assert w.json()['available'] and w.json()['provider'] == 'groq'
    assert any(k.endswith('analytics/ai_report.json') for k in get_storage().list(m.store_prefix))
    assert c.get(url).json()['report']['text'] == rep['text']  # everyone in the org can read it
    assert analyst.post(url).json()['report']['created_at'] == rep['created_at'] and Scripted.calls == 2  # saved: no new requests
    assert analyst.post(url + '?refresh=true').status_code == 200 and Scripted.calls == 4

    # player threat: risk in the replay frames and the per-death report, when a model is installed
    from tracecore.models import threat
    th = c.get('/api/v1/matches/%s/threat' % r['match_id'])
    if threat.load() is None:
        assert th.status_code == 404 and rb['frames']['risk'] is None
    else:
        assert th.status_code == 200, th.text
        tj = th.json()
        assert len(tj['deaths']) > 100 and len(tj['players']) == 10
        assert all(0 <= x['risk_before'] <= 1 for x in tj['deaths'])
        risk = rb['frames']['risk']
        assert len(risk) == len(rb['frames']['x'])
        pairs = list(zip(risk, rb['frames']['alive']))
        assert all(v is None for v, alive in pairs if not alive)
        assert sum(v is not None for v, alive in pairs if alive) > 0.95 * sum(alive for _, alive in pairs)


def test_web_app_pages_open_directly():
    """/match/<id> and other app pages get the web app's index.html; API paths keep their 404."""
    import main
    from fastapi.testclient import TestClient
    if not main.DIST_DIR.exists():
        pytest.skip('web app not built')
    c = TestClient(main.app)
    for path in ('/', '/match/0b1c', '/match/0b1c/replay', '/scouting'):
        r = c.get(path)
        assert r.status_code == 200 and '<div id="root">' in r.text, path
    assert c.get('/api/v1/no-such-endpoint').status_code == 404
    assert c.get('/assets/no-such-file.js').status_code == 404


def test_health_and_no_legacy_routes():
    """The old unversioned API (replay WebSocket, CV, GSI live feed, videos) is gone; /health reports the models."""
    import main
    from fastapi.testclient import TestClient
    h = TestClient(main.app).get('/health').json()
    assert h['status'] == 'ok' and set(h['models']) == {'winprob', 'threat'}
    paths = set(main.app.openapi()['paths'])  # every endpoint, including the included routers
    old = ('/ws', '/matches', '/videos', '/api/cv', '/api/gsi', '/api/demos', '/api/available_demos')
    assert not [p for p in paths if p.startswith(old)]
    assert '/api/v1/matches/{match_id}/summary' in paths and '/health' in paths
    assert all(p.startswith(('/api/v1/', '/api/auth/', '/api/orgs')) for p in paths - {'/health'}), sorted(paths)
