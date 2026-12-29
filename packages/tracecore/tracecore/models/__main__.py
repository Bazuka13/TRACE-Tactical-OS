# tracecore/models/__main__.py
"""Train and evaluate the corpus models (time-based split by game build; the test set is only reported).

   python -m tracecore.models winprob train [--rebuild]   round win probability (M1)
   python -m tracecore.models threat train [--rebuild]    player threat v3: four heads, promotion gate (M2, M3)
   python -m tracecore.models threat dense                every-frame alert evaluation of production vs v3
   python -m tracecore.models <model> report              print the saved evaluation
"""
import argparse
import json
import sys
import time

import numpy as np
import pandas as pd

from tracecore.config import DATA
from tracecore.models import evaluate as EV
from tracecore.models import threat as TH
from tracecore.models import winprob as W

CACHE = DATA / 'model_data'


def choose_calibration(raw, y, groups, seed=42):
    """Isotonic calibration only if it helps on validation maps it was not fitted on.

    The validation matches are split in two by match; isotonic is fitted on one half and scored on
    the other (both ways). Returns (calibrator fitted on all validation, or None; the comparison)."""
    from sklearn.isotonic import IsotonicRegression
    from sklearn.metrics import log_loss
    raw, y, groups = np.asarray(raw), np.asarray(y), np.asarray(groups)
    ids = np.unique(groups)
    rng = np.random.default_rng(seed)
    a = np.isin(groups, rng.choice(ids, len(ids) // 2, replace=False))
    cross = np.empty_like(raw)
    for fit_m, score_m in ((a, ~a), (~a, a)):
        iso = IsotonicRegression(out_of_bounds='clip', y_min=1e-4, y_max=1 - 1e-4).fit(raw[fit_m], y[fit_m])
        cross[score_m] = iso.transform(raw[score_m])
    clip = lambda p: np.clip(p, 1e-4, 1 - 1e-4)  # noqa: E731
    cmp = {'val_log_loss_raw': round(float(log_loss(y, clip(raw))), 5),
           'val_log_loss_isotonic_crossfit': round(float(log_loss(y, clip(cross))), 5)}
    use = cmp['val_log_loss_isotonic_crossfit'] < cmp['val_log_loss_raw']
    cmp['calibration'] = 'isotonic' if use else 'none'
    cal = IsotonicRegression(out_of_bounds='clip', y_min=1e-4, y_max=1 - 1e-4).fit(raw, y) if use else None
    return cal, cmp


def _dataset(name, idx, build, rebuild):
    path = CACHE / ('%s_rows.parquet' % name)
    data = None
    if path.exists() and not rebuild:
        data = pd.read_parquet(path)
        if set(data.match_id) != set(idx.match_id):
            print('corpus changed since the cached dataset: rebuilding')
            data = None
    if data is None:
        data = build(idx)
        path.parent.mkdir(parents=True, exist_ok=True)
        data.to_parquet(path, index=False)
    return data.merge(idx[['match_id', 'map_name']], on='match_id')


def _split_sizes(idx, parts):
    return {'by': 'game build', 'train_below': W.SPLIT_BUILDS[0], 'test_from': W.SPLIT_BUILDS[1],
            'maps': {s: int((idx.split == s).sum()) for s in ('train', 'val', 'test')},
            'rows': {s: len(d) for s, d in zip(('train', 'val', 'test'), parts)}}


def _print(res):
    for k, v in res.items():
        extra = ''.join('  %s %.4f' % (n, v[n]) for n in ('pr_auc', 'precision_top5pct') if n in v)
        print('  %-40s log-loss %.4f  Brier %.4f  ECE %.4f  AUC %s%s' % (k, v['log_loss'], v['brier'], v['ece'], v['auc'], extra))


def _importance(booster, features):
    gain = booster.feature_importance('gain')
    return dict(sorted(zip(features, (gain / gain.sum()).round(4).tolist()), key=lambda kv: -kv[1]))


def _train(name, mod, build, fit, metric, baselines, rebuild):
    t0 = time.time()
    idx = W.corpus_index()
    data = _dataset('%s_v2' % name, idx, build, rebuild)
    tr, va, te = (data[data.split == s].reset_index(drop=True) for s in ('train', 'val', 'test'))
    print('%s: %d maps; rows train %d, val %d, test %d; positive rate %.3f' % (
        name, len(idx), len(tr), len(va), len(te), tr.y.mean()))
    booster = fit(tr, va)
    cal, cmp = choose_calibration(booster.predict(va[mod.FEATURES]), va.y, va.match_id)
    raw_te = booster.predict(te[mod.FEATURES])
    p_te = cal.transform(raw_te) if cal is not None else raw_te
    res = {k: metric(te.y, f(tr)(te)) for k, f in baselines.items()}
    res['lightgbm'] = metric(te.y, p_te)
    print('test set (newest game builds); calibration: %s' % cmp['calibration'])
    _print(res)
    check = None
    if name == 'winprob':
        check = EV.calibration_check(te.assign(round_key=te.match_id + '#' + te.round_num.astype(str)), p_te)
        print('calibration check: overall ECE %.4f (target %.2f); maps over their noise floor: %s' % (
            check['overall_ece'], EV.ECE_TARGET, check['maps_over_noise_floor'] or 'none'))
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    meta = {'model': name, 'version': mod.VERSION, 'id': '%s-%s' % (mod.VERSION, stamp.replace(':', '').replace('-', '')),
            'trained_at': stamp, 'label': mod.LABEL, 'features': mod.FEATURES,
            'split': _split_sizes(idx, (tr, va, te)), 'iterations': booster.best_iteration, 'params': mod.PARAMS,
            'calibration': cmp, 'chosen': 'lightgbm', 'test': res,
            'test_slices': EV.slices(te, p_te, metric), 'importance': _importance(booster, mod.FEATURES),
            'calibration_check': check}
    mod.save(booster, cal, meta)
    print('saved %s (%d trees, %.0f s)' % (mod.MODEL_DIR, booster.best_iteration, time.time() - t0))
    return meta


def train_winprob(rebuild=False):
    return _train('winprob', W, W.build_dataset, W.fit_booster, W.metrics, {
        'constant': lambda tr: (lambda d: np.full(len(d), tr.y.mean())),
        'alive-count table': W.alive_table,
        'logistic (alive, time, bomb)': W.baseline,
    }, rebuild)


def _platt(score_tr, y_tr):
    """1-D logistic on the logit of another model's score: a fair calibrated baseline for a new label."""
    from sklearn.linear_model import LogisticRegression
    lg = lambda s: np.log(np.clip(s, 1e-5, 1 - 1e-5) / (1 - np.clip(s, 1e-5, 1 - 1e-5)))[:, None]  # noqa: E731
    lr = LogisticRegression(max_iter=1000).fit(lg(np.asarray(score_tr)), y_tr)
    return lambda s: lr.predict_proba(lg(np.asarray(s)))[:, 1]


def train_threat(rebuild=False):
    """Threat v3: one LightGBM per head on the v3 features, baselines per head (base rate, logistic, the
    production model's 5 s death risk re-fitted to the label), then the promotion gate on the main head."""
    t0 = time.time()
    idx = W.corpus_index()
    data = _dataset('threat_v3', idx, TH.build_dataset, rebuild)
    tr, va, te = (data[data.split == s].reset_index(drop=True) for s in ('train', 'val', 'test'))
    del data
    print('threat v3: %d maps; rows train %d, val %d, test %d; rates %s' % (
        len(idx), len(tr), len(va), len(te), {h: round(float(tr[h].mean()), 4) for h in TH.HEADS}))
    prod = TH.load(TH.production_dir())
    prod_tr, prod_te = TH.predict(tr, prod), TH.predict(te, prod)
    boosters, cals, heads = {}, {}, {}
    for h in TH.HEADS:
        b = TH.fit(tr, va, label=h)
        cal, cmp = choose_calibration(b.predict(va[TH.FEATURES]), va[h], va.match_id)
        raw = b.predict(te[TH.FEATURES])
        p = cal.transform(raw) if cal is not None else raw
        res = {'base rate': EV.event_metrics(te[h], np.full(len(te), tr[h].mean())),
               'logistic (health, enemies, sight, distance)': EV.event_metrics(te[h], TH.baseline(tr, h)(te)),
               'production 5 s risk, re-fitted to this label': EV.event_metrics(te[h], _platt(prod_tr, tr[h])(prod_te)),
               'lightgbm v3': EV.event_metrics(te[h], p)}
        if h == 'y':
            res['production (%s)' % TH.model_id(prod)] = EV.event_metrics(te.y, prod_te)
        print('head %s (%s): %d trees, calibration %s (%.0f s)' % (h, TH.HEADS[h], b.best_iteration, cmp['calibration'], time.time() - t0))
        _print(res)
        boosters[h], cals[h] = b, cal
        heads[h] = {'label': TH.HEADS[h], 'iterations': b.best_iteration, 'calibration': cmp, 'test': res,
                    'importance': _importance(b, TH.FEATURES)}
        if h == 'y':
            heads[h]['test_slices'] = EV.slices(te, p, EV.event_metrics)
    main = heads['y']['test']
    decision = EV.gate(main['lightgbm v3'], main['production (%s)' % TH.model_id(prod)], 'pr_auc', higher_is_better=True)
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    meta = {'model': 'threat', 'version': TH.VERSION, 'id': '%s-%s' % (TH.VERSION, stamp.replace(':', '').replace('-', '')),
            'trained_at': stamp, 'label': TH.LABEL, 'features': TH.FEATURES, 'heads': heads,
            'split': _split_sizes(idx, (tr, va, te)), 'params': TH.PARAMS, 'iterations': boosters['y'].best_iteration,
            'calibration': heads['y']['calibration'], 'chosen': 'lightgbm v3', 'test': main,
            'test_slices': heads['y']['test_slices'], 'importance': heads['y']['importance'],
            'gate': decision, 'val_alert_threshold_5pct': round(float(np.quantile(
                (cals['y'].transform if cals['y'] is not None else (lambda x: x))(boosters['y'].predict(va[TH.FEATURES])), 0.95)), 4)}
    if cals['y'] is not None:
        print('note: the main head is calibrated; the other heads keep their raw output')
    TH.save(boosters['y'], cals['y'], meta, heads={h: b for h, b in boosters.items() if h != 'y'})
    entry = EV.record('threat', TH.MODEL_DIR.name, meta, decision)
    TH.load.cache_clear()
    TH.load_heads.cache_clear()
    print('gate: %s -> %s; production is %s (%.0f s)' % (decision['reason'], 'promoted' if decision['promote'] else 'kept',
                                                       entry['production'], time.time() - t0))
    return meta


def _deaths(kills):
    k = kills.dropna(subset=['victim_slot']).sort_values('tick')
    k = k.assign(slot=k.victim_slot.astype(int)).groupby(['round_num', 'slot'], as_index=False).first()
    return k[['round_num', 'slot', 'tick']]


def dense_threat(split='test', ring=0.15):
    """Every frame of every `split` match: PR-AUC of the 5 s head, and alerts at two thresholds per model
    (the share of player-frames that alerts on validation set to 5%, and the 15% danger ring), for the v2
    model and the v3 candidate. Also the share of deaths "not seen coming" (risk < SURPRISE 1 s before)."""
    from sklearn.metrics import average_precision_score
    t0 = time.time()
    idx = W.corpus_index()
    idx = idx[idx.split == split]
    models = {'v2': TH.load(TH.V2_DIR), 'v3': TH.load(TH.MODEL_DIR)}
    if any(m is None for m in models.values()):
        sys.exit('train both models first')
    va = pd.read_parquet(CACHE / 'threat_v3_rows.parquet', filters=[('split', '==', 'val')])
    thr = {k: float(np.quantile(TH.predict(va, m), 0.95)) for k, m in models.items()}
    del va
    ys, ps, counts, surprise = [], {k: [] for k in models}, {}, {k: [0, 0] for k in models}
    for i, r in enumerate(idx.itertuples(), 1):
        tb = TH.load_tables(r.match_id)
        rows = TH.player_features(tb, r.map_name, 1, labels=True)
        deaths = _deaths(tb['kills'])
        ys.append(rows.y.to_numpy(np.int8))
        for k, m in models.items():
            p = TH.predict(rows, m).astype(np.float32)
            ps[k].append(p)
            risk = rows[['round_num', 'tick', 'slot', 'clock_s']].assign(risk=p)
            for name, th in (('budget_5pct', thr[k]), ('ring_%d' % (ring * 100), ring)):
                counts.setdefault((k, name), []).append(EV.alert_counts(risk, deaths, th))
            d = TH.death_report(risk, tb['kills'])
            surprise[k][0] += int((d.risk_before < TH.SURPRISE).sum())
            surprise[k][1] += len(d)
        if i % 20 == 0:
            print('  %d/%d matches (%.0f s)' % (i, len(idx), time.time() - t0))
    y = np.concatenate(ys)
    out = {'split': split, 'matches': len(idx), 'player_frames': int(len(y)), 'base_rate': round(float(y.mean()), 4),
           'thresholds': {k: round(v, 4) for k, v in thr.items()}, 'models': {}}
    for k in models:
        p = np.concatenate(ps[k])
        out['models'][k] = {'id': TH.model_id(models[k]), 'pr_auc': round(float(average_precision_score(y, p)), 4),
                            'ece': round(EV.ece(y, p), 4),
                            'alerts': {name: EV.merge_alerts(c) for (m, name), c in counts.items() if m == k},
                            'not_seen_coming_pct': round(100 * surprise[k][0] / max(surprise[k][1], 1), 1)}
    print(json.dumps(out, indent=2))
    path = TH.MODEL_DIR / 'dense_eval.json'
    path.write_text(json.dumps(out, indent=2), encoding='utf-8')
    print('saved %s (%.0f s)' % (path, time.time() - t0))
    return out


def report(name):
    mod = W if name == 'winprob' else TH
    m = mod.load()
    if m is None:
        sys.exit('no model: run  python -m tracecore.models %s train' % name)
    print(json.dumps(m[2], indent=2))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(prog='python -m tracecore.models')
    ap.add_argument('model', choices=['winprob', 'threat'])
    ap.add_argument('action', choices=['train', 'report', 'dense'])
    ap.add_argument('--rebuild', action='store_true', help='recompute the feature dataset')
    a = ap.parse_args()
    if a.action == 'report':
        report(a.model)
    elif a.action == 'dense':
        dense_threat()
    else:
        (train_winprob if a.model == 'winprob' else train_threat)(a.rebuild)
