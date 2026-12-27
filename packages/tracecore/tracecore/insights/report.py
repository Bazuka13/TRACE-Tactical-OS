# tracecore/insights/report.py
"""AI match report: an LLM agent reads this match through read-only tools and writes a coach's report.

The findings engine and the exact analytics stay the source of truth. The model gets the result and every finding,
can call tools for more (team and player stats, any round in detail, the biggest win-probability swings, the threat
report, and the teams' past matches when the caller provides them), and writes the report. Then:

- every number in it must appear in the data it was given or in a tool result of this run;
- every round it cites as [R5] must exist, and it must cite at least one;
- a report that fails is sent back once with the problems; if it fails again the template summary is used.

The agent is built for free tiers (about 100 requests a day): the findings come in the first message, tools are
called only for details, and a report takes 2-5 requests.
"""
import json
import logging
import re
import time
from datetime import datetime, timezone

import pandas as pd

from tracecore.insights import findings as F
from tracecore.insights.summary import numbers_in, template_summary
from tracecore.models.threat import SURPRISE, SURPRISE_TYPICAL_PCT

log = logging.getLogger('trace.insights')

MAX_STEPS = 4         # requests that may call tools; the last of them must answer
MAX_TOOL_CALLS = 6
MIN_WORDS = 80
MAX_TOKENS = 8192   # per request; thinking models count their reasoning in it, so a tight cap cuts reports off
CITE = re.compile(r'\[R(\d{1,2})\]')

SYSTEM = """You are TRACE's match analyst. You write the post-match report for a Counter-Strike 2 coach.

You get the match result and the findings TRACE computed from the demo. Tools read more of this match: team and \
player stats, any round in detail, the biggest win-probability swings, the threat model's report on deaths, and \
(when available) the teams' past matches. Call a tool only when it adds something the findings do not have.

Rules:
- Every number you write must appear in the data you were given or in a tool result. Never calculate, estimate or \
round a number yourself. If you do not have a number, write the point without it.
- Cite the rounds behind each claim as [R<round>], one tag per round, for example [R4] [R5].
- Name only players, teams, places and rounds that appear in the data.
- Plain, direct English for a coach. No hype, no emojis, no tables.

Structure, in Markdown, roughly 200 to 300 words:
## What decided the match
## Key players
## What to work on
(the last section gives concrete points for each team, the losing team first)"""


def _pct(x):
    return None if x is None or pd.isna(x) else int(round(float(x) * 100))


def _int(x):
    return None if x is None or pd.isna(x) else int(x)


def map_label(map_name):
    return (map_name or '').replace('de_', '').replace('_', ' ').title()


