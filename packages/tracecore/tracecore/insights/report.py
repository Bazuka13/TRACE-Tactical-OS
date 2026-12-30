# tracecore/insights/report.py
"""AI match report: an LLM agent reads this match through read-only tools and writes a coach's report.

The findings engine and the exact analytics stay the source of truth. The model gets the result and every finding,
can call tools for more (team and player stats, any round in detail, the biggest win-probability swings, the threat
report, and the teams' past matches when the caller provides them), and writes the report. Then:

- every number in it must appear in the data it was given or in a tool result of this run, with the team or player
  the data gives it to, and no comparison word (double, twice) the data does not use;
- every round it cites as [R5] must exist, and it must cite at least one;
- a sentence that fails is dropped when the rest still makes a report; otherwise the report is sent back once with
  the problems, and if it fails again the template summary is used.

Optionally (TRACE_LLM_VERIFY=1) the model then fact-checks the report claim by claim, and every claim it shows
wrong in the data's own words is dropped. Off by default: on gpt-oss-120b most of what it flagged was right.

The agent is built for free tiers (Groq: 8000 tokens a minute): the stats and findings come in the first message,
tools are called only for details, and a report takes 1-4 requests.
"""
import inspect
import json
import logging
import re
import time
from collections import defaultdict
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
SPACED = re.compile(r'\[\s*R\s*(\d{1,2})\s*\]')                                    # [ R14 ], [R 5]
SPAN = re.compile(r'\[\s*R\s*(\d{1,2})\s*(?:[-\u2013\u2011]|to)\s*R?\s*(\d{1,2})\s*\]')   # [R3-8], [R3-R8]
WORDS = ('two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen '
         'eighteen nineteen twenty').split()
WORD_NUM = re.compile(r'(?<![\w\-\u2011])(%s)(?![\w\-\u2011])' % '|'.join(WORDS), re.I)
MARK = re.compile(r'^(?:[-*]|\d+\.)\s+')
MAX_DROPPED = 3       # sentences a first draft may lose; more and it is written again
WRITE_NOW = 'Write the report now from what you have. Do not call any more tools.'

SYSTEM = """You are TRACE's match analyst. You write the post-match report for a Counter-Strike 2 coach.

The first message has the match: the score, who won each round, each team's and each player's stats, and the \
findings TRACE computed from the demo. Tools read more: any round in detail, the biggest win-probability swings, the \
match's highlights and costliest mistakes, the threat model's report on deaths, and (when available) the teams' past \
matches. Call a tool only when it adds \
something the first message does not have; you can call several at once.

Rules:
- Every number you write must appear in the data, with the same team or player and the same stat the data gives it \
for (an eco record is not an anti-eco record). Write numbers as digits (12, not twelve). Never calculate, estimate or \
round a number, and never compare numbers in words of your own (such as double or twice). If you do not have a \
number, write the point without it.
- Before you say who won a round, check the round winners.
- Cite the rounds behind a claim as [R<round>], at most three per sentence; for a streak, its first and last round. \
Write no other bracketed tags.
- Say only what the data shows. Do not guess causes or habits it does not show (such as over-extension or poor \
positioning); where the data shows a problem but not its cause, say what to review in the replay.
- A death "not seen coming" is one where the threat model put the risk under 5% one second before: a moment to review, \
not proof of a mistake. The same holds for TRACE's mistakes (died alone, trade not taken, grenades unused): flagged \
for review, not proven errors.
- Impact is the round win chance a player added per round in this match; it describes this match only.
- Call a tool only with the arguments it lists.
- Name only players, teams, places and rounds that appear in the data.
- Plain, direct English for a coach. No hype, no emojis, no tables.

Structure, in Markdown, roughly 200 to 300 words:
## What decided the match
## Key players
## What to work on
Under the last heading, a bold line with each team's name, the losing team first, and under each name only points \
about that team."""

VERIFY = """You check a Counter-Strike 2 match report against the match data, claim by claim.

List every statement the data does not support:
- a number given to the wrong team, player or round, or a number that is not in the data;
- a round said to be won, lost or decided in a way the round winners or round details do not show;
- a comparison or calculation the numbers do not back (such as "more than double");
- a cause, habit or plan the data does not show;
- two statements in the report that contradict each other.
Flag a statement only when words in the data show it is wrong, and copy those words as the evidence. Do not flag a \
statement because you cannot find it, and do not flag style, emphasis, or advice that follows from a supported fact. \
At most 5 problems, the most serious first.

Answer with JSON only: {"problems": [{"quote": "<the exact words from the report>", "evidence": "<the exact words \
from the data>", "why": "<one short sentence>"}]}, with an empty list when every claim is supported."""

