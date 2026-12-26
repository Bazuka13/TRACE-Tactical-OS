# tracecore/analytics/scouting.py
"""Scouting across matches: how a team plays, from every stored match it appears in.

Per map: record, T-side site choice (overall, on pistols and by buy type) and plant timing,
CT setups (where the five players stand SETUP_AT_S seconds in), AWP spots, the team's common
utility on T side, and per-player numbers with a heuristic role. Roles here are simple rules;
the learned role model is M7 (P4).
"""
import re
from collections import Counter

import numpy as np
import pandas as pd

from tracecore import analytics
from tracecore.analytics import spatial
from tracecore.parse import store

SETUP_AT_S = 15.0          # CT setup: positions this many seconds after freeze end
AWP_WINDOW_S = (5.0, 35.0)  # CT AWP spots: frames in this part of the round
T_UTILITY_S = 45.0         # T-side utility thrown before this time (defaults and executes)
LURK_WINDOW_S = (20.0, 50.0)


def _usable_matches():
    """Stored match ids, without known duplicates (corpus manifest), newest parser first."""
    ids = store.list_matches()
    try:
        from tracecore.corpus import manifest as M
        df = M.load(M.MANIFEST)
        dup = set(df[df.duplicate_of != ''].match_id)
        ids = [m for m in ids if m not in dup]
    except Exception:
        pass
    return ids


# Spellings of one team across tournaments ("Team Vitality" / "Vitality", "Virtus.pro" / "VirtusPro",
# "NAVI" / "Natus Vincere") share one key. Academy teams ("G2 Ares") keep their own.
_PREFIXES = ('team', 'the')
_SUFFIXES = ('esports', 'esport', 'gaming', 'clan', 'team')
TEAM_ALIASES = {
    'navi': 'natusvincere',
    'themongolz': 'mongolz',
    'bb': 'betboom',
    'nip': 'ninjasinpyjamas',
    'mnglz': 'mongolz',
    'pvision': 'parivision',
    '100thievesroobet': '100thieves',
    'imperialsportsbet': 'imperial',
}


def team_key(name):
    """Normalised team name: case, punctuation, 'Team'/'The' prefixes, 'Esports'/'Gaming'/'Clan'/'Team' suffixes
    and known short names do not matter."""
    words = [w for w in re.split(r'[^a-z0-9]+', str(name).lower()) if w]
    if len(words) > 1 and words[0] in _PREFIXES:
        words = words[1:]
    if len(words) > 1 and words[-1] in _SUFFIXES:
        words = words[:-1]
    key = ''.join(words)
    return TEAM_ALIASES.get(key, key)


def find_team(name, map_name=None, match_ids=None):
    """[(match_id, team_id, meta)] for matches of the team called `name` (any spelling with the same
    team_key). Only when no team has that key does a part of the name match ("vita" -> Vitality).
    `match_ids` limits the search (e.g. to one organisation's matches); default: every stored match."""
    q = team_key(name)
    exact, part = [], []
    for m in (_usable_matches() if match_ids is None else match_ids):
        if not (store.match_dir(m) / 'meta.json').exists():
            continue
        meta = store.load_meta(m)
        if map_name and meta.get('map_name') != map_name:
            continue
        keys = {int(k): team_key(v) for k, v in meta.get('teams', {}).items()}
        e = [t for t, k in keys.items() if k == q]
        p = [t for t, k in keys.items() if q and q in k]
        if len(e) == 1:
            exact.append((m, e[0], meta))
        elif len(p) == 1:
            part.append((m, p[0], meta))
    return exact or part


def _setup_label(places):
    c = Counter(p if isinstance(p, str) and p else '?' for p in places)
    return ' + '.join('%d %s' % (n, p) if n > 1 else p for p, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))


