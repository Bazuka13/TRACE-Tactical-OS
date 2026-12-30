# tests/test_moments.py
import pandas as pd
import pytest

from tracecore.insights import moments as MO

I = lambda v: pd.array(v, dtype='Int64')  # noqa: E731


def _frames(rnd, ticks, alive, x=None, inventory=None):
    """alive(tick, slot) -> bool; x(slot) -> position; inventory(slot) -> str."""
    rows = []
    for tick in ticks:
        for s in range(10):
            rows.append(dict(round_num=rnd, tick=tick, slot=s, side=0 if s < 5 else 1, x=float(x(s) if x else 100 * s),
                             y=0.0, z=0.0, is_alive=alive(tick, s), round_clock_s=(tick - ticks[0]) / 64,
                             inventory=inventory(s) if inventory else 'Knife|Glock-18'))
    return rows


def _event(rnd, tick, actor, a_side, target, t_side, p0, p1, kind='kill'):
    return dict(round_num=rnd, tick=tick, t=tick / 64, kind=kind, actor_slot=actor, actor_side=a_side, target_slot=target,
                target_side=t_side, assister_slot=None, weapon=None, p_before=p0, p_after=p1, delta_t=round(p1 - p0, 4))


def _kills(rows):
    k = pd.DataFrame(rows)
    k['attacker_slot'], k['victim_slot'] = I(k.attacker_slot), I(k.victim_slot)
    for c in ('noscope', 'penetrated', 'thrusmoke', 'attackerblind', 'attackerinair'):
        k[c] = k[c].fillna(False).astype(bool) if c in k else False
    k['post_round'] = False
    return k


def test_multi_kills_rare_kills_and_collaterals():
    kills = _kills([dict(round_num=1, tick=1100, attacker_slot=0, victim_slot=5, weapon='awp', noscope=True),
                    dict(round_num=1, tick=1150, attacker_slot=0, victim_slot=6, weapon='awp'),
                    dict(round_num=1, tick=1300, attacker_slot=0, victim_slot=7, weapon='awp'),
                    dict(round_num=1, tick=1200, attacker_slot=8, victim_slot=1, weapon='m4a1'),
                    dict(round_num=2, tick=2100, attacker_slot=2, victim_slot=8, weapon='ak47'),
                    dict(round_num=2, tick=2100, attacker_slot=2, victim_slot=9, weapon='ak47'),
                    dict(round_num=2, tick=2500, attacker_slot=7, victim_slot=3, weapon='knife_karambit')])
    ev = pd.DataFrame([_event(1, 1100, 0, 0, 5, 1, 0.5, 0.6), _event(1, 1150, 0, 0, 6, 1, 0.6, 0.7),
                       _event(1, 1200, 8, 1, 1, 0, 0.7, 0.68), _event(1, 1300, 0, 0, 7, 1, 0.68, 0.88),
                       _event(2, 2100, 2, 0, 8, 1, 0.5, 0.6), _event(2, 2100, 2, 0, 9, 1, 0.6, 0.7),
                       _event(2, 2500, 7, 1, 3, 0, 0.7, 0.68)])
    tables = {'kills': kills, 'rounds': pd.DataFrame({'round_num': [1, 2], 'winner_side': [0, 0], 'plant_tick': I([None, None])}),
              'frames': pd.DataFrame(_frames(1, [1000], lambda t, s: True))}
    h = MO.highlights(tables, {'events': ev}).set_index(['round_num', 'slot'])
    ace = h.loc[(1, 0)]
    assert ace.kind == 'multi_kill' and ace.kills == 3 and ace.tags == ['no-scope'] and ace.span_s == pytest.approx(3.1)
    assert ace.swing == pytest.approx(0.1 + 0.1 + 0.2)
    assert ace.score == pytest.approx(0.4 + 0.04 * 2 + 0.03 * 2 + 0.05)      # swing, kills, quick, one rare tag
    assert h.loc[(2, 2)].tags == ['collateral'] and h.loc[(2, 2)].kills == 2
    assert h.loc[(2, 7)].kind == 'kill' and h.loc[(2, 7)].tags == ['knife']   # a small swing, but a knife kill
    assert (1, 8) not in h.index                                               # small and ordinary: not a highlight
    assert list(h.score) == sorted(h.score, reverse=True)
    names = {0: 'apEX', 2: 'flameZ', 7: 'jL'}.get
    assert MO.describe_highlight(h.reset_index().iloc[0].to_dict(), names) == 'apEX: 3 kills in 3.1 s (no-scope)'