COMPARE = re.compile(r'\b(?:doubl\w*|tripl\w*|quadrupl\w*|halved|(?:twice|three times|half) (?:as|the|that|what))\b', re.I)
TAG = re.compile(r'\s?\[(?!R\d{1,2}\])[^\[\]\n]{1,40}\](?!\()')     # [findings], [Miami stats]: not round citations
LISTED = re.compile(r'\[(R\d{1,2}(?:\s*,\s*R\d{1,2})+)\]')            # [R1, R13]
RUN = re.compile(r'(?:\[R\d{1,2}\][\s,]*){4,}')
ROUND_REF = re.compile(r'\b(?:rounds?|R)\s*\(?\s*\d+(?:\s*(?:[-\u2013\u2011]|to)\s*\d+)?'
                       r'(?:\s*(?:,|and|&)\s*\d+(?:\s*(?:[-\u2013\u2011]|to)\s*\d+)?)*', re.I)
PAIR = re.compile(r'(?<![\w.])(\d+)\s+(?:out\s+)?of\s+(?:the\s+|their\s+|its\s+|his\s+|her\s+)?(\d+)(?![\w.])')
SENTENCE = re.compile(r'(?<=[.!?])\s+')
SPAN_NUM = re.compile(r'(?<![\w.])(\d{1,2})\s*[-\u2013\u2011]\s*(\d{1,2})(?![\w.%])')   # a round range (7-12), not a score (13-4)
VERSUS = re.compile(r'\b(?:vs\.?|versus|compared (?:with|to)|opponents?|opposition|rivals?|the other team)(?!\w)', re.I)


def _pct(x):
    return None if x is None or pd.isna(x) else int(round(float(x) * 100))


def _int(x):
    return None if x is None or pd.isna(x) else int(x)


def _z(x):
    v = _int(x)
    return 0 if v is None else v


def map_label(map_name):
    return (map_name or '').replace('de_', '').replace('_', ' ').title()


