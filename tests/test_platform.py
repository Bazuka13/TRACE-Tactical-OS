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


def test_api_rejects_non_demo_uploads():
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app)
    assert c.post('/api/v1/demos', content=b'hello', headers={'X-Filename': 'x.txt'}).status_code == 415
    assert c.post('/api/v1/demos', content=b'hello', headers={'X-Filename': 'x.dem'}).status_code == 415
    assert c.get('/api/v1/jobs/not-a-uuid').status_code == 404
    assert c.get('/api/v1/matches').status_code == 200


SMALL_DEMO = DEMOS / 'Match14_last-bullet-vs-fengda-m2-mirage.dem'


@pytest.mark.skipif(not SMALL_DEMO.exists(), reason='demo file not available locally')
def test_real_demo_ingest_end_to_end():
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
    assert {'meta.json', 'frames.parquet', 'rounds.parquet', 'visibility.parquet'} <= names
    assert register_demo(SMALL_DEMO)['deduplicated']
