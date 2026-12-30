# tests/test_wpa.py
import numpy as np
import pandas as pd
import pytest

from tracecore.models import winprob as W
from tracecore.models import wpa
from tracecore.parse import store

MATCH = 'Match14_last-bullet-vs-fengda-m2-mirage'
HAVE_STORE = (store.match_dir(MATCH) / 'damage.parquet').exists()


class Linear:
    """A stand-in win model whose numbers can be worked out by hand:
    P(T) = 0.5 + 0.1 * (T alive - CT alive) + 0.001 * (T health - CT health) + 0.2 * planted."""

    def predict(self, X):
        p = 0.5 + 0.1 * X.alive_diff + 0.001 * (X.t_hp - X.ct_hp) + 0.2 * X.planted
        return np.clip(p.to_numpy(float), 0.01, 0.99)


MODEL = (Linear(), None, {'id': 'linear'})


def _frames(rnd, ticks, state):
    """state(tick, slot) -> (alive, health, defusing)."""
    rows = []
    for tick in ticks:
        for slot in range(10):
            alive, hp, defusing = state(tick, slot)
            rows.append(dict(tick=tick, round_num=rnd, slot=slot, side=0 if slot < 5 else 1, x=100.0 * slot, y=0.0, z=0.0,
                             health=hp if alive else 0, armor=100, has_helmet=True, has_defuser=False, is_alive=alive,
                             equip_value=4000, round_clock_s=(tick - ticks[0]) / 64, is_defusing=defusing))
    return rows


def _tables():
    """Round 1 (T win): slot 0 hits slot 5 down to 60 at tick 30; at ticks 70 and 72, in the same frame gap,
    slot 0 kills slot 5 (slot 1 assists) and slot 6 kills slot 2; slot 3 plants on A at tick 140.
    Round 2 (T win): one CT left; slot 4 kills him at tick 1070, which settles the round; a hit at 1100 is ignored.
    Round 3 (CT win): T plants at 2010, slot 7 defuses at 2150 (the bomb table names no defuser)."""
    r1 = _frames(1, [0, 64, 128, 192, 256], lambda tk, s: (
        not (tk >= 128 and s in (2, 5)), 60 if (s == 5 and tk >= 64) else 100, False))
    r2 = _frames(2, [1000, 1064, 1128], lambda tk, s: (s < 5 or (s == 5 and tk < 1128), 100, False))
    r3 = _frames(3, [2000, 2064, 2128, 2192], lambda tk, s: (True, 100, s == 7 and tk == 2128))
    frames = pd.DataFrame(r1 + r2 + r3)
    rounds = pd.DataFrame({'round_num': [1, 2, 3], 'winner_side': [0, 0, 1],
                           'plant_tick': pd.array([140, None, 2010], dtype='Int64'),
                           'plant_site': pd.array(['A', None, 'B'], dtype='string')})
    I = lambda v: pd.array(v, dtype='Int64')  # noqa: E731
    kills = pd.DataFrame({'tick': [70, 72, 1070, 2100], 'round_num': [1, 1, 2, 3], 'attacker_slot': I([0, 6, 4, None]),
                          'victim_slot': I([5, 2, 5, 9]), 'assister_slot': I([1, None, None, None]),
                          'weapon': ['ak47', 'm4a1', 'ak47', 'world'], 'post_round': [False] * 3 + [True]})
    damage = pd.DataFrame({'tick': [30, 70, 1100, 2020], 'round_num': [1, 1, 2, 3], 'attacker_slot': I([0, 0, 3, None]),
                           'victim_slot': I([5, 5, 6, 8]), 'dmg_health': [40, 60, 20, 5], 'dmg_armor': [10, 0, 0, 0],
                           'health_after': [60, 0, 80, 95], 'weapon': ['ak47'] * 3 + ['world'], 'post_round': [False] * 4})
    bomb = pd.DataFrame({'tick': [140, 2010, 2150, 500], 'event': ['plant', 'plant', 'defuse', 'drop'],
                         'slot': I([3, 1, None, 3]), 'round_num': [1, 3, 3, 1], 'site': ['A', 'B', 'B', None]})
    return {'frames': frames, 'rounds': rounds, 'kills': kills, 'damage': damage, 'bomb': bomb}


