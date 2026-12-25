# tracecore/parse/demo.py
"""Parser v2: one CS2 demo -> a set of tidy tables (the TRACE match store).

Tables produced (all coordinates in world units; ticks at 64 Hz):
  rounds     one row per live round: start/end, winner, reason, bomb, score, team names, equipment
  frames     every STEP-th tick of every live round, one row per player (10 per frame)
  kills      player_death with positions, weapon and modifiers (post_round: after round end, 2.1.0+)
  damage     player_hurt with positions (post_round as for kills)
  shots      weapon_fire with shooter position and view angles
  grenades   detonations of every grenade type (+ throws), with positions
  utility    smoke and molotov areas with real start/end ticks
  flashes    who was blinded, by whom, for how long
  bomb       plant / explode / defuse / pickup / drop
  purchases  every item bought or sold, assigned to its round
  roster     the 10 players: slot, steamid, name, team
  scoreboard the game's own scoreboard counters per player, snapshot after every round (2.1.0+)
"""
import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from tracecore.config import TICK_RATE, STEP

PARSER_VERSION = '2.1.0'

# The in-game scoreboard counters (cumulative per player); snapshot after every round as the
# reference that exact analytics are checked against (tracecore.analytics.reference).
SCOREBOARD_PROPS = [
    'kills_total', 'deaths_total', 'assists_total', 'headshot_kills_total', 'damage_total',
    'utility_damage_total', 'enemies_flashed_total', 'alive_time_total', 'objective_total',
    'cash_earned_total', '3k_rounds_total', '4k_rounds_total', 'ace_rounds_total', 'mvps', 'score',
]
SCOREBOARD_TAIL_S = 20.0  # after the last round: how far to look for the final counters

FRAME_PROPS = [
    'X', 'Y', 'Z', 'yaw', 'pitch', 'health', 'armor_value', 'has_helmet', 'has_defuser',
    'balance', 'current_equip_value', 'flash_duration', 'is_scoped', 'ducking', 'is_walking',
    'is_defusing', 'active_weapon_name', 'inventory', 'team_num', 'is_alive',
    'last_place_name', 'approximate_spotted_by',
]
REQUIRED_FRAME_PROPS = {'X', 'Y', 'Z', 'health', 'team_num', 'is_alive'}
FRAME_DEFAULTS = {'has_helmet': False, 'has_defuser': False, 'is_scoped': False, 'ducking': False,
                  'is_walking': False, 'is_defusing': False, 'flash_duration': 0.0, 'inventory': None,
                  'last_place_name': '', 'approximate_spotted_by': None, 'active_weapon_name': None}
EVENT_PLAYER_PROPS = ['X', 'Y', 'Z', 'last_place_name']
PURCHASE_WINDOW_S = 70  # purchases up to this long before freeze-end belong to the round
POST_ROUND_S = 7.0      # kills/damage this long after round end (exit frags, bomb deaths) belong to the round


@dataclass
class MatchData:
    match_id: str
    meta: dict
    tables: dict = field(default_factory=dict)

    def __getitem__(self, name):
        return self.tables[name]


def _ev(parser, name, **kw):
    """parse_event that returns an empty frame when the event is absent."""
    try:
        d = parser.parse_event(name, **kw)
    except Exception:
        return pd.DataFrame()
    if not isinstance(d, pd.DataFrame):
        return pd.DataFrame()
    return d


def _slots(series, slot_of):
    """Steam IDs (strings or ints) -> slot numbers, exactly (no float round-trip)."""
    if series is None:
        return pd.Series(dtype='Int64')
    by_str = {str(k): v for k, v in slot_of.items()}
    s = pd.Series(series).astype('string').str.replace(r'\.0$', '', regex=True)
    return s.map(by_str).astype('Int64')


def side_of(team_num):
    """CS team_num -> TRACE side: 0 = T (attack), 1 = CT (defense)."""
    return np.where(np.asarray(team_num) == 3, 1, 0)


