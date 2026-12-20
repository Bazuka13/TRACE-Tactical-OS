import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'services' / 'api'))
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from tracecore.config import FEATS  # noqa: E402

client = TestClient(main.app)
MATCH = 'Match01_morningstar-vs-fengda-m1-mirage'
HAS_MATCH = (FEATS / (MATCH + '_players.parquet')).exists()


def test_health():
    r = client.get('/health')
    assert r.status_code == 200
    assert r.json()['status'] == 'ok'


def test_academic_endpoints_removed():
    assert client.get('/api/ml/metrics').status_code == 404


@pytest.mark.parametrize('name', ['../../etc/passwd', 'C:/Windows/win.ini', '..\\x.dem', 'a/b.dem', 'x.txt'])
def test_demo_process_rejects_paths(name):
    r = client.post('/api/demos/process', json={'demo_name': name}).json()
    assert r['ok'] is False


def test_match_id_must_be_safe():
    assert client.get('/matches/..%5C..%5Cx/rounds').json() == {'rounds': []}


def test_websocket_rejects_foreign_origin():
    with pytest.raises(Exception):
        with client.websocket_connect('/ws/replay/%s/7' % MATCH, headers={'origin': 'http://evil.example'}) as ws:
            ws.receive_text()


@pytest.mark.skipif(not HAS_MATCH, reason='match features not generated locally')
def test_replay_streams_frames():
    r = client.get('/matches/%s/7/initial_frame' % MATCH).json()
    assert 'error' not in r
    assert r['meta']['total_frames'] > 0
    assert 0.0 <= r['frame']['win_prob'] <= 1.0
    with client.websocket_connect('/ws/replay/%s/7' % MATCH, headers={'origin': 'http://localhost:5173'}) as ws:
        meta = json.loads(ws.receive_text())
        frame = json.loads(ws.receive_text())
    assert meta['type'] == 'meta'
    assert frame['type'] == 'frame' and len(frame['players']) == 10
