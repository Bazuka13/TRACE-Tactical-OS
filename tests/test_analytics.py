"""Exact analytics: definitions checked on small hand-made matches, plus real stores if present."""
import numpy as np
import pandas as pd
import pytest

from tracecore.analytics import match as A
from tracecore.analytics import reference as R
from tracecore.parse.demo import assign_round

TR = 64  # ticks per second


def _match(kills=(), damage=(), rounds=1, winners=(0,), t_team=(0,), plant=None, equip=4000.0):
    """10 players; slots 0-4 are team 0, 5-9 team 1. Each round lasts 100 s from tick r*10000."""
    rows = []
    for i in range(rounds):
        rows.append({'round_num': i + 1, 'start_tick': i * 10000 + 1000, 'end_tick': i * 10000 + 1000 + 100 * TR,
                     'winner_team_id': winners[i], 't_team_id': t_team[i], 'ct_team_id': 1 - t_team[i],
                     'winner_side': 0 if winners[i] == t_team[i] else 1, 'reason': 't_killed',
                     'plant_site': pd.NA, 'plant_tick': pd.NA if plant is None else plant, 'explode_tick': pd.NA})
    rounds_df = pd.DataFrame(rows)
    rounds_df['plant_tick'] = rounds_df.plant_tick.astype('Int64')
    rounds_df['explode_tick'] = rounds_df.explode_tick.astype('Int64')
    rounds_df['plant_site'] = rounds_df.plant_site.astype('string')
    roster = pd.DataFrame({'slot': range(10), 'steamid': range(100, 110), 'name': ['p%d' % i for i in range(10)],
                           'start_side': [0] * 5 + [1] * 5, 'team_id': [0] * 5 + [1] * 5, 'team_name': ''})
    kills = [tuple(x) + (False,) * (5 - len(x)) for x in kills]  # (tick, attacker, victim, round[, post_round])
    k = pd.DataFrame(kills, columns=['tick', 'attacker_slot', 'victim_slot', 'round_num', 'post_round'])
    k['attacker_slot'] = k.attacker_slot.astype('Int64')
    k['assister_slot'] = pd.array([pd.NA] * len(k), dtype='Int64')
    k['headshot'] = False
    k['assistedflash'] = False
    k['weapon'] = pd.array(['ak47'] * len(k), dtype='string')
    k['post_round'] = k.post_round.fillna(False).astype(bool)
    d = pd.DataFrame(list(damage), columns=['tick', 'attacker_slot', 'victim_slot', 'dmg_health', 'health_after',
                                            'round_num'])
    d['attacker_slot'] = d.attacker_slot.astype('Int64')
    d['weapon'] = pd.array(['ak47'] * len(d), dtype='string')
    # frames every second; a player is alive until their death tick
    death = {(int(r.round_num), int(r.victim_slot)): int(r.tick) for r in k.itertuples()}
    fr = []
    for r in rounds_df.itertuples():
        side = {s: (0 if (s < 5) == (r.t_team_id == 0) else 1) for s in range(10)}
        for tick in range(r.start_tick, r.end_tick + 1, TR):
            for s in range(10):
                fr.append((r.round_num, tick, s, side[s], 100.0 * s, 0.0, 0.0, tick < death.get((r.round_num, s), 10 ** 9),
                           800.0, equip, False, (tick - r.start_tick) / TR, 'ak47', 'Mid', 0 if s < 5 else 1))
    frames = pd.DataFrame(fr, columns=A.FRAME_COLS)
    empty = pd.DataFrame()
    return {'rounds': rounds_df, 'roster': roster, 'kills': k, 'damage': d, 'flashes': empty, 'grenades': empty,
            'purchases': empty, 'bomb': empty, 'frames': frames, 'scoreboard': empty, 'meta': {}}


def _row(pr, rn, slot):
    return pr[(pr.round_num == rn) & (pr.slot == slot)].iloc[0]


def test_damage_uses_game_rule():
    # 23 then a 94 headshot on the same victim: the game counts 23 + 77 (100 - 23), not 23 + 76
    t = _match(damage=[(2000, 5, 0, 23, 76, 1), (2010, 5, 0, 94, 0, 1)], kills=[(2010, 5, 0, 1)])
    pr = A.player_rounds(t)
    assert _row(pr, 1, 5).damage == 100


def test_team_damage_not_counted():
    t = _match(damage=[(2000, 1, 0, 30, 70, 1)])
    assert _row(A.player_rounds(t), 1, 1).damage == 0


