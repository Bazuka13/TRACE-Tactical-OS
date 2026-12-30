# tracecore/insights/findings.py
"""Rules that turn a match's analytics into structured findings.

A finding states only numbers it carries in `facts`, names the rounds behind it and, where there is one,
the moment to open in the replay. Its `text` is a plain sentence built from those facts; the optional LLM
step (tracecore.insights.llm) may rephrase findings but never add to them.
"""
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from tracecore.models.threat import SURPRISE, SURPRISE_TYPICAL_PCT  # deaths not seen coming

FAVOURED = 0.80   # win probability: a side this likely to win that still lost the round "threw" it


@dataclass
class Finding:
    id: str
    kind: str                 # match | team | player | moment
    title: str
    text: str
    importance: float         # 0..1, used to order and pick findings for the summary
    team_id: int | None = None
    slot: int | None = None
    facts: dict = field(default_factory=dict)
    rounds: list = field(default_factory=list)
    moment: dict | None = None  # {'round': n, 't': seconds since freeze end} to open in the replay

    def to_dict(self):
        d = asdict(self)
        d['importance'] = round(float(self.importance), 3)
        return d


def map_label(name):
    return (name or '').replace('de_', '').replace('_', ' ').title()


def _pct(a, b):
    return int(round(100 * a / b)) if b else 0


class _Ctx:
    def __init__(self, data):
        self.map = data.get('map_name')
        self.players = data['players']
        self.rounds = data['rounds'].sort_values('round_num').reset_index(drop=True)
        self.teams = data['teams'].set_index('team_id')
        self.player_rounds = data.get('player_rounds')
        self.swings = data.get('swings')
        self.series = data.get('series')
        self.deaths = data.get('deaths')
        self.impact = data.get('impact')            # tracecore.models.wpa: per player wpa and impact
        self.mistakes = data.get('mistakes')        # tracecore.insights.moments
        self.highlights = data.get('highlights')
        names = list(data.get('team_names') or [])
        self.team_name = {int(t): (str(r.team_name) if pd.notna(r.team_name) and str(r.team_name) else
                                   (names[int(t)] if int(t) < len(names) and names[int(t)] else 'Team %s' % 'AB'[int(t)]))
                          for t, r in self.teams.iterrows()}
        self.pname = {int(r.slot): str(r['name']) for _, r in self.players.iterrows()}
        self.pteam = {int(r.slot): int(r.team_id) for _, r in self.players.iterrows()}

    def tn(self, t):
        return self.team_name.get(int(t), 'Team %s' % t)

    def other(self, t):
        return 1 - int(t)

    def side_of(self, team, round_num):
        r = self.rounds[self.rounds.round_num == round_num]
        if r.empty:
            return None
        return 0 if int(r.t_team_id.iloc[0]) == team else 1


# ---- rules ---------------------------------------------------------------------------------------
def result(c):
    t = c.teams
    s0, s1 = int(t.loc[0, 'rounds_won']), int(t.loc[1, 'rounds_won'])
    w, l = (0, 1) if s0 >= s1 else (1, 0)
    sw, sl = max(s0, s1), min(s0, s1)
    verb = 'drew with' if s0 == s1 else 'beat'
    text = '%s %s %s %d-%d on %s.' % (c.tn(w), verb, c.tn(l), sw, sl, map_label(c.map))
    return [Finding('result', 'match', 'Result', text, 1.0, team_id=w,
                    facts={'winner': c.tn(w), 'loser': c.tn(l), 'score_winner': sw, 'score_loser': sl,
                           'map': map_label(c.map), 'rounds': int(len(c.rounds))})]