class MatchTools:
    """Read-only tools over one match. `history(team, map_name, source)` returns a scouting report (or None)."""

    def __init__(self, data, findings, history=None):
        self.c = F._Ctx(data)
        self.findings = findings
        self.history = history
        self.gain = F.wpa(self.c)
        self.n_rounds = int(self.c.rounds.round_num.max()) if len(self.c.rounds) else 0

    # ---- lookups -----------------------------------------------------------------------------------
    def _team(self, name):
        q = str(name or '').strip().lower()
        for t, n in self.c.team_name.items():
            if q and (q == n.lower() or q in n.lower() or n.lower() in q):
                return t
        raise KeyError('no team %r; the teams are %s' % (name, ' and '.join(self.c.team_name.values())))

    def _player(self, name):
        q = str(name or '').strip().lower()
        exact = [s for s, n in self.c.pname.items() if n.lower() == q]
        part = [s for s, n in self.c.pname.items() if q and q in n.lower()]
        if exact or len(part) == 1:
            return (exact or part)[0]
        raise KeyError('no single player %r; the players are %s' % (name, ', '.join(self.c.pname.values())))

    def _name(self, slot):
        return None if slot is None or pd.isna(slot) else self.c.pname.get(int(slot), '?')

    # ---- the first message -------------------------------------------------------------------------
    def context(self):
        c = self.c
        won = {t: _int(r.rounds_won) for t, r in c.teams.iterrows()}
        win = max(won, key=won.get)
        r1 = c.rounds.iloc[0] if len(c.rounds) else None
        lines = ['Match: %s vs %s on %s. Final score %s %d, %s %d (%s won). %d rounds.' % (
            c.tn(0), c.tn(1), map_label(c.map), c.tn(0), won.get(0, 0), c.tn(1), won.get(1, 0), c.tn(win), self.n_rounds)]
        if r1 is not None:
            lines.append('First half: %s on T, %s on CT.' % (c.tn(r1.t_team_id), c.tn(r1.ct_team_id)))
        for t in (0, 1):
            lines.append('%s players: %s.' % (c.tn(t), ', '.join(n for s, n in c.pname.items() if c.pteam.get(s) == t)))
        lines.append('\nFindings, most important first:')
        for f in self.findings:
            d = f.to_dict() if hasattr(f, 'to_dict') else f
            refs = (' (rounds %s)' % ', '.join(map(str, d['rounds'][:12]))) if d.get('rounds') else ''
            lines.append('- %s%s' % (d['text'], refs))
        lines.append('\nPast-match tool: %s.' % ('available' if self.history else 'not available'))
        return '\n'.join(lines)

    # ---- tools ---------------------------------------------------------------------------------------
    def schemas(self):
        def fn(name, desc, props, req=()):
            return {'type': 'function', 'function': {'name': name, 'description': desc, 'parameters': {
                'type': 'object', 'properties': props, 'required': list(req)}}}
        out = [
            fn('team_stats', "A team's results in this match: sides, pistols, buys, plants, retakes, opening duels, best players.",
               {'team': {'type': 'string', 'description': 'team name'}}, ['team']),
            fn('player_stats', "A player's stats in this match: kills, deaths, ADR, KAST, openings, trades, utility, multi-kills, clutches, win probability added.",
               {'player': {'type': 'string', 'description': 'player name'}}, ['player']),
            fn('round_detail', 'One round in detail: buys, plant, opening duel, each player\'s kills and damage, win chance over the round and the kills that moved it.',
               {'round': {'type': 'integer', 'description': 'round number'}}, ['round']),
            fn('biggest_swings', 'The kills that moved the win chance most in this match.',
               {'limit': {'type': 'integer', 'description': 'how many, at most 10'}}),
            fn('threat_report', 'The threat model on deaths: per player average risk one second before dying and deaths not seen coming.', {}),
        ]
        if self.history:
            out.append(fn('team_history', "A team's record and tendencies in past matches (this organisation's matches, or the pro corpus).",
                          {'team': {'type': 'string'}, 'map': {'type': 'string', 'description': 'optional, e.g. de_mirage'},
                           'source': {'type': 'string', 'enum': ['org', 'pro']}}, ['team']))
        return out

    def call(self, name, args):
        """Run one tool. Bad arguments give {'error': ...} so the model can correct itself."""
        fn = {'team_stats': self.team_stats, 'player_stats': self.player_stats, 'round_detail': self.round_detail,
              'biggest_swings': self.biggest_swings, 'threat_report': self.threat_report,
              'team_history': self.team_history if self.history else None}.get(name)
        if fn is None:
            return {'error': 'unknown tool %s' % name}
        try:
            return fn(**(args or {}))
        except (KeyError, ValueError, TypeError) as e:
            return {'error': str(e).strip('"\'')}

    def team_stats(self, team):
        t = self._team(team)
        r = self.c.teams.loc[t]
        p = self.c.players[self.c.players.team_id == t].sort_values('adr', ascending=False)
        buys = {b: {'rounds': _int(r['%s_rounds' % b]), 'won': _int(r['%s_won' % b])}
                for b in ('eco', 'semi-eco', 'semi-buy', 'full') if _int(r['%s_rounds' % b])}
        return {'team': self.c.tn(t), 'rounds_won': _int(r.rounds_won), 'rounds': _int(r.rounds),
                'T_side': {'rounds': _int(r.t_rounds), 'won': _int(r.t_won)}, 'CT_side': {'rounds': _int(r.ct_rounds), 'won': _int(r.ct_won)},
                'pistols': {'played': _int(r.pistols), 'won': _int(r.pistols_won)},
                'after_pistol': {'rounds': _int(r.pistol_conversions), 'won': _int(r.pistol_conversions_won)},
                'buys': buys, 'anti_eco': {'rounds': _int(r.anti_eco_rounds), 'won': _int(r.anti_eco_won)},
                'plants': {'total': _int(r.plants), 'A': _int(r.plants_a), 'B': _int(r.plants_b), 'won': _int(r.post_plant_won)},
                'retakes': {'played': _int(r.retakes), 'won': _int(r.retakes_won)},
                'opening_duels': {'won': _int(r.opening_kills), 'rounds_won_after_opening_kill': _int(r.won_after_opening_kill),
                                  'rounds_won_after_opening_death': _int(r.won_after_opening_death)},
                'players_by_adr': [{'player': x['name'], 'kills': _int(x.kills), 'deaths': _int(x.deaths), 'adr': _int(round(x.adr))}
                                   for _, x in p.iterrows()]}

    def player_stats(self, player):
        s = self._player(player)
        x = self.c.players.set_index('slot').loc[s]
        multi = {k: _int(x[k]) for k in ('k2', 'k3', 'k4', 'k5') if _int(x[k])}
        out = {'player': self.c.pname[s], 'team': self.c.tn(self.c.pteam[s]), 'kills': _int(x.kills), 'deaths': _int(x.deaths),
               'assists': _int(x.assists), 'adr': _int(round(x.adr)), 'kast_pct': _int(round(x.kast_pct)),
               'headshot_pct': _int(round(x.hs_pct)), 'opening_kills': _int(x.opening_kills), 'opening_deaths': _int(x.opening_deaths),
               'trade_kills': _int(x.trade_kills), 'deaths_traded': _int(x.traded_deaths), 'awp_kills': _int(x.awp_kills),
               'utility_damage': _int(x.utility_damage), 'enemies_flashed': _int(x.enemies_flashed),
               'multi_kill_rounds': multi, 'clutches': {'played': _int(x.clutches), 'won': _int(x.clutches_won)}}
        if self.gain:
            out['win_probability_added_pct_points'] = int(round(self.gain.get(s, 0.0) * 100))
        return out

    def round_detail(self, round):
        n = int(round)
        rr = self.c.rounds[self.c.rounds.round_num == n]
        if rr.empty:
            raise ValueError('round %d does not exist; rounds are 1 to %d' % (n, self.n_rounds))
        r = rr.iloc[0]
        tn = self.c.tn
        out = {'round': n, 'winner': tn(r.winner_team_id), 'how': str(r.reason).replace('_', ' '),
               'T': tn(r.t_team_id), 'CT': tn(r.ct_team_id), 'T_buy': r.t_buy, 'CT_buy': r.ct_buy,
               'T_equipment_value': _int(r.t_buy_value), 'CT_equipment_value': _int(r.ct_buy_value),
               'length_s': _int(round_s(r.duration_s)), 'alive_at_end': {'T': _int(r.t_alive_end), 'CT': _int(r.ct_alive_end)}}
        if bool(r.planted):
            out['bomb'] = {'site': r.plant_site, 'planted_at_s': _int(round_s(r.plant_time_s)), 'defused': bool(r.defused)}
        if not pd.isna(r.opening_kill_slot):
            out['opening_duel'] = '%s killed %s' % (self._name(r.opening_kill_slot), self._name(r.opening_death_slot))
        for side in ('t', 'ct'):
            if not pd.isna(r['%s_clutch_slot' % side]):
                out['clutch'] = '%s 1v%d' % (self._name(r['%s_clutch_slot' % side]), int(r['%s_clutch_vs' % side]))
        pr = self.c.player_rounds
        if pr is not None:
            g = pr[pr.round_num == n]
            out['players'] = [{'player': self._name(x.slot), 'team': tn(x.team_id), 'kills': _int(x.kills), 'died': not bool(x.survived),
                               'damage': _int(x.damage)} for x in g.itertuples() if x.kills or x.damage or not x.survived]
        s = self.c.series
        if s is not None and len(s):
            g = s[s.round_num == n]
            if len(g):
                p = g.p_t.to_numpy()
                out['T_win_chance_pct'] = {'start': _pct(p[0]), 'highest': _pct(p.max()), 'lowest': _pct(p.min())}
        sw = self.c.swings
        if sw is not None and len(sw):
            k = sw[sw.round_num == n].sort_values('t')
            out['kills_and_T_win_chance'] = [{'at_s': _int(round_s(x.t)), 'killer': self._name(x.attacker_slot), 'victim': self._name(x.victim_slot),
                                              'T_win_chance_before_pct': _pct(x.p_before), 'after_pct': _pct(x.p_after)}
                                             for x in k.itertuples()]
        return out

    def biggest_swings(self, limit=5):
        sw = self.c.swings
        if sw is None or not len(sw):
            return {'swings': [], 'note': 'no win-probability model for this match'}
        k = sw.reindex(sw.swing.abs().sort_values(ascending=False).index).head(max(1, min(int(limit or 5), 10)))
        out = []
        for x in k.itertuples():
            t_team = self.c.rounds.set_index('round_num').t_team_id.get(x.round_num)
            gainer = t_team if x.swing > 0 else (None if t_team is None else 1 - int(t_team))
            before, after = (x.p_before, x.p_after) if x.swing > 0 else (1 - x.p_before, 1 - x.p_after)
            out.append({'round': int(x.round_num), 'at_s': _int(round_s(x.t)), 'killer': self._name(x.attacker_slot),
                        'victim': self._name(x.victim_slot), 'team_gaining': self.c.tn(gainer) if gainer is not None else None,
                        'their_win_chance_before_pct': _pct(before), 'after_pct': _pct(after)})
        return {'swings': out}

    def threat_report(self):
        d = self.c.deaths
        if d is None or not len(d):
            return {'players': [], 'note': 'no threat data for this match'}
        d = d.copy()
        players = []
        for slot, g in d.groupby('victim_slot'):
            players.append({'player': self._name(slot), 'team': self.c.tn(self.c.pteam.get(int(slot), 0)), 'deaths': int(len(g)),
                            'average_risk_1s_before_pct': _pct(g.risk_before.mean()),
                            'deaths_not_seen_coming': int((g.risk_before < SURPRISE).sum())})
        worst = d[d.risk_before < SURPRISE].sort_values('risk_before').head(6)
        return {'not_seen_coming_means_risk_below_pct': int(SURPRISE * 100), 'typical_share_of_deaths_pct': SURPRISE_TYPICAL_PCT,
                'players': sorted(players, key=lambda p: -p['deaths_not_seen_coming']),
                'worst': [{'round': int(x.round_num), 'at_s': _int(round_s(x.t)), 'victim': self._name(x.victim_slot),
                           'killer': self._name(x.attacker_slot), 'risk_1s_before_pct': _pct(x.risk_before)} for x in worst.itertuples()]}

    def team_history(self, team, map=None, source='org'):
        rep = self.history(str(team), map or None, source if source in ('org', 'pro') else 'org')
        if not rep or not rep.get('matches'):
            return {'team': team, 'matches': 0, 'note': 'no past matches for this team'}
        maps = []
        for m in rep['maps'][:3]:
            t = m.get('t_side') or {}
            maps.append({'map': m['map'], 'record': m.get('record'),
                         'T_side': {'rounds': t.get('rounds'), 'won': t.get('won'), 'plant_rate_pct': _pct(t.get('plant_rate')),
                                    'site_share_pct': {k: _pct(v) for k, v in (t.get('site_share') or {}).items()}},
                         'common_CT_setups': [{'setup': s['setup'], 'share_pct': _pct(s['share'])} for s in (m.get('ct_setups') or [])[:3]],
                         'awp_spots': [{'place': s['place'], 'share_pct': _pct(s['share'])} for s in (m.get('awp_spots') or [])[:3]],
                         'players': [{'player': p['name'], 'maps': p.get('maps'), 'kills': p.get('kills'), 'deaths': p.get('deaths'),
                                      'adr': _int(round(p['adr'])) if p.get('adr') is not None else None, 'role': p.get('role')}
                                     for p in (m.get('players') or [])[:5]]})
        return {'team': rep.get('team'), 'source': source, 'matches': rep['matches'], 'maps': maps}