class MatchTools:
    """Read-only tools over one match. `history(team, map_name, source)` returns a scouting report (or None)."""

    def __init__(self, data, findings, history=None):
        self.c = F._Ctx(data)
        self.findings = findings
        self.history = history
        self.gain = F.wpa(self.c)
        imp = self.c.impact
        self.impact = {} if imp is None or not len(imp) else {int(x.slot): round(float(x.impact), 1) for x in imp.itertuples()}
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
        lines += self._facts()
        lines.append('\nFindings, most important first:')
        for f in self.findings:
            d = f.to_dict() if hasattr(f, 'to_dict') else f
            refs = (' (rounds %s)' % ', '.join(map(str, d['rounds'][:12]))) if d.get('rounds') else ''
            lines.append('- %s%s' % (d['text'], refs))
        lines.append('\nPast-match tool: %s.' % ('available' if self.history else 'not available'))
        return '\n'.join(lines)

    def _facts(self):
        """Who won each round and every team's and player's numbers, each on a line that names its owner."""
        c, p = self.c, self.c.players
        d = c.deaths if c.deaths is not None and len(c.deaths) else None
        unseen = {} if d is None else d[d.risk_before < SURPRISE].groupby('victim_slot').size().to_dict()
        won = [r for _, r in c.rounds.iterrows() if pd.notna(r.winner_team_id)]
        out = ['Round winners: %s.' % ', '.join('R%d %s' % (int(r.round_num), c.tn(r.winner_team_id)) for r in won)]
        pistols = [int(r.round_num) for _, r in c.rounds.iterrows() if bool(r.pistol)]
        if pistols:
            out.append('Pistol rounds: %s.' % ', '.join('R%d' % n for n in pistols))
        out.append('\nTeam stats:')
        for t in (0, 1):
            r, g = c.teams.loc[t], p[p.team_id == t]
            parts = ['won %d of %d rounds' % (_z(r.rounds_won), _z(r.rounds)), 'T side won %d of %d' % (_z(r.t_won), _z(r.t_rounds)),
                     'CT side won %d of %d' % (_z(r.ct_won), _z(r.ct_rounds)),
                     'pistol rounds won %d of %d' % (_z(r.pistols_won), _z(r.pistols))]
            for b, label in (('full', 'full buys'), ('semi-buy', 'semi-buys'), ('semi-eco', 'semi-ecos'), ('eco', 'ecos')):
                if _z(r['%s_rounds' % b]):
                    parts.append('%s won %d of %d' % (label, _z(r['%s_won' % b]), _z(r['%s_rounds' % b])))
            if _z(r.anti_eco_rounds):
                parts.append('rounds against an eco won %d of %d' % (_z(r.anti_eco_won), _z(r.anti_eco_rounds)))
            parts.append('bomb planted %d times (%d on A and %d on B) and won %d of those rounds' % (
                _z(r.plants), _z(r.plants_a), _z(r.plants_b), _z(r.post_plant_won)))
            if _z(r.retakes):
                parts.append('retakes won %d of %d' % (_z(r.retakes_won), _z(r.retakes)))
            lost = _z(c.teams.loc[1 - t].opening_kills) if (1 - t) in c.teams.index else 0
            parts += ['won the opening duel in %d rounds and won %d of those rounds' % (_z(r.opening_kills), _z(r.won_after_opening_kill)),
                      'lost the opening duel in %d rounds and won %d of those rounds' % (lost, _z(r.won_after_opening_death)),
                      'utility damage %d' % _z(g.utility_damage.sum()), 'enemies flashed %d' % _z(g.enemies_flashed.sum()),
                      'deaths traded %d of %d' % (_z(g.traded_deaths.sum()), _z(g.deaths.sum()))]
            if d is not None:
                mine = d[d.victim_slot.map(lambda s: c.pteam.get(int(s))) == t]
                parts.append('deaths not seen coming %d of %d' % (int((mine.risk_before < SURPRISE).sum()), len(mine)))
            out.append('- %s: %s.' % (c.tn(t), '; '.join(parts)))
        if d is not None:
            out.append('A death not seen coming: the threat model put the risk under %d%% one second before (%d%% of deaths in '
                       'a typical pro match).' % (int(SURPRISE * 100), SURPRISE_TYPICAL_PCT))
        if self.impact:
            out.append('\nPlayer stats (impact: percentage points of round win chance the player added per round, from every '
                       'kill, death, assist, damage, plant and defuse; win probability added: the same summed over the match):')
        else:
            out.append('\nPlayer stats (win probability added: percentage points, summed over the player\'s kills):')
        for t in (0, 1):
            for _, x in p[p.team_id == t].sort_values('kills', ascending=False).iterrows():
                parts = ['%d kills' % _z(x.kills), '%d deaths' % _z(x.deaths), '%d assists' % _z(x.assists),
                         '%d ADR' % _z(round(x.adr)), '%d%% KAST' % _z(round(x.kast_pct)), '%d%% headshots' % _z(round(x.hs_pct)),
                         '%d opening kills' % _z(x.opening_kills), '%d opening deaths' % _z(x.opening_deaths),
                         '%d trade kills' % _z(x.trade_kills), '%d utility damage' % _z(x.utility_damage),
                         '%d enemies flashed' % _z(x.enemies_flashed)]
                if _z(x.awp_kills):
                    parts.append('%d AWP kills' % _z(x.awp_kills))
                parts += ['%d rounds with %d kills' % (_z(x[k]), n) for n, k in ((2, 'k2'), (3, 'k3'), (4, 'k4'), (5, 'k5')) if _z(x[k])]
                if _z(x.clutches):
                    parts.append('clutches won %d of %d' % (_z(x.clutches_won), _z(x.clutches)))
                if d is not None:
                    parts.append('%d deaths not seen coming' % unseen.get(int(x.slot), 0))
                if self.impact:
                    parts.append('impact %s' % self.impact.get(int(x.slot), 0.0))
                if self.gain:
                    parts.append('win probability added %d' % int(round(self.gain.get(int(x.slot), 0.0) * 100)))
                out.append('- %s (%s): %s.' % (c.pname[int(x.slot)], c.tn(t), ', '.join(parts)))
        return out

    # ---- tools ---------------------------------------------------------------------------------------
    def schemas(self):
        def fn(name, desc, props, req=()):
            return {'type': 'function', 'function': {'name': name, 'description': desc, 'parameters': {
                'type': 'object', 'properties': props, 'required': list(req)}}}
        out = [  # team_stats and player_stats repeat the first message, so they are callable but not offered
            fn('round_detail', 'One round in detail: buys, plant, opening duel, each player\'s kills and damage, win chance over the round and the kills that moved it.',
               {'round': {'type': 'integer', 'description': 'round number'}}, ['round']),
            fn('biggest_swings', 'The kills that moved the win chance most in this match.',
               {'limit': {'type': 'integer', 'description': 'how many, at most 10'}}),
            fn('threat_report', 'The threat model on deaths: per player average risk one second before dying, and the deaths least seen coming.', {}),
        ]
        if self._has(self.c.highlights) or self._has(self.c.mistakes):
            out.append(fn('moments', "The match's highlights (multi-kills, clutches, rare kills, close defuses) and costliest mistakes "
                          '(died alone, trade not taken, grenades unused, round lost from a lead), each with its round and the '
                          'change in round win chance.', {'player': {'type': 'string', 'description': 'optional: only this player'}}))
        if self.history:
            out.append(fn('team_history', "A team's record and tendencies in past matches (this organisation's matches, or the pro corpus).",
                          {'team': {'type': 'string'}, 'map': {'type': 'string', 'description': 'optional, e.g. de_mirage'},
                           'source': {'type': 'string', 'enum': ['org', 'pro']}}, ['team']))
        return out

    def call(self, name, args):
        """Run one tool. Bad arguments give {'error': ...} so the model can correct itself."""
        fn = {'team_stats': self.team_stats, 'player_stats': self.player_stats, 'round_detail': self.round_detail,
              'biggest_swings': self.biggest_swings, 'threat_report': self.threat_report, 'moments': self.moments,
              'team_history': self.team_history if self.history else None}.get(name)
        if fn is None:
            return {'error': 'unknown tool %s' % name}
        params = inspect.signature(fn).parameters
        try:  # arguments the tool does not have are ignored (gpt-oss sometimes sends {"": {}})
            return fn(**{k: v for k, v in (args or {}).items() if k in params})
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
        if self.impact:
            out['impact_per_round'] = self.impact.get(s, 0.0)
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
            won = self.c.rounds.set_index('round_num').winner_team_id.get(x.round_num)
            out.append({'round': int(x.round_num), 'at_s': _int(round_s(x.t)), 'killer': self._name(x.attacker_slot),
                        'victim': self._name(x.victim_slot), 'team_gaining': self.c.tn(gainer) if gainer is not None else None,
                        'their_win_chance_before_pct': _pct(before), 'after_pct': _pct(after),
                        'round_won_by': None if won is None or pd.isna(won) else self.c.tn(won)})
        return {'swings': out}

    @staticmethod
    def _has(df):
        return df is not None and len(df) > 0

    def moments(self, player=None):
        h, m = self.c.highlights, self.c.mistakes
        if not self._has(h) and not self._has(m):
            return {'highlights': [], 'mistakes': [], 'note': 'no win-probability model for this match'}
        s = None if not player else self._player(player)
        pick = lambda d: d if s is None else d[d.slot == s]  # noqa: E731
        out = {'highlights': [], 'mistakes': []}
        if self._has(h):
            out['highlights'] = [{'round': int(x.round_num), 'player': self._name(x.slot), 'what': x.text,
                                  'win_chance_change_pct_points': _pct(x.swing)} for x in pick(h).head(8).itertuples()]
        if self._has(m):
            out['mistakes'] = [{'round': int(x.round_num), 'player': None if pd.isna(x.slot) else self._name(x.slot), 'what': x.text,
                                'win_chance_lost_pct_points': _pct(x.cost)} for x in pick(m).head(8).itertuples()]
        return out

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
def tidy(text):
    """Write citations one way ([R5]), drop bracket tags that are not round citations, shorten long runs."""
    text = SPAN.sub(lambda m: '[R%s]\u2013[R%s]' % m.groups(), text or '')
    text = SPACED.sub(lambda m: '[R%s]' % m.group(1), text)
    text = LISTED.sub(lambda m: ' '.join('[%s]' % x.strip() for x in m.group(1).split(',')), text)
    text = TAG.sub('', text)

    def run(m):
        s = m.group(0)
        tail = s[len(s.rstrip(' ,')):]
        rs = [int(x) for x in CITE.findall(s)]
        if rs == list(range(rs[0], rs[0] + len(rs))):
            return '[R%d]\u2013[R%d]%s' % (rs[0], rs[-1], tail)
        return ' '.join('[R%d]' % r for r in rs[:3]) + tail
    return RUN.sub(run, text).strip()