def side_split(c):
    out = []
    for team, r in c.teams.iterrows():
        tr, tw, cr, cw = int(r.t_rounds), int(r.t_won), int(r.ct_rounds), int(r.ct_won)
        if tr < 3 or cr < 3:
            continue
        gap = abs(tw / tr - cw / cr)
        if gap < 0.35:
            continue
        strong, weak = ('CT', 'T') if cw / cr > tw / tr else ('T', 'CT')
        sw, sr = (cw, cr) if strong == 'CT' else (tw, tr)
        ww, wr = (tw, tr) if strong == 'CT' else (cw, cr)
        text = '%s won %d of %d rounds on %s but %d of %d on %s.' % (c.tn(team), sw, sr, strong, ww, wr, weak)
        # the rounds of the side furthest from an even split (lets the summary skip a streak saying the same)
        far_t = abs(tw / tr - 0.5) >= abs(cw / cr - 0.5)
        col = c.rounds.t_team_id if far_t else c.rounds.ct_team_id
        rounds = c.rounds[col.astype(int) == int(team)].round_num.astype(int).tolist()
        out.append(Finding('side_split', 'team', '%s side carried %s' % (strong, c.tn(team)), text, 0.45 + 0.4 * gap,
                           team_id=int(team), facts={'t_won': tw, 't_rounds': tr, 'ct_won': cw, 'ct_rounds': cr}, rounds=rounds))
    return sorted(out, key=lambda f: -f.importance)[:1]  # the more lopsided team only


def openings(c):
    t = c.teams
    ok = {i: int(t.loc[i, 'opening_kills']) for i in (0, 1)}
    n = ok[0] + ok[1]
    if n < 5:
        return []
    lead = 0 if ok[0] >= ok[1] else 1
    won = int(t.loc[lead, 'won_after_opening_kill'])
    share = ok[lead] / n
    rounds = c.rounds[c.rounds.opening_team_id == lead].round_num.astype(int).tolist()
    text = '%s won %d of %d opening duels and turned %d of them into rounds (%d%%).' % (
        c.tn(lead), ok[lead], n, won, _pct(won, ok[lead]))
    out = [Finding('openings', 'team', 'Opening duels', text, 0.3 + 0.9 * abs(share - 0.5), team_id=lead,
                   facts={'opening_kills': ok[lead], 'opening_duels': n, 'won_after': won,
                          'conversion_pct': _pct(won, ok[lead])}, rounds=rounds)]
    other = c.other(lead)
    comeback = int(t.loc[other, 'won_after_opening_death'])
    if comeback >= 3:
        out.append(Finding('comebacks', 'team', 'Won from behind', '%s still won %d rounds after losing the opening duel.' % (
            c.tn(other), comeback), 0.35 + 0.03 * comeback, team_id=other, facts={'rounds_won_after_opening_death': comeback}))
    return out


def pistols(c):
    t = c.teams
    out = []
    for team in (0, 1):
        p, pw = int(t.loc[team, 'pistols']), int(t.loc[team, 'pistols_won'])
        cv, cw = int(t.loc[team, 'pistol_conversions']), int(t.loc[team, 'pistol_conversions_won'])
        if p and pw == p and p >= 2:
            text = '%s won both pistol rounds' % c.tn(team)
            text += ' and %d of %d conversion rounds after them.' % (cw, cv) if cv else '.'
            rounds = c.rounds[c.rounds.pistol.astype(bool)].round_num.astype(int).tolist()
            out.append(Finding('pistols', 'team', 'Pistol rounds', text, 0.5, team_id=team,
                               facts={'pistols_won': pw, 'pistols': p, 'conversions_won': cw, 'conversions': cv}, rounds=rounds))
    return out


def economy(c):
    t = c.teams
    out = []
    for team in (0, 1):
        upset = sum(int(t.loc[team, k + '_won']) for k in ('eco', 'semi-eco', 'semi-buy'))
        played = sum(int(t.loc[team, k + '_rounds']) for k in ('eco', 'semi-eco', 'semi-buy'))
        if upset >= 2:
            side_buy = np.where(c.rounds.t_team_id == team, c.rounds.t_buy, c.rounds.ct_buy)
            rounds = c.rounds[(c.rounds.winner_team_id == team) & pd.Series(side_buy).isin(['eco', 'semi-eco', 'semi-buy']).to_numpy()]
            out.append(Finding('buy_upsets', 'team', 'Wins without a full buy', '%s won %d of %d rounds on an eco or force buy.' % (
                c.tn(team), upset, played), 0.35 + 0.07 * upset, team_id=team, facts={'won': upset, 'rounds': played},
                rounds=rounds.round_num.astype(int).tolist()))
        ae, aw = int(t.loc[team, 'anti_eco_rounds']), int(t.loc[team, 'anti_eco_won'])
        if ae - aw >= 1:
            out.append(Finding('anti_eco_lost', 'team', 'Anti-eco rounds lost', '%s lost %d of %d rounds against an eco or force buy.' % (
                c.tn(team), ae - aw, ae), 0.35 + 0.08 * (ae - aw), team_id=team, facts={'lost': ae - aw, 'rounds': ae}))
        fr, fw = int(t.loc[team, 'full_rounds']), int(t.loc[team, 'full_won'])
        if fr >= 5 and fw / fr <= 0.4:
            out.append(Finding('full_buys', 'team', 'Full buys not converted', 'With full buys, %s won only %d of %d rounds.' % (
                c.tn(team), fw, fr), 0.4 + 0.5 * (0.4 - fw / fr), team_id=team, facts={'full_won': fw, 'full_rounds': fr}))
    return out


