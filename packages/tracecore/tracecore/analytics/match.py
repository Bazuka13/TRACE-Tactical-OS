# tracecore/analytics/match.py
"""Exact analytics for one match, computed from its TRACE match store (no models).

Tables produced (all written under data/matches/<id>/analytics/):
  player_rounds  one row per (round, player): kills, deaths, damage, KAST parts, trades, opening duel,
                 clutch, utility, economy, time alive, distance
  players        the same per player over the match (ADR, KAST %, HS %, multi-kills, clutches, ...)
  rounds         one row per round: buy type per side, plant, end reason, opening kill, clutch, duration
  teams          one row per team: side win rates, pistols and conversions, buy-type results, retakes

Definitions (documented in the logbook, entry 016/017):
  - enemy kill: attacker and victim on different teams; team kills and suicides are counted apart
  - damage: each hit's reported damage, capped at 100 minus what the victim already took that round
    (the game's own rule; enemy damage only). Post-round kills and damage count, like the scoreboard,
    but are left out of opening duels, trades and clutches.
  - trade: an enemy kill on the killer of a teammate within TRADE_S seconds
  - KAST: the round had a kill, an assist, survival or a traded death
  - opening duel: the first enemy kill of the round
  - clutch: a player who becomes the last one alive on their team while enemies are still alive (1vX)
  - buy type: team equipment value at the end of buy time, in BUY_BANDS (pistol rounds named apart)
"""
import numpy as np
import pandas as pd

from tracecore.config import TICK_RATE
from tracecore.parse import store

TRADE_S = 5.0
BUY_TIME_S = 20.0
BUY_BANDS = ((5000, 'eco'), (10000, 'semi-eco'), (20000, 'semi-buy'))  # team equipment value; above: 'full'
UTILITY_WEAPONS = ('hegrenade', 'inferno', 'molotov', 'incgrenade')
MAX_STEP_UNITS = 100.0  # larger jumps between frames are teleports/respawns, not movement
FLASH_MIN_S = 1.0       # an enemy counts as flashed when alive and blinded longer than this (closest to the
                        # game's own counter, which the demo does not explain; see logbook entry 017)
FRAME_COLS = ['round_num', 'tick', 'slot', 'side', 'x', 'y', 'z', 'is_alive', 'money', 'equip_value',
              'filled', 'round_clock_s', 'weapon', 'place', 'team_id']
TABLE_NAMES = ('rounds', 'roster', 'kills', 'damage', 'flashes', 'grenades', 'purchases', 'bomb', 'scoreboard')
# the game's own figures, copied next to TRACE's when the store has a scoreboard
GAME_COLUMNS = {'damage_total': 'damage_game', 'utility_damage_total': 'utility_damage_game',
                'enemies_flashed_total': 'enemies_flashed_game', 'mvps': 'mvps', 'score': 'score'}


def load(match_id):
    """The store tables analytics needs (frames limited to the columns used)."""
    t = {n: store.load_table(match_id, n) for n in TABLE_NAMES}
    t['frames'] = store.load_table(match_id, 'frames', columns=FRAME_COLS)
    t['meta'] = store.load_meta(match_id)
    return t


def _team_of(roster):
    return {int(s): int(tm) for s, tm in zip(roster.slot, roster.team_id)}


def buy_type(team_equip, pistol=False):
    if pistol:
        return 'pistol'
    for limit, name in BUY_BANDS:
        if team_equip < limit:
            return name
    return 'full'


def pistol_rounds(rounds):
    """Round numbers that open a regulation half (MR12: rounds 1 and 13, found from the side switch)."""
    r = rounds.sort_values('round_num')
    out = {int(r.round_num.iloc[0])}
    t_team = r.t_team_id.astype('Int64').to_numpy()
    for i in range(1, min(len(r), 24)):
        if t_team[i] != t_team[i - 1]:
            out.add(int(r.round_num.iloc[i]))
            break
    return out


