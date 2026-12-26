"""Accounts and organisation scoping: one organisation never sees another's data, roles are enforced,
sessions expire and can be revoked, sign-in failures are rate-limited."""
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services' / 'api'))

from traceplatform import auth, migrate  # noqa: E402
from traceplatform.db import session_scope  # noqa: E402
from traceplatform.models import AuthSession, DemoFile, Job, Match  # noqa: E402

migrate.upgrade()
import main  # noqa: E402

PW = 'correct horse battery'


def _email(prefix='u'):
    return '%s-%s@example.com' % (prefix, uuid.uuid4().hex[:10])


def make_member(role='owner', org_id=None, email=None):
    """A new account with `role` in a new organisation (or in org_id). Returns (email, org_id)."""
    email = email or _email()
    with session_scope() as s:
        u = auth.create_user(s, email, PW)
        if org_id is None:
            org_id = auth.create_org(s, 'Org %s' % uuid.uuid4().hex[:6], owner=u if role == 'owner' else None).id
            if role != 'owner':
                auth.set_member(s, org_id, u, role)
        else:
            auth.set_member(s, org_id, u, role)
    return email, org_id


def signed_in(email):
    c = TestClient(main.app)
    r = c.post('/api/v1/auth/login', json={'email': email, 'password': PW})
    assert r.status_code == 200, r.text
    return c


def make_match(org_id):
    with session_scope() as s:
        d = DemoFile(org_id=org_id, sha256=uuid.uuid4().hex * 2, size_bytes=1, original_name='x.dem', storage_key='k')
        s.add(d)
        s.flush()
        m = Match(org_id=org_id, demo_file_id=d.id, title='test match', status='pending')
        s.add(m)
        s.flush()
        j = Job(kind='ingest_demo', org_id=org_id, match_id=m.id)
        s.add(j)
        s.flush()
        return str(m.id), str(j.id)


def test_password_hashing():
    h = auth.hash_password('a long password')
    assert h.startswith('scrypt$') and h != auth.hash_password('a long password')  # salted
    assert auth.verify_password('a long password', h)
    assert not auth.verify_password('a long passwore', h) and not auth.verify_password('x', 'garbage')
    with pytest.raises(auth.AuthError):
        auth.check_password_rules('short')


def test_signup_closed_once_accounts_exist(monkeypatch):
    make_member()  # an account exists, so sign-up is closed by default
    c = TestClient(main.app)
    assert c.get('/api/v1/auth/config').json() == {'signup_open': False}
    body = {'email': _email(), 'password': PW, 'org_name': 'New Team'}
    assert c.post('/api/v1/auth/signup', json=body).status_code == 403
    monkeypatch.setenv('TRACE_OPEN_SIGNUP', '1')
    r = c.post('/api/v1/auth/signup', json=body)
    assert r.status_code == 201, r.text
    assert r.json()['orgs'][0]['role'] == 'owner' and r.json()['orgs'][0]['name'] == 'New Team'
    assert c.get('/api/v1/auth/me').json()['user']['email'] == body['email']  # cookie set
    assert c.post('/api/v1/auth/signup', json=body).status_code == 422  # email taken
    assert c.post('/api/v1/auth/signup', json=body | {'email': _email(), 'password': 'short'}).status_code == 422


def test_login_logout_and_bearer_token():
    email, _ = make_member()
    anon = TestClient(main.app)
    assert anon.get('/api/v1/auth/me').status_code == 401
    assert anon.get('/api/v1/matches').status_code == 401
    assert anon.post('/api/v1/auth/login', json={'email': email, 'password': 'wrong password'}).status_code == 401
    c = TestClient(main.app)
    r = c.post('/api/v1/auth/login', json={'email': email.upper(), 'password': PW})  # email is case-insensitive
    assert r.status_code == 200 and r.json()['user']['email'] == email
    token = r.json()['token']
    bearer = TestClient(main.app, headers={'Authorization': 'Bearer ' + token})
    assert bearer.get('/api/v1/auth/me').status_code == 200
    assert c.post('/api/v1/auth/logout').status_code == 200
    assert c.get('/api/v1/auth/me').status_code == 401
    assert bearer.get('/api/v1/auth/me').status_code == 401  # same session: gone for every client


def test_failed_logins_are_rate_limited():
    email, _ = make_member()
    c = TestClient(main.app)
    for _ in range(5):
        assert c.post('/api/v1/auth/login', json={'email': email, 'password': 'wrong password'}).status_code == 401
    assert c.post('/api/v1/auth/login', json={'email': email, 'password': PW}).status_code == 429


def test_expired_session_is_rejected():
    email, _ = make_member()
    c = signed_in(email)
    from sqlalchemy import select
    from traceplatform.models import User
    with session_scope() as s:
        uid = s.scalar(select(User.id).where(User.email == email))
        for sess in s.scalars(select(AuthSession).where(AuthSession.user_id == uid)):
            sess.expires_at = auth.utcnow() - timedelta(seconds=1)
    assert c.get('/api/v1/auth/me').status_code == 401