def _digits(s):
    """Number words as digits, so 'won twelve of seventeen' is checked like 'won 12 of 17'."""
    return WORD_NUM.sub(lambda m: str(WORDS.index(m.group(1).lower()) + 2), s)


class _Names:
    """The match's players and teams, found in text by name (a team also by its short name: Spirit for Team Spirit)."""

    def __init__(self, tools):
        c = tools.c
        self.kind, self.team_of, self.members, pats = {}, {}, defaultdict(set), []
        for _, n in c.team_name.items():
            self.kind[n] = 'team'
            short = re.sub(r'\s+(?:gaming|esports?|club)$', '', re.sub(r'^(?:team|the)\s+', '', n, flags=re.I), flags=re.I)
            pats += [(a, n) for a in {n, short} if len(a) >= 2]
        for s, n in c.pname.items():
            self.kind[n], self.team_of[n] = 'player', c.tn(c.pteam[s])
            self.members[self.team_of[n]].add(n)
            pats.append((n, n))
        pats.sort(key=lambda a: -len(a[0]))
        self.canon = {a.lower(): n for a, n in pats}
        self.rx = re.compile('|'.join(r'(?<!\w)%s(?!\w)' % re.escape(a) for a, _ in pats), re.I) if pats else None

    def find(self, s):
        """(names in s, s with the names blanked out: some names hold digits, like 3gl)."""
        if not self.rx:
            return set(), s
        return {self.canon[m.group(0).lower()] for m in self.rx.finditer(s)}, self.rx.sub(' ', s)

    def owns(self, name, f):
        """Whether a data fragment about the names `f` can back a number given to `name`: a player's own lines and
        his team's lines that name no player (not a teammate's); a team's lines (not one about one of its players)."""
        if self.kind.get(name) == 'player':
            return name in f or (self.team_of[name] in f and not any(self.kind[x] == 'player' for x in f))
        return name in f

    def opponents(self, name):
        team = self.team_of.get(name, name)
        return {n for n, k in self.kind.items() if k == 'team' and n != team}

    def label(self, f):
        """A fragment about one player names his team only as a label ('m0NESY (G2)'): it is about the player."""
        players = [n for n in f if self.kind[n] == 'player']
        if len(players) == 1:
            return f - {self.team_of[players[0]]}
        return f

    def about(self, found, section):
        """Who a sentence can be about: the players it names (their own team's name is only a label), else the teams it
        names and the team of the section it is in."""
        players = {n for n in found if self.kind[n] == 'player'}
        teams = {n for n in found if self.kind[n] == 'team'}
        if players:
            return players | (teams - {self.team_of[n] for n in players})
        return teams | ({section} if section else set())


