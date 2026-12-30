# tests/test_insights.py
import pandas as pd
import pytest

from tracecore.insights import findings as F
from tracecore.insights import llm, match_findings, numbers_ok, summarize, template_summary
from tracecore.parse import store

MATCH = 'Match14_last-bullet-vs-fengda-m2-mirage'
HAVE_STORE = (store.match_dir(MATCH) / 'meta.json').exists()


def _data():
    from tracecore import analytics
    return {'map_name': 'de_mirage', 'team_names': None,
            **{n: analytics.load(MATCH, n) for n in ('players', 'rounds', 'teams', 'player_rounds')}}


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_findings_state_the_match_tables():
    data = _data()
    fs = match_findings(data)
    by = {f.id: f for f in fs}
    teams = data['teams'].set_index('team_id')
    assert fs[0].id == 'result' and fs[0].text == 'Lastbullet beat FengDa Gaming 13-4 on Mirage.'
    s = by['side_split']
    assert s.team_id == 0 and s.facts == {'t_won': 0, 't_rounds': 12, 'ct_won': 4, 'ct_rounds': 5}
    assert len(s.rounds) == 12  # FengDa's T half: the side furthest from an even split
    o = by['openings']
    assert (o.facts['opening_kills'], o.facts['won_after']) == (teams.loc[1, 'opening_kills'], teams.loc[1, 'won_after_opening_kill'])
    star = by['star']
    p = data['players'].set_index('slot').loc[star.slot]
    assert star.facts['kills'] == p.kills and star.facts['adr'] == round(p.adr)
    for f in fs:  # every finding states only its own numbers, and points at real rounds
        assert numbers_ok(f.text, [f]), f.text
        assert set(f.rounds) <= set(data['rounds'].round_num)
    # the summary: headline plus key points, the streak over FengDa's T half is not repeated
    sm = template_summary(fs)
    ids = [x['id'] for x in sm['points']]
    assert sm['headline'] == fs[0].text and len(ids) <= 6 and not ({'streak', 'side_split'} <= set(ids))
    assert sm['source'] == 'template' and sm['text'].startswith(sm['headline'])


def test_thrown_rounds_need_an_in_round_gain():
    rounds = pd.DataFrame({'round_num': [1, 2], 'winner_team_id': [1, 1], 't_team_id': [0, 0], 'ct_team_id': [1, 1]})
    c = type('C', (), {})()
    c.series = pd.DataFrame({'round_num': [1, 1, 1, 2, 2, 2], 't': [0, 30, 60, 0, 30, 60],
                             'p_t': [0.95, 0.96, 0.2, 0.5, 0.9, 0.1]})  # T (team 0) lost both
    c.rounds = rounds
    c.tn = lambda t: 'Team %d' % t
    out = F.thrown(c)
    assert len(out) == 1  # round 1 was favoured from the start (economy), round 2 was played into 90%
    f = out[0]
    assert f.team_id == 0 and f.rounds == [2] and f.facts['peak_pct'] == 90
    assert f.text == 'Team 0 lost round 2 after being 90% to win it.' and f.moment == {'round': 2, 't': 27.0}


def test_the_biggest_swing_says_who_won_the_round():
    c = type('C', (), {})()
    c.rounds = pd.DataFrame({'round_num': [1, 2], 'winner_team_id': [1, 0], 't_team_id': [0, 0], 'ct_team_id': [1, 1]})
    c.pname, c.pteam = {0: 'snow', 5: 'TeSeS'}, {0: 0, 5: 1}
    c.tn = lambda t: ['paiN', 'HEROIC'][int(t)]
    c.side_of = lambda team, r: team  # team 0 is T in both rounds
    swing = lambda r: pd.DataFrame({'round_num': [r], 'attacker_slot': [0], 'victim_slot': [5], 'p_before': [0.11],
                                    'p_after': [0.62], 'swing': [0.51], 't': [40.0]})
    c.swings = swing(1)
    assert F.swings(c)[0].text == ("The biggest swing: snow killing TeSeS in round 1 raised paiN's chance to win the round "
                                   "from 11% to 62%. HEROIC still won it.")
    c.swings = swing(2)
    assert F.swings(c)[0].text.endswith('from 11% to 62%. They won it.')


def _findings():
    return [F.Finding('result', 'match', 'Result', 'A beat B 13-7 on Nuke.', 1.0, facts={'score_winner': 13, 'score_loser': 7}),
            F.Finding('openings', 'team', 'Opening duels', 'A won 14 of 20 opening duels.', 0.6,
                      facts={'opening_kills': 14, 'opening_duels': 20}, rounds=[3, 4])]


def test_summary_keeps_narration_only_with_the_findings_numbers():
    fs = _findings()
    good = summarize(fs, lambda h, pts: 'A beat B 13-7 on Nuke, winning 14 of the 20 opening duels.')
    assert good['source'] == 'llm' and good['text'].startswith('A beat B 13-7')
    invented = summarize(fs, lambda h, pts: 'A beat B 13-7 on Nuke with 85% of trades.')
    assert invented['source'] == 'template' and 'rejected' in invented['narration_error']
    assert invented['text'] == template_summary(fs)['text']

    def down(h, pts):
        raise ConnectionError('provider unavailable')
    failed = summarize(fs, down)
    assert failed['source'] == 'template' and 'unavailable' in failed['narration_error']
    assert summarize(fs)['points'][0]['rounds'] == [3, 4]  # points always come from the findings


