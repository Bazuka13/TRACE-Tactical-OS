# tracecore/models/wpa.py
"""Win probability added (M8): what each kill, damage hit, plant, defuse and explosion did to the round win
chance, and who gets the credit. Derived from the win model (tracecore.models.winprob); no model of its own.

Each event is scored on the state just before it: the last frame before the event (frames are about 0.1 s
apart) with the events already applied that fell between that frame and this one. The win model scores that
state and the same state with this event applied (the victim removed, the health and armour lowered, the
bomb planted). So two kills in the same tenth of a second each get their own change, and the changes add up.
When the result is settled (one side has nobody left, the bomb is defused or explodes) the chance after
the event is that result.

Credit, as the change in the credited player's own team's chance:
- kill: the killer (75% when a teammate has the assist, who gets 25%); the victim takes their team's change
- team kill: the killer takes it; suicide or the world (fall, bomb): the victim takes it
- damage that does not kill: the attacker, when it is an enemy
- plant: the planter; defuse: the defuser; explosion: nobody (it stays with the team)
What no event explains (time passing, movement, the round ending on time) is "other" for the team.
"""
import numpy as np
import pandas as pd

from tracecore.models import winprob as WP

TICK_RATE = WP.TICK_RATE
ASSIST_SHARE = 0.25
KINDS = ('damage', 'kill', 'plant', 'defuse', 'explode')  # order of events on the same tick
EVENT_COLS = ['round_num', 'tick', 't', 'kind', 'actor_slot', 'actor_side', 'target_slot', 'target_side',
              'assister_slot', 'weapon', 'p_before', 'p_after', 'delta_t']
CREDIT_COLS = ['round_num', 'tick', 'slot', 'side', 'kind', 'wpa']


def _slot(v):
    return None if v is None or pd.isna(v) else int(v)


def _raw_events(tables, W, ticks, rnd):
    """Kills, non-lethal damage and bomb events in round time, before the round is decided."""
    out = []
    k = tables.get('kills')
    if k is not None and len(k):
        post = k['post_round'].fillna(False).astype(bool) if 'post_round' in k else pd.Series(False, index=k.index)
        for x in k[~post & k.victim_slot.notna()].itertuples():
            out.append(dict(round_num=int(x.round_num), tick=int(x.tick), kind='kill', actor_slot=_slot(x.attacker_slot),
                            target_slot=int(x.victim_slot), weapon=getattr(x, 'weapon', None),
                            assister_slot=_slot(getattr(x, 'assister_slot', None))))
    d = tables.get('damage')
    if d is not None and len(d):
        post = d['post_round'].fillna(False).astype(bool) if 'post_round' in d else pd.Series(False, index=d.index)
        d = d[~post & d.victim_slot.notna() & (d.health_after > 0) & (d.dmg_health.fillna(0) > 0)]
        for x in d.itertuples():
            out.append(dict(round_num=int(x.round_num), tick=int(x.tick), kind='damage', actor_slot=_slot(x.attacker_slot),
                            target_slot=int(x.victim_slot), weapon=getattr(x, 'weapon', None), health_after=float(x.health_after),
                            dmg_armor=float(x.dmg_armor) if pd.notna(x.dmg_armor) else 0.0))
    b = tables.get('bomb')
    if b is not None and len(b):
        for x in b[b.event.isin(['plant', 'defuse', 'explode'])].itertuples():
            slot = _slot(x.slot)
            if x.event == 'defuse' and slot is None:
                slot = _defuser(W, ticks, rnd, int(x.round_num), int(x.tick))
            out.append(dict(round_num=int(x.round_num), tick=int(x.tick), kind=x.event, actor_slot=slot))
    if not out:
        return pd.DataFrame(columns=['round_num', 'tick', 'kind', 'actor_slot', 'target_slot'])
    ev = pd.DataFrame(out)
    ev['order'] = ev.kind.map({k: i for i, k in enumerate(KINDS)})
    return ev.sort_values(['round_num', 'tick', 'order'], kind='stable').reset_index(drop=True)


def _defuser(W, ticks, rnd, round_num, tick):
    """The bomb table has no defuser: the CT shown defusing in the last frame before the defuse."""
    rows = np.flatnonzero((rnd == round_num) & (ticks < tick))
    if not len(rows) or 'defusing' not in W:
        return None
    who = np.flatnonzero(W['defusing'][rows[-1]] & W['alive'][rows[-1]])
    return int(who[0]) if len(who) else None


def events(tables, map_name, model=None):
    """Every scored event: round_num, tick, t (seconds into the round), kind, actor and target slots and sides,
    assister, weapon, p_before and p_after (T's chance) and delta_t = p_after - p_before."""
    return _events(tables, map_name, model)[0]