def _fragments(sources, names):
    """[(names, numbers)]: the numbers of each clause of the data, with the players and teams it is about."""
    out = []

    def walk(obj, inherited):
        if isinstance(obj, list):
            for x in obj:
                walk(x, inherited)
            return
        if not isinstance(obj, dict):
            return
        own, nums, kids = set(), set(), []
        for k, v in obj.items():
            if isinstance(v, str):
                found, rest = names.find(v)
                own |= found
                nums |= numbers_in(ROUND_REF.sub(' ', rest))
            elif isinstance(v, (dict, list)):
                kids.append(v)
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and k not in ('round', 'round_num'):
                nums |= numbers_in(str(v))
        if not own:
            own = set(inherited)
        elif not any(names.kind[n] == 'team' for n in own):
            own |= {n for n in inherited if names.kind[n] == 'team'}
        own = names.label(own)
        if nums:
            out.append((own, nums))
        for v in kids:
            walk(v, own if own else inherited)

    for src in sources:
        try:
            obj = json.loads(src)
        except (TypeError, ValueError):
            obj = None
        if isinstance(obj, (dict, list)):
            walk(obj, set())
            continue
        for line in str(src).splitlines():
            line_names, _ = names.find(line)
            colon = line.find(':')
            head = names.find(line[:colon])[0] if 0 <= colon < 60 else set()
            for clause in re.split(r'[;,]', ROUND_REF.sub(' ', line)):
                found, rest = names.find(clause)
                nums = numbers_in(rest)
                if nums:
                    out.append((names.label(found | head if found or head else line_names), nums))
    return out


