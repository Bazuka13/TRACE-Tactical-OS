import numpy as np
import pandas as pd
import pytest

from tracecore.config import TICKS
from tracecore.parse.demo import MatchData, assign_round, spotted_mask, _slots
from tracecore.parse import store
from tracecore.parse.validate import validate_match


ROUNDS = pd.DataFrame({'round_num': [1, 2], 'start_tick': [100, 400], 'end_tick': [300, 700]})


def test_assign_round_windows():
    ticks = [50, 100, 101, 300, 301, 399, 400, 401, 700, 701]
    assert assign_round(ticks, ROUNDS).tolist() == [0, 0, 1, 1, 0, 0, 0, 2, 2, 0]


def test_assign_round_lead_time_for_purchases():
    # with a lead window, events during freeze time belong to the coming round
    r = assign_round([350, 399], ROUNDS, lead_s=1.0)  # 64 ticks of lead -> window starts at 336
    assert r.tolist() == [2, 2]


def test_steamid_mapping_is_exact():
    # 17-digit Steam IDs differ only in the last digits: a float round-trip would merge them
    slot_of = {76561198272060920: 0, 76561198272060921: 1}
    got = _slots(pd.Series(['76561198272060920', '76561198272060921', None, '123']), slot_of)
    assert got.tolist()[:2] == [0, 1]
    assert got.isna().tolist()[2:] == [True, True]


def test_spotted_mask_bits():
    slot_of = {11: 0, 22: 3, 33: 9}
    m = spotted_mask([[], [22], [11, 33], None], slot_of)
    assert m.tolist() == [0, 1 << 3, 1 | (1 << 9), 0]


def _load(mid):
    return MatchData(mid, store.load_meta(mid), {n: store.load_table(mid, n) for n in store.TABLES})


STORES = store.list_matches()


@pytest.mark.skipif(not STORES, reason='no parsed match stores locally')
@pytest.mark.parametrize('mid', STORES)
def test_store_is_valid(mid):
    rep = validate_match(_load(mid))
    assert rep['ok'], rep['errors']


LEGACY = [m for m in STORES if (TICKS / (m + '.parquet')).exists()][:3]


@pytest.mark.skipif(not LEGACY, reason='no store + legacy tick pairs locally')
@pytest.mark.parametrize('mid', LEGACY)
def test_legacy_adapter_reproduces_ticks(mid):
    from tracecore.parse.legacy import to_legacy
    key = ['round_num', 'tick', 'slot']
    old = pd.read_parquet(TICKS / (mid + '.parquet')).sort_values(key).reset_index(drop=True)
    new = to_legacy(_load(mid))[0].sort_values(key).reset_index(drop=True)[old.columns]
    assert len(old) == len(new)
    for c in old.columns:
        if old[c].dtype.kind in 'fciub':
            assert np.allclose(old[c].astype(float), new[c].astype(float), atol=1e-4), c
        else:
            assert (old[c].astype(str) == new[c].astype(str)).all(), c


def test_older_demo_without_some_fields_still_parses(monkeypatch):
    """2024 demos lack fields such as `ducking` and `cash_earned_total`: they get neutral values, not a failure."""
    from pathlib import Path
    import demoparser2
    from tracecore.parse.demo import parse_demo
    demo = Path(__file__).resolve().parents[1] / 'data' / 'demos' / 'Match14_last-bullet-vs-fengda-m2-mirage.dem'
    if not demo.exists():
        pytest.skip('demo file not available locally')
    real = demoparser2.DemoParser

    class OldDemo:
        def __init__(self, path):
            self._p = real(path)

        def __getattr__(self, name):
            return getattr(self._p, name)

        def parse_ticks(self, props, **kw):
            df = self._p.parse_ticks(props, **kw)
            return df.drop(columns=[c for c in ('ducking', 'cash_earned_total') if c in df])

    monkeypatch.setattr(demoparser2, 'DemoParser', OldDemo)
    m = parse_demo(demo, match_id='old_demo_test')
    assert m.meta['n_rounds'] == 17
    assert {'ducking', 'cash_earned_total'} <= set(m.meta['missing_fields'])
    assert not m.tables['frames'].is_ducking.any()
    sb = m.tables['scoreboard']
    assert sb.cash_earned_total.isna().all() and sb.kills_total.notna().all()
