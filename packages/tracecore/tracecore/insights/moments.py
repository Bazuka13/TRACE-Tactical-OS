# tracecore/insights/moments.py
"""Highlights (M9) and mistakes (M10) of one match, scored with win probability added (tracecore.models.wpa).

Highlights: a player's kills that come close together in a round (a multi-kill), clutches won, single kills
that swing the round a lot or are rare (no-scope, wallbang, through smoke, while blind, in the air, knife or
zeus, collateral) and close defuses. A moment's score is the swing in its team's round chance plus bonuses for
the clutch size, the number and speed of kills and rare kills.

Mistakes, each with its cost in the team's round chance:
- isolated death: killed, not traded, with teammates alive but none within ISOLATED_UNITS; with the threat
  model installed, also the player's death risk there one second before, and the same with a teammate close;
- trade missed (on the teammate): a teammate had a clear line to the killer within TRADE_LOOK_S after the death
  and the killer was not traded;
- died with utility: killed holding UTILITY_MIN or more grenades (decoys aside) in a round the team lost;
- round lost from a lead: the team's chance rose by LEAD_GAIN or more during the round to THROW_FROM or more,
  and the round was still lost (a lead from the buy alone, like a full buy against an eco, does not count).
Untraded deaths in general are not flagged: about half of all deaths in pro matches are untraded.
"""
import numpy as np
import pandas as pd

TICK_RATE = 64
MULTI_GAP_S = 10.0      # kills of one player this close together form one moment
QUICK_S = 5.0
TRADE_S = 5.0           # as in tracecore.analytics.match
ISOLATED_UNITS = 1000.0
UTILITY_MIN = 2
THROW_FROM = 0.85
LEAD_GAIN = 0.20
TRADE_LOOK_S = 3.0
MIN_COST = 0.03         # mistakes that cost less than 3 points of round chance are left out
BIG_SWING = 0.15
GRENADES = ('Smoke Grenade', 'Flashbang', 'High Explosive Grenade', 'Molotov', 'Incendiary Grenade')
RARE = {'noscope': 'no-scope', 'penetrated': 'wallbang', 'thrusmoke': 'through smoke', 'attackerblind': 'while blind',
        'attackerinair': 'in the air'}


def _rare_tags(k):
    tags = [label for col, label in RARE.items() if col in k and bool(k[col]) and not pd.isna(k[col])]
    w = str(k.get('weapon') or '')
    if 'knife' in w or 'bayonet' in w:
        tags.append('knife')
    elif w == 'taser':
        tags.append('zeus')
    return tags


def _side_of(w_events):
    """{(round_num, slot): side} from the WPA events."""
    out = {}
    for e in w_events.itertuples():
        for s, sd in ((e.actor_slot, e.actor_side), (e.target_slot, e.target_side)):
            if not pd.isna(s) and not pd.isna(sd):
                out[(int(e.round_num), int(s))] = int(sd)
    return out


def _kills(tables, w_events):
    """Enemy kills in round time with their WPA swing for the killer's side and the rare-kill flags."""
    k = tables.get('kills')
    ev = w_events[w_events.kind == 'kill']
    if k is None or k.empty or ev.empty:
        return pd.DataFrame()
    k = k[k.victim_slot.notna() & k.attacker_slot.notna()].copy()
    k = k[~k.post_round.fillna(False).astype(bool)] if 'post_round' in k else k
    k['attacker_slot'], k['victim_slot'] = k.attacker_slot.astype(int), k.victim_slot.astype(int)
    e = ev[['round_num', 'tick', 'target_slot', 'actor_side', 'target_side', 't', 'delta_t']].rename(columns={'target_slot': 'victim_slot'})
    e = e.assign(victim_slot=e.victim_slot.astype(int))
    k = k.merge(e, on=['round_num', 'tick', 'victim_slot'], how='inner')
    k = k[k.actor_side != k.target_side]
    k['swing'] = np.where(k.actor_side == 0, k.delta_t, -k.delta_t)
    # two victims on the same tick by one attacker: a collateral
    k['collateral'] = k.groupby(['round_num', 'tick', 'attacker_slot']).victim_slot.transform('size') > 1
    return k.sort_values(['round_num', 'tick']).reset_index(drop=True)


