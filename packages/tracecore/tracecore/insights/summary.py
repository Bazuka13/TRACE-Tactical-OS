# tracecore/insights/summary.py
"""The match summary: a headline and the key points, written from the findings.

The plain template always works. When an LLM is configured (tracecore.insights.llm) it may rewrite the
same points as prose; its text is kept only if every number in it appears in the findings it was given.
"""
import re

MAX_POINTS = 6
PER_KIND = {'team': 3, 'player': 2, 'moment': 2}


RUNS = {'streak', 'side_split'}  # findings about a run of rounds: two over the same rounds say the same thing


def _repeats(f, points):
    """A point that retells one already picked: a run of rounds mostly covered by another run (a streak inside a
    side split), or a moment in a round a picked point already opens (a clutch, the swing it made and the round
    the other team lost are one story)."""
    if f.moment and any(p.moment and p.moment['round'] == f.moment['round'] for p in points):
        return True
    if f.id not in RUNS or len(f.rounds) < 3:
        return False
    mine = set(f.rounds)
    return any(p.id in RUNS and len(mine & set(p.rounds)) >= 0.75 * len(mine) for p in points)


def pick(findings, max_points=MAX_POINTS):
    """The headline finding and the key points: most important first, a few of each kind, no repeats."""
    head = next((f for f in findings if f.id == 'result'), None)
    used, points = {}, []
    for f in findings:
        if f is head or len(points) >= max_points:
            continue
        if used.get(f.kind, 0) >= PER_KIND.get(f.kind, 2) or _repeats(f, points):
            continue
        used[f.kind] = used.get(f.kind, 0) + 1
        points.append(f)
    return head, points


def template_summary(findings, max_points=MAX_POINTS):
    head, points = pick(findings, max_points)
    headline = head.text if head else ''
    return {
        'headline': headline,
        'points': [{'id': f.id, 'title': f.title, 'text': f.text, 'rounds': f.rounds, 'moment': f.moment} for f in points],
        'text': ' '.join([headline] + [f.text for f in points]).strip(),
        'source': 'template',
    }


_NUM = re.compile(r'(?<![\w.])\d+(?:\.\d+)?')


def numbers_in(text):
    return set(_NUM.findall(text or ''))


def numbers_ok(text, findings):
    """True when every number in `text` is stated by the findings (their text or facts)."""
    allowed = set()
    for f in findings:
        allowed |= numbers_in(f.text) | numbers_in(f.title)
        for v in f.facts.values():
            allowed |= numbers_in(str(v))
        allowed |= {str(r) for r in f.rounds}
    return numbers_in(text) <= allowed


def summarize(findings, narrator=None, max_points=MAX_POINTS):
    """Template summary, rewritten by `narrator(headline, points) -> str` when one is given and its text
    passes the number check. The points (with their rounds and replay moments) are always the findings'."""
    out = template_summary(findings, max_points)
    if narrator is None:
        return out
    head, points = pick(findings, max_points)
    used = [f for f in ([head] if head else []) + points]
    try:
        text = narrator(out['headline'], [f.to_dict() for f in points])
    except Exception as e:  # noqa: BLE001  (a provider outage must not break the match page)
        out['narration_error'] = str(e)[:200]
        return out
    if text and numbers_ok(text, used):
        out['text'] = text.strip()
        out['source'] = 'llm'
    elif text:
        out['narration_error'] = 'rejected: the text stated numbers that are not in the findings'
    return out
