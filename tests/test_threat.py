# tests/test_threat.py
import numpy as np
import pandas as pd
import pytest

from tracecore.models import threat as T
from tracecore.parse import store

MATCH = 'Match14_last-bullet-vs-fengda-m2-mirage'
HAVE_STORE = (store.match_dir(MATCH) / 'visibility.parquet').exists()
STEP = 64  # one frame a second keeps the arithmetic readable


def _tables(n=12, death_frame=8):
    """One round. Slot 0 (T) has slot 5 (CT) in view the whole time; slot 5 sees nobody. Slot 0 kills
    slot 5 at frame `death_frame`."""
    rows, vis = [], []
    for k in range(n):
        tick = 1000 + k * STEP
        for slot in range(10):
            side = 0 if slot < 5 else 1
            alive = not (slot == 5 and k >= death_frame)
            rows.append(dict(tick=tick, round_num=1, slot=slot, side=side, x=float(slot * 300), y=0.0, z=0.0,
                             health=100 if alive else 0, armor=100, has_helmet=True, has_defuser=False,
                             is_alive=alive, equip_value=4700, round_clock_s=float(k), is_scoped=False,
                             is_ducking=False, is_walking=False, is_defusing=False, flash_duration=0.0,
                             weapon='AK-47' if side == 0 else 'AWP',
                             inventory='Knife|Glock-18|AK-47' if side == 0 else 'Knife|USP-S|AWP'))
            los = (1 << 5) if slot == 0 else 0
            vis.append(dict(tick=tick, round_num=1, slot=slot, los_mask=los, sees_mask=los, spotted_by=1 if slot == 5 else 0))
    rounds = pd.DataFrame({'round_num': [1], 'winner_side': [0], 'plant_tick': pd.array([None], dtype='Int64'),
                           'plant_site': pd.array([None], dtype='string')})
    kills = pd.DataFrame({'round_num': [1], 'tick': [1000 + death_frame * STEP], 'attacker_slot': pd.array([0], dtype='Int64'),
                          'victim_slot': pd.array([5], dtype='Int64'), 'weapon': ['AK-47']})
    return {'frames': pd.DataFrame(rows), 'rounds': rounds, 'bomb': pd.DataFrame(columns=['tick', 'event', 'slot', 'round_num']),
            'kills': kills, 'visibility': pd.DataFrame(vis)}


def test_player_features_read_sight_lines():
    tb = _tables()
    f = T.player_features(tb, 'de_mirage').set_index(['tick', 'slot'])
    first = 1000
    p0, p5 = f.loc[(first, 0)], f.loc[(first, 5)]
    assert p0.enemy_i_see == 1 and p0.enemy_seeing_me == 0 and p0.enemy_los == 1
    assert p5.enemy_seeing_me == 1 and p5.enemy_i_see == 0 and p5.enemy_unseen_seeing_me == 1 and p5.enemy_los == 1
    assert p5.spotted_by_enemies == 1  # bit 0 = slot 0, an enemy
    assert p0.nearest_enemy == pytest.approx(1500) and p0.nearest_mate == pytest.approx(300)
    assert p0.weapon_active == T.ACTIVE_CLASS['AK-47'] and p0.weapon_best == 3 and p5.weapon_best == 4
    assert p0.mates_alive == 4 and p0.enemies_alive == 5
    # the dead CT has no rows after the kill; slot 0 sees one enemy fewer alive
    assert (f.index.get_level_values('slot')[f.index.get_level_values('tick') >= 1000 + 8 * STEP] != 5).all()
    assert f.loc[(1000 + 8 * STEP, 0)].enemies_alive == 4
    assert set(T.FEATURES) <= set(f.columns) and len(T.player_features(tb, 'de_mirage', every=4)) < len(f)


def test_labels_mark_the_five_seconds_before_a_death():
    tb = _tables()
    f = T.add_labels(T.player_features(tb, 'de_mirage'), tb['kills'])
    v = f[f.slot == 5].set_index('tick').y
    # death at frame 8 (1 frame = 1 s): frames 3..7 are within 5 s, frames 0..2 are not
    assert list(v) == [0, 0, 0, 1, 1, 1, 1, 1]
    assert f[f.slot != 5].y.sum() == 0


def test_death_report_and_player_summary():
    tb = _tables()
    rows = T.player_features(tb, 'de_mirage')
    rows['risk'] = np.where(rows.slot == 5, 0.05 + 0.1 * rows.clock_s, 0.02)
    risk = rows[['round_num', 'tick', 'slot', 'clock_s', 'risk']]
    d = T.death_report(risk, tb['kills'])
    assert len(d) == 1
    x = d.iloc[0]
    assert x.victim_slot == 5 and x.attacker_slot == 0 and x.weapon == 'AK-47'
    assert x.risk_before == pytest.approx(0.05 + 0.1 * 7)  # the frame one second before the kill
    assert x.risk_peak_5s == pytest.approx(0.75) and x.t == pytest.approx(8)
    s = T.player_summary(risk, d).set_index('slot')
    assert s.loc[5, 'deaths'] == 1 and s.loc[5, 'surprise_deaths'] == 0 and s.loc[0, 'deaths'] == 0
    assert T.death_report(risk.iloc[:0], tb['kills']).empty


