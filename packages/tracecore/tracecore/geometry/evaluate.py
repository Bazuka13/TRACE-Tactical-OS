# tracecore/geometry/evaluate.py
"""How well does each line-of-sight method agree with the game's own spotting signal?

Ground truth: the store's `spotted_by` bitmask (bit j set on player i = enemy j spots i).
Only living enemy pairs count. Each method predicts "observer j can see target i".
"""
import numpy as np
import pandas as pd

from tracecore.config import FEATS
from tracecore.parse import store
from tracecore.geometry import visibility as V

FOV_ANGLES = (45, 60, 90)


def _counts(pred, truth, mask):
    p, t = pred[mask], truth[mask]
    return {'tp': int((p & t).sum()), 'fp': int((p & ~t).sum()), 'fn': int((~p & t).sum()),
            'n': int(mask.sum()), 'pos': int(t.sum())}


def score(c):
    prec = c['tp'] / max(1, c['tp'] + c['fp'])
    rec = c['tp'] / max(1, c['tp'] + c['fn'])
    f1 = 2 * prec * rec / max(1e-12, prec + rec)
    return {'precision': round(prec, 4), 'recall': round(rec, 4), 'f1': round(f1, 4),
            'pairs': c['n'], 'spotted_pairs': c['pos']}


def evaluate_match(match_id, fov_angles=FOV_ANGLES):
    meta = store.load_meta(match_id)
    frames = store.load_table(match_id, 'frames')
    utility = store.load_table(match_id, 'utility')
    A, _ = V.match_visibility(frames, utility, meta['map_name'], fov_half_angle=V.FOV_DEFAULT)

    spotted = V.bits_to_matrix(A['spotted_by'])          # [f, target i, observer j]
    truth = spotted.transpose(0, 2, 1)                    # [f, observer, target]
    alive, side = A['alive'], A['side']
    mask = (side[:, :, None] != side[:, None, :]) & alive[:, :, None] & alive[:, None, :]

    methods = {'3d_geometry': A['geo'], '3d_geometry+smoke': A['los']}
    for ang in fov_angles:
        methods['3d+smoke+fov%d' % ang] = A['los'] & V.in_fov(A['eyes'], A['eyes'], A['yaw'], A['pitch'], ang)
    methods['sees_mask (default)'] = A['sees']  # 3D + smoke + FOV_DEFAULT + not blinded

    # the original 2D wall model (features.py), when its feature file exists for this match
    legacy = FEATS / (match_id + '_players.parquet')
    if legacy.exists():
        lf = pd.read_parquet(legacy, columns=['round_num', 'tick', 'slot', 'los_bits'])
        lf = lf.sort_values(['round_num', 'tick', 'slot'])
        key = pd.MultiIndex.from_arrays([A['round_num'], A['tick']])
        lk = pd.MultiIndex.from_arrays([lf.round_num.to_numpy()[::10], lf.tick.to_numpy()[::10]])
        if len(lk) == len(key) and (lk == key).all():
            methods['2d_walls+smoke (old)'] = V.bits_to_matrix(lf.los_bits.to_numpy().reshape(-1, 10))
    return {name: _counts(pred, truth, mask) for name, pred in methods.items()}


def evaluate(match_ids=None, log=print):
    match_ids = match_ids or store.list_matches()
    total = {}
    per_match = {}
    for mid in match_ids:
        res = evaluate_match(mid)
        per_match[mid] = {k: score(v) for k, v in res.items()}
        for k, c in res.items():
            t = total.setdefault(k, {'tp': 0, 'fp': 0, 'fn': 0, 'n': 0, 'pos': 0})
            for f in t:
                t[f] += c[f]
        log('%-46s %s' % (mid[:46], '  '.join('%s F1=%.3f' % (k, s['f1']) for k, s in per_match[mid].items()
                                                if k in ('sees_mask (default)', '2d_walls+smoke (old)'))))
    overall = {k: score(v) for k, v in total.items()}
    return {'overall': overall, 'per_match': per_match, 'matches': len(match_ids)}