def _alive_counts(frames):
    """Per frame tick: living players per side (0 = T, 1 = CT)."""
    f = frames[frames.is_alive.astype(bool)]
    return f.groupby(['round_num', 'tick', 'side']).size().unstack('side', fill_value=0).reset_index()


def highlights(tables, w, top=10, player_rounds=None):
    """The best moments of the match, best first: round_num, kind, slot, side, start_tick, end_tick, t_start
    (seconds into the round), kills, victims, swing, score, tags."""
    k = _kills(tables, w['events'])
    cols = ['round_num', 'kind', 'slot', 'side', 'start_tick', 'end_tick', 't_start', 'kills', 'victims', 'swing', 'score', 'tags', 'vs']
    # clutches won: from the moment the player is the last one alive to the round end
    out, in_clutch = [], {}
    if player_rounds is not None and len(player_rounds) and 'clutch_won' in player_rounds:
        ac = _alive_counts(tables['frames'])
        p_side = _round_chance(w['events'])
        sides = _side_of(w['events'])
        clock = tables['frames'].groupby('tick').round_clock_s.first()
        rounds = tables['rounds'].set_index('round_num')
        for c in player_rounds[player_rounds.clutch_won.astype(bool) & (player_rounds.clutch_vs > 0)].itertuples():
            rnd, slot = int(c.round_num), int(c.slot)
            side = sides.get((rnd, slot))
            if side is None:
                continue
            a = ac[ac.round_num == rnd]
            last = a[(a.get(side, 0) == 1)]
            if last.empty:
                continue
            start = int(last.tick.iloc[0])
            p_t = p_side(rnd, start)
            swing = 1 - (p_t if side == 0 else 1 - p_t)
            mine = k[(k.round_num == rnd) & (k.attacker_slot == slot) & (k.tick >= start)] if not k.empty else k
            in_clutch[(rnd, slot)] = start
            end = int(rounds.end_tick.get(rnd, start)) if 'end_tick' in rounds else start
            out.append(dict(round_num=rnd, kind='clutch', slot=slot, side=side, start_tick=start, end_tick=end,
                            t_start=round(float(clock.get(start, 0.0)), 2), kills=len(mine), victims=[int(v) for v in mine.victim_slot] if len(mine) else [],
                            swing=round(swing, 4), score=round(swing + 0.05 * int(c.clutch_vs), 4), tags=[], vs=int(c.clutch_vs)))
    # kills: alone or in quick sequences; a clutch winner's kills from the clutch on belong to the clutch only
    if not k.empty:
        per_round = k.groupby(['round_num', 'attacker_slot']).size()
        cut = k.apply(lambda x: x.tick >= in_clutch.get((x.round_num, x.attacker_slot), np.inf), axis=1) if in_clutch else False
        for (rnd, slot), g in k[~cut].groupby(['round_num', 'attacker_slot']) if in_clutch else k.groupby(['round_num', 'attacker_slot']):
            seq = (g.tick.diff().fillna(0) > MULTI_GAP_S * TICK_RATE).cumsum()
            five = per_round[(rnd, slot)] >= 5
            for _, s in g.groupby(seq):
                n = len(s)
                span = (s.tick.iloc[-1] - s.tick.iloc[0]) / TICK_RATE
                tags = sorted({t for _, x in s.iterrows() for t in _rare_tags(x)} | ({'collateral'} if s.collateral.any() else set()))
                swing = float(s.swing.sum())
                if n < 2 and abs(swing) < BIG_SWING and not tags:
                    continue
                score = swing + 0.04 * (n - 1) + (0.03 * (n - 1) if n >= 2 and span <= QUICK_S else 0) + 0.05 * min(len(tags), 3)
                if five and n >= 3:
                    score += 0.1
                    tags = tags + ['ace']
                out.append(dict(round_num=int(rnd), kind='multi_kill' if n >= 2 else 'kill', slot=int(slot), side=int(s.actor_side.iloc[0]),
                                start_tick=int(s.tick.iloc[0]), end_tick=int(s.tick.iloc[-1]), t_start=float(s.t.iloc[0]),
                                kills=n, victims=[int(v) for v in s.victim_slot], swing=round(swing, 4), score=round(score, 4),
                                tags=tags, vs=None, span_s=round(span, 1)))
    # close defuses: under 3 s of bomb time left
    rounds = tables['rounds'].set_index('round_num')
    for e in w['events'][w['events'].kind == 'defuse'].itertuples():
        plant = rounds.plant_tick.get(e.round_num)
        if pd.isna(plant) or pd.isna(e.actor_slot):
            continue
        left = 40 - (e.tick - int(plant)) / TICK_RATE
        if left < 3:
            sw = -float(e.delta_t)
            out.append(dict(round_num=int(e.round_num), kind='defuse', slot=int(e.actor_slot), side=1, start_tick=int(e.tick) - 10 * TICK_RATE,
                            end_tick=int(e.tick), t_start=max(float(e.t) - 10, 0), kills=0, victims=[], swing=round(sw, 4),
                            score=round(sw + 0.1, 4), tags=['%.1f s left' % left], vs=None))
    if not out:
        return pd.DataFrame(columns=cols)
    h = pd.DataFrame(out).sort_values('score', ascending=False)
    h = h[h.groupby('round_num').cumcount() < 2]  # at most two moments from one round
    return h.head(top).reset_index(drop=True)