def file_sha256(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def build_rounds(parser):
    """Live rounds: freeze-end -> round-end, with winner and reason.

    Same pairing rule as the original ingest (keeps round numbering compatible):
    each round_end is paired with the closest preceding freeze-end.
    """
    fe = _ev(parser, 'round_freeze_end')
    en = _ev(parser, 'round_end')
    if fe.empty or en.empty:
        return pd.DataFrame()
    fe = fe[['tick']].rename(columns={'tick': 'start_tick'}).astype('int64')
    en = en[['tick', 'winner', 'reason']].rename(columns={'tick': 'end_tick'})
    en['end_tick'] = en['end_tick'].astype('int64')
    r = pd.merge_asof(fe.sort_values('start_tick'), en.sort_values('end_tick'),
                      left_on='start_tick', right_on='end_tick', direction='forward')
    r = r.dropna(subset=['end_tick']).drop_duplicates('end_tick', keep='last')
    # A knife round or a restart before the real match ends with begin_new_match, which also resets
    # the game's counters: the match is what comes after the last one.
    nm = _ev(parser, 'begin_new_match')
    if not nm.empty:
        later = r[r.start_tick > int(nm.tick.max())]
        if len(later):
            r = later
    w = r['winner'].astype(str).str.upper()
    r['winner_side'] = np.select([w.isin(['T', '2', 'TERRORIST']),
                                  w.isin(['CT', '3', 'COUNTERTERRORIST', 'COUNTER-TERRORIST'])],
                                 [0, 1], default=-1)
    r = r[r.winner_side >= 0].reset_index(drop=True)
    r['round_num'] = np.arange(1, len(r) + 1)
    r['end_tick'] = r['end_tick'].astype('int64')
    r['reason'] = r['reason'].astype(str)
    return r[['round_num', 'start_tick', 'end_tick', 'winner_side', 'reason']]


def assign_round(ticks, rounds, lead_s=0.0, tail_s=0.0):
    """Round number for each event tick, or 0 when it falls outside every round window.

    A round's window is (previous round end, end_tick], cut to at most `lead_s`
    seconds before its freeze-end (so warmup/timeout events are not attached), and extended
    `tail_s` seconds past its end (never into the next round's window) for post-round events.
    """
    ticks = np.asarray(ticks, dtype='int64')
    if len(rounds) == 0 or len(ticks) == 0:
        return np.zeros(len(ticks), dtype='int64')
    ends = rounds.end_tick.to_numpy('int64')
    starts = rounds.start_tick.to_numpy('int64')
    prev_end = np.r_[-1, ends[:-1]]
    lo = np.maximum(prev_end, starts - int(lead_s * TICK_RATE))
    hi = ends + int(tail_s * TICK_RATE)
    hi[:-1] = np.minimum(hi[:-1], lo[1:])
    idx = np.searchsorted(hi, ticks, side='left')
    out = np.zeros(len(ticks), dtype='int64')
    ok = idx < len(hi)
    j = idx[ok]
    inside = (ticks[ok] > lo[j]) & (ticks[ok] <= hi[j])
    res = np.where(inside, rounds.round_num.to_numpy()[j], 0)
    out[ok] = res
    return out


def spotted_mask(lists, slot_of):
    """List of spotter steamids -> int bitmask over slots (bit j = slot j spots this player)."""
    out = np.zeros(len(lists), dtype='int64')
    for i, lst in enumerate(lists):
        if lst is None or (isinstance(lst, float) and np.isnan(lst)) or len(lst) == 0:
            continue
        m = 0
        for s in lst:
            j = slot_of.get(int(s))
            if j is not None:
                m |= 1 << j
        out[i] = m
    return out


def _player_cols(df, prefix, slot_of):
    """Rename '<prefix>_X' style event columns and add the slot."""
    out = pd.DataFrame(index=df.index)
    out[prefix + '_slot'] = _slots(df.get(prefix + '_steamid', pd.Series(index=df.index, dtype=object)), slot_of)
    for c in ('X', 'Y', 'Z'):
        if prefix + '_' + c in df:
            out['%s_%s' % (prefix, c.lower())] = pd.to_numeric(df[prefix + '_' + c], errors='coerce')
    if prefix + '_last_place_name' in df:
        out[prefix + '_place'] = df[prefix + '_last_place_name'].astype('string')
    return out


def parse_demo(path, match_id=None):
    """Parse one demo file into a MatchData (does not write anything)."""
    from demoparser2 import DemoParser

    t0 = time.time()
    path = Path(path)
    match_id = match_id or path.stem
    parser = DemoParser(str(path))
    header = parser.parse_header()
    map_name = header.get('map_name', '')

    rounds = build_rounds(parser)
    if rounds.empty:
        raise ValueError('no complete rounds found in demo')

    # ---------- frames ----------
    parts = []
    for r in rounds.itertuples():
        t = np.arange(r.start_tick, r.end_tick + 1, STEP, dtype='int64')
        parts.append(pd.DataFrame({'tick': t, 'round_num': r.round_num}))
    grid = pd.concat(parts, ignore_index=True)

    raw = parser.parse_ticks(FRAME_PROPS, ticks=grid.tick.tolist())
    # older demos lack some fields (demoparser2 leaves the column out): fill a neutral value instead of failing
    missing_props = [p for p in FRAME_PROPS if p not in raw.columns]
    if set(missing_props) & REQUIRED_FRAME_PROPS:
        raise ValueError('demo lacks required player fields: %s' % sorted(set(missing_props) & REQUIRED_FRAME_PROPS))
    for p in missing_props:
        raw[p] = FRAME_DEFAULTS.get(p, np.nan)
    raw = raw[raw.team_num.isin([2, 3])]
    raw = raw.merge(grid, on='tick')
    counts = raw.steamid.value_counts()
    if len(counts) < 10:
        raise ValueError('expected 10 players, found %d' % len(counts))
    ids = sorted(int(s) for s in counts.head(10).index)
    raw = raw[raw.steamid.astype('int64').isin(ids)]
    slot_of = {sid: i for i, sid in enumerate(ids)}

    fr = pd.DataFrame({
        'round_num': raw.round_num.to_numpy(),
        'tick': raw.tick.to_numpy(),
        'slot': raw.steamid.astype('int64').map(slot_of).to_numpy(),
        'side': side_of(raw.team_num),
        'x': raw.X.to_numpy(float), 'y': raw.Y.to_numpy(float), 'z': raw.Z.to_numpy(float),
        'yaw': raw.yaw.to_numpy(float), 'pitch': raw.pitch.to_numpy(float),
        'health': raw.health.to_numpy(float), 'armor': raw.armor_value.to_numpy(float),
        'has_helmet': raw.has_helmet.astype(bool).to_numpy(),
        'has_defuser': raw.has_defuser.astype(bool).to_numpy(),
        'is_alive': raw.is_alive.astype(bool).to_numpy(),
        'money': raw.balance.to_numpy(float),
        'equip_value': raw.current_equip_value.to_numpy(float),
        'flash_duration': raw.flash_duration.to_numpy(float),
        'is_scoped': raw.is_scoped.astype(bool).to_numpy(),
        'is_ducking': raw.ducking.astype(bool).to_numpy(),
        'is_walking': raw.is_walking.astype(bool).to_numpy(),
        'is_defusing': raw.is_defusing.astype(bool).to_numpy(),
        'weapon': raw.active_weapon_name.astype('string').to_numpy(),
        'inventory': raw.inventory.map(lambda v: '|'.join(v) if isinstance(v, (list, np.ndarray)) else '').to_numpy(),
        'place': raw.last_place_name.astype('string').to_numpy(),
        'spotted_by': spotted_mask(raw.approximate_spotted_by.tolist(), slot_of),
    })
    fr = fr.sort_values(['round_num', 'tick', 'slot'])
    # Dropped server ticks: rebuild the full (round, tick, slot) grid and carry the last known state.
    full = grid.merge(pd.DataFrame({'slot': np.arange(10)}), how='cross')
    fr = full.merge(fr, on=['round_num', 'tick', 'slot'], how='left')
    fr['filled'] = fr['x'].isna()
    # only the rebuilt rows are filled; genuine missing values (e.g. no weapon when dead) stay missing
    fill_cols = [c for c in fr.columns if c not in ('round_num', 'tick', 'slot', 'filled')]
    if fr['filled'].any():
        # copy the whole previous real row of the same player (or the next one at a round start)
        fr = fr.reset_index(drop=True)
        src = pd.Series(np.where(fr['filled'], np.nan, np.arange(len(fr))), index=fr.index)
        keys = [fr.round_num, fr.slot]
        src = src.groupby(keys).ffill()
        src = src.groupby(keys).bfill()
        tgt = fr.index[fr['filled'] & src.notna()]
        fr.loc[tgt, fill_cols] = fr.loc[src[tgt].astype(int), fill_cols].to_numpy()
    fr = fr.dropna(subset=['x', 'y']).sort_values(['round_num', 'tick', 'slot']).reset_index(drop=True)
    start_of = rounds.set_index('round_num').start_tick
    fr['round_clock_s'] = (fr.tick - fr.round_num.map(start_of)) / TICK_RATE
    for c in ('side',):
        fr[c] = fr[c].astype('int8')
    for c in ('has_helmet', 'has_defuser', 'is_alive', 'is_scoped', 'is_ducking', 'is_walking', 'is_defusing'):
        fr[c] = fr[c].astype(bool)
    fr['spotted_by'] = fr['spotted_by'].astype('int64')

    # ---------- roster and teams ----------
    names = raw.groupby(raw.steamid.astype('int64'))['name'].agg(lambda s: s.mode().iat[0] if len(s.mode()) else '')
    first = fr[fr.round_num == fr.round_num.min()].groupby('slot').side.first()
    clan = {}
    try:
        cl = parser.parse_ticks(['team_clan_name', 'team_num'], ticks=[int(rounds.start_tick.iloc[0])])
        for row in cl.itertuples():
            if int(row.steamid) in slot_of:
                clan[slot_of[int(row.steamid)]] = str(row.team_clan_name or '')
    except Exception:
        pass
    roster = pd.DataFrame({
        'slot': np.arange(10),
        'steamid': ids,
        'name': [str(names.get(s, '')) for s in ids],
        'start_side': [int(first.get(i, -1)) for i in range(10)],
    })
    # team_id 0 = the team that started on T, 1 = started on CT (stable across side switches)
    roster['team_id'] = roster.start_side.clip(lower=0).astype('int8')
    roster['team_name'] = [clan.get(i, '') for i in range(10)]
    team_names = {}
    for tid in (0, 1):
        nm = roster[roster.team_id == tid].team_name
        nm = nm[nm != '']
        team_names[tid] = nm.mode().iat[0] if len(nm) else ('Team %s' % 'AB'[tid])
    team_of_slot = roster.set_index('slot').team_id
    fr['team_id'] = fr.slot.map(team_of_slot).astype('int8')

    # ---------- rounds enrichment ----------
    f0 = fr.sort_values('tick').groupby('round_num').head(10)  # first frame of each round
    eq = f0.groupby(['round_num', 'side']).equip_value.sum().unstack().reindex(columns=[0, 1]).fillna(0)
    money = f0.groupby(['round_num', 'side']).money.sum().unstack().reindex(columns=[0, 1]).fillna(0)
    rounds['t_equip_value'] = rounds.round_num.map(eq[0]).astype(float)
    rounds['ct_equip_value'] = rounds.round_num.map(eq[1]).astype(float)
    rounds['t_money'] = rounds.round_num.map(money[0]).astype(float)
    rounds['ct_money'] = rounds.round_num.map(money[1]).astype(float)
    side_team = f0.groupby(['round_num', 'side']).team_id.agg(lambda s: int(s.mode().iat[0])).unstack()
    rounds['t_team_id'] = rounds.round_num.map(side_team[0]).astype('Int64')
    rounds['ct_team_id'] = rounds.round_num.map(side_team[1]).astype('Int64')
    rounds['winner_team_id'] = np.where(rounds.winner_side == 0, rounds.t_team_id, rounds.ct_team_id)

    plants = _ev(parser, 'bomb_planted', player=['which_bomb_zone', 'last_place_name'])
    explodes = _ev(parser, 'bomb_exploded')
    rounds['plant_tick'] = pd.array([pd.NA] * len(rounds), dtype='Int64')
    rounds['plant_site'] = pd.array([pd.NA] * len(rounds), dtype='string')
    rounds['explode_tick'] = pd.array([pd.NA] * len(rounds), dtype='Int64')
    if not plants.empty:
        plants = plants.assign(round_num=assign_round(plants.tick, rounds))
        plants = plants[plants.round_num > 0].drop_duplicates('round_num', keep='first').set_index('round_num')
        zone = plants.get('user_which_bomb_zone', pd.Series(dtype=float))
        site = zone.map({1: 'A', 2: 'B'})
        rounds['plant_tick'] = rounds.round_num.map(plants.tick).astype('Int64')
        rounds['plant_site'] = rounds.round_num.map(site).astype('string')
    if not explodes.empty:
        explodes = explodes.assign(round_num=assign_round(explodes.tick, rounds))
        explodes = explodes[explodes.round_num > 0].drop_duplicates('round_num').set_index('round_num')
        rounds['explode_tick'] = rounds.round_num.map(explodes.tick).astype('Int64')
    # running score before each round (per stable team id)
    won = pd.get_dummies(rounds.winner_team_id).reindex(columns=[0, 1], fill_value=0).astype(int)
    rounds['team0_score_before'] = won[0].cumsum().shift(fill_value=0).to_numpy()
    rounds['team1_score_before'] = won[1].cumsum().shift(fill_value=0).to_numpy()

    tables = {'rounds': rounds, 'frames': fr, 'roster': roster}

    # ---------- kills ----------
    k = _ev(parser, 'player_death', player=EVENT_PLAYER_PROPS)
    if not k.empty:
        kills = pd.concat([k[['tick']].astype('int64'),
                           _player_cols(k, 'attacker', slot_of),
                           _player_cols(k, 'user', slot_of).rename(columns=lambda c: c.replace('user', 'victim')),
                           _player_cols(k, 'assister', slot_of)[['assister_slot']]], axis=1)
        for c in ('weapon', 'hitgroup'):
            kills[c] = k[c].astype('string') if c in k else pd.NA
        for c in ('headshot', 'penetrated', 'thrusmoke', 'noscope', 'attackerblind', 'assistedflash', 'attackerinair'):
            kills[c] = k[c].fillna(False).astype(bool) if c in k else False
        kills['distance'] = pd.to_numeric(k.get('distance'), errors='coerce')
        kills['round_num'] = assign_round(kills.tick, rounds, tail_s=POST_ROUND_S)
        kills = kills[kills.round_num > 0].reset_index(drop=True)
        kills['post_round'] = kills.tick.to_numpy() > kills.round_num.map(rounds.set_index('round_num').end_tick).to_numpy()
    else:
        kills = pd.DataFrame()
    tables['kills'] = kills

    # ---------- damage ----------
    h = _ev(parser, 'player_hurt', player=EVENT_PLAYER_PROPS)
    if not h.empty:
        dmg = pd.concat([h[['tick']].astype('int64'),
                         _player_cols(h, 'attacker', slot_of),
                         _player_cols(h, 'user', slot_of).rename(columns=lambda c: c.replace('user', 'victim'))], axis=1)
        dmg['weapon'] = h['weapon'].astype('string')
        dmg['hitgroup'] = h['hitgroup'].astype('string') if 'hitgroup' in h else pd.NA
        dmg['dmg_health'] = pd.to_numeric(h['dmg_health'], errors='coerce')
        dmg['dmg_armor'] = pd.to_numeric(h['dmg_armor'], errors='coerce')
        dmg['health_after'] = pd.to_numeric(h['health'], errors='coerce')
        dmg['round_num'] = assign_round(dmg.tick, rounds, tail_s=POST_ROUND_S)
        dmg = dmg[dmg.round_num > 0].reset_index(drop=True)
        dmg['post_round'] = dmg.tick.to_numpy() > dmg.round_num.map(rounds.set_index('round_num').end_tick).to_numpy()
    else:
        dmg = pd.DataFrame()
    tables['damage'] = dmg

    # ---------- shots ----------
    s = _ev(parser, 'weapon_fire', player=['X', 'Y', 'Z', 'yaw', 'pitch'])
    if not s.empty:
        shots = pd.DataFrame({'tick': s.tick.astype('int64'),
                              'slot': _slots(s.user_steamid, slot_of),
                              'weapon': s.weapon.astype('string'),
                              'x': pd.to_numeric(s.get('user_X'), errors='coerce'),
                              'y': pd.to_numeric(s.get('user_Y'), errors='coerce'),
                              'z': pd.to_numeric(s.get('user_Z'), errors='coerce'),
                              'yaw': pd.to_numeric(s.get('user_yaw'), errors='coerce'),
                              'pitch': pd.to_numeric(s.get('user_pitch'), errors='coerce')})
        shots['round_num'] = assign_round(shots.tick, rounds)
        shots = shots[(shots.round_num > 0) & shots.slot.notna()].reset_index(drop=True)
    else:
        shots = pd.DataFrame()
    tables['shots'] = shots

    # ---------- grenades ----------
    gparts = []
    for ev_name, kind in (('smokegrenade_detonate', 'smoke'), ('flashbang_detonate', 'flash'),
                          ('hegrenade_detonate', 'he'), ('inferno_startburn', 'molotov'),
                          ('decoy_started', 'decoy')):
        d = _ev(parser, ev_name)
        if d.empty:
            continue
        gparts.append(pd.DataFrame({
            'tick': d.tick.astype('int64'), 'type': kind,
            'entity_id': pd.to_numeric(d.get('entityid'), errors='coerce').astype('Int64'),
            'thrower_slot': _slots(d.get('user_steamid'), slot_of),
            'x': pd.to_numeric(d.get('x'), errors='coerce'),
            'y': pd.to_numeric(d.get('y'), errors='coerce'),
            'z': pd.to_numeric(d.get('z'), errors='coerce'),
        }))
    grenades = pd.concat(gparts, ignore_index=True) if gparts else pd.DataFrame()
    if not grenades.empty:
        # round_num 0 = outside any live round (warmup, after round end); kept for completeness
        grenades['round_num'] = assign_round(grenades.tick, rounds)
        grenades = grenades.sort_values('tick').reset_index(drop=True)
    tables['grenades'] = grenades

    thr = _ev(parser, 'grenade_thrown')
    if not thr.empty:
        throws = pd.DataFrame({'tick': thr.tick.astype('int64'),
                               'slot': _slots(thr.user_steamid, slot_of),
                               'weapon': thr.weapon.astype('string')})
        throws['round_num'] = assign_round(throws.tick, rounds)
        throws = throws[throws.round_num > 0].reset_index(drop=True)
    else:
        throws = pd.DataFrame()
    tables['throws'] = throws

    # ---------- utility areas (smokes, molotovs) with real durations ----------
    uparts = []
    # entity ids are reused, so an end event only counts if it comes within max_s of the start;
    # utility is also cleared at round end.
    for start_ev, end_ev, kind, default_s, max_s in (('smokegrenade_detonate', 'smokegrenade_expired', 'smoke', 22.0, 30.0),
                                                     ('inferno_startburn', 'inferno_expire', 'molotov', 7.0, 12.0)):
        a, b = _ev(parser, start_ev), _ev(parser, end_ev)
        if a.empty:
            continue
        a = a[['tick', 'entityid', 'x', 'y', 'z', 'user_steamid']].rename(columns={'tick': 'start_tick'})
        if not b.empty:
            b = b[['tick', 'entityid']].rename(columns={'tick': 'end_tick'})
            a = a.sort_values('start_tick')
            b = b.sort_values('end_tick')
            m = pd.merge_asof(a, b, left_on='start_tick', right_on='end_tick', by='entityid',
                              direction='forward', tolerance=int(max_s * TICK_RATE))
        else:
            m = a.assign(end_tick=np.nan)
        m['end_estimated'] = m.end_tick.isna()
        m['end_tick'] = m.end_tick.fillna(m.start_tick + default_s * TICK_RATE)
        uparts.append(pd.DataFrame({
            'type': kind, 'start_tick': m.start_tick.astype('int64'), 'end_tick': m.end_tick.astype('int64'),
            'end_estimated': m.end_estimated.astype(bool),
            'thrower_slot': _slots(m.user_steamid, slot_of),
            'x': m.x.astype(float), 'y': m.y.astype(float), 'z': m.z.astype(float)}))
    utility = pd.concat(uparts, ignore_index=True) if uparts else pd.DataFrame()
    if not utility.empty:
        utility['round_num'] = assign_round(utility.start_tick, rounds)
        utility = utility[utility.round_num > 0].sort_values('start_tick').reset_index(drop=True)
        rend = utility.round_num.map(rounds.set_index('round_num').end_tick)
        utility['end_tick'] = np.minimum(utility.end_tick, rend).astype('int64')
    tables['utility'] = utility

    # ---------- flashes (who got blinded, by whom) ----------
    tables['flashes'] = _flashes(parser, grenades, slot_of, fr)

    # ---------- bomb ----------
    bparts = []
    if not plants.empty:
        p2 = plants.reset_index()
        bparts.append(pd.DataFrame({'tick': p2.tick.astype('int64'), 'event': 'plant',
                                    'slot': _slots(p2.user_steamid, slot_of),
                                    'site': p2.get('user_which_bomb_zone', pd.Series(dtype=float)).map({1: 'A', 2: 'B'}).astype('string')}))
    for ev_name, kind in (('bomb_exploded', 'explode'), ('bomb_pickup', 'pickup'), ('bomb_dropped', 'drop')):
        d = _ev(parser, ev_name)
        if not d.empty:
            bparts.append(pd.DataFrame({'tick': d.tick.astype('int64'), 'event': kind,
                                        'slot': _slots(d.get('user_steamid'), slot_of),
                                        'site': pd.array([pd.NA] * len(d), dtype='string')}))
    defused = rounds[rounds.reason.str.contains('defus', case=False)]
    if len(defused):
        bparts.append(pd.DataFrame({'tick': defused.end_tick.astype('int64'), 'event': 'defuse',
                                    'slot': pd.array([pd.NA] * len(defused), dtype='Int64'),
                                    'site': defused.plant_site.astype('string')}))
    bomb = pd.concat(bparts, ignore_index=True) if bparts else pd.DataFrame()
    if not bomb.empty:
        bomb['round_num'] = assign_round(bomb.tick, rounds, lead_s=PURCHASE_WINDOW_S)
        bomb = bomb[bomb.round_num > 0].sort_values('tick').reset_index(drop=True)
    tables['bomb'] = bomb

    # ---------- purchases ----------
    pu = _ev(parser, 'item_purchase')
    if not pu.empty:
        purchases = pd.DataFrame({'tick': pu.tick.astype('int64'),
                                  'slot': _slots(pu.steamid, slot_of),
                                  'item': pu.item_name.astype('string'),
                                  'cost': pd.to_numeric(pu.cost, errors='coerce'),
                                  'was_sold': pu.was_sold.fillna(False).astype(bool) if 'was_sold' in pu else False})
        purchases['round_num'] = assign_round(purchases.tick, rounds, lead_s=PURCHASE_WINDOW_S)
        purchases = purchases[(purchases.round_num > 0) & purchases.slot.notna()].reset_index(drop=True)
    else:
        purchases = pd.DataFrame()
    tables['purchases'] = purchases

    # ---------- scoreboard (reference counters) ----------
    tables['scoreboard'] = scoreboard_snapshots(parser, rounds, slot_of)

    final = rounds.iloc[-1]
    won_final = rounds.winner_team_id.value_counts()
    meta = {
        'match_id': match_id,
        'parser_version': PARSER_VERSION,
        'source_file': path.name,
        'source_size_bytes': path.stat().st_size,
        'source_sha256': file_sha256(path),
        'map_name': map_name,
        'tick_rate': TICK_RATE,
        'frame_step': STEP,
        'header': {k: header.get(k) for k in ('patch_version', 'server_name', 'client_name', 'demo_version_name')},
        'teams': {str(t): team_names[t] for t in (0, 1)},
        'final_score': {str(t): int(won_final.get(t, 0)) for t in (0, 1)},
        'missing_fields': missing_props + [c for c in SCOREBOARD_PROPS if tables['scoreboard'].empty
                                           or c not in tables['scoreboard'] or tables['scoreboard'][c].isna().all()],
        'n_rounds': int(len(rounds)),
        'n_frames': int(fr.tick.nunique()),
        'last_round_end_tick': int(final.end_tick),
        'parse_seconds': round(time.time() - t0, 1),
    }
    return MatchData(match_id=match_id, meta=meta, tables=tables)


def scoreboard_snapshots(parser, rounds, slot_of):
    """The game's scoreboard counters for every player, read shortly after each round ends.

    One row per (round_num, slot); values are cumulative over the match. Several counters (damage,
    for one) are only updated at round_officially_ended, about 5 s after round_end, so each snapshot
    is taken one tick before the next round starts. For the last round, the latest tick the demo has
    within SCOREBOARD_TAIL_S of its end is used.

    Round 0 is a baseline taken one tick before the first live round: a demo that starts partway into
    a match (or counters left over from warmup) make it non-zero, and stats compare against
    final - baseline.
    """
    cols = ['round_num', 'slot', 'tick'] + SCOREBOARD_PROPS
    ends = rounds.end_tick.to_numpy('int64')
    starts = rounds.start_tick.to_numpy('int64')
    base = max(int(starts[0]) - 1, 0)
    snap = np.r_[starts[1:] - 1, -1]
    tail = [int(ends[-1]) + s * TICK_RATE // 2 for s in range(int(2 * SCOREBOARD_TAIL_S) + 1)]
    want = sorted(set(snap[:-1].tolist()) | set(tail) | {base})
    try:
        d = parser.parse_ticks(SCOREBOARD_PROPS, ticks=want)
    except Exception:
        return pd.DataFrame(columns=cols)
    if d is None or len(d) == 0:
        return pd.DataFrame(columns=cols)
    d = d[d.steamid.astype('int64').isin(slot_of.keys())].copy()
    d['slot'] = d.steamid.astype('int64').map(slot_of)
    rows = []
    b = d[d.tick == base].drop_duplicates('slot', keep='last')
    if len(b):
        rows.append(b.assign(round_num=0))
    last = len(rounds) - 1
    for i, rn in enumerate(rounds.round_num.to_numpy()):
        if i == last:  # the latest tick the demo still has after the final round
            at = d[d.tick.isin(tail)]
            at = at[at.tick == at.tick.max()] if len(at) else at
        else:
            at = d[d.tick == snap[i]]
        if at.empty:
            continue
        at = at.drop_duplicates('slot', keep='last')
        rows.append(at.assign(round_num=int(rn)))
    if not rows:
        return pd.DataFrame(columns=cols)
    out = pd.concat(rows, ignore_index=True)
    for c in SCOREBOARD_PROPS:  # a counter the demo does not have (older game builds) stays missing
        out[c] = pd.to_numeric(out[c], errors='coerce').astype('Int64') if c in out else pd.array([pd.NA] * len(out), dtype='Int64')
    out['tick'] = out.tick.astype('int64')
    out['slot'] = out.slot.astype('int64')
    return out[cols].sort_values(['round_num', 'slot']).reset_index(drop=True)


def add_scoreboard(match_id, demo_path):
    """Back-fill the scoreboard table into an existing store from its demo (no full re-parse)."""
    from demoparser2 import DemoParser
    from tracecore.parse import store

    rounds = store.load_table(match_id, 'rounds')
    roster = store.load_table(match_id, 'roster')
    slot_of = {int(s): int(i) for s, i in zip(roster.steamid, roster.slot)}
    sb = scoreboard_snapshots(DemoParser(str(demo_path)), rounds, slot_of)
    store.save_table(match_id, 'scoreboard', sb)
    return sb


def _flashes(parser, grenades, slot_of, fr):
    """Blind events: a player's flash_duration jumps right after a flashbang detonates."""
    cols = ['tick', 'round_num', 'flasher_slot', 'victim_slot', 'duration', 'is_teammate']
    if grenades.empty or not ((grenades.type == 'flash') & (grenades.round_num > 0)).any():
        return pd.DataFrame(columns=cols)
    det = grenades[(grenades.type == 'flash') & (grenades.round_num > 0)].reset_index(drop=True)
    before = (det.tick - 1).astype('int64')
    after = (det.tick + 2).astype('int64')
    want = sorted(set(before.tolist()) | set(after.tolist()))
    d = parser.parse_ticks(['flash_duration', 'team_num'], ticks=want)
    d = d[d.steamid.astype('int64').isin(slot_of.keys())]
    d['slot'] = d.steamid.astype('int64').map(slot_of)
    piv = d.pivot_table(index='tick', columns='slot', values='flash_duration', aggfunc='last')
    side = d.pivot_table(index='tick', columns='slot', values='team_num', aggfunc='last')
    rows = []
    for g, b, a in zip(det.itertuples(), before, after):
        if a not in piv.index:
            continue
        dur_a = piv.loc[a]
        dur_b = piv.loc[b] if b in piv.index else pd.Series(0.0, index=dur_a.index)
        for slot in dur_a.index:
            da = float(dur_a[slot]) if pd.notna(dur_a[slot]) else 0.0
            db = float(dur_b.get(slot, 0.0)) if pd.notna(dur_b.get(slot, 0.0)) else 0.0
            if da > 0 and abs(da - db) > 1e-6:
                fl = g.thrower_slot
                mate = (pd.notna(fl) and int(fl) in side.columns and slot in side.columns
                        and side.loc[a].get(int(fl)) == side.loc[a].get(slot) and int(fl) != slot)
                rows.append((int(g.tick), int(g.round_num), fl, int(slot), round(da, 2), bool(mate)))
    out = pd.DataFrame(rows, columns=cols)
    out['flasher_slot'] = out.flasher_slot.astype('Int64')
    return out