def sentence_problems(text, sources, n_rounds, tools=None):
    """[(line index, sentence, kind, detail)] for every problem that sits in one sentence: numbers not in the data
    ('unknown'), rounds that do not exist ('round'), comparison words the data does not use ('compare') and, given
    the tools, numbers the data gives to another team or player ('owner').

    A sentence is about the players it names, else the teams it names and the team of the bold line or heading it
    sits under, else what the sentence before it on the line was about."""
    allowed = set().union(*(numbers_in(s) for s in sources))
    data_words = {w.lower() for s in sources for w in COMPARE.findall(s)}
    names = _Names(tools) if tools is not None else None
    frags = _fragments(sources, names) if names else []
    free = [n for f, n in frags if not f]  # numbers with no owner, like the 5% risk line
    out, section = [], None
    for i, line in enumerate((text or '').splitlines()):
        s = line.strip()
        if s.startswith('#'):
            section = None
        last = set()
        for sent in SENTENCE.split(s):
            plain = _digits(CITE.sub(' ', sent))
            unknown = sorted(numbers_in(plain) - allowed, key=float)
            if unknown:
                out.append((i, sent, 'unknown', unknown))
            wrong = sorted({int(x) for x in CITE.findall(sent)} - set(range(1, n_rounds + 1)))
            if wrong:
                out.append((i, sent, 'round', wrong))
            words = sorted({w.lower() for w in COMPARE.findall(sent)} - data_words)
            if words:
                out.append((i, sent, 'compare', words))
            if names is None or unknown:
                continue
            found, rest = names.find(plain)
            rest = SPAN_NUM.sub(lambda m: ' ' if int(m.group(1)) < int(m.group(2)) else m.group(0), ROUND_REF.sub(' ', rest))
            nums = numbers_in(rest)
            if not nums:
                teams = [n for n in found if names.kind[n] == 'team']
                if len(teams) == 1 and len(found) == 1 and (s.startswith(('#', '**')) or s.endswith(':')):
                    section = teams[0]  # a subheading: the lines under it are about this team
                last = names.about(found, None) if found else last
                continue
            who = names.about(found, section) if found else (last or ({section} if section else set()))
            if not who:
                continue
            last = who
            if VERSUS.search(plain):  # 'their 735 vs 450', 'compared with the opponent': the other team's number too
                who = who | {o for w in who for o in names.opponents(w)}
            mine = [n for f, n in frags if any(names.owns(w, f) for w in who)] + free
            label = ' or '.join(sorted(who))
            kind = names.kind[sorted(who)[0]]

            def owner(*xs):
                if any(all(x in n for x in xs) for n in mine):
                    return None
                for f, n in frags:
                    if f and all(x in n for x in xs):
                        return sorted(f, key=lambda e: (names.kind[e] != kind, e))[0]
                return None
            for a, b in PAIR.findall(rest):
                o = owner(a, b)
                if o:
                    out.append((i, sent, 'owner', '"%s of %s" belongs to %s, not %s' % (a, b, o, label)))
            for x in sorted(nums, key=float):
                o = owner(x)
                if o:
                    out.append((i, sent, 'owner', '%s belongs to %s, not %s' % (x, o, label)))
    return out


def misattributed(text, sources, tools):
    """Numbers (and 'X of Y' pairs) the report gives to one team or player that the data gives only to another."""
    return list(dict.fromkeys(d for *_, k, d in sentence_problems(text, sources, 10 ** 6, tools) if k == 'owner'))


def check(text, sources, n_rounds, tools=None):
    """Problems with a report: numbers not in the data or given to the wrong team or player, comparisons the data
    does not make, rounds that do not exist, no citations, too short."""
    if not text or len(text.split()) < MIN_WORDS:
        return ['the report is empty or shorter than %d words' % MIN_WORDS]
    local = sentence_problems(text, sources, n_rounds, tools)

    def of(kind):
        return [d for *_, k, d in local if k == kind]
    problems = []
    bad = sorted({x for d in of('unknown') for x in d}, key=float)
    if bad:
        problems.append('these numbers are not in the data: %s' % ', '.join(bad))
    wrong = sorted({x for d in of('round') for x in d})
    if wrong:
        problems.append('these rounds do not exist: %s' % ', '.join(map(str, wrong)))
    if not CITE.search(text):
        problems.append('no round is cited as [R<round>]')
    words = sorted({x for d in of('compare') for x in d})
    if words:
        problems.append('comparisons the data does not make: %s' % ', '.join(words))
    owners = list(dict.fromkeys(of('owner')))
    if owners:
        problems.append('numbers given to the wrong team or player: %s' % '; '.join(owners[:5]))
    return problems