def test_a_clutch_takes_in_the_clutcher_s_kills():
    # round 3: slot 0 kills CT 7 at 3100; T slots 1-4 die by tick 3200; slot 0 then kills CT 8 and 9 (1v2) and wins.
    # The kill at 3100 is within 10 s of the clutch kills but before the clutch: it stays a kill of its own
    alive = lambda t, s: not ((s in (1, 2, 3, 4) and t >= 3200) or (s in (5, 6) and t >= 3000) or (s == 7 and t >= 3100)  # noqa: E731
                              or (s == 8 and t >= 3400))
    frames = pd.DataFrame(_frames(3, [3000, 3200, 3400, 3600], alive))
    kills = _kills([dict(round_num=3, tick=3100, attacker_slot=0, victim_slot=7, weapon='ak47'),
                    dict(round_num=3, tick=3300, attacker_slot=0, victim_slot=8, weapon='ak47'),
                    dict(round_num=3, tick=3500, attacker_slot=0, victim_slot=9, weapon='ak47')])
    ev = pd.DataFrame([_event(3, 3100, 0, 0, 7, 1, 0.30, 0.50), _event(3, 3150, 9, 1, 4, 0, 0.50, 0.15),
                       _event(3, 3300, 0, 0, 8, 1, 0.15, 0.55),
                       _event(3, 3500, 0, 0, 9, 1, 0.55, 1.0)])
    pr = pd.DataFrame({'round_num': [3], 'slot': [0], 'clutch_vs': [2], 'clutch_won': [True]})
    tables = {'kills': kills, 'frames': frames,
              'rounds': pd.DataFrame({'round_num': [3], 'winner_side': [0], 'plant_tick': I([None]), 'end_tick': [3600]})}
    h = MO.highlights(tables, {'events': ev}, player_rounds=pr)
    c = h[h.kind == 'clutch'].iloc[0]
    assert c.slot == 0 and c.vs == 2 and c.kills == 2 and c.start_tick == 3200 and c.end_tick == 3600
    assert c.swing == pytest.approx(1 - 0.15) and c.score == pytest.approx(0.85 + 0.1)
    assert (h.kind != 'multi_kill').all()                                      # the clutch kills count once
    k = h[h.kind == 'kill'].iloc[0]
    assert k.slot == 0 and k.kills == 1 and k.start_tick == 3100 and k.swing == pytest.approx(0.2)
    assert MO.describe_highlight({**c.to_dict(), 'kills': 1, 'vs': 1}, {0: 'apEX'}.get) == 'apEX won a 1v1 clutch with 1 kill'
    assert MO.describe_highlight(c.to_dict(), {0: 'm0NESY'}.get) == 'm0NESY won a 1v2 clutch with 2 kills'