def bomb(c):
    t = c.teams
    out = []
    for team in (0, 1):
        pl, ppw = int(t.loc[team, 'plants']), int(t.loc[team, 'post_plant_won'])
        a, b = int(t.loc[team, 'plants_a']), int(t.loc[team, 'plants_b'])
        if pl >= 3:
            site = 'A' if a >= b else 'B'
            n_site = max(a, b)
            won = 'won every one of those rounds' if ppw == pl else 'won %d of those rounds' % ppw
            text = '%s planted %d times (%d on %s) and %s.' % (c.tn(team), pl, n_site, site, won)
            rounds = c.rounds[(c.rounds.t_team_id == team) & c.rounds.planted.astype(bool)].round_num.astype(int).tolist()
            out.append(Finding('post_plant', 'team', 'After the plant', text, 0.3 + 0.3 * abs(ppw / pl - 0.5), team_id=team,
                               facts={'plants': pl, 'site': site, 'site_plants': n_site, 'post_plant_won': ppw}, rounds=rounds))
        rt, rw = int(t.loc[team, 'retakes']), int(t.loc[team, 'retakes_won'])
        if rw >= 2:
            out.append(Finding('retakes', 'team', 'Retakes', '%s won %d of %d retakes.' % (c.tn(team), rw, rt), 0.35 + 0.05 * rw,
                               team_id=team, facts={'retakes_won': rw, 'retakes': rt}))
    return out


def trades(c):
    p = c.players
    rate = {}
    for team in (0, 1):
        g = p[p.team_id == team]
        d, td = int(g.deaths.sum()), int(g.traded_deaths.sum())
        rate[team] = (td, d)
    if min(rate[0][1], rate[1][1]) < 10:
        return []
    r0, r1 = (rate[i][0] / rate[i][1] for i in (0, 1))
    if abs(r0 - r1) < 0.1:
        return []
    low = 0 if r0 < r1 else 1
    td, d = rate[low]
    hi_td, hi_d = rate[c.other(low)]
    text = 'Only %d%% of %s\'s deaths were traded (%d of %d), against %d%% for %s.' % (
        _pct(td, d), c.tn(low), td, d, _pct(hi_td, hi_d), c.tn(c.other(low)))
    return [Finding('trades', 'team', 'Untraded deaths', text, 0.3 + abs(r0 - r1), team_id=low,
                    facts={'traded': td, 'deaths': d, 'traded_pct': _pct(td, d), 'other_traded_pct': _pct(hi_td, hi_d)})]


def streak(c):
    w = c.rounds.winner_team_id.astype(int).tolist()
    best, start, cur, cur_start = 0, 0, 0, 0
    for i, x in enumerate(w):
        if i and x == w[i - 1]:
            cur += 1
        else:
            cur, cur_start = 1, i
        if cur > best:
            best, start = cur, cur_start
    if best < 5:
        return []
    team = w[start]
    r0, r1 = int(c.rounds.round_num.iloc[start]), int(c.rounds.round_num.iloc[start + best - 1])
    return [Finding('streak', 'team', 'Round streak', '%s won %d rounds in a row (rounds %d-%d).' % (c.tn(team), best, r0, r1),
                    0.3 + 0.03 * best, team_id=team, facts={'streak': best, 'from_round': r0, 'to_round': r1},
                    rounds=list(range(r0, r1 + 1)))]


