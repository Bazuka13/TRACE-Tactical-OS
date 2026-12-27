# tests/test_winprob.py
import numpy as np
import pandas as pd
import pytest

from tracecore.models import winprob as W
from tracecore.parse import store

MATCH = 'Match14_last-bullet-vs-fengda-m2-mirage'
HAVE_STORE = (store.match_dir(MATCH) / 'meta.json').exists()


def _tables():
    """Two rounds, 10 players. Round 1: T plants at tick 128 on B and wins. Round 2: CT wins, no plant."""
    rows = []
    for rnd, ticks in ((1, [0, 64, 128, 192]), (2, [1000, 1064])):
        for k, tick in enumerate(ticks):
            for slot in range(10):
                side = 0 if slot < 5 else 1
                dead = rnd == 1 and k >= 1 and slot == 9  # one CT dies after the first frame
                rows.append(dict(tick=tick, round_num=rnd, slot=slot, side=side, x=100.0 * slot, y=0.0, z=0.0,
                                 health=0 if dead else 100, armor=100, has_helmet=slot % 2 == 0,
                                 has_defuser=side == 1 and slot < 7, is_alive=not dead,
                                 equip_value=4000 if side == 0 else 5000, round_clock_s=(tick - ticks[0]) / 64))
    frames = pd.DataFrame(rows)
    rounds = pd.DataFrame({'round_num': [1, 2], 'winner_side': [0, 1],
                           'plant_tick': pd.array([128, None], dtype='Int64'),
                           'plant_site': pd.array(['B', None], dtype='string')})
    bomb = pd.DataFrame({'tick': [128], 'event': ['plant'], 'slot': pd.array([2], dtype='Int64'), 'round_num': [1]})
    return {'frames': frames, 'rounds': rounds, 'bomb': bomb}


def test_frame_features_on_a_small_match():
    f = W.frame_features(_tables(), 'de_mirage')
    assert list(f.round_num) == [1, 1, 1, 1, 2, 2]
    assert list(f.t_alive) == [5] * 6 and list(f.ct_alive) == [5, 4, 4, 4, 5, 5]
    assert list(f.y) == [1, 1, 1, 1, 0, 0]
    assert f.ct_kits.iloc[0] == 2 and f.t_helmets.iloc[0] == 3  # slots 5, 6 have kits; 0, 2, 4 helmets
    assert f.t_equip.iloc[0] == 20000 and f.ct_equip.iloc[1] == 20000  # the dead CT carries nothing
    assert f.equip_share.iloc[0] == pytest.approx(20000 / 45000)
    # before the plant: round clock; after it: the 40 s bomb timer
    assert list(f.planted) == [0, 0, 1, 1, 0, 0]
    assert f.time_left.iloc[0] == pytest.approx(115) and f.time_left.iloc[3] == pytest.approx(39)
    assert list(f.site_b) == [-1, -1, 1, 1, -1, -1]
    # the bomb lies where slot 2 stood (x = 200): nearest T is the planter, nearest live CT is slot 5
    assert f.bomb_dist_t.iloc[2] == pytest.approx(0) and f.bomb_dist_ct.iloc[2] == pytest.approx(300)
    assert f.bomb_dist_t.iloc[:2].isna().all()
    assert (f.map_code == W.MAPS.index('de_mirage')).all()
    assert set(W.FEATURES) <= set(f.columns)


def test_metrics_and_ece():
    rng = np.random.default_rng(0)
    p = rng.uniform(size=200_000)
    y = (rng.uniform(size=p.size) < p).astype(int)  # perfectly calibrated by construction
    assert W.ece(y, p) < 0.01
    assert W.ece(y, np.clip(p + 0.2, 0, 1)) > 0.1
    m = W.metrics(y, p)
    assert set(m) == {'log_loss', 'brier', 'ece', 'auc', 'rows'} and 0.7 < m['auc'] < 0.9


def test_kill_swings():
    series = pd.DataFrame({'round_num': [1] * 4, 'tick': [0, 32, 64, 96], 't': [0, 0.5, 1, 1.5],
                           'p_t': [0.5, 0.5, 0.7, 0.7]})
    kills = pd.DataFrame({'round_num': [1, 1], 'tick': [40, 500], 'attacker_slot': pd.array([1, None], dtype='Int64'),
                          'victim_slot': pd.array([7, 3], dtype='Int64')})
    s = W.kill_swings(series, kills)
    assert len(s) == 1  # the second kill is after the last point of the round
    k = s.iloc[0]
    assert k.p_before == 0.5 and k.p_after == 0.7 and k.swing == pytest.approx(0.2) and k.t == pytest.approx(0.625, abs=0.01)
    assert W.kill_swings(series.iloc[:0], kills).empty


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_train_and_score_a_real_match(tmp_path):
    tables = W.load_tables(MATCH)
    f = W.frame_features(tables, 'de_mirage')
    winners = tables['rounds'].set_index('round_num').winner_side
    assert (f.groupby('round_num').y.first() == (winners == 0).astype(int)).all()
    assert f.t_alive.between(0, 5).all() and f.ct_alive.between(0, 5).all()
    assert f.time_left.between(-5, 115).all() and f.planted.isin([0, 1]).all()
    assert f[f.planted == 1].bomb_dist_t.notna().any()

    # a tiny model trained on this match only, to exercise fit / save / load / series
    tr, va = f[f.round_num <= 12], f[f.round_num > 12]
    booster = W.fit_booster(tr, va)
    W.save(booster, None, {'version': 'test'}, out=tmp_path)
    model = W.load(tmp_path)
    assert model[2]['version'] == 'test'
    s = W.match_series(tables, 'de_mirage', model)
    assert set(s.round_num) == set(f.round_num) and s.p_t.between(0, 1).all()
    assert (s.groupby('round_num').t.diff().dropna() > 0).all()
    assert len(s) < len(f) / 3  # thinned to about two points a second
    sw = W.kill_swings(s, store.load_table(MATCH, 'kills'))
    assert len(sw) > 50 and sw.p_before.between(0, 1).all() and sw.swing.abs().max() <= 1
    W.load.cache_clear()
