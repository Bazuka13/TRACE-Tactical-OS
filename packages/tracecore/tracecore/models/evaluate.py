# tracecore/models/evaluate.py
"""Evaluation harness for the corpus models (plan §6): one place for the metrics, the slices, the alert
metrics on every frame, the calibration targets and the promotion gate with its registry.

- Probabilities: log-loss, Brier, ECE, AUC and reliability bins, overall, by map and by round phase.
- Events (threat): PR-AUC and precision when a fixed share of player-frames raises an alert.
- Alerts on every frame of the test matches: an alert starts when a player's risk reaches the threshold and
  ends when it falls below 80% of it. Reported: the share of deaths an alert came before (within the
  horizon), how long before, and alerts per round that no death followed.
- Calibration per map: a map with a few hundred rounds has a high ECE even for a perfect model, because
  every frame of a round shares one outcome. Each map is judged against that noise floor (ece_null): its
  ECE should not be above what a calibrated model gets in 90% of simulated seasons.
- Promotion: a candidate replaces the production model only if it beats it on the test builds in its main
  metric and does not raise ECE by more than ECE_SLACK. models/registry.json records every decision.
"""
import json
import time

import numpy as np
import pandas as pd

from tracecore.config import MODELS

ECE_TARGET = 0.03        # overall
MAP_MIN_ROWS = 20_000    # maps with fewer test rows are reported, not judged
NULL_SIMS = 200
ECE_SLACK = 0.005        # a candidate may not raise ECE by more than this
REGISTRY = MODELS / 'registry.json'
TICK_RATE = 64


# ---- probabilities -------------------------------------------------------------------------------
def ece(y, p, bins=10):
    """Expected calibration error: when the model says 70%, does it happen about 70% of the time?"""
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.clip((p * bins).astype(int), 0, bins - 1)
    return float(sum((idx == b).mean() * abs(y[idx == b].mean() - p[idx == b].mean())
                     for b in range(bins) if (idx == b).any()))


def reliability(y, p, bins=10):
    """Per probability bin: the mean prediction, how often it happened, and the rows."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.clip((p * bins).astype(int), 0, bins - 1)
    return [{'bin': '%.1f-%.1f' % (b / bins, (b + 1) / bins), 'p_mean': round(float(p[idx == b].mean()), 4),
             'rate': round(float(y[idx == b].mean()), 4), 'rows': int((idx == b).sum())}
            for b in range(bins) if (idx == b).any()]


def prob_metrics(y, p):
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
    y = np.asarray(y)
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return {'log_loss': round(float(log_loss(y, p, labels=[0, 1])), 4),
            'brier': round(float(brier_score_loss(y, p)), 4),
            'ece': round(ece(y, p), 4),
            'auc': round(float(roc_auc_score(y, p)), 4) if len(set(y.tolist())) > 1 else None,
            'rows': int(len(y))}


def event_metrics(y, p, alert_rate=0.05):
    """prob_metrics plus PR-AUC, the base rate and the precision when the riskiest `alert_rate` of rows alert."""
    from sklearn.metrics import average_precision_score
    y, p = np.asarray(y), np.asarray(p, float)
    m = prob_metrics(y, p)
    m['pr_auc'] = round(float(average_precision_score(y, p)), 4) if y.any() else None
    m['base_rate'] = round(float(y.mean()), 4)
    thr = np.quantile(p, 1 - alert_rate)
    m['precision_top5pct' if alert_rate == 0.05 else 'precision_top%gpct' % (alert_rate * 100)] = \
        round(float(y[p >= thr].mean()), 4)
    return m


def phase_of(d):
    """Round phase of each row: 0-30 s, 30-60 s, 60 s+ and after the plant."""
    return np.where(d.planted == 1, 'post_plant', np.where(d.clock_s < 30, '0-30 s', np.where(d.clock_s < 60, '30-60 s', '60 s+')))


def slices(d, p, metric):
    """Metrics on parts of a test set: by map and by round phase."""
    p = pd.Series(np.asarray(p), index=d.index)
    out = {'by_map': {}, 'by_phase': {}}
    for m, g in d.groupby('map_name'):
        if g.y.nunique() > 1:
            out['by_map'][m] = metric(g.y, p[g.index])
    phase = phase_of(d)
    for ph in ('0-30 s', '30-60 s', '60 s+', 'post_plant'):
        g = d[phase == ph]
        if len(g) and g.y.nunique() > 1:
            out['by_phase'][ph] = metric(g.y, p[g.index])
    return out


def ece_null(p, rounds, sims=NULL_SIMS, seed=0):
    """ECE a calibrated model would get on these rows: (median, 90th percentile) over `sims` seasons.

    Every row of a round shares one outcome; a calibrated chance is a martingale, so the outcome is drawn
    from the round's last chance and every row of the round gets it."""
    p, rounds = np.asarray(p, float), np.asarray(rounds)
    order = np.argsort(rounds, kind='stable')
    uniq, first, inv = np.unique(rounds[order], return_index=True, return_inverse=True)
    last = np.r_[first[1:], len(order)] - 1
    p_last = p[order][last]
    rng = np.random.default_rng(seed)
    sims_ece = []
    for _ in range(sims):
        y = np.empty(len(p))
        y[order] = (rng.random(len(uniq)) < p_last)[inv]
        sims_ece.append(ece(y, p))
    return float(np.median(sims_ece)), float(np.quantile(sims_ece, 0.9))