def test_v3_labels_from_exact_event_times():
    tb = _tables()
    f = T.player_features(tb, 'de_mirage', labels=True).set_index(['tick', 'slot'])
    v = f.xs(5, level='slot')
    k = (v.index - 1000) // STEP  # frame number = seconds
    assert list(k[v.y == 1]) == [3, 4, 5, 6, 7]          # dies at 8 s: within 5 s from 3 s on
    assert list(k[v.y2 == 1]) == [6, 7]
    assert list(k[v.dmg2 == 1]) == [6, 7]                # 100 -> 0 health within 2 s
    assert list(k[v.amb == 1]) == [3, 4, 5, 6, 7]        # slot 5 never had its killer in view
    assert f.xs(0, level='slot')[list(T.HEADS)].sum().sum() == 0   # the killer is never at risk here


def test_v3_aim_and_history_features():
    tb = _tables()
    f = T.player_features(tb, 'de_mirage').set_index(['tick', 'slot'])
    killer, victim, mate = f.xs(0, level='slot'), f.xs(5, level='slot'), f.xs(1, level='slot')
    # slot 0 looks along +x straight at slot 5 (1500 units away, chest 24 units below the eyes)
    assert (victim.enemy_aim_err < 1.5).all() and (victim.enemy_aim_10 == 1).all()
    before = killer.iloc[:8]  # slot 5 dies at 8 s; after that no enemy has a line to slot 0
    assert (before.my_aim_err < 1.5).all() and (before.enemy_aim_err > 170).all() and (killer.enemy_aim_10 == 0).all()
    assert killer.my_aim_err.iloc[8:].isna().all()
    assert mate.enemy_aim_err.isna().all() and (mate.since_enemy_los == mate.clock_s).all()   # no enemy line
    assert (killer.since_enemy_los.iloc[:8] == 0).all() and killer.since_enemy_los.iloc[-1] > 0
    assert (victim.enemy_sniper_los == 0).all() and (victim.enemy_los_1s == 1).all()
    after = f[(f.index.get_level_values('tick') >= 1000 + 8 * STEP)]
    assert (after.xs(6, level='slot').mates_died_5s == 1).all() and (after.xs(0, level='slot').enemies_died_5s == 1).all()
    assert set(T.FEATURES_V2) < set(T.FEATURES) and T.FEATURES[:len(T.FEATURES_V2)] == T.FEATURES_V2


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store with visibility not available')
def test_threat_on_a_real_match(tmp_path):
    tb = T.load_tables(MATCH)
    f = T.player_features(tb, 'de_mirage', every=5, labels=True)
    assert 0.02 < f.y.mean() < 0.15 and f.y2.mean() < f.y.mean() and 0 < f.amb.mean() < f.y.mean()
    assert (f.y == T.add_labels(f.drop(columns=list(T.HEADS)), tb['kills']).y).all()
    assert f.enemy_los.max() >= 1 and f.weapon_best.max() == 4 and f.hp.between(1, 100).all()
    # a tiny model trained on part of this match, to exercise fit / save / load / risk
    tr, va = f[f.round_num <= 12], f[f.round_num > 12]
    booster = T.fit(tr, va)
    T.save(booster, None, {'version': 'test'}, out=tmp_path)
    model = T.load(tmp_path)
    ticks, risk = T.round_risk(tb, 'de_mirage', 3, model)
    assert risk.shape == (len(ticks), 10) and np.nanmax(risk) <= 1 and np.isnan(risk).any()
    r = T.match_risk(tb, 'de_mirage', model, every=5)
    d = T.death_report(r, tb['kills'])
    assert len(d) > 50 and d.risk_before.between(0, 1).all()
    # a second head saved next to the main one; a model trained on the v2 columns still predicts on v3 rows
    T.save(booster, None, {'version': 'test'}, out=tmp_path, heads={'amb': T.fit(tr, va, label='amb')})
    T.load_heads.cache_clear()
    assert set(T.predict_heads(f.head(50), tmp_path)) == {'amb'}
    old = T.fit(tr, va, features=T.FEATURES_V2)
    assert old.feature_name() == T.FEATURES_V2 and len(T.predict(f.head(50), (old, None, {}))) == 50
    T.load.cache_clear()
    T.load_heads.cache_clear()
