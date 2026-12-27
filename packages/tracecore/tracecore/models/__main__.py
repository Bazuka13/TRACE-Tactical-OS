# tracecore/models/__main__.py
"""Train and evaluate the corpus models (time-based split by game build; the test set is only reported).

   python -m tracecore.models winprob train [--rebuild]   round win probability (M1)
   python -m tracecore.models threat train [--rebuild]    player death risk in the next 5 s (M2 baseline)
   python -m tracecore.models <model> report              print the saved evaluation
"""
import argparse
import json
import sys
import time

import numpy as np
import pandas as pd

from tracecore.config import DATA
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
    path = CACHE / ('%s_v2_rows.parquet' % name)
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


def _slices(d, p, metric):
    """Metrics on parts of the test set: by map and by time in the round (after the plant on its own)."""
    p = pd.Series(np.asarray(p), index=d.index)
    out = {'by_map': {m: metric(g.y, p[g.index]) for m, g in d.groupby('map_name')}, 'by_phase': {}}
    phase = np.where(d.planted == 1, 'post_plant', np.where(d.clock_s < 30, '0-30 s', np.where(d.clock_s < 60, '30-60 s', '60 s+')))
    for ph in ('0-30 s', '30-60 s', '60 s+', 'post_plant'):
        g = d[phase == ph]
        if len(g) and g.y.nunique() > 1:
            out['by_phase'][ph] = metric(g.y, p[g.index])
    return out


def _train(name, mod, build, fit, metric, baselines, rebuild):
    t0 = time.time()
    idx = W.corpus_index()
    data = _dataset(name, idx, build, rebuild)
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
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    meta = {'model': name, 'version': mod.VERSION, 'id': '%s-%s' % (mod.VERSION, stamp.replace(':', '').replace('-', '')),
            'trained_at': stamp, 'label': mod.LABEL, 'features': mod.FEATURES,
            'split': _split_sizes(idx, (tr, va, te)), 'iterations': booster.best_iteration, 'params': mod.PARAMS,
            'calibration': cmp, 'chosen': 'lightgbm', 'test': res,
            'test_slices': _slices(te, p_te, metric), 'importance': _importance(booster, mod.FEATURES)}
    mod.save(booster, cal, meta)
    print('saved %s (%d trees, %.0f s)' % (mod.MODEL_DIR, booster.best_iteration, time.time() - t0))
    return meta


def train_winprob(rebuild=False):
    return _train('winprob', W, W.build_dataset, W.fit_booster, W.metrics, {
        'constant': lambda tr: (lambda d: np.full(len(d), tr.y.mean())),
        'alive-count table': W.alive_table,
        'logistic (alive, time, bomb)': W.baseline,
    }, rebuild)


def train_threat(rebuild=False):
    return _train('threat', TH, TH.build_dataset, TH.fit, TH.metrics, {
        'base rate': lambda tr: (lambda d: np.full(len(d), tr.y.mean())),
        'logistic (health, enemies, sight, distance)': TH.baseline,
    }, rebuild)


def report(name):
    mod = W if name == 'winprob' else TH
    m = mod.load()
    if m is None:
        sys.exit('no model: run  python -m tracecore.models %s train' % name)
    print(json.dumps(m[2], indent=2))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(prog='python -m tracecore.models')
    ap.add_argument('model', choices=['winprob', 'threat'])
    ap.add_argument('action', choices=['train', 'report'])
    ap.add_argument('--rebuild', action='store_true', help='recompute the feature dataset')
    a = ap.parse_args()
    if a.action == 'report':
        report(a.model)
    else:
        (train_winprob if a.model == 'winprob' else train_threat)(a.rebuild)