def calibration_check(d, p, round_key='round_key', min_rows=MAP_MIN_ROWS):
    """Overall ECE against ECE_TARGET, and every map with min_rows rows against its noise floor (ece_null).
    d: rows with y, map_name and a round id column; p: the model's chances for those rows."""
    p = pd.Series(np.asarray(p, float), index=d.index)
    overall = ece(d.y, p)
    maps = {}
    for m, g in d.groupby('map_name'):
        if len(g) < min_rows:
            continue
        med, p90 = ece_null(p[g.index], g[round_key])
        e = ece(g.y, p[g.index])
        maps[m] = {'ece': round(e, 4), 'null_median': round(med, 4), 'null_p90': round(p90, 4),
                   'rounds': int(g[round_key].nunique()), 'ok': e <= p90}
    over = [m for m, v in maps.items() if not v['ok']]
    return {'overall_ece': round(overall, 4), 'overall_ok': overall <= ECE_TARGET, 'maps': maps,
            'maps_over_noise_floor': over, 'ok': overall <= ECE_TARGET and not over}


# ---- alerts on every frame -----------------------------------------------------------------------
def alert_episodes(ticks, risk, thr, off=0.8):
    """[(start_tick, end_tick)] of one player's alerts in one round: on at >= thr, off below off * thr."""
    out, start = [], None
    for t, r in zip(ticks, risk):
        if start is None and r >= thr:
            start = t
        elif start is not None and r < off * thr:
            out.append((start, t))
            start = None
    if start is not None:
        out.append((start, ticks[-1]))
    return out


def alert_metrics(risk, deaths, thr, horizon_s=5.0):
    """Alerts against deaths on every frame of one match (see alert_counts); merge_alerts sums matches."""
    return merge_alerts([alert_counts(risk, deaths, thr, horizon_s)])


def merge_alerts(parts):
    """One summary from per-match alert_counts: deaths caught, lead time, alerts and false alerts per round."""
    deaths = sum(p['deaths'] for p in parts)
    rounds = sum(p['rounds'] for p in parts)
    caught = sum(p['caught_n'] for p in parts)
    alerts = sum(p['alerts_n'] for p in parts)
    false = sum(p['false_n'] for p in parts)
    leads = [x for p in parts for x in p['leads']]
    return {'threshold': round(parts[0]['threshold'], 4) if parts else None, 'matches': len(parts), 'rounds': rounds,
            'deaths': deaths, 'deaths_caught': round(caught / deaths, 4) if deaths else None,
            'lead_s_median': round(float(np.median(leads)), 2) if leads else None,
            'lead_s_p25': round(float(np.quantile(leads, 0.25)), 2) if leads else None,
            'alerts_per_round': round(alerts / max(rounds, 1), 3),
            'false_alerts_per_round': round(false / max(rounds, 1), 3),
            'alert_precision': round(1 - false / alerts, 4) if alerts else None}


def alert_counts(risk, deaths, thr, horizon_s=5.0):
    """Raw alert counts for one match.

    risk: round_num, tick, slot, risk for every living player-frame; deaths: round_num, slot, tick. An alert is
    followed by a death when the player dies during it or within horizon_s of its start. A death is caught when
    an alert started in the horizon_s before it; its lead time is the death tick minus that start."""
    h = horizon_s * TICK_RATE
    death = {(int(r.round_num), int(r.slot)): int(r.tick) for r in deaths.itertuples()}
    caught, leads, alerts, false = 0, [], 0, 0
    for (rnd, slot), g in risk.sort_values('tick').groupby(['round_num', 'slot']):
        eps = alert_episodes(g.tick.to_numpy(), g.risk.to_numpy(), thr)
        dt = death.get((int(rnd), int(slot)))
        alerts += len(eps)
        false += sum(1 for s, e in eps if dt is None or not (s <= dt <= max(e, s + h)))
        if dt is not None:
            starts = [s for s, e in eps if dt - h <= s <= dt]
            if starts:
                caught += 1
                leads.append((dt - min(starts)) / TICK_RATE)
    return {'threshold': float(thr), 'deaths': len(death), 'rounds': int(risk.round_num.nunique()),
            'caught_n': caught, 'alerts_n': alerts, 'false_n': false, 'leads': leads}


# ---- registry and promotion ----------------------------------------------------------------------
def registry():
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text(encoding='utf-8'))
    return {}


def production_dir(name, default):
    """The folder of the production model `name` (models/registry.json), else `default`."""
    entry = registry().get(name) or {}
    d = entry.get('production')
    return (MODELS / d) if d and (MODELS / d / 'meta.json').exists() else default


def gate(candidate, production, main, higher_is_better=False):
    """Whether a candidate's test metrics beat production's on `main` without raising ECE by > ECE_SLACK.
    Both are metric dicts on the same test rows."""
    if production is None:
        return {'promote': True, 'reason': 'no production model'}
    c, p = candidate[main], production[main]
    better = c > p if higher_is_better else c < p
    ece_ok = candidate['ece'] <= production['ece'] + ECE_SLACK
    reason = '%s %.4f vs %.4f (%s); ECE %.4f vs %.4f (%s)' % (
        main, c, p, 'better' if better else 'not better', candidate['ece'], production['ece'], 'ok' if ece_ok else 'worse')
    return {'promote': bool(better and ece_ok), 'reason': reason}


def record(name, folder, meta, decision):
    """Write the decision to the registry; on promotion the folder becomes production."""
    reg = registry()
    entry = reg.setdefault(name, {'production': None, 'history': []})
    entry['history'].append({'folder': folder, 'id': meta.get('id'), 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                             'promoted': decision['promote'], 'reason': decision['reason']})
    if decision['promote']:
        entry['production'] = folder
    REGISTRY.write_text(json.dumps(reg, indent=2), encoding='utf-8')
    return entry