def test_trade_kast_and_opening():
    # 5 kills 0 (opening), 1 kills 5 within 5 s (trade), 6 kills 2 after 10 s (not traded)
    t = _match(kills=[(2000, 5, 0, 1), (2000 + 3 * TR, 1, 5, 1), (3000, 6, 2, 1)])
    pr = A.player_rounds(t)
    assert _row(pr, 1, 0).traded_deaths == 1 and _row(pr, 1, 0).kast
    assert _row(pr, 1, 1).trade_kills == 1
    assert _row(pr, 1, 2).traded_deaths == 0 and not _row(pr, 1, 2).kast
    assert _row(pr, 1, 5).opening_kills == 1 and _row(pr, 1, 0).opening_deaths == 1
    assert _row(pr, 1, 3).kast  # survived


def test_clutch_detected_and_won():
    # team 0 loses 0..3 -> slot 4 alone against 5 alive, then kills two; team 0 wins the round
    kills = [(2000 + i, 5, i, 1) for i in range(4)] + [(3000, 4, 5, 1), (3100, 4, 6, 1)]
    pr = A.player_rounds(_match(kills=kills, winners=(0,)))
    r4 = _row(pr, 1, 4)
    assert r4.clutch_vs == 5 and r4.clutch_won
    assert _row(pr, 1, 4).kills == 2


def test_team_kill_and_suicide_for_scoreboard():
    t = _match(kills=[(2000, 1, 0, 1), (2100, 2, 2, 1), (2200, 5, 3, 1)])
    pl = A.players(A.player_rounds(t), t['roster']).set_index('slot')
    assert pl.loc[1, 'team_kills'] == 1 and pl.loc[1, 'kills'] == 0
    assert pl.loc[2, 'suicides'] == 1
    assert int(R.scoreboard_kills(pl).loc[1]) == 0  # the game takes nothing away for a team kill
    assert pl.loc[0, 'deaths'] == 1


def test_post_round_kill_counts_but_not_as_opening():
    end = 1000 + 100 * TR
    t = _match(kills=[(end + 2 * TR, 7, 3, 1, True)])
    pr = A.player_rounds(t)
    assert _row(pr, 1, 7).kills == 1
    assert _row(pr, 1, 7).opening_kills == 0
    assert not _row(pr, 1, 3).survived


def test_buy_types_and_pistols():
    assert A.buy_type(3000) == 'eco' and A.buy_type(7000) == 'semi-eco'
    assert A.buy_type(15000) == 'semi-buy' and A.buy_type(26000) == 'full'
    assert A.buy_type(26000, pistol=True) == 'pistol'
    r = pd.DataFrame({'round_num': range(1, 17), 't_team_id': [0] * 12 + [1] * 4})
    assert A.pistol_rounds(r) == {1, 13}


def test_round_and_team_tables():
    t = _match(kills=[(2000, 5, 0, 1)], rounds=2, winners=(1, 0), t_team=(0, 0), equip=5000.0)
    out = A.analyze(t)
    rt, tt = out['rounds'], out['teams'].set_index('team_id')
    assert rt.loc[0, 't_buy'] == 'pistol' and rt.loc[1, 't_buy'] == 'full'  # 5 x 5000 = 25000
    assert int(rt.loc[0, 'opening_team_id']) == 1
    assert tt.loc[0, 'rounds_won'] == 1 and tt.loc[1, 'ct_won'] == 1
    assert tt.loc[1, 'won_after_opening_kill'] == 1


def test_assign_round_tail_for_post_round_events():
    r = pd.DataFrame({'round_num': [1, 2], 'start_tick': [100, 1000], 'end_tick': [500, 1500]})
    got = assign_round([500, 600, 990, 1000, 1600], r, tail_s=2.0)
    assert got.tolist() == [1, 1, 0, 0, 2]  # 600 is within 2 s after round 1; 990 is too late


def test_scoreboard_baseline_is_subtracted():
    sb = pd.DataFrame({'round_num': [0, 0, 1, 1], 'slot': [0, 1, 0, 1], 'tick': [1, 1, 9, 9],
                       'kills_total': [3, 0, 5, 1], 'damage_total': [200, 0, 450, 90]})
    tot = R.match_totals(sb)
    assert tot.loc[0, 'kills_total'] == 2 and tot.loc[0, 'damage_total'] == 250
    assert tot.loc[1, 'kills_total'] == 1