def _events(tables, map_name, model=None):
    """(events, {round_num: T's chance in the round's first frame})."""
    feats, W, bomb_d = WP.frame_state(tables, map_name)
    if feats.empty:
        return pd.DataFrame(columns=EVENT_COLS), {}
    fr = tables['frames']
    if 'is_defusing' in fr:  # the defuser, for defuse events that do not name one
        f = fr.sort_values(['tick', 'slot'])
        f = f[f.groupby('tick').slot.transform('size') == 10]
        W['defusing'] = f.is_defusing.fillna(False).astype(bool).to_numpy().reshape(-1, 10)
    ticks, rnd = feats.tick.to_numpy(), feats.round_num.to_numpy()
    p_real = WP.predict(feats, model)
    first = {int(r): float(p_real[i]) for r, i in zip(*np.unique(rnd, return_index=True))}
    raw = _raw_events(tables, W, ticks, rnd)
    if raw.empty:
        return pd.DataFrame(columns=EVENT_COLS), first
    other = [c for c in WP.FEATURES if c not in WP.TEAM_FEATURES]
    other_vals = feats[other].to_numpy(float)
    planted_at = feats.planted.to_numpy()

    rows, chain, meta = [], [], []   # what-if feature rows to score; per event: (index of its 'before' row or
    state = None                     # a fixed chance, index of its 'after' row or a fixed chance)
    settled = set()
    for e in raw.itertuples():
        if e.round_num in settled:
            continue
        in_round = np.flatnonzero(rnd == e.round_num)
        before = in_round[ticks[in_round] < e.tick]
        if not len(before):
            continue
        i = before[-1]
        if state is None or state['frame'] != i or state['round'] != e.round_num:
            state = {'frame': i, 'round': e.round_num, 'template': i, 'p': ('real', i),
                     'alive': W['alive'][i].copy(), 'hp': W['hp'][i].copy(), 'armor': W['armor'][i].copy(),
                     'bomb_d': bomb_d[i].copy()}
        side = W['side'][i]
        a = None if pd.isna(e.actor_slot) else int(e.actor_slot)  # NaN when the world or a fall did it
        tg = None if pd.isna(e.target_slot) else int(e.target_slot)
        if e.kind in ('kill', 'damage') and (tg is None or not state['alive'][tg]):
            continue  # already dead in this state
        p_before = state['p']
        fixed = None
        if e.kind == 'kill':
            state['alive'][tg] = False
            t_left = int((state['alive'] & (side == 0)).sum())
            ct_left = int((state['alive'] & (side == 1)).sum())
            planted = planted_at[state['template']] == 1
            if ct_left == 0:
                fixed = 1.0
            elif t_left == 0 and not planted:
                fixed = 0.0
        elif e.kind == 'damage':
            state['hp'][tg] = e.health_after
            state['armor'][tg] = max(0.0, state['armor'][tg] - e.dmg_armor)
        elif e.kind == 'plant':
            after = in_round[ticks[in_round] >= e.tick]
            if len(after):
                state['template'] = after[0]
                state['bomb_d'] = bomb_d[after[0]].copy()
        elif e.kind == 'defuse':
            fixed = 0.0
        elif e.kind == 'explode':
            fixed = 1.0
        if fixed is None:
            r = dict(zip(other, other_vals[state['template']]))
            blk = WP.team_block(state['alive'][None], side[None], state['hp'][None], state['armor'][None],
                                W['helmet'][i][None], W['kit'][i][None], W['equip'][i][None], state['bomb_d'][None])
            r.update({c: v[0] for c, v in blk.items()})
            rows.append(r)
            state['p'] = ('row', len(rows) - 1)
        else:
            state['p'] = ('fixed', fixed)
            settled.add(e.round_num)
        meta.append(dict(round_num=int(e.round_num), tick=int(e.tick),
                         t=round(float(feats.clock_s.iat[i] + (e.tick - ticks[i]) / TICK_RATE), 2), kind=e.kind,
                         actor_slot=a, actor_side=None if a is None else int(side[a]),
                         target_slot=tg, target_side=None if tg is None else int(side[tg]),
                         assister_slot=None if pd.isna(getattr(e, 'assister_slot', None)) else int(e.assister_slot),
                         weapon=None if pd.isna(getattr(e, 'weapon', None)) else str(e.weapon)))
        chain.append((p_before, state['p']))
    p_rows = WP.predict(pd.DataFrame(rows, columns=WP.FEATURES), model) if rows else np.array([])

    def value(ref):
        kind, v = ref
        return float(p_real[v]) if kind == 'real' else float(p_rows[v]) if kind == 'row' else float(v)

    out = pd.DataFrame(meta, columns=EVENT_COLS[:10])
    out['p_before'] = [round(value(b), 4) for b, _ in chain]
    out['p_after'] = [round(value(a), 4) for _, a in chain]
    out['delta_t'] = (out.p_after - out.p_before).round(4)
    for c in ('actor_slot', 'actor_side', 'target_slot', 'target_side', 'assister_slot'):
        out[c] = out[c].astype('Int64')
    return out, first