def _round_chance(events):
    """f(round, tick) -> T's chance just before `tick`, from the WPA events (the last p_after before it)."""
    by = {r: g.sort_values('tick') for r, g in events.groupby('round_num')}

    def f(rnd, tick):
        g = by.get(rnd)
        if g is None or g.empty:
            return 0.5
        before = g[g.tick <= tick]
        return float(before.p_after.iloc[-1]) if len(before) else float(g.p_before.iloc[0])
    return f


def _positions(frames):
    f = frames.sort_values('tick')
    return {r: g for r, g in f.groupby('round_num')}


def mistakes(tables, w, threat_model=None, map_name=None):
    """Costly mistakes, costliest first: round_num, tick, t, kind, slot, side, cost (points of round chance lost,
    0-1), detail (dict)."""
    cols = ['round_num', 'tick', 't', 'kind', 'slot', 'side', 'cost', 'detail']
    k = _kills(tables, w['events'])
    out = []
    fr = _positions(tables['frames'])
    winner = tables['rounds'].set_index('round_num').winner_side
    lines = _round_lines(tables['frames'], tables.get('visibility'))
    if not k.empty:
        for d in k.itertuples():
            cost = abs(float(d.delta_t))
            if cost < MIN_COST:
                continue
            g = fr.get(d.round_num)
            before = g[g.tick < d.tick] if g is not None else None
            if before is None or before.empty:
                continue
            at = before[before.tick == before.tick.max()].set_index('slot')
            me = at.loc[d.victim_slot] if d.victim_slot in at.index else None
            if me is None:
                continue
            mates = at[(at.side == me.side) & at.is_alive.astype(bool) & (at.index != d.victim_slot)]
            traded = ((k.round_num == d.round_num) & (k.victim_slot == d.attacker_slot) & (k.tick > d.tick)
                      & (k.tick <= d.tick + TRADE_S * TICK_RATE) & (k.actor_side == d.target_side)).any()
            base = dict(round_num=int(d.round_num), tick=int(d.tick), t=float(d.t), slot=int(d.victim_slot), side=int(d.target_side),
                        cost=round(cost, 4))
            inv = str(me.get('inventory') or '').split('|')
            nades = sum(inv.count(g_) for g_ in GRENADES)
            lost = not pd.isna(winner.get(d.round_num)) and int(winner.get(d.round_num)) != int(d.target_side)
            if nades >= UTILITY_MIN and lost:
                out.append(dict(base, kind='died_with_utility', detail={'grenades': int(nades), 'killer': int(d.attacker_slot)}))
            if traded or mates.empty:
                continue
            dist = np.sqrt((mates.x - me.x) ** 2 + (mates.y - me.y) ** 2 + (mates.z - me.z) ** 2)
            near = float(dist.min())
            nearest = int(dist.idxmin())
            if near > ISOLATED_UNITS:
                out.append(dict(base, kind='isolated_death', detail={'nearest_teammate': nearest, 'distance': round(near),
                                                                     'teammates_alive': len(mates), 'killer': int(d.attacker_slot)}))
            seen = _had_line(lines.get(d.round_num), mates.index, int(d.attacker_slot), int(d.tick))
            if seen is not None:
                out.append(dict(base, kind='trade_missed', slot=seen, detail={'died': int(d.victim_slot), 'killer': int(d.attacker_slot)}))
    # rounds lost from a lead built during the round
    for r, g in w['events'].groupby('round_num'):
        won = winner.get(r)
        if pd.isna(won):
            continue
        for side in (0, 1):
            p = g.p_after if side == 0 else 1 - g.p_after
            start = g.p_before.iloc[0] if side == 0 else 1 - g.p_before.iloc[0]
            if int(won) != side and len(p) and p.max() >= THROW_FROM and p.max() - start >= LEAD_GAIN:
                i = int(p.idxmax())
                out.append(dict(round_num=int(r), tick=int(g.tick[i]), t=float(g.t[i]), kind='lost_from_lead', slot=None, side=side,
                                cost=round(float(p.max()), 4), detail={'peak': round(float(p.max()), 4)}))
    m = pd.DataFrame(out, columns=cols)
    if threat_model is not None and map_name and len(m) and 'visibility' in tables:
        m = _isolation_counterfactual(m, tables, threat_model, map_name)
    return m.sort_values('cost', ascending=False).reset_index(drop=True)