def drop_sentences(text, bad):
    """The report without the sentences in `bad` ({line index: {sentence}}). A bullet or line left empty goes, and so
    does a bold team line left with nothing under it."""
    lines = (text or '').splitlines()
    for i, sents in bad.items():
        s = lines[i].strip()
        kept = [x for x in SENTENCE.split(s) if x not in sents]
        if not kept or not CITE.sub('', ' '.join(kept)).strip(' -*.'):
            lines[i] = None
            continue
        new = ' '.join(kept)
        m = MARK.match(s)
        if m and not MARK.match(new):
            new = m.group(0) + new
        lines[i] = lines[i][:len(lines[i]) - len(lines[i].lstrip())] + new
    lines = [x for x in lines if x is not None]
    out = []
    for j, x in enumerate(lines):
        if x.strip().startswith('**') and x.strip().endswith('**'):
            nxt = next((y.strip() for y in lines[j + 1:] if y.strip()), '')
            if not nxt or nxt.startswith('#') or (nxt.startswith('**') and nxt.endswith('**')):
                continue
        out.append(x)
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()


def parse_problems(content):
    """The fact check's answer as [{'quote', 'evidence', 'why'}], or None when it is not readable."""
    s = content or ''
    i, j = s.find('{'), s.rfind('}')
    if i < 0 or j < i:
        return None
    try:
        obj = json.loads(s[i:j + 1])
    except ValueError:
        return None
    probs = obj.get('problems') if isinstance(obj, dict) else None
    if not isinstance(probs, list):
        return None
    return [{k: str(x.get(k) or '').strip()[:300] for k in ('quote', 'evidence', 'why')}
            for x in probs if isinstance(x, dict) and str(x.get('quote') or '').strip()]


def _squash(s):
    return re.sub(r'\s+', ' ', _digits(s or '').replace('\u202f', ' ').replace('\u2011', '-')).strip().lower()


def _containing(text, quotes):
    """{line index: {sentence}} for the sentences of the report that hold one of the quotes."""
    out = {}
    for i, line in enumerate((text or '').splitlines()):
        for sent in SENTENCE.split(line.strip()):
            q = _squash(sent)
            if any(x and (x in q or (len(q) > 20 and q in x)) for x in quotes):
                out.setdefault(i, set()).add(sent)
    return out


# ---- the agent -------------------------------------------------------------------------------------
def _fact_check(text, sources, send, problems_of):
    """The model checks every claim of a report that passed the number check. A problem counts only when its quote
    is in the report and its evidence is in the data, word for word; those sentences are dropped, and the result is
    kept if it still passes. The report already passed, so a provider error here keeps it as written."""
    from tracecore.insights.llm import LLMError
    out = {'problems': None, 'kept': [], 'dropped': [], 'text': text}
    data = sources[0] + ''.join('\n\nTool result:\n%s' % s for s in sources[1:])
    try:
        reply = send([{'role': 'system', 'content': VERIFY},
                      {'role': 'user', 'content': 'MATCH DATA\n%s\n\nREPORT\n%s' % (data, text)}])
    except LLMError as e:
        log.warning('the fact check failed at the provider (%s); keeping the checked report', str(e)[:200])
        out['error'] = str(e)[:300]
        return out
    found = out['problems'] = parse_problems(reply['content'])
    if found is None:
        log.info('the fact check gave no readable answer (finish %s); keeping the report as written', reply.get('finish_reason'))
        out['unread'] = {'finish_reason': reply.get('finish_reason'), 'content': (reply['content'] or '')[:500]}
        return out
    blob = _squash(data)
    shown = [x for x in found if x['evidence'] and _squash(x['evidence']) in blob]
    bad = _containing(text, [_squash(x['quote']) for x in shown])
    if bad:
        fixed = drop_sentences(text, bad)
        if problems_of(fixed):
            log.warning('dropping what the fact check found leaves no report; keeping it as written')
        else:
            out.update(text=fixed, kept=shown, dropped=[s for v in bad.values() for s in sorted(v)])
    return out