def credits(ev):
    """Per-player credit rows (round_num, tick, slot, side, kind, wpa): wpa is the change in that player's
    own team's chance (see the module docstring for who gets what)."""
    rows = []
    for e in ev.itertuples():
        d_t = float(e.delta_t)
        mine = lambda s: d_t if s == 0 else -d_t  # noqa: E731

        def add(slot, side, kind, w):
            rows.append((int(e.round_num), int(e.tick), int(slot), int(side), kind, round(w, 5)))
        a, tg = e.actor_slot, e.target_slot
        a_ok, tg_ok = not pd.isna(a), not pd.isna(tg)
        if e.kind == 'kill' and tg_ok:
            if a_ok and a != tg and e.actor_side != e.target_side:
                asst = e.assister_slot
                share = ASSIST_SHARE if (not pd.isna(asst) and asst != a) else 0.0
                add(a, e.actor_side, 'kill', mine(e.actor_side) * (1 - share))
                if share:
                    add(asst, e.actor_side, 'assist', mine(e.actor_side) * share)
                add(tg, e.target_side, 'death', mine(e.target_side))
            elif a_ok and a != tg:
                add(a, e.actor_side, 'team_kill', mine(e.actor_side))
            else:
                add(tg, e.target_side, 'death', mine(e.target_side))
        elif e.kind == 'damage' and a_ok and tg_ok and e.actor_side != e.target_side:
            add(a, e.actor_side, 'damage', mine(e.actor_side))
        elif e.kind in ('plant', 'defuse') and a_ok:
            add(a, e.actor_side, e.kind, mine(e.actor_side))
    return pd.DataFrame(rows, columns=CREDIT_COLS)


def player_wpa(cr, n_rounds):
    """Per slot: wpa (sum), impact (percentage points of round win chance added per round) and the parts."""
    if cr.empty:
        return pd.DataFrame(columns=['slot', 'wpa', 'impact'])
    parts = cr.pivot_table(index='slot', columns='kind', values='wpa', aggfunc='sum', fill_value=0.0)
    parts.columns = ['wpa_%s' % c for c in parts.columns]
    out = parts.assign(wpa=cr.groupby('slot').wpa.sum()).reset_index()
    out['impact'] = (100 * out.wpa / max(int(n_rounds), 1)).round(2)
    return out.round(4)


def round_wpa(ev, feats_first, winners):
    """Per round and side (0 = T): the chance at the start, the result, what the events added and 'other'.
    feats_first: {round_num: T's chance in the round's first frame}; winners: {round_num: winning side}."""
    rows = []
    for r, p0 in feats_first.items():
        g = ev[ev.round_num == r]
        res_t = 1.0 if winners.get(r) == 0 else 0.0
        for side in (0, 1):
            sign = 1 if side == 0 else -1
            start = p0 if side == 0 else 1 - p0
            result = res_t if side == 0 else 1 - res_t
            parts = {k: round(float(sign * g[g.kind == k].delta_t.sum()), 4) for k in KINDS}
            rows.append(dict(round_num=int(r), side=side, start=round(start, 4), result=result, **parts,
                             other=round(result - start - sum(parts.values()), 4)))
    return pd.DataFrame(rows)


def match_wpa(tables, map_name, model=None):
    """events, credits, per-player WPA and per-round parts for one match."""
    ev, first = _events(tables, map_name, model)
    cr = credits(ev)
    winners = dict(zip(tables['rounds'].round_num.astype(int), tables['rounds'].winner_side))
    return {'events': ev, 'credits': cr, 'players': player_wpa(cr, len(first)), 'rounds': round_wpa(ev, first, winners)}


def swings(ev):
    """Kills with the swing each caused, in the columns of the old winprob.kill_swings."""
    cols = ['round_num', 'tick', 't', 'attacker_slot', 'victim_slot', 'p_before', 'p_after', 'swing']
    if ev is None or ev.empty:
        return pd.DataFrame(columns=cols)
    k = ev[ev.kind == 'kill'].rename(columns={'actor_slot': 'attacker_slot', 'target_slot': 'victim_slot'})
    k = k.assign(swing=k.delta_t)
    return k[cols].reset_index(drop=True)