def _kills(t):
    k = t['kills']
    if k is None or k.empty:
        return pd.DataFrame({'tick': pd.Series(dtype='int64'), 'round_num': pd.Series(dtype='int64'),
                             'attacker_slot': pd.Series(dtype='Int64'), 'victim_slot': pd.Series(dtype='int64'),
                             'assister_slot': pd.Series(dtype='Int64'), 'headshot': pd.Series(dtype=bool),
                             'assistedflash': pd.Series(dtype=bool), 'weapon': pd.Series(dtype='string'),
                             'att_team': pd.Series(dtype='Int64'), 'vic_team': pd.Series(dtype='Int64'),
                             'enemy': pd.Series(dtype=bool), 'teamkill': pd.Series(dtype=bool),
                             'suicide': pd.Series(dtype=bool), 'post_round': pd.Series(dtype=bool)})
    team_of = _team_of(t['roster'])
    k = k[k.victim_slot.notna()].copy()
    k['victim_slot'] = k.victim_slot.astype('int64')
    k['post_round'] = k.post_round.astype(bool) if 'post_round' in k else False  # parser 2.1.0+
    att = k.attacker_slot.astype('Int64')
    k['att_team'] = att.map(team_of).astype('Int64')
    k['vic_team'] = k.victim_slot.map(team_of).astype('Int64')
    has_att = att.notna()
    k['suicide'] = (~has_att) | (att == k.victim_slot).fillna(False)
    k['enemy'] = (has_att & (k.att_team != k.vic_team)).fillna(False)
    k['teamkill'] = (has_att & (k.att_team == k.vic_team) & ~k.suicide).fillna(False)
    return k.sort_values('tick').reset_index(drop=True)


def _trades(k):
    """(traded_deaths, trade_kills): sets of kill-row indices."""
    e = k[k.enemy & ~k.post_round][['tick', 'round_num', 'attacker_slot', 'victim_slot', 'att_team',
                                     'vic_team']].reset_index()
    if e.empty:
        return set(), set()
    m = e.merge(e, on='round_num', suffixes=('', '_2'))
    win = int(TRADE_S * TICK_RATE)
    m = m[(m.victim_slot_2 == m.attacker_slot) & (m.att_team_2 == m.vic_team)
          & (m.tick_2 > m.tick) & (m.tick_2 <= m.tick + win)]
    return set(m['index']), set(m['index_2'])


def _real_damage(t):
    d = t['damage']
    if d is None or d.empty:
        return pd.DataFrame(columns=['round_num', 'attacker_slot', 'victim_slot', 'weapon', 'real', 'enemy'])
    team_of = _team_of(t['roster'])
    d = d[d.victim_slot.notna()].sort_values('tick', kind='stable').copy()
    d['victim_slot'] = d.victim_slot.astype('int64')
    # Health is fractional in the game and `health_after` is rounded, so the game's own count is:
    # each hit's reported damage, capped at 100 minus the damage the victim already took this round.
    dmg = d.dmg_health.fillna(0).clip(lower=0)
    before = dmg.groupby([d.round_num, d.victim_slot]).cumsum() - dmg
    d['real'] = np.minimum(dmg, (100 - before).clip(lower=0))
    att = d.attacker_slot.astype('Int64')
    d['enemy'] = (att.notna() & (att.map(team_of).astype('Int64') != d.victim_slot.map(team_of))).fillna(False)
    return d


def _clutches(rounds, k, alive0, team_of):
    """One row per clutch: round, slot, team, vs, won."""
    rows = []
    winner = dict(zip(rounds.round_num, rounds.winner_team_id))
    for rn, deaths in k.groupby('round_num'):
        alive = {tm: set(s) for tm, s in alive0.get(rn, {}).items()}
        if len(alive) < 2 or any(len(s) < 2 for s in alive.values()):
            continue  # shorthanded from the start: not a clutch situation
        done = set()
        for d in deaths.itertuples():
            v = int(d.victim_slot)
            tm = team_of.get(v)
            if tm in alive:
                alive[tm].discard(v)
            for team, players in alive.items():
                other = [s for tt, s in alive.items() if tt != team]
                n_enemy = len(other[0]) if other else 0
                if team not in done and len(players) == 1 and n_enemy >= 1:
                    done.add(team)
                    rows.append((int(rn), int(next(iter(players))), int(team), int(n_enemy),
                                 bool(winner.get(rn) == team)))
    return pd.DataFrame(rows, columns=['round_num', 'slot', 'team_id', 'vs', 'won'])


def _alive_at(fr, slots, ticks):
    """Whether each (slot, tick) player was alive in the latest frame at or before the tick."""
    q = pd.DataFrame({'slot': np.asarray(slots, 'int64'), 'tick': np.asarray(ticks, 'int64'),
                      'i': np.arange(len(slots))}).sort_values('tick')
    f = fr[['tick', 'slot', 'is_alive']].sort_values('tick')
    m = pd.merge_asof(q, f, on='tick', by='slot', direction='backward')
    return m.sort_values('i').is_alive.fillna(False).astype(bool).to_numpy()