def _round_lines(frames, vis):
    """{round: (ticks, alive (F, 10), los (F, 10) bitmasks)} for the trade check."""
    if vis is None or not len(vis):
        return {}
    f = frames[['round_num', 'tick', 'slot', 'is_alive']].merge(vis[['tick', 'slot', 'los_mask']], on=['tick', 'slot'], how='left')
    f = f.sort_values(['tick', 'slot'])
    f = f[f.groupby('tick').slot.transform('size') == 10]
    out = {}
    for r, g in f.groupby('round_num'):
        n = len(g) // 10
        out[r] = (g.tick.to_numpy()[::10], g.is_alive.astype(bool).to_numpy().reshape(n, 10),
                  g.los_mask.fillna(0).to_numpy(np.int64).reshape(n, 10))
    return out


def _had_line(round_lines, mates, killer, tick):
    """The living teammate (of `mates`) with a clear line to the living killer within TRADE_LOOK_S after `tick`
    (the first to have one), or None."""
    if round_lines is None:
        return None
    ticks, alive, los = round_lines
    rows = np.flatnonzero((ticks > tick) & (ticks <= tick + TRADE_LOOK_S * TICK_RATE) & alive[:, killer])
    best = None
    for j in mates:
        j = int(j)
        line = alive[rows, j] & ((((los[rows, j] >> killer) & 1) | ((los[rows, killer] >> j) & 1)) > 0)
        if line.any():
            first = rows[np.argmax(line)]
            if best is None or first < best[0]:
                best = (first, j)
    return None if best is None else best[1]


