# tracecore/analytics/replay.py
"""One round of a match store as a compact replay for the 2D radar.

Positions are radar coordinates (0..1 on the map's radar image, y down) with a vertical level
(0 = main radar, 1 = lower radar on two-level maps). Per-frame player values are flat arrays of
length frames x 10, slot-major within a frame: value of slot s in frame i is at i * 10 + s.
Strings that repeat (weapons) are sent once in a list and referenced by index.
"""
import numpy as np
import pandas as pd

from tracecore.geometry import maps

N_SLOTS = 10
TICK_RATE = 64


def _norm(info, x, y, z):
    nx, ny = info.world_to_norm(x, y)
    return np.round(nx, 4), np.round(ny, 4), info.level(z)


def _num(v, nd=None):
    a = pd.to_numeric(pd.Series(v), errors='coerce').to_numpy(float)
    a = np.where(np.isfinite(a), a, 0.0)
    return np.round(a, nd) if nd is not None else a


def round_replay(tables, map_name, round_num):
    """tables: dict of store tables (frames, rounds, roster, kills, utility, grenades, bomb).
    Raises KeyError if the round is not in the match."""
    rounds = tables['rounds']
    r = rounds[rounds.round_num == round_num]
    if r.empty:
        raise KeyError('round %s not found' % round_num)
    r = r.iloc[0]
    info = maps.get(map_name)
    fr = tables['frames']
    fr = fr[fr.round_num == round_num].sort_values(['tick', 'slot'])
    ticks = np.sort(fr.tick.unique())
    # complete (tick, slot) grid: the parser already fills dropped ticks, this guards odd stores
    grid = pd.MultiIndex.from_product([ticks, range(N_SLOTS)], names=['tick', 'slot'])
    fr = fr.drop_duplicates(['tick', 'slot']).set_index(['tick', 'slot']).reindex(grid).reset_index()

    x, y, lv = _norm(info, _num(fr.x), _num(fr.y), _num(fr.z))
    weapons = fr.weapon.astype('string').fillna('')
    wlist = sorted(set(weapons.tolist()))
    widx = {w: i for i, w in enumerate(wlist)}
    inv = fr.inventory.astype('string').fillna('')
    out = {
        'map': map_name, 'round': int(round_num), 'tick_rate': TICK_RATE,
        'start_tick': int(r.start_tick), 'end_tick': int(r.end_tick),
        'winner_side': int(r.winner_side), 'reason': str(r.reason),
        'plant_site': None if pd.isna(r.plant_site) else str(r.plant_site),
        'score_before': [int(r.team0_score_before), int(r.team1_score_before)],
        'players': [{'slot': int(p.slot), 'name': str(p.name), 'team_id': int(p.team_id)}
                    for p in tables['roster'].sort_values('slot').itertuples()],
        'ticks': ticks.astype(int).tolist(),
        'weapons': wlist,
        'frames': {
            'x': x.tolist(), 'y': y.tolist(), 'level': lv.astype(int).tolist(),
            'side': fr.side.fillna(-1).astype(int).tolist(),
            'hp': _num(fr.health).astype(int).tolist(),
            'armor': _num(fr.armor).astype(int).tolist(),
            'alive': fr.is_alive.fillna(False).astype(bool).astype(int).tolist(),
            'yaw': _num(fr.yaw, 0).astype(int).tolist(),
            'weapon': [widx[w] for w in weapons.tolist()],
            'flash': (_num(fr.flash_duration) > 0).astype(int).tolist(),
            'bomb': inv.str.contains('C4', regex=False).astype(int).tolist(),
            'defuser': fr.has_defuser.fillna(False).astype(bool).astype(int).tolist(),
            'money': _num(fr.money).astype(int).tolist(),
        },
    }

    def rows(name):
        t = tables.get(name)
        if t is None or t.empty or 'round_num' not in t:
            return pd.DataFrame()
        return t[t.round_num == round_num]

    k = rows('kills')
    if len(k):
        vx, vy, vl = _norm(info, _num(k.victim_x), _num(k.victim_y), _num(k.victim_z))
    out['kills'] = [] if k.empty else [
        {'tick': int(t), 'attacker': None if pd.isna(a) else int(a), 'victim': int(v), 'weapon': str(w),
         'headshot': bool(h), 'x': float(px), 'y': float(py), 'level': int(pl)}
        for t, a, v, w, h, px, py, pl in zip(k.tick, k.attacker_slot, k.victim_slot, k.weapon.astype(str),
                                             k.headshot.fillna(False), vx, vy, vl)]
    u = rows('utility')
    if len(u):
        ux, uy, ul = _norm(info, _num(u.x), _num(u.y), _num(u.z))
    out['utility'] = [] if u.empty else [
        {'type': str(tp), 'start': int(s), 'end': int(e), 'thrower': None if pd.isna(th) else int(th),
         'x': float(px), 'y': float(py), 'level': int(pl)}
        for tp, s, e, th, px, py, pl in zip(u.type, u.start_tick, u.end_tick, u.thrower_slot, ux, uy, ul)]
    g = rows('grenades')
    g = g[g.type.isin(['flash', 'he'])] if len(g) else g
    if len(g):
        gx, gy, gl = _norm(info, _num(g.x), _num(g.y), _num(g.z))
    out['detonations'] = [] if g.empty else [
        {'tick': int(t), 'type': str(tp), 'x': float(px), 'y': float(py), 'level': int(pl)}
        for t, tp, px, py, pl in zip(g.tick, g.type, gx, gy, gl)]
    b = rows('bomb')
    b = b[b.event.isin(['plant', 'defuse', 'explode', 'begin_plant', 'begin_defuse'])] if len(b) else b
    out['bomb'] = [] if b.empty else [
        {'tick': int(t), 'event': str(ev), 'slot': None if pd.isna(sl) else int(sl),
         'site': None if pd.isna(st) else str(st)}
        for t, ev, sl, st in zip(b.tick, b.event, b.slot, b.site)]
    return out


def map_payload(map_name):
    """Radar transform and levels of a map, for drawing world positions."""
    info = maps.get(map_name)
    return {'name': map_name, 'pos_x': info.pos_x, 'pos_y': info.pos_y, 'scale': info.scale,
            'radar_size': maps.RADAR_SIZE, 'levels': [0, 1] if info.lower_below_z is not None else [0],
            'lower_below_z': info.lower_below_z}