def player_rounds(t):
    rounds, fr = t['rounds'], t['frames']
    team_of = _team_of(t['roster'])
    fr = fr.sort_values(['round_num', 'slot', 'tick'])
    first = fr.groupby(['round_num', 'slot'], as_index=False).first()
    pr = first[['round_num', 'slot', 'side', 'money', 'equip_value']].rename(
        columns={'money': 'start_money', 'equip_value': 'start_equip'})
    pr['team_id'] = pr.slot.map(team_of).astype('int64')
    buy = fr[(fr.round_clock_s <= BUY_TIME_S) & fr.is_alive].groupby(['round_num', 'slot']).equip_value.max()
    pr['buy_equip'] = pd.MultiIndex.from_frame(pr[['round_num', 'slot']]).map(buy.to_dict().get)
    pr['buy_equip'] = pr.buy_equip.fillna(pr.start_equip).astype(float)

    k = _kills(t)
    traded, trade_kill = _trades(k)
    k['traded'] = k.index.isin(traded)
    k['trade_kill'] = k.index.isin(trade_kill)
    key = ['round_num', 'slot']

    def count(df, slot_col, name, mask=None):
        df = df if mask is None else df[mask]
        return df.groupby(['round_num', df[slot_col].astype('int64').rename('slot')]).size().rename(name)

    e = k[k.enemy]
    parts = [
        count(e, 'attacker_slot', 'kills'),
        count(e[e.headshot], 'attacker_slot', 'hs_kills'),
        count(k, 'victim_slot', 'deaths'),
        count(k[k.teamkill], 'attacker_slot', 'team_kills'),
        count(k[k.suicide], 'victim_slot', 'suicides'),
        count(k[k.weapon.astype('string').str.lower() == 'planted_c4'], 'victim_slot', 'bomb_deaths'),
        count(e[e.trade_kill], 'attacker_slot', 'trade_kills'),
        count(e[e.traded], 'victim_slot', 'traded_deaths'),
        count(e[e.weapon.astype('string').str.lower().isin(['awp'])], 'attacker_slot', 'awp_kills'),
    ]
    asst = k[k.assister_slot.notna()].copy()
    if len(asst):
        asst['as_team'] = asst.assister_slot.astype('int64').map(team_of)
        asst = asst[asst.as_team != asst.vic_team]
        parts += [count(asst, 'assister_slot', 'assists'),
                  count(asst[asst.assistedflash], 'assister_slot', 'flash_assists')]
    opening = e[~e.post_round].groupby('round_num').head(1)
    parts += [count(opening, 'attacker_slot', 'opening_kills'), count(opening, 'victim_slot', 'opening_deaths')]

    d = _real_damage(t)
    de = d[d.enemy & d.attacker_slot.notna()]
    if len(de):
        g = de.groupby(['round_num', de.attacker_slot.astype('int64').rename('slot')])
        parts.append(g.real.sum().rename('damage'))
        u = de[de.weapon.astype('string').str.lower().isin(UTILITY_WEAPONS)]
        if len(u):
            parts.append(u.groupby(['round_num', u.attacker_slot.astype('int64').rename('slot')]).real.sum()
                         .rename('utility_damage'))

    fl = t['flashes']
    if fl is not None and len(fl):
        fl = fl[fl.flasher_slot.notna()].copy()
        fl['f_team'] = fl.flasher_slot.astype('int64').map(team_of)
        fl['v_team'] = fl.victim_slot.astype('int64').map(team_of)
        fl['victim_alive'] = _alive_at(fr, fl.victim_slot.astype('int64'), fl.tick)
        fe = fl[(fl.f_team != fl.v_team) & fl.victim_alive]
        if len(fe):
            g = fe.groupby(['round_num', fe.flasher_slot.astype('int64').rename('slot')])
            parts += [g.duration.sum().rename('enemy_blind_s')]
            fe = fe[fe.duration > FLASH_MIN_S]
            if len(fe):
                parts.append(fe.groupby(['round_num', fe.flasher_slot.astype('int64').rename('slot')]).size()
                             .rename('enemies_flashed'))
        ft = fl[(fl.f_team == fl.v_team) & (fl.flasher_slot.astype('int64') != fl.victim_slot.astype('int64'))]
        if len(ft):
            parts.append(ft.groupby(['round_num', ft.flasher_slot.astype('int64').rename('slot')]).size()
                         .rename('teammates_flashed'))

    gr = t['grenades']
    if gr is not None and len(gr):
        gr = gr[(gr.round_num > 0) & gr.thrower_slot.notna()]
        for kind in ('smoke', 'flash', 'he', 'molotov', 'decoy'):
            gk = gr[gr.type == kind]
            if len(gk):
                parts.append(gk.groupby(['round_num', gk.thrower_slot.astype('int64').rename('slot')]).size()
                             .rename(kind + 's_thrown'))

    pu = t['purchases']
    if pu is not None and len(pu):
        sign = np.where(pu.was_sold, -1.0, 1.0)
        spent = (pu.cost.fillna(0) * sign).groupby([pu.round_num, pu.slot.astype('int64').rename('slot')]).sum()
        parts.append(spent.rename('spent'))

    stats = pd.concat(parts, axis=1) if parts else pd.DataFrame()
    stats.index = stats.index.set_names(key)
    pr = pr.merge(stats.reset_index(), on=key, how='left')
    int_cols = ['kills', 'hs_kills', 'deaths', 'team_kills', 'suicides', 'bomb_deaths', 'trade_kills', 'traded_deaths', 'awp_kills',
                'assists', 'flash_assists', 'opening_kills', 'opening_deaths', 'enemies_flashed',
                'teammates_flashed', 'smokes_thrown', 'flashs_thrown', 'hes_thrown', 'molotovs_thrown',
                'decoys_thrown']
    for c in int_cols:
        pr[c] = pr[c].fillna(0).astype('int64') if c in pr else 0
    for c in ('damage', 'utility_damage', 'enemy_blind_s', 'spent'):
        pr[c] = pr[c].fillna(0.0).astype(float) if c in pr else 0.0
    pr = pr.rename(columns={'flashs_thrown': 'flashes_thrown'})

    # survival, time alive, value lost or saved
    start = rounds.set_index('round_num').start_tick
    end = rounds.set_index('round_num').end_tick
    death_tick = k.drop_duplicates(['round_num', 'victim_slot']).set_index(['round_num', 'victim_slot']).tick
    idx = pd.MultiIndex.from_frame(pr[key])
    dt = idx.map(death_tick.to_dict().get)
    pr['died_tick'] = pd.array(dt, dtype='Int64')
    pr['survived'] = pr.died_tick.isna()
    until = pr.died_tick.astype('float').fillna(pr.round_num.map(end).astype(float))
    pr['alive_s'] = ((until - pr.round_num.map(start)) / TICK_RATE).clip(lower=0).round(2)
    alive_fr = fr[fr.is_alive]
    last_alive = alive_fr.groupby(key).last()
    pr['end_equip'] = idx.map(last_alive.equip_value.to_dict().get).astype(float)
    winner = rounds.set_index('round_num').winner_team_id
    pr['round_won'] = pr.round_num.map(winner).astype('Int64') == pr.team_id
    pr['value_lost'] = np.where(pr.survived, 0.0, pr.end_equip.fillna(0))
    pr['saved_value'] = np.where(pr.survived & ~pr.round_won, pr.end_equip.fillna(0), 0.0)

    # distance moved while alive (real frames only)
    mv = alive_fr[~alive_fr.filled]
    dx = mv.groupby(key).x.diff()
    dy = mv.groupby(key).y.diff()
    step = np.hypot(dx, dy)
    step = step.where(step <= MAX_STEP_UNITS, 0).fillna(0)
    pr['distance'] = idx.map(step.groupby([mv.round_num, mv.slot]).sum().to_dict().get).astype(float)
    pr['distance'] = pr.distance.fillna(0).round(1)

    # KAST
    pr['kast'] = (pr.kills > 0) | (pr.assists > 0) | pr.survived | (pr.traded_deaths > 0)
    pr['multi_kill'] = pr.kills.clip(upper=5)

    # clutches
    alive0 = {}
    for (rn, tm), g in pr.groupby(['round_num', 'team_id']):
        alive0.setdefault(int(rn), {})[int(tm)] = list(g.slot)
    cl = _clutches(rounds, k[~k.post_round][['round_num', 'tick', 'victim_slot']], alive0, team_of)
    pr = pr.merge(cl[['round_num', 'slot', 'vs', 'won']].rename(columns={'vs': 'clutch_vs', 'won': 'clutch_won'}),
                  on=key, how='left')
    pr['clutch_vs'] = pr.clutch_vs.fillna(0).astype('int64')
    pr['clutch_won'] = pr.clutch_won.fillna(False).astype(bool)
    return pr.sort_values(key).reset_index(drop=True)