def round_s(x):
    return None if x is None or pd.isna(x) else round(float(x))


# ---- the guard -------------------------------------------------------------------------------------
def check(text, sources, n_rounds):
    """Problems with a report: numbers not in the data, rounds that do not exist, no citations, too short."""
    problems = []
    if not text or len(text.split()) < MIN_WORDS:
        return ['the report is empty or shorter than %d words' % MIN_WORDS]
    allowed = set().union(*(numbers_in(s) for s in sources))
    bad = sorted(numbers_in(CITE.sub(' ', text)) - allowed, key=float)
    if bad:
        problems.append('these numbers are not in the data: %s' % ', '.join(bad))
    cited = {int(x) for x in CITE.findall(text)}
    wrong = sorted(r for r in cited if not 1 <= r <= n_rounds)
    if wrong:
        problems.append('these rounds do not exist: %s' % ', '.join(map(str, wrong)))
    if not cited:
        problems.append('no round is cited as [R<round>]')
    return problems


# ---- the agent -------------------------------------------------------------------------------------
def write_report(tools, chat, max_steps=MAX_STEPS):
    """Run the agent. Returns the report dict; raises tracecore.insights.llm.LLMError / RateLimited when the provider
    fails (nothing is written then)."""
    t0 = time.perf_counter()
    sources = [tools.context()]
    messages = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': sources[0]}]
    requests, calls, usage, text = 0, [], {'prompt_tokens': 0, 'completion_tokens': 0}, ''
    finish = [None]

    def ask(**kw):
        nonlocal requests
        out = chat.chat(messages, max_tokens=MAX_TOKENS, **kw)
        requests += 1
        finish[0] = out.get('finish_reason')
        for k in usage:
            usage[k] += int((out.get('usage') or {}).get(k) or 0)
        return out

    for step in range(max_steps):
        final = step == max_steps - 1 or len(calls) >= MAX_TOOL_CALLS
        out = ask(tools=tools.schemas(), tool_choice='none' if final else 'auto')
        if out['tool_calls'] and not final:
            messages.append({'role': 'assistant', 'content': out['content'] or '', 'tool_calls': out['tool_calls']})
            for tc in out['tool_calls']:
                fn = tc.get('function') or {}
                try:
                    args = json.loads(fn.get('arguments') or '{}')
                except json.JSONDecodeError:
                    args = {}
                result = json.dumps(tools.call(fn.get('name'), args if isinstance(args, dict) else {}), ensure_ascii=False, default=str)
                sources.append(result)
                calls.append({'tool': fn.get('name'), 'args': args})
                messages.append({'role': 'tool', 'tool_call_id': tc.get('id'), 'content': result})
            continue
        text = (out['content'] or '').strip()
        break

    def problems_of(text):
        p = check(text, sources, tools.n_rounds)
        return p + ['the answer was cut off at the length limit'] if finish[0] == 'length' else p

    problems = problems_of(text)
    retried = False
    if problems:  # one chance to fix it, with the problems spelled out
        retried = True
        messages.append({'role': 'assistant', 'content': text or '(empty)'})
        messages.append({'role': 'user', 'content': 'The report failed the check: %s. Write it again. Use only numbers that '
                         'appear in the data above, cite rounds as [R<round>], keep the same structure.' % '; '.join(problems)})
        text = (ask(tools=tools.schemas(), tool_choice='none')['content'] or '').strip()
        problems = problems_of(text)

    meta = {'provider': chat.provider, 'model': chat.model, 'requests': requests, 'tool_calls': calls, 'retried': retried,
            'tokens': usage, 'seconds': round(time.perf_counter() - t0, 1),
            'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    if problems:
        log.warning('AI report rejected after a retry (%s); using the template', '; '.join(problems))
        return {'source': 'template', 'text': template_summary(tools.findings)['text'], 'rounds_cited': [],
                'error': 'the AI report failed the number check: %s' % '; '.join(problems), **meta}
    return {'source': 'llm', 'text': text, 'rounds_cited': sorted({int(x) for x in CITE.findall(text)}), **meta}