def write_report(tools, chat, max_steps=MAX_STEPS, verify=None):
    """Run the agent: read with tools, write, check (drop failing sentences, or one retry), and, if `verify` (default:
    the client's `verify`, TRACE_LLM_VERIFY), a fact check by the model. Returns the report dict; raises
    tracecore.insights.llm.LLMError / RateLimited when the provider fails (nothing is written then)."""
    t0 = time.perf_counter()
    verify = getattr(chat, 'verify', False) if verify is None else verify
    sources = [tools.context()]
    messages = [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': sources[0]}]
    requests, calls, usage, text = 0, [], {'prompt_tokens': 0, 'completion_tokens': 0}, ''
    finish = [None]

    def send(msgs, **kw):
        nonlocal requests
        out = chat.chat(msgs, max_tokens=getattr(chat, 'max_tokens', None) or MAX_TOKENS, **kw)
        requests += 1
        for k in usage:
            usage[k] += int((out.get('usage') or {}).get(k) or 0)
        return out

    def ask(**kw):
        out = send(messages, **kw)
        finish[0] = out.get('finish_reason')
        return out

    def answer():
        """The final answer, asked with no tools on offer: some models (gpt-oss on Groq) call a tool even when
        tool_choice is 'none', which the provider then rejects."""
        messages.append({'role': 'user', 'content': WRITE_NOW})
        return ask()

    from tracecore.insights.llm import LLMError
    done = {}  # (tool, args) -> result: a repeated call gets a pointer, not the same result again
    for step in range(max_steps):
        if step == max_steps - 1 or len(calls) >= MAX_TOOL_CALLS:
            out = answer()
            text = (out['content'] or '').strip()
            break
        try:
            out = ask(tools=tools.schemas(), tool_choice='auto')
        except LLMError as e:
            if 'tool_use_failed' not in str(e):  # a malformed tool call is the model's fault: just ask it to write
                raise
            log.info('the model made a tool call the provider rejected; asking for the report')
            out = answer()
        if out['tool_calls']:
            messages.append({'role': 'assistant', 'content': out['content'] or '', 'tool_calls': out['tool_calls']})
            for tc in out['tool_calls']:
                fn = tc.get('function') or {}
                try:
                    args = json.loads(fn.get('arguments') or '{}')
                except json.JSONDecodeError:
                    args = {}
                args = args if isinstance(args, dict) else {}
                key = (fn.get('name'), json.dumps(args, sort_keys=True, default=str))
                if key in done:
                    result = json.dumps({'note': 'you already called %s with these arguments; the result is above' % key[0]})
                else:
                    result = done[key] = json.dumps(tools.call(fn.get('name'), args), ensure_ascii=False, default=str)
                    sources.append(result)
                calls.append({'tool': fn.get('name'), 'args': args})
                messages.append({'role': 'tool', 'tool_call_id': tc.get('id'), 'content': result})
            continue
        text = (out['content'] or '').strip()
        break

    def problems_of(text):
        p = check(text, sources, tools.n_rounds, tools)
        return p + ['the answer was cut off at the length limit'] if finish[0] == 'length' else p

    def settle(text, most):
        """(text, problems, dropped sentences): problems that sit in at most `most` sentences cost those sentences."""
        problems = problems_of(text)
        if problems and finish[0] != 'length':
            bad = {}
            for i, sent, *_ in sentence_problems(text, sources, tools.n_rounds, tools):
                bad.setdefault(i, set()).add(sent)
            n = sum(len(v) for v in bad.values())
            if 0 < n <= most:
                fixed = drop_sentences(text, bad)
                if not problems_of(fixed):
                    log.info('dropped %d sentence(s) that failed the check: %s', n, '; '.join(problems))
                    return fixed, [], [s for v in bad.values() for s in sorted(v)]
        return text, problems, []

    text, problems, dropped = settle(tidy(text), MAX_DROPPED)
    retried = False
    if problems:  # one chance to fix it, with the problems spelled out
        retried = True
        messages.append({'role': 'assistant', 'content': text or '(empty)'})
        messages.append({'role': 'user', 'content': 'The report failed the check: %s. Write it again. Use only numbers that '
                         'appear in the data above, each with the team or player it belongs to, cite rounds as [R<round>], '
                         'keep the same structure.' % '; '.join(problems)})
        text, problems, dropped = settle(tidy(ask()['content'] or ''), 10 ** 6)

    verified = None
    if verify and not problems:
        verified = _fact_check(text, sources, send, problems_of)
        text = verified.pop('text')

    meta = {'provider': chat.provider, 'model': chat.model, 'requests': requests, 'tool_calls': calls, 'retried': retried,
            'dropped': dropped, 'verified': verified,
            'tokens': usage, 'seconds': round(time.perf_counter() - t0, 1),
            'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    if problems:
        log.warning('AI report rejected after a retry (%s); using the template', '; '.join(problems))
        return {'source': 'template', 'text': template_summary(tools.findings)['text'], 'rounds_cited': [],
                'error': 'the AI report failed the number check: %s' % '; '.join(problems), **meta}
    return {'source': 'llm', 'text': text, 'rounds_cited': sorted({int(x) for x in CITE.findall(text)}), **meta}