def players(pr, roster):
    g = pr.groupby('slot')
    out = pd.DataFrame({
        'rounds': g.size(),
        'kills': g.kills.sum(), 'deaths': g.deaths.sum(), 'assists': g.assists.sum(),
        'flash_assists': g.flash_assists.sum(), 'hs_kills': g.hs_kills.sum(),
        'team_kills': g.team_kills.sum(), 'suicides': g.suicides.sum(), 'bomb_deaths': g.bomb_deaths.sum(),
        'damage': g.damage.sum(), 'utility_damage': g.utility_damage.sum(),
        'opening_kills': g.opening_kills.sum(), 'opening_deaths': g.opening_deaths.sum(),
        'trade_kills': g.trade_kills.sum(), 'traded_deaths': g.traded_deaths.sum(),
        'awp_kills': g.awp_kills.sum(),
        'enemies_flashed': g.enemies_flashed.sum(), 'enemy_blind_s': g.enemy_blind_s.sum().round(2),
        'teammates_flashed': g.teammates_flashed.sum(),
        'smokes_thrown': g.smokes_thrown.sum(), 'flashes_thrown': g.flashes_thrown.sum(),
        'hes_thrown': g.hes_thrown.sum(), 'molotovs_thrown': g.molotovs_thrown.sum(),
        'kast_rounds': g.kast.sum(),
        'alive_s': g.alive_s.sum().round(1), 'distance': g.distance.sum().round(0),
        'spent': g.spent.sum(), 'value_lost': g.value_lost.sum(), 'saved_value': g.saved_value.sum(),
    })
    for n in range(2, 6):
        out['k%d' % n] = g.multi_kill.apply(lambda s, n=n: int((s == n).sum()))
    cl = pr[pr.clutch_vs > 0]
    out['clutches'] = cl.groupby('slot').size().reindex(out.index, fill_value=0)
    out['clutches_won'] = cl[cl.clutch_won].groupby('slot').size().reindex(out.index, fill_value=0)
    for n in range(1, 6):
        out['clutch_1v%d_won' % n] = cl[cl.clutch_won & (cl.clutch_vs == n)].groupby('slot').size() \
            .reindex(out.index, fill_value=0)
    r = out.rounds.clip(lower=1)
    out['adr'] = (out.damage / r).round(1)
    out['kast_pct'] = (100 * out.kast_rounds / r).round(1)
    out['hs_pct'] = (100 * out.hs_kills / out.kills.clip(lower=1)).round(1)
    out['kpr'] = (out.kills / r).round(3)
    out['dpr'] = (out.deaths / r).round(3)
    out['kd_diff'] = out.kills - out.deaths
    out = out.reset_index()
    ro = roster.set_index('slot')
    out.insert(1, 'name', out.slot.map(ro.name))
    out.insert(2, 'steamid', out.slot.map(ro.steamid).astype('int64'))
    out.insert(3, 'team_id', out.slot.map(ro.team_id).astype('int64'))
    return out