def test_heatmap_and_clusters():
    from tracecore.analytics import spatial
    try:
        from tracecore.geometry import maps
        maps.get('de_mirage')
    except Exception:
        pytest.skip('map assets not available')
    t = _match()
    hm = spatial.match_heatmaps(t['frames'], t['rounds'], 'de_mirage', bins=16)
    assert hm.frames.sum() == t['frames'].is_alive.sum()
    g = pd.DataFrame({'type': ['smoke'] * 4, 'x': [0, 10, 20, 5000], 'y': [0, 0, 5, 0], 'z': [0, 0, 0, 0]})
    cl = spatial.utility_clusters(g, 'de_mirage', min_count=2)
    assert len(cl) == 1 and cl['count'].iloc[0] == 3


from tracecore.parse import store  # noqa: E402


def test_scouting_report_on_stored_matches():
    from tracecore.analytics import scouting
    games = scouting.find_team('fengda')
    if len(games) < 2:
        pytest.skip('needs 2+ stored matches of one team')
    rep = scouting.report('fengda')
    assert rep['matches'] == len(games) and rep['maps']
    m = rep['maps'][0]
    assert m['record']['maps'] >= 1 and m['players'] and m['ct_setups']
    assert {p['role'] for p in m['players']} <= {'AWPer', 'entry', 'lurker', 'rifler'}
    import json
    json.dumps(rep)  # JSON-safe for the API
    assert 'players:' in scouting.format_report(rep)

WITH_SB = [m for m in store.list_matches() if not store.load_table(m, 'scoreboard').empty][:4]


@pytest.mark.skipif(not WITH_SB, reason='no stored match with a scoreboard')
@pytest.mark.parametrize('mid', WITH_SB)
def test_real_match_matches_scoreboard(mid):
    from tracecore import analytics
    out = analytics.run(mid, save=False)
    cmp = R.compare(out['players'], store.load_table(mid, 'scoreboard'), R.patch_of(store.load_meta(mid)))
    exact = cmp[cmp.stat.isin(['kills_sb', 'deaths_sb', 'assists', 'hs_kills', 'k3', 'k4', 'k5'])]
    assert (exact['diff'].abs() <= 1).all(), exact[exact['diff'].abs() > 1]
    dmg = cmp[cmp.stat == 'damage']
    assert (dmg['diff'].abs() / dmg.scoreboard.clip(lower=1)).max() < 0.05


def test_team_names_share_a_key_across_spellings():
    from tracecore.analytics.scouting import team_key
    same = [('Team Vitality', 'Vitality'), ('Virtus.pro', 'VirtusPro'), ('NAVI', 'Natus Vincere'),
            ('G2 Esports', 'G2'), ('FaZe Clan', 'FaZe'), ('TheMongolz_', 'The MongolZ'), ('MNGLZ', 'MongolZ'),
            ('BB TEAM', 'BetBoom Team'), ('LEGACY', 'Legacy'), ('NIP', 'Ninjas in Pyjamas')]
    for a, b in same:
        assert team_key(a) == team_key(b), (a, b)
    assert team_key('G2 Ares') != team_key('G2')  # academy teams stay apart
    assert team_key('Team') == 'team'  # a one-word name is never emptied


REPLAY_MATCH = 'Match14_last-bullet-vs-fengda-m2-mirage'


@pytest.mark.skipif(not (store.match_dir(REPLAY_MATCH) / 'meta.json').exists(), reason='Match14 store not available')
def test_round_replay_payload():
    import json
    from tracecore.analytics.replay import N_SLOTS, map_payload, round_replay
    tables = {t: store.load_table(REPLAY_MATCH, t) for t in ('frames', 'rounds', 'roster', 'kills', 'utility', 'grenades', 'bomb')}
    r = round_replay(tables, 'de_mirage', 2)
    n = len(r['ticks'])
    assert n > 100 and r['ticks'] == sorted(r['ticks'])
    for k, v in r['frames'].items():
        assert len(v) == n * N_SLOTS, k
    assert all(0 <= x <= 1 for x in r['frames']['x']) and set(r['frames']['side']) <= {0, 1}
    assert len(r['players']) == 10 and r['kills'] and r['utility']
    k = r['kills'][0]
    assert r['start_tick'] <= k['tick'] <= r['end_tick'] + 7 * 64 and 0 <= k['x'] <= 1
    # the victim is dead after the kill and alive at the start
    i = max(j for j, t in enumerate(r['ticks']) if t <= k['tick'] + 64)
    assert r['frames']['alive'][i * N_SLOTS + k['victim']] == 0 and r['frames']['alive'][k['victim']] == 1
    assert len(json.dumps(r)) < 2_000_000
    with pytest.raises(KeyError):
        round_replay(tables, 'de_mirage', 999)
    assert map_payload('de_nuke')['levels'] == [0, 1] and map_payload('de_mirage')['levels'] == [0]