def test_every_event_gets_its_own_exact_change():
    ev = wpa.events(_tables(), 'de_mirage', MODEL)
    r1 = ev[ev.round_num == 1].set_index('tick')
    assert list(r1.kind) == ['damage', 'kill', 'kill', 'plant']     # the lethal hit is part of the kill; drops are not events
    assert r1.loc[30, ['p_before', 'p_after']].tolist() == pytest.approx([0.50, 0.54])   # CT health 500 -> 460
    # the two kills share the frame at tick 64 and are applied one after the other
    assert r1.loc[70, ['p_before', 'p_after']].tolist() == pytest.approx([0.54, 0.70])   # 5v4, health +100 for T
    assert r1.loc[72, ['p_before', 'p_after']].tolist() == pytest.approx([0.70, 0.50])   # back to 4v4
    assert r1.loc[140, ['p_before', 'p_after']].tolist() == pytest.approx([0.50, 0.70])  # the plant
    assert r1.loc[72, 'actor_side'] == 1 and r1.loc[72, 't'] == pytest.approx(72 / 64, abs=0.01)


def test_a_settled_round_ends_the_scoring():
    ev = wpa.events(_tables(), 'de_mirage', MODEL)
    r2 = ev[ev.round_num == 2]
    assert len(r2) == 1 and r2.p_after.iloc[0] == 1.0      # the last CT is dead: T has won; the later hit is ignored
    r3 = ev[ev.round_num == 3].set_index('kind')
    assert r3.loc['defuse', 'actor_slot'] == 7 and r3.loc['defuse', 'p_after'] == 0.0
    # fall damage has no attacker: scored, credited to nobody; a kill after the round is over is not scored
    assert pd.isna(r3.loc['damage', 'actor_slot']) and 'kill' not in r3.index
    assert wpa.credits(ev)[lambda c: c.round_num == 3].kind.tolist() == ['plant', 'defuse']


def test_credit_goes_to_killer_assister_victim_and_planter():
    out = wpa.match_wpa(_tables(), 'de_mirage', MODEL)
    cr = out['credits']
    k70 = cr[cr.tick == 70].set_index('kind').wpa
    assert k70['kill'] == pytest.approx(0.12) and k70['assist'] == pytest.approx(0.04) and k70['death'] == pytest.approx(-0.16)
    k72 = cr[cr.tick == 72].set_index('slot').wpa
    assert k72[6] == pytest.approx(0.20) and k72[2] == pytest.approx(-0.20)              # 100% to an unassisted killer
    assert cr[(cr.tick == 30)].set_index('slot').wpa[0] == pytest.approx(0.04)           # damage: the attacker only
    assert cr[cr.kind == 'plant'].set_index('round_num').wpa[1] == pytest.approx(0.20)
    assert cr[cr.kind == 'defuse'].slot.tolist() == [7]
    pl = out['players'].set_index('slot')
    assert pl.loc[0, 'wpa'] == pytest.approx(0.04 + 0.12)          # the hit and 75% of the kill
    assert pl.loc[4, 'wpa'] == pytest.approx(0.01)                 # 5v1 is already 0.99 in this model: the kill settles it
    assert pl.loc[0, 'impact'] == pytest.approx(100 * pl.loc[0, 'wpa'] / 3, abs=0.01)  # 3 rounds, 2 decimals


def test_round_parts_add_up_to_the_result():
    rw = wpa.match_wpa(_tables(), 'de_mirage', MODEL)['rounds']
    total = rw[list(wpa.KINDS) + ['other']].sum(axis=1) + rw.start
    assert np.allclose(total, rw.result)
    t1 = rw[(rw.round_num == 1) & (rw.side == 0)].iloc[0]
    assert t1.start == pytest.approx(0.5) and t1.kill == pytest.approx(-0.04) and t1.plant == pytest.approx(0.2)
    assert t1.other == pytest.approx(0.3)                          # 1 - 0.5 - (0.04 - 0.04 + 0.2)
    ct1 = rw[(rw.round_num == 1) & (rw.side == 1)].iloc[0]
    assert ct1.kill == pytest.approx(0.04) and ct1.result == 0


def test_swings_keep_the_old_columns():
    s = wpa.swings(wpa.events(_tables(), 'de_mirage', MODEL))
    assert list(s.columns) == ['round_num', 'tick', 't', 'attacker_slot', 'victim_slot', 'p_before', 'p_after', 'swing']
    assert len(s) == 3 and s.swing.tolist() == pytest.approx([0.16, -0.20, 0.01])


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_wpa_on_a_real_match():
    tb = {t: store.load_table(MATCH, t) for t in ('frames', 'rounds', 'bomb', 'kills', 'damage')}
    model = W.load()
    if model is None:
        pytest.skip('win model not trained')
    out = wpa.match_wpa(tb, 'de_mirage', model)
    rw = out['rounds']
    assert np.allclose(rw[list(wpa.KINDS) + ['other']].sum(axis=1) + rw.start, rw.result, atol=1e-3)
    assert len(out['players']) == 10 and out['players'].wpa.between(-5, 5).all()
    ev = out['events']
    assert ev.p_before.between(0, 1).all() and (ev.kind == 'kill').sum() >= 100