def round_table(t, pr):
    rounds = t['rounds'].copy()
    pistols = pistol_rounds(rounds)
    team_buy = pr.groupby(['round_num', 'side']).buy_equip.sum().unstack().reindex(columns=[0, 1]).fillna(0)
    out = rounds[['round_num', 'start_tick', 'end_tick', 'winner_side', 'winner_team_id', 't_team_id',
                  'ct_team_id', 'reason', 'plant_site', 'plant_tick', 'explode_tick']].copy()
    out['duration_s'] = ((out.end_tick - out.start_tick) / TICK_RATE).round(1)
    out['pistol'] = out.round_num.isin(pistols)
    out['t_buy_value'] = out.round_num.map(team_buy[0]).astype(float)
    out['ct_buy_value'] = out.round_num.map(team_buy[1]).astype(float)
    out['t_buy'] = [buy_type(v, p) for v, p in zip(out.t_buy_value, out.pistol)]
    out['ct_buy'] = [buy_type(v, p) for v, p in zip(out.ct_buy_value, out.pistol)]
    out['planted'] = out.plant_tick.notna()
    out['plant_time_s'] = ((out.plant_tick.astype(float) - out.start_tick) / TICK_RATE).round(1)
    out['defused'] = out.reason.str.contains('defus', case=False)
    k = _kills(t)
    first = k[k.enemy & ~k.post_round].groupby('round_num').head(1).set_index('round_num')
    out['opening_kill_slot'] = out.round_num.map(first.attacker_slot).astype('Int64')
    out['opening_death_slot'] = out.round_num.map(first.victim_slot).astype('Int64')
    out['opening_team_id'] = out.round_num.map(first.att_team).astype('Int64')
    out['kills'] = out.round_num.map(k[k.enemy].groupby('round_num').size()).fillna(0).astype('int64')
    cl = pr[pr.clutch_vs > 0]
    for side, name in ((0, 't'), (1, 'ct')):
        c = cl[cl.side == side].set_index('round_num')
        out['%s_clutch_slot' % name] = out.round_num.map(c.slot).astype('Int64')
        out['%s_clutch_vs' % name] = out.round_num.map(c.clutch_vs).astype('Int64')
    survivors = pr[pr.survived].groupby(['round_num', 'side']).size().unstack().reindex(columns=[0, 1]).fillna(0)
    out['t_alive_end'] = out.round_num.map(survivors[0]).fillna(0).astype('int64')
    out['ct_alive_end'] = out.round_num.map(survivors[1]).fillna(0).astype('int64')
    return out