def _map_report(map_name, games):
    """games: list of (match_id, team_id, meta)."""
    t_rounds, ct_setups, awp, util, prows = [], Counter(), Counter(), [], []
    record = {'maps': len(games), 'won': 0, 'rounds': 0, 'rounds_won': 0}
    lurk, ct_pos = {}, {}
    for mid, tm, meta in games:
        rt = analytics.load(mid, 'rounds')
        pr = analytics.load(mid, 'player_rounds')
        pl = analytics.load(mid, 'players')
        score = meta.get('final_score', {})
        record['won'] += int(score.get(str(tm), 0) > score.get(str(1 - tm), 0))
        record['rounds'] += len(rt)
        record['rounds_won'] += int((rt.winner_team_id == tm).sum())
        as_t = rt[rt.t_team_id == tm].assign(match_id=mid)
        t_rounds.append(as_t[['match_id', 'round_num', 'pistol', 't_buy', 'planted', 'plant_site', 'plant_time_s',
                              'winner_team_id']].assign(won=as_t.winner_team_id == tm))

        fr = store.load_table(mid, 'frames', columns=['round_num', 'slot', 'side', 'team_id', 'round_clock_s',
                                                      'is_alive', 'place', 'weapon', 'x', 'y'])
        mine = fr[(fr.team_id == tm) & fr.is_alive]
        # CT setups at SETUP_AT_S
        ct = mine[mine.side == 1]
        at = ct.iloc[(ct.round_clock_s - SETUP_AT_S).abs().argsort()] if len(ct) else ct
        at = at.drop_duplicates(['round_num', 'slot'])
        for rn, g in at.groupby('round_num'):
            if len(g) == 5:
                ct_setups[_setup_label(g.place.tolist())] += 1
        sid_of = dict(zip(pl.slot, pl.steamid.astype('int64')))
        for slot, place in zip(at.slot, at.place.astype('string').fillna('?')):
            ct_pos.setdefault(sid_of[int(slot)], Counter())[place] += 1
        w = ct[(ct.round_clock_s >= AWP_WINDOW_S[0]) & (ct.round_clock_s <= AWP_WINDOW_S[1])
               & (ct.weapon.astype('string').str.lower() == 'awp')]
        awp.update(p for p in w.place.astype('string').fillna('?'))
        # lurk: mean distance to the nearest teammate on T side
        tt = mine[(mine.side == 0) & (mine.round_clock_s >= LURK_WINDOW_S[0]) & (mine.round_clock_s <= LURK_WINDOW_S[1])]
        for _, g in tt.groupby(['round_num', (tt.round_clock_s // 2)]):
            g = g.drop_duplicates('slot')  # one position per player in each 2 s bucket
            if len(g) < 3:
                continue
            xy = g[['x', 'y']].to_numpy(float)
            dm = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
            np.fill_diagonal(dm, np.inf)
            for slot, dist in zip(g.slot, dm.min(1)):
                lurk.setdefault(sid_of[int(slot)], []).append(float(dist))
        # T-side utility
        gr = store.load_table(mid, 'grenades')
        if len(gr):
            slots = set(pl[pl.team_id == tm].slot)
            g = gr[(gr.round_num.isin(as_t.round_num)) & gr.thrower_slot.isin(slots)].copy()
            start = rt.set_index('round_num').start_tick
            g = g[(g.tick - g.round_num.map(start)) / 64.0 <= T_UTILITY_S]
            util.append(g.assign(match_id=mid))
        # players
        p = pl[pl.team_id == tm].copy()
        t_pr = pr[(pr.team_id == tm) & (pr.side == 0)]
        opening_t = (t_pr.opening_kills + t_pr.opening_deaths).groupby(t_pr.slot).sum()
        p['t_rounds'] = p.slot.map(t_pr.groupby('slot').size()).fillna(0)
        p['t_opening_attempts'] = p.slot.map(opening_t).fillna(0)
        p['ct_rounds'] = p.slot.map(pr[(pr.team_id == tm) & (pr.side == 1)].groupby('slot').size()).fillna(0)
        prows.append(p.assign(match_id=mid))

    t = pd.concat(t_rounds, ignore_index=True) if t_rounds else pd.DataFrame()
    rep = {'map': map_name, 'record': record}
    if len(t):
        planted = t[t.planted]
        rep['t_side'] = {
            'rounds': len(t), 'won': int(t.won.sum()),
            'plant_rate': round(len(planted) / len(t), 3),
            'site_share': {s: round(float((planted.plant_site == s).mean()), 3) for s in ('A', 'B')} if len(planted) else {},
            'median_plant_time_s': float(planted.plant_time_s.median()) if len(planted) else None,
            'pistol_sites': planted[planted.pistol].plant_site.value_counts().to_dict(),
            'by_buy': {b: {'rounds': int((t.t_buy == b).sum()),
                           'won': int(t[t.t_buy == b].won.sum()),
                           'sites': planted[planted.t_buy == b].plant_site.value_counts().to_dict()}
                       for b in ('pistol', 'eco', 'semi-eco', 'semi-buy', 'full') if (t.t_buy == b).any()},
        }
    n_setups = sum(ct_setups.values())
    rep['ct_setups'] = [{'setup': s, 'rounds': n, 'share': round(n / n_setups, 3)} for s, n in ct_setups.most_common(5)]
    n_awp = sum(awp.values())
    rep['awp_spots'] = [{'place': p, 'share': round(n / n_awp, 3)} for p, n in awp.most_common(5)]
    if util:
        cl = spatial.utility_clusters(pd.concat(util, ignore_index=True), map_name, min_count=3)
        cl = cl[cl.type.isin(['smoke', 'molotov', 'flash', 'he'])]
        rep['t_utility'] = cl.groupby('type').head(5)[['type', 'place', 'count', 'matches', 'share']].to_dict('records')
    else:
        rep['t_utility'] = []
    rep['players'] = _players(pd.concat(prows, ignore_index=True), lurk, ct_pos) if prows else []
    return rep


def _players(p, lurk, ct_pos):
    g = p.groupby('steamid')
    out = pd.DataFrame({
        'name': g.name.agg(lambda s: s.mode().iat[0]), 'maps': g.size(), 'rounds': g.rounds.sum(),
        'kills': g.kills.sum(), 'deaths': g.deaths.sum(), 'damage': g.damage.sum(), 'kast_rounds': g.kast_rounds.sum(),
        'awp_kills': g.awp_kills.sum(), 'opening_kills': g.opening_kills.sum(), 'opening_deaths': g.opening_deaths.sum(),
        't_rounds': g.t_rounds.sum(), 't_opening_attempts': g.t_opening_attempts.sum(),
    })
    r = out.rounds.clip(lower=1)
    out['adr'] = (out.damage / r).round(1)
    out['kast_pct'] = (100 * out.kast_rounds / r).round(1)
    out['awp_kill_share'] = (out.awp_kills / out.kills.clip(lower=1)).round(3)
    out['t_entry_rate'] = (out.t_opening_attempts / out.t_rounds.clip(lower=1)).round(3)
    out['t_spacing'] = [round(float(np.median(lurk.get(s, [np.nan]))), 0) for s in out.index]

    def spots(sid):
        c = ct_pos.get(sid, Counter())
        n = sum(c.values())
        return [{'place': p, 'share': round(k / n, 3)} for p, k in c.most_common(2)] if n else []
    out['ct_spots'] = [spots(s) for s in out.index]
    out['role'] = 'rifler'
    left = set(out.index)
    if len(out) and out.awp_kill_share.max() >= 0.3:
        s = out.awp_kill_share.idxmax()
        out.loc[s, 'role'] = 'AWPer'
        left.discard(s)
    for col, role in (('t_entry_rate', 'entry'), ('t_spacing', 'lurker')):
        cand = out.loc[sorted(left)][col].dropna()
        if len(cand):
            s = cand.idxmax()
            out.loc[s, 'role'] = role
            left.discard(s)
    out = out.reset_index().sort_values('rounds', ascending=False)
    return out[['name', 'steamid', 'maps', 'rounds', 'kills', 'deaths', 'adr', 'kast_pct', 'awp_kill_share',
                't_entry_rate', 't_spacing', 'ct_spots', 'role']].to_dict('records')


def corpus_matches():
    """Match ids of the pro corpus (imported bundles and local demos in the corpus manifest), duplicates left out."""
    from tracecore.corpus import manifest as M
    df = M.load(M.MANIFEST)
    ok = df[(df.valid == 'True') & (df.duplicate_of == '') & (df.match_id != '')]
    return [m for m in ok.match_id if (store.match_dir(m) / 'meta.json').exists()]


def team_names(match_ids):
    """[{'team', 'matches', 'maps': {map: n}}] of every team in these matches (spellings merged by
    team_key, shown with the most used one), most matches first."""
    count, maps, spell = Counter(), {}, {}
    for m in match_ids:
        if not (store.match_dir(m) / 'meta.json').exists():
            continue
        meta = store.load_meta(m)
        names = {team_key(v): str(v) for v in meta.get('teams', {}).values() if v}
        for k, n in names.items():
            count[k] += 1
            maps.setdefault(k, Counter())[meta.get('map_name')] += 1
            spell.setdefault(k, Counter())[n] += 1
    return [{'team': spell[k].most_common(1)[0][0], 'matches': c, 'maps': dict(maps[k].most_common())}
            for k, c in count.most_common()]


def report(team, map_name=None, match_ids=None):
    games = find_team(team, map_name, match_ids)
    names = Counter(meta['teams'][str(tm)] for _, tm, meta in games)
    rep = {'query': team, 'team': names.most_common(1)[0][0] if names else None, 'matches': len(games), 'maps': []}
    by_map = {}
    for g in games:
        by_map.setdefault(g[2].get('map_name'), []).append(g)
    for mp in sorted(by_map, key=lambda m: -len(by_map[m])):
        rep['maps'].append(_map_report(mp, by_map[mp]))
    return _plain(rep)


def _plain(o):
    """Plain Python types (numpy scalars and NaN become int/float/None) so the report is JSON-safe."""
    if isinstance(o, dict):
        return {str(k): _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and np.isnan(o):
        return None
    return o


def format_report(rep):
    if not rep['matches']:
        return 'no stored matches for "%s"' % rep['query']
    lines = ['%s: %d stored maps' % (rep['team'], rep['matches'])]
    for m in rep['maps']:
        rc = m['record']
        lines.append('\n== %s: %d-%d in maps, rounds %d/%d' % (m['map'], rc['won'], rc['maps'] - rc['won'],
                                                             rc['rounds_won'], rc['rounds']))
        ts = m.get('t_side')
        if ts:
            lines.append('  T side: %d/%d won, plants in %.0f%% of rounds, sites %s, median plant at %ss' % (
                ts['won'], ts['rounds'], 100 * ts['plant_rate'], ts['site_share'], ts['median_plant_time_s']))
            for b, v in ts['by_buy'].items():
                lines.append('    %-9s %2d rounds, %2d won, plants %s' % (b, v['rounds'], v['won'], v['sites']))
        if m['ct_setups']:
            lines.append('  CT setups at %.0fs:' % SETUP_AT_S)
            for s in m['ct_setups']:
                lines.append('    %4.0f%%  %s' % (100 * s['share'], s['setup']))
        if m['awp_spots']:
            lines.append('  CT AWP spots: ' + ', '.join('%s %.0f%%' % (s['place'], 100 * s['share']) for s in m['awp_spots']))
        if m['t_utility']:
            lines.append('  T-side utility spots:')
            for u in m['t_utility']:
                lines.append('    %-7s %-18s x%-3d in %d maps' % (u['type'], u['place'], u['count'], u['matches']))
        lines.append('  players:')
        for p in m['players']:
            lines.append('    %-14s %-7s %3d rds  K-D %3d-%-3d ADR %5.1f  KAST %4.1f%%  AWP %3.0f%%  entry %.2f  CT %s' % (
                p['name'], p['role'], p['rounds'], p['kills'], p['deaths'], p['adr'], p['kast_pct'],
                100 * p['awp_kill_share'], p['t_entry_rate'],
                ', '.join('%s %.0f%%' % (s['place'], 100 * s['share']) for s in p['ct_spots'])))
    return '\n'.join(lines)
