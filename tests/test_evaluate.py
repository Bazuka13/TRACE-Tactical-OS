# tests/test_evaluate.py
import json

import numpy as np
import pandas as pd

from tracecore.models import evaluate as EV


def test_ece_and_reliability():
    y = np.array([0, 0, 1, 1])
    assert EV.ece(y, [0.0, 0.0, 1.0, 1.0]) == 0
    assert abs(EV.ece(y, [0.5] * 4)) < 1e-9          # says 50%, happens 50%
    assert abs(EV.ece([1, 1, 1, 1], [0.5] * 4) - 0.5) < 1e-9
    r = EV.reliability([0, 1, 1, 1], [0.05, 0.75, 0.78, 0.71])
    assert [b['bin'] for b in r] == ['0.0-0.1', '0.7-0.8'] and r[1]['rate'] == 1.0 and r[1]['rows'] == 3


def test_event_metrics_and_slices():
    rng = np.random.default_rng(1)
    p = rng.random(4000) * 0.2
    y = (rng.random(4000) < p).astype(int)
    m = EV.event_metrics(y, p)
    assert 0 < m['pr_auc'] < 1 and m['base_rate'] == round(y.mean(), 4) and m['precision_top5pct'] > m['base_rate']
    d = pd.DataFrame({'y': y, 'map_name': np.where(np.arange(4000) % 2, 'de_a', 'de_b'),
                      'planted': (np.arange(4000) % 5 == 0).astype(int), 'clock_s': np.arange(4000) % 90})
    s = EV.slices(d, p, EV.prob_metrics)
    assert set(s['by_map']) == {'de_a', 'de_b'} and set(s['by_phase']) == {'0-30 s', '30-60 s', '60 s+', 'post_plant'}


def test_alert_episodes_switch_off_below_80_percent():
    ticks = np.arange(8) * 64
    risk = [0.1, 0.3, 0.25, 0.19, 0.3, 0.1, 0.1, 0.4]
    # on at 0.3 (>= 0.25); 0.25 and 0.19 stay on (>= 0.2 is on, 0.19 < 0.2 switches off)
    assert EV.alert_episodes(ticks, risk, 0.25) == [(64, 192), (256, 320), (448, 448)]


def test_alert_counts_catch_deaths_with_lead_time_and_count_false_alerts():
    # round 1: slot 0 alerts from 2 s and dies at 5 s (caught, 3 s ahead); slot 1 alerts and lives (false)
    # round 2: slot 0 dies with no alert (missed)
    rows = []
    for rnd in (1, 2):
        for k in range(8):
            for slot in (0, 1):
                hot = rnd == 1 and k >= 2 and (slot == 0 or k < 4)
                rows.append(dict(round_num=rnd, tick=k * 64, slot=slot, risk=0.5 if hot else 0.01))
    risk = pd.DataFrame(rows)
    deaths = pd.DataFrame({'round_num': [1, 2], 'slot': [0, 0], 'tick': [5 * 64, 6 * 64]})
    m = EV.alert_metrics(risk, deaths, 0.3)
    assert m['deaths'] == 2 and m['deaths_caught'] == 0.5 and m['lead_s_median'] == 3.0
    assert m['alerts_per_round'] == 1.0 and m['false_alerts_per_round'] == 0.5 and m['alert_precision'] == 0.5
    both = EV.merge_alerts([EV.alert_counts(risk, deaths, 0.3)] * 2)
    assert both['deaths'] == 4 and both['deaths_caught'] == 0.5 and both['matches'] == 2


def _season(bias=0.0, rounds=300, seed=0):
    """Rounds of 30 frames whose chance walks as a martingale to the outcome; the model adds `bias`."""
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(rounds):
        p = 0.5
        path = []
        for _ in range(30):
            p = float(np.clip(p + rng.normal(0, 0.06), 0.02, 0.98))
            path.append(p)
        y = int(rng.random() < path[-1])
        rows += [dict(round_key='r%d' % r, map_name='de_x', y=y, p=min(q + bias, 0.99)) for q in path]
    return pd.DataFrame(rows)


def test_ece_noise_floor_tells_noise_from_bias():
    fair = _season()
    med, p90 = EV.ece_null(fair.p, fair.round_key, sims=100)
    assert 0.01 < med < p90 < 0.15
    ok = EV.calibration_check(fair, fair.p, min_rows=1000)
    assert ok['maps']['de_x']['ok'] and ok['maps']['de_x']['rounds'] == 300
    biased = _season(bias=0.15)
    bad = EV.calibration_check(biased, biased.p, min_rows=1000)
    assert bad['maps_over_noise_floor'] == ['de_x'] and not bad['ok']
    assert EV.calibration_check(fair, fair.p, min_rows=10 ** 6)['maps'] == {}  # too few rows: not judged


def test_gate_and_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(EV, 'MODELS', tmp_path)
    monkeypatch.setattr(EV, 'REGISTRY', tmp_path / 'registry.json')
    prod = {'pr_auc': 0.37, 'ece': 0.001}
    assert EV.gate({'pr_auc': 0.40, 'ece': 0.004}, prod, 'pr_auc', higher_is_better=True)['promote']
    assert not EV.gate({'pr_auc': 0.40, 'ece': 0.010}, prod, 'pr_auc', higher_is_better=True)['promote']  # ECE worse
    assert not EV.gate({'pr_auc': 0.36, 'ece': 0.001}, prod, 'pr_auc', higher_is_better=True)['promote']
    assert EV.gate({'log_loss': 0.44, 'ece': 0.01}, {'log_loss': 0.45, 'ece': 0.01}, 'log_loss')['promote']
    assert EV.gate({'pr_auc': 0.1, 'ece': 0.1}, None, 'pr_auc')['promote']
    default = tmp_path / 'm_v1'
    assert EV.production_dir('m', default) == default            # nothing registered
    (tmp_path / 'm_v2').mkdir()
    (tmp_path / 'm_v2' / 'meta.json').write_text('{}')
    EV.record('m', 'm_v2', {'id': 'x'}, {'promote': False, 'reason': 'not better'})
    assert EV.production_dir('m', default) == default
    EV.record('m', 'm_v2', {'id': 'y'}, {'promote': True, 'reason': 'better'})
    assert EV.production_dir('m', default) == tmp_path / 'm_v2'
    reg = json.loads((tmp_path / 'registry.json').read_text())
    assert [h['promoted'] for h in reg['m']['history']] == [False, True]