def test_scouting_sources():
    from tracecore.analytics import scouting
    email, _ = make_member('player')
    c = signed_in(email)
    assert c.get('/api/v1/scouting', params={'team': 'Natus Vincere'}).status_code == 404  # org has no matches
    assert c.get('/api/v1/scouting', params={'team': 'x', 'source': 'web'}).status_code == 422
    try:
        have_corpus = bool(scouting.find_team('Natus Vincere', match_ids=scouting.corpus_matches()))
    except Exception:  # noqa: BLE001
        have_corpus = False
    if have_corpus:
        r = c.get('/api/v1/scouting', params={'team': 'Natus Vincere', 'map': 'de_mirage', 'source': 'pro'})
        assert r.status_code == 200 and r.json()['source'] == 'pro' and r.json()['maps']


def test_password_change_signs_out_other_sessions():
    email, _ = make_member()
    a, b = signed_in(email), signed_in(email)
    assert a.post('/api/v1/auth/password', json={'current': 'nope nope nope', 'new': 'a new password!'}).status_code == 401
    assert a.post('/api/v1/auth/password', json={'current': PW, 'new': 'a new password!'}).status_code == 200
    assert a.get('/api/v1/auth/me').status_code == 200   # this browser got a new session
    assert b.get('/api/v1/auth/me').status_code == 401   # the other one is signed out


def test_organisations_never_see_each_other():
    ea, org_a = make_member()
    eb, org_b = make_member()
    mid, jid = make_match(org_a)
    a, b = signed_in(ea), signed_in(eb)
    assert mid in [m['id'] for m in a.get('/api/v1/matches').json()['matches']]
    assert mid not in [m['id'] for m in b.get('/api/v1/matches').json()['matches']]
    assert a.get('/api/v1/matches/%s' % mid).status_code == 200
    for path in ('/api/v1/matches/%s' % mid, '/api/v1/matches/%s/stats' % mid,
                 '/api/v1/matches/%s/heatmap' % mid, '/api/v1/jobs/%s' % jid):
        assert b.get(path).status_code == 404, path  # as if it did not exist
    assert a.get('/api/v1/matches/%s/stats' % mid).status_code == 409  # exists, but still pending


def test_roles_are_enforced():
    owner, org = make_member('owner')
    player, _ = make_member('player', org_id=org)
    analyst, _ = make_member('analyst', org_id=org)
    p, an, ow = signed_in(player), signed_in(analyst), signed_in(owner)
    junk = {'content': b'hello', 'headers': {'X-Filename': 'x.dem'}}
    assert p.post('/api/v1/demos', **junk).status_code == 403       # players only view
    assert an.post('/api/v1/demos', **junk).status_code == 415      # analysts may upload (this is not a demo)
    assert p.get('/api/v1/matches').status_code == 200
    assert an.post('/api/v1/org/members', json={'email': _email(), 'role': 'player', 'password': PW}).status_code == 403
    new = _email('new')
    r = ow.post('/api/v1/org/members', json={'email': new, 'role': 'analyst', 'password': PW})
    assert r.status_code == 201 and new in [m['email'] for m in r.json()['members']]
    assert signed_in(new).get('/api/v1/auth/me').json()['orgs'][0]['role'] == 'analyst'
    me = ow.get('/api/v1/auth/me').json()['user']['id']
    assert ow.patch('/api/v1/org/members/%s' % me, json={'role': 'analyst'}).status_code == 422  # last owner
    assert ow.patch('/api/v1/org/members/%s' % me, json={'role': 'king'}).status_code == 422
    pid = [m['user_id'] for m in ow.get('/api/v1/org/members').json()['members'] if m['email'] == player][0]
    assert ow.delete('/api/v1/org/members/%s' % pid).status_code == 200
    assert p.get('/api/v1/matches').status_code == 403  # no organisation left


def test_choosing_the_organisation():
    email, org1 = make_member()
    c = signed_in(email)
    org2 = c.post('/api/v1/orgs', json={'name': 'Second Team'}).json()
    mid, _ = make_match(uuid.UUID(org2['id']))
    assert mid not in [m['id'] for m in c.get('/api/v1/matches').json()['matches']]  # first org by default
    got = c.get('/api/v1/matches', headers={'X-Org': org2['slug']}).json()['matches']
    assert mid in [m['id'] for m in got]
    assert c.get('/api/v1/matches', headers={'X-Org': 'someone-else'}).status_code == 404


def test_cookie_requests_from_other_sites_are_refused():
    email, _ = make_member('analyst')
    c = signed_in(email)
    junk = {'content': b'hello', 'headers': {'X-Filename': 'x.dem'}}
    assert c.post('/api/v1/demos', content=b'hello',
                  headers={'X-Filename': 'x.dem', 'Origin': 'https://evil.example'}).status_code == 403
    assert c.post('/api/v1/demos', content=b'hello',
                  headers={'X-Filename': 'x.dem', 'Origin': 'http://localhost:5173'}).status_code == 415
    assert c.post('/api/v1/demos', **junk).status_code == 415


def test_cli_creates_accounts(monkeypatch, capsys):
    from traceplatform.__main__ import main as cli
    email = _email('cli')
    monkeypatch.setenv('TRACE_NEW_PASSWORD', PW)
    assert cli(['user', 'add', email, '--org', 'cli-team-%s' % uuid.uuid4().hex[:4], '--role', 'analyst']) == 0
    assert signed_in(email).get('/api/v1/auth/me').json()['orgs'][0]['role'] == 'analyst'
    assert cli(['user', 'disable', email]) == 0
    assert TestClient(main.app).post('/api/v1/auth/login', json={'email': email, 'password': PW}).status_code == 401