def test_narrator_rephrases_with_the_findings_only():
    seen = {}

    class Chat:
        def chat(self, messages, **kw):
            seen['prompt'] = messages[0]['content']
            return {'content': ' A beat B 13-7 on Nuke. ', 'tool_calls': [], 'usage': {}}
    pts = [f.to_dict() for f in _findings()[1:]]
    assert llm.narrator(Chat())('A beat B 13-7 on Nuke.', pts) == 'A beat B 13-7 on Nuke.'
    assert 'A beat B 13-7 on Nuke.' in seen['prompt'] and '"opening_kills": 14' in seen['prompt']


def test_one_moment_is_told_once():
    mk = lambda i, imp, rnd: F.Finding(i, 'moment', i, '%s in round %d.' % (i, rnd), imp, rounds=[rnd],
                                       moment={'round': rnd, 't': 10.0})
    fs = [F.Finding('result', 'match', 'Result', 'A beat B 13-7 on Nuke.', 1.0),
          mk('clutch', 0.8, 1), mk('big_swing', 0.7, 1), mk('thrown_rounds', 0.6, 3)]
    ids = [p['id'] for p in template_summary(fs)['points']]
    assert ids == ['clutch', 'thrown_rounds']  # the swing that made the round-1 clutch is the same story


def _mistake_ctx(rows):
    c = type('C', (), {})()
    c.mistakes = pd.DataFrame(rows, columns=['round_num', 't', 'kind', 'slot', 'side', 'cost', 'text'])
    c.pteam = {0: 0, 1: 0, 5: 1}
    c.pname = {0: 'ropz', 1: 'broky', 5: 'zont1x'}
    c.tn = lambda t: ['FaZe', 'Spirit'][int(t)]
    return c


def test_mistakes_name_the_costliest_and_the_repeated():
    rows = [(3, 40.0, 'trade_missed', 0, 0, 0.22, 'ropz had a clear line to zont1x within 3 s of broky dying and did not trade'),
            (5, 20.0, 'isolated_death', 1, 0, 0.12, 'broky died alone, 1800 units from the nearest teammate, and was not traded'),
            (7, 30.0, 'isolated_death', 1, 1, 0.09, 'broky died alone, 1500 units from the nearest teammate, and was not traded'),
            (9, 25.0, 'isolated_death', 1, 1, 0.05, 'broky died alone, 1200 units from the nearest teammate, and was not traded'),
            (9, 70.0, 'lost_from_lead', None, 1, 0.9, 'Spirit lost the round from a 90% chance'),
            (4, 50.0, 'died_with_utility', 5, 1, 0.08, 'zont1x died with 3 grenades unused')]
    out = {f.id: f for f in F.mistakes(_mistake_ctx(rows))}
    assert set(out) == {'costly_mistakes', 'mistake_pattern'}   # Spirit: none above 15 points; lost leads are thrown_rounds
    cm = out['costly_mistakes']
    assert cm.team_id == 0 and cm.rounds == [3] and cm.moment == {'round': 3, 't': 36.0} and cm.facts['worst_cost_pts'] == 22
    assert cm.text == ('Mistakes that cost FaZe the most round win chance: ropz had a clear line to zont1x within 3 s of broky '
                       'dying and did not trade in round 3 (22 points).')
    mp = out['mistake_pattern']
    assert mp.slot == 1 and mp.facts == {'kind': 'isolated_death', 'times': 3, 'cost_pts': 26} and mp.rounds == [5, 7, 9]
    assert mp.text == 'broky died alone, far from every teammate and not traded, 3 times (rounds 5, 7, 9).'
    assert all(numbers_ok(f.text, [f]) for f in out.values())
    assert F.mistakes(_mistake_ctx([])) == []


def test_player_of_the_match_uses_the_full_wpa_when_given():
    c = type('C', (), {})()
    c.impact = pd.DataFrame({'slot': [0, 1], 'wpa': [1.2, -0.3], 'impact': [7.06, -1.76]})
    c.pteam, c.swings = {0: 0, 1: 1}, None
    assert F.wpa(c) == {0: 1.2, 1: -0.3}


@pytest.mark.skipif(not HAVE_STORE, reason='Match14 store not available')
def test_findings_with_wpa_and_moments_on_a_real_match():
    from tracecore.insights.__main__ import match_data
    from tracecore.models import winprob
    if winprob.load() is None:
        pytest.skip('no win probability model')
    data = match_data(MATCH)
    assert {'impact', 'highlights', 'mistakes'} <= set(data) and data['highlights'].text.notna().all()
    fs = match_findings(data)
    star = next(f for f in fs if f.id == 'star')
    assert 'impact_per_round' in star.facts and 'per round' in star.text
    for f in fs:
        assert numbers_ok(f.text, [f]), f.text
        assert set(f.rounds) <= set(data['rounds'].round_num)