def _mistake_tables():
    """Round 1, CT wins. Slot 1 (x 3000) dies far from every teammate. Slot 2 (x 200) dies next to slot 0, who
    has a clear line to the killer (slot 6) a second later and does not trade. Slot 3 dies with three grenades.
    Slot 4 dies but it hardly matters (1 point)."""
    dead = {1: 100, 2: 200, 3: 300, 4: 400}
    alive = lambda t, s: not (s in dead and t >= dead[s])  # noqa: E731
    xs = {0: 0, 1: 3000, 2: 200, 3: 600, 4: 900}
    inv = lambda s: 'Knife|Glock-18|Flashbang|Flashbang|Smoke Grenade' if s == 3 else 'Knife|Glock-18|Decoy Grenade|Decoy Grenade'  # noqa: E731
    frames = pd.DataFrame(_frames(1, list(range(0, 640, 64)), alive, x=lambda s: xs.get(s, 5000 + 100 * s), inventory=inv))
    vis = frames[['round_num', 'tick', 'slot']].copy()
    vis['los_mask'] = [(1 << 6) if (s == 0 and tk == 256) else 0 for tk, s in zip(vis.tick, vis.slot)]
    kills = _kills([dict(round_num=1, tick=100, attacker_slot=5, victim_slot=1, weapon='awp'),
                    dict(round_num=1, tick=200, attacker_slot=6, victim_slot=2, weapon='m4a1'),
                    dict(round_num=1, tick=300, attacker_slot=7, victim_slot=3, weapon='m4a1'),
                    dict(round_num=1, tick=400, attacker_slot=7, victim_slot=4, weapon='m4a1')])
    ev = pd.DataFrame([_event(1, 100, 5, 1, 1, 0, 0.5, 0.4), _event(1, 200, 6, 1, 2, 0, 0.4, 0.3),
                       _event(1, 300, 7, 1, 3, 0, 0.3, 0.2), _event(1, 400, 7, 1, 4, 0, 0.2, 0.19)])
    rounds = pd.DataFrame({'round_num': [1], 'winner_side': [1], 'plant_tick': I([None])})
    return {'frames': frames, 'kills': kills, 'visibility': vis, 'rounds': rounds}, {'events': ev}


def test_mistakes_isolated_trade_missed_and_utility():
    tables, w = _mistake_tables()
    m = MO.mistakes(tables, w)
    got = {(r.kind, r.slot) for r in m.itertuples()}
    assert ('isolated_death', 1) in got and m[m.kind == 'isolated_death'].detail.iloc[0]['distance'] == 2100  # to slot 4 at x 900
    assert ('trade_missed', 0) in got and m[m.kind == 'trade_missed'].detail.iloc[0] == {'died': 2, 'killer': 6}
    assert ('died_with_utility', 3) in got and m[m.kind == 'died_with_utility'].detail.iloc[0]['grenades'] == 3  # decoys aside
    assert all(r.slot != 4 for r in m.itertuples())                            # a 1-point death is left out
    assert ('isolated_death', 2) not in got and ('isolated_death', 3) not in got  # teammates within 1000 units
    assert m.cost.is_monotonic_decreasing and (m.cost >= MO.MIN_COST).all()
    names = {0: 'ropz', 1: 'broky', 2: 'rain', 6: 'zont1x'}.get
    tm = m[m.kind == 'trade_missed'].iloc[0].to_dict()
    assert MO.describe_mistake(tm, names) == 'ropz had a clear line to zont1x within 3 s of rain dying and did not trade'


def test_a_lead_lost_counts_only_when_it_was_built_in_the_round():
    ev = pd.DataFrame([_event(1, 100, 5, 1, 1, 0, 0.50, 0.30), _event(1, 200, 6, 1, 2, 0, 0.30, 0.08),   # CT up to 92%
                       _event(1, 300, 1, 0, 6, 1, 0.08, 1.00, kind='explode'),
                       _event(2, 100, 5, 1, 1, 0, 0.02, 0.01), _event(2, 200, 1, 0, 6, 1, 0.01, 1.0, kind='explode')])
    tables = {'frames': pd.DataFrame(_frames(1, [0], lambda t, s: True)), 'kills': None,
              'rounds': pd.DataFrame({'round_num': [1, 2], 'winner_side': [0, 0], 'plant_tick': I([None, None])})}
    m = MO.mistakes(tables, {'events': ev})
    assert len(m) == 1 and m.iloc[0].kind == 'lost_from_lead' and m.iloc[0].side == 1 and m.iloc[0].round_num == 1
    assert m.iloc[0].cost == pytest.approx(0.92)                                # round 2 was 98% from the buy: not counted
    assert MO.describe_mistake(m.iloc[0].to_dict(), str, team=lambda s: 'Spirit') == 'Spirit lost the round from a 92% chance'