def utility(c):
    """Utility damage and enemies flashed, each only when one team clearly did more."""
    p = c.players
    out = []
    for col, label, floor, title in (('utility_damage', '%s did %d utility damage to %s\'s %d.', 100, 'Utility damage'),
                                     ('enemies_flashed', '%s flashed %d enemies to %s\'s %d.', 10, 'Flashes')):
        v = {t: int(p[p.team_id == t][col].sum()) for t in (0, 1)}
        lead = 0 if v[0] >= v[1] else 1
        other = c.other(lead)
        ratio = (v[lead] + 1) / (v[other] + 1)
        if v[lead] < floor or ratio < 1.5:
            continue
        out.append(Finding(col, 'team', title, label % (c.tn(lead), v[lead], c.tn(other), v[other]),
                           min(0.5, 0.2 + 0.1 * ratio), team_id=lead, facts={col: v[lead], 'other_' + col: v[other]}))
    return out


def wpa(c):
    """Win probability added per player: the full WPA (every kill, death, assist, damage, plant and defuse) when the
    match has it, else the gain from each player's kills (the kill swings)."""
    if c.impact is not None and len(c.impact):
        return {int(x.slot): float(x.wpa) for x in c.impact.itertuples() if int(x.slot) in c.pteam}
    s = c.swings
    if s is None or len(s) == 0:
        return {}
    gain = {}
    for k in s.itertuples():
        if pd.isna(k.attacker_slot) or int(k.attacker_slot) not in c.pteam:
            continue
        a = int(k.attacker_slot)
        side = c.side_of(c.pteam[a], k.round_num)
        if side is None:
            continue
        g = k.swing if side == 0 else -k.swing
        gain[a] = gain.get(a, 0.0) + g
    return gain


def players(c):
    p = c.players.copy()
    out = []
    gain = wpa(c)
    p['wpa'] = p.slot.map(gain).fillna(0.0)
    p['score_'] = p.adr.rank(pct=True) + p.kast_pct.rank(pct=True) + p.kills.rank(pct=True) + (p.wpa.rank(pct=True) if gain else 0)
    star = p.sort_values('score_', ascending=False).iloc[0]
    text = '%s led the match with %d kills, %d ADR and %d%% KAST' % (star['name'], int(star.kills), int(round(star.adr)),
                                                                    int(round(star.kast_pct)))
    facts = {'kills': int(star.kills), 'deaths': int(star.deaths), 'adr': int(round(star.adr)), 'kast_pct': int(round(star.kast_pct))}
    if gain:
        pts = int(round(100 * star.wpa))
        if c.impact is not None and len(c.impact):
            imp = round(float(c.impact.set_index('slot').impact.get(int(star.slot), 0.0)), 1)
            text += '; their play added %d percentage points of round win chance over the match (impact %s per round)' % (pts, imp)
            facts['impact_per_round'] = imp
        else:
            text += '; their kills added %d percentage points of win probability' % pts
        facts['win_probability_added_pts'] = pts
    out.append(Finding('star', 'player', 'Player of the match', text + '.', 0.85, team_id=int(star.team_id), slot=int(star.slot),
                       facts=facts))
    # clutches and multi-kills from the per-round table
    pr = c.player_rounds
    if pr is not None and len(pr):
        cl = pr[pr.clutch_won.fillna(False).astype(bool) & (pr.clutch_vs.fillna(0) >= 2)].sort_values('clutch_vs', ascending=False)
        for x in cl.head(2).itertuples():
            n = int(x.clutch_vs)
            out.append(Finding('clutch', 'player', 'Clutch', '%s won a 1v%d in round %d.' % (c.pname.get(int(x.slot), '?'), n, int(x.round_num)),
                               0.4 + 0.08 * n, team_id=c.pteam.get(int(x.slot)), slot=int(x.slot),
                               facts={'vs': n, 'round': int(x.round_num)}, rounds=[int(x.round_num)], moment={'round': int(x.round_num), 't': 0}))
        mk = pr[pr.kills >= 4].sort_values('kills', ascending=False)
        for x in mk.head(2).itertuples():
            k = int(x.kills)
            what = 'an ace' if k >= 5 else '%d kills' % k
            out.append(Finding('multi_kill', 'player', 'Multi-kill', '%s got %s in round %d.' % (c.pname.get(int(x.slot), '?'), what, int(x.round_num)),
                               0.35 + 0.1 * (k - 3), team_id=c.pteam.get(int(x.slot)), slot=int(x.slot),
                               facts={'kills': k, 'round': int(x.round_num)}, rounds=[int(x.round_num)], moment={'round': int(x.round_num), 't': 0}))
    return out