def team_table(rt, meta):
    rows = []
    for tm in (0, 1):
        as_t = rt[rt.t_team_id == tm]
        as_ct = rt[rt.ct_team_id == tm]
        won = rt.winner_team_id == tm
        own_buy = np.where(rt.t_team_id == tm, rt.t_buy, rt.ct_buy)
        opp_buy = np.where(rt.t_team_id == tm, rt.ct_buy, rt.t_buy)
        pist = rt[rt.pistol]
        conv_n = conv_w = 0
        for rn in pist[pist.winner_team_id == tm].round_num:
            nxt = rt[rt.round_num == rn + 1]
            if len(nxt):
                conv_n += 1
                conv_w += int(nxt.winner_team_id.iloc[0] == tm)
        planted_t = as_t[as_t.planted]
        planted_ct = as_ct[as_ct.planted]
        opening = rt[rt.opening_team_id.notna()]
        row = {
            'team_id': tm, 'team_name': meta.get('teams', {}).get(str(tm), ''),
            'rounds': len(rt), 'rounds_won': int(won.sum()),
            't_rounds': len(as_t), 't_won': int((as_t.winner_team_id == tm).sum()),
            'ct_rounds': len(as_ct), 'ct_won': int((as_ct.winner_team_id == tm).sum()),
            'pistols': len(pist), 'pistols_won': int((pist.winner_team_id == tm).sum()),
            'pistol_conversions': conv_n, 'pistol_conversions_won': conv_w,
            'plants': len(planted_t), 'plants_a': int((planted_t.plant_site == 'A').sum()),
            'plants_b': int((planted_t.plant_site == 'B').sum()),
            'post_plant_won': int((planted_t.winner_team_id == tm).sum()),
            'retakes': len(planted_ct), 'retakes_won': int((planted_ct.winner_team_id == tm).sum()),
            'opening_kills': int((opening.opening_team_id == tm).sum()),
            'won_after_opening_kill': int(((opening.opening_team_id == tm) & (opening.winner_team_id == tm)).sum()),
            'won_after_opening_death': int(((opening.opening_team_id != tm) & (opening.winner_team_id == tm)).sum()),
        }
        for b in ('eco', 'semi-eco', 'semi-buy', 'full'):
            m = (own_buy == b) & ~rt.pistol.to_numpy()
            row['%s_rounds' % b] = int(m.sum())
            row['%s_won' % b] = int((m & won.to_numpy()).sum())
        anti = (own_buy == 'full') & np.isin(opp_buy, ['eco', 'semi-eco'])
        row['anti_eco_rounds'] = int(anti.sum())
        row['anti_eco_won'] = int((anti & won.to_numpy()).sum())
        rows.append(row)
    return pd.DataFrame(rows)


def analyze(t):
    """All analytics tables for one match from its loaded store tables."""
    pr = player_rounds(t)
    rt = round_table(t, pr)
    pl = players(pr, t['roster'])
    sb = t.get('scoreboard')
    for col in GAME_COLUMNS.values():
        pl[col] = np.nan
    if sb is not None and len(sb):
        from tracecore.analytics.reference import match_totals
        tot = match_totals(sb)
        for src, col in GAME_COLUMNS.items():
            if src in tot:
                pl[col] = pl.slot.map(tot[src]).astype(float)
    return {'player_rounds': pr, 'players': pl, 'rounds': rt, 'teams': team_table(rt, t.get('meta', {}))}