def _isolation_counterfactual(m, tables, model, map_name):
    """For isolated deaths: the threat model's risk one second before, and the same with a teammate 400 units away."""
    from tracecore.models import threat as TH
    iso = m[m.kind == 'isolated_death']
    if iso.empty:
        return m
    fr, vis = tables['frames'], tables['visibility']
    want = set(iso.round_num)
    sub = {k: v for k, v in tables.items() if v is not None}
    sub['frames'], sub['visibility'] = fr[fr.round_num.isin(want)], vis[vis.round_num.isin(want)]
    rows = TH.player_features(sub, map_name)
    for rnd, g in iso.groupby('round_num'):
        for i, x in g.iterrows():
            r = rows[(rows.round_num == rnd) & (rows.slot == x.slot) & (rows.tick <= x.tick - TICK_RATE)]
            if r.empty:
                continue
            r = r.tail(1)
            alone = float(TH.predict(r, model)[0])
            near = r.copy()
            near['nearest_mate'] = 400.0
            near['mates_800'] = near.mates_800.clip(lower=1)
            with_mate = float(TH.predict(near, model)[0])
            m.at[i, 'detail'] = dict(x.detail, risk_alone=round(alone, 3), risk_with_teammate=round(with_mate, 3))
    return m


def describe_highlight(h, name):
    """One line for a highlight; name(slot) gives the player's name."""
    who = name(h['slot'])
    tags = (' (%s)' % ', '.join(h['tags'])) if h.get('tags') else ''
    if h['kind'] == 'clutch':
        n = h['kills']
        return '%s won a 1v%d clutch%s' % (who, h['vs'], (' with %d kill%s' % (n, '' if n == 1 else 's')) if n else '')
    if h['kind'] == 'multi_kill':
        return '%s: %d kills in %.1f s%s' % (who, h['kills'], h.get('span_s') or 0, tags)
    if h['kind'] == 'defuse':
        return '%s defused with %s' % (who, h['tags'][0] if h['tags'] else 'little time left')
    return '%s: a kill worth %+d points of round chance%s' % (who, round(100 * h['swing']), tags)


def describe_mistake(m, name, team=None):
    d = m['detail'] or {}
    if m['kind'] == 'isolated_death':
        extra = ''
        if 'risk_alone' in d and d['risk_alone'] - d['risk_with_teammate'] >= 0.02:  # only when a teammate would have helped
            extra = '; the threat model gave %d%% risk there, %d%% with a teammate close' % (
                round(100 * d['risk_alone']), round(100 * d['risk_with_teammate']))
        return '%s died alone, %d units from the nearest teammate, and was not traded%s' % (name(m['slot']), d['distance'], extra)
    if m['kind'] == 'trade_missed':
        return '%s had a clear line to %s within %d s of %s dying and did not trade' % (
            name(m['slot']), name(d['killer']), TRADE_LOOK_S, name(d['died']))
    if m['kind'] == 'died_with_utility':
        return '%s died with %d grenades unused' % (name(m['slot']), d['grenades'])
    return '%s lost the round from a %d%% chance' % (team(m['side']) if team else ('T' if m['side'] == 0 else 'CT'), round(100 * d['peak']))


def annotate(highlights, mistakes, name, team=None):
    """Copies with each moment's one-line text and player name. name(slot) -> str; team(round, side) -> team name."""
    h, m = highlights.copy(), mistakes.copy()
    h['text'] = [describe_highlight(x, name) for x in h.to_dict('records')]
    h['name'] = [name(s) for s in h.slot] if len(h) else []
    m['text'] = [describe_mistake(x, name, team=(lambda s, r=x['round_num']: team(r, s)) if team else None)
                 for x in m.to_dict('records')]
    m['name'] = [None if s is None or pd.isna(s) else name(s) for s in m.slot] if len(m) else []
    return h, m