def swings(c):
    s = c.swings
    if s is None or len(s) == 0:
        return []
    k = s.reindex(s.swing.abs().sort_values(ascending=False).index).iloc[0]
    if pd.isna(k.attacker_slot) or abs(k.swing) < 0.2:
        return []
    a, v, r = int(k.attacker_slot), int(k.victim_slot), int(k.round_num)
    team = c.pteam.get(a)
    side = c.side_of(team, r) if team is not None else None
    p0, p1 = (k.p_before, k.p_after) if side == 0 else (1 - k.p_before, 1 - k.p_after)
    rr = c.rounds[c.rounds.round_num == r]
    winner = rr.winner_team_id.iloc[0] if len(rr) else None
    who = c.tn(team) if team is not None else 'their team'
    # say who won the round: a big swing for a team that still lost it reads as a win otherwise
    end = '' if winner is None or pd.isna(winner) else ' They won it.' if int(winner) == team else ' %s still won it.' % c.tn(winner)
    text = "The biggest swing: %s killing %s in round %d raised %s's chance to win the round from %d%% to %d%%.%s" % (
        c.pname.get(a, '?'), c.pname.get(v, '?'), r, who, _pct(p0, 1), _pct(p1, 1), end)
    return [Finding('big_swing', 'moment', 'Biggest swing', text, 0.55, team_id=team, slot=a,
                    facts={'round': r, 'from_pct': _pct(p0, 1), 'to_pct': _pct(p1, 1)}, rounds=[r],
                    moment={'round': r, 't': round(float(k.t), 2) if 't' in s else 0})]


def thrown(c):
    """Rounds a team lost after being FAVOURED or more to win them (from the win-probability series)."""
    s = c.series
    if s is None or len(s) == 0:
        return []
    out = []
    lost = {0: [], 1: []}
    for r, g in s.groupby('round_num'):
        row = c.rounds[c.rounds.round_num == r]
        if row.empty:
            continue
        t_team, winner = int(row.t_team_id.iloc[0]), int(row.winner_team_id.iloc[0])
        loser = 1 - winner
        p = g.p_t.to_numpy() if loser == t_team else 1 - g.p_t.to_numpy()
        i = int(np.argmax(p))
        # the team must have played itself into the winning position: a round it was favoured in from the
        # start on equipment alone and lost is an upset (economy rule), not a round that got away
        if p[i] >= FAVOURED and p[i] >= p[0] + 0.15:
            lost[loser].append((int(r), int(round(100 * p[i])), float(g.t.iloc[i])))
    for team, items in lost.items():
        if not items:
            continue
        items.sort(key=lambda x: -x[1])
        r, peak, t = items[0]
        if len(items) == 1:
            text = '%s lost round %d after being %d%% to win it.' % (c.tn(team), r, peak)
        else:
            text = '%s lost %d rounds they were at least %d%% to win (rounds %s); the worst was round %d from %d%%.' % (
                c.tn(team), len(items), int(FAVOURED * 100), ', '.join(str(x[0]) for x in sorted(items)), r, peak)
        out.append(Finding('thrown_rounds', 'team', 'Rounds that got away', text, 0.4 + 0.08 * len(items), team_id=team,
                           facts={'rounds_lost_when_favoured': len(items), 'worst_round': r, 'peak_pct': peak},
                           rounds=sorted(x[0] for x in items), moment={'round': r, 't': round(max(0.0, t - 3), 2)}))
    return out


def off_guard(c):
    d = c.deaths
    if d is None or len(d) == 0:
        return []
    out = []
    d = d.copy()
    d['team'] = d.victim_slot.map(c.pteam)
    for team in (0, 1):
        g = d[d.team == team]
        if len(g) < 10:
            continue
        sur = g[g.risk_before < SURPRISE]
        share = len(sur) / len(g)
        if share < 1.3 * SURPRISE_TYPICAL_PCT / 100 or len(sur) < 3:
            continue
        top = sur.victim_slot.value_counts()
        who = int(top.index[0]) if len(top) else None
        worst = sur.sort_values('risk_before').iloc[0]
        text = '%d of %s\'s %d deaths (%d%%) came with under %d%% risk one second before, against %d%% in a typical pro match' % (
            len(sur), c.tn(team), len(g), _pct(len(sur), len(g)), int(SURPRISE * 100), SURPRISE_TYPICAL_PCT)
        if who is not None and top.iloc[0] >= 2:
            text += '; %s was caught %d times' % (c.pname.get(who, '?'), int(top.iloc[0]))
        out.append(Finding('off_guard', 'team', 'Caught off guard', text + '.', min(0.6, 0.3 + 2 * (share - 0.11)), team_id=team, slot=who,
                           facts={'surprise_deaths': int(len(sur)), 'deaths': int(len(g)), 'share_pct': _pct(len(sur), len(g)),
                                  'risk_below_pct': int(SURPRISE * 100), 'typical_pct': SURPRISE_TYPICAL_PCT},
                           rounds=sorted(set(sur.round_num.astype(int))),
                           moment={'round': int(worst.round_num), 't': round(max(0.0, float(worst.t) - 4), 2)}))
    return out


MISTAKE_PATTERN = {  # (how many times a player must do it, the sentence)
    'isolated_death': (3, '%s died alone, far from every teammate and not traded, %d times'),
    'trade_missed': (3, '%s had a clear line to a teammate\'s killer within 3 s and did not trade %d times'),
    'died_with_utility': (3, '%s died in lost rounds with 2 or more grenades unused %d times'),
}
COSTLY = 0.15   # a single mistake that took this much round win chance is worth a look on its own


def mistakes(c):
    """Mistakes a coach should review (tracecore.insights.moments): the costliest single ones per team, and a
    player making the same one again and again. Rounds lost from a lead are the thrown_rounds rule."""
    m = c.mistakes
    if m is None or not len(m):
        return []
    m = m[m.kind != 'lost_from_lead'].dropna(subset=['slot']).copy()
    m['team'] = m.slot.astype(int).map(c.pteam)
    out = []
    for team, g in m.groupby('team'):
        top = g[g.cost >= COSTLY].sort_values('cost', ascending=False).head(3)
        if not len(top):
            continue
        items = ['%s in round %d (%d points)' % (x.text, int(x.round_num), _pct(x.cost, 1)) for x in top.itertuples()]
        worst = top.iloc[0]
        out.append(Finding('costly_mistakes', 'team', 'Costliest mistakes', 'Mistakes that cost %s the most round win chance: %s.' % (
            c.tn(team), '; '.join(items)), min(0.55, 0.3 + float(top.cost.sum()) / 2), team_id=int(team), slot=int(worst.slot),
            facts={'mistakes': int(len(top)), 'worst_cost_pts': _pct(worst.cost, 1), 'worst_round': int(worst.round_num)},
            rounds=sorted(set(top.round_num.astype(int))), moment={'round': int(worst.round_num), 't': round(max(0.0, float(worst.t) - 4), 2)}))
    patterns = []
    for (slot, kind), g in m.groupby(['slot', 'kind']):
        need, sentence = MISTAKE_PATTERN.get(kind, (None, None))
        if need is None or len(g) < need:
            continue
        s = int(slot)
        rounds = sorted(set(g.round_num.astype(int)))
        patterns.append(Finding('mistake_pattern', 'player', 'Repeated mistake', (sentence % (c.pname.get(s, '?'), len(g))) +
                                ' (rounds %s).' % ', '.join(map(str, rounds)), min(0.5, 0.25 + 0.05 * len(g)), team_id=c.pteam.get(s), slot=s,
                                facts={'kind': kind, 'times': int(len(g)), 'cost_pts': _pct(g.cost.sum(), 1)}, rounds=rounds,
                                moment={'round': rounds[0], 't': round(max(0.0, float(g.sort_values('round_num').t.iloc[0]) - 4), 2)}))
    return out + sorted(patterns, key=lambda f: -f.importance)[:2]


RULES = (result, side_split, openings, pistols, economy, bomb, trades, streak, utility, players, swings, thrown, off_guard, mistakes)


def match_findings(data):
    """All findings for one match, most important first.

    data: map_name, team_names, players, rounds, teams (analytics tables), and optionally player_rounds,
    swings (wpa.swings), series (winprob.match_series), impact (wpa players), highlights and mistakes
    (insights.moments, with their text) and deaths (threat.death_report)."""
    c = _Ctx(data)
    out = []
    for rule in RULES:
        try:
            out.extend(rule(c))
        except (KeyError, ValueError, IndexError):  # a table without a column: skip that rule
            continue
    return sorted(out, key=lambda f: -f.importance)
