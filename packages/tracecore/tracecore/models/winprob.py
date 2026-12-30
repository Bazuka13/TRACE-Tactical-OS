# tracecore/models/winprob.py
"""Round win probability (M1 v2): P(T wins the round) from the state of both teams in one frame.

Features come straight from the v2 match store (frames, rounds, bomb), so every parsed match can be
scored: players alive, health, armour, equipment value, defuse kits, time left on the round clock or
the bomb timer, the bomb site and how far the nearest player of each side is from a planted bomb,
and the map.

Training uses a time-based split by game build (builds only go up with time): older builds train,
the next ones calibrate, the newest are the test set. See `python -m tracecore.models winprob --help`.
"""
import json
import time
from functools import lru_cache

import numpy as np
import pandas as pd

from tracecore.config import MODELS

VERSION = '2.0.0'
MODEL_DIR = MODELS / 'winprob_v2'
LABEL = 'T wins the round'
TICK_RATE = 64
ROUND_TIME_S = 115.0
BOMB_TIME_S = 40.0
MAPS = ['de_ancient', 'de_anubis', 'de_cache', 'de_dust2', 'de_inferno', 'de_mirage', 'de_nuke',
        'de_overpass', 'de_train', 'de_vertigo']
FEATURES = [
    't_alive', 'ct_alive', 'alive_diff',
    't_hp', 'ct_hp', 't_armor', 'ct_armor', 't_helmets', 'ct_helmets',
    't_equip', 'ct_equip', 'equip_share',
    'ct_kits',
    'clock_s', 'time_left', 'planted', 'site_b', 'bomb_dist_t', 'bomb_dist_ct',
    'map_code',
]
SPLIT_BUILDS = (14141, 14165)  # train < 14141 <= val < 14165 <= test


def _frames_wide(frames):
    """(ticks, 10 slots) arrays from the long frames table."""
    f = frames.sort_values(['tick', 'slot'])
    f = f[f.groupby('tick').slot.transform('size') == 10]
    n = len(f) // 10

    def a(col, dtype=float, fill=0):
        return pd.to_numeric(f[col], errors='coerce').fillna(fill).to_numpy(dtype).reshape(n, 10)

    return f.tick.to_numpy()[::10], f.round_num.to_numpy()[::10], {
        'side': a('side', int, -1), 'alive': a('is_alive', bool, False), 'hp': a('health'),
        'armor': a('armor'), 'helmet': a('has_helmet', bool, False), 'kit': a('has_defuser', bool, False),
        'equip': a('equip_value'), 'clock': f.round_clock_s.to_numpy(float)[::10],
        'x': a('x'), 'y': a('y'), 'z': a('z'),
    }


TEAM_FEATURES = ['t_alive', 'ct_alive', 'alive_diff', 't_hp', 'ct_hp', 't_armor', 'ct_armor', 't_helmets', 'ct_helmets',
                 't_equip', 'ct_equip', 'equip_share', 'ct_kits', 'bomb_dist_t', 'bomb_dist_ct']


def team_block(alive, side, hp, armor, helmet, kit, equip, bomb_d):
    """The features that depend on who is alive and in what state, from (frames, 10) arrays. bomb_d is each
    player's distance to the planted bomb (NaN before the plant)."""
    t_m, ct_m = alive & (side == 0), alive & (side == 1)
    o = {'t_alive': t_m.sum(1), 'ct_alive': ct_m.sum(1)}
    o['alive_diff'] = o['t_alive'] - o['ct_alive']
    o['t_hp'], o['ct_hp'] = (hp * t_m).sum(1), (hp * ct_m).sum(1)
    o['t_armor'], o['ct_armor'] = ((armor > 0) & t_m).sum(1), ((armor > 0) & ct_m).sum(1)
    o['t_helmets'], o['ct_helmets'] = (helmet & t_m).sum(1), (helmet & ct_m).sum(1)
    o['t_equip'], o['ct_equip'] = (equip * t_m).sum(1), (equip * ct_m).sum(1)
    tot = o['t_equip'] + o['ct_equip']
    o['equip_share'] = np.where(tot > 0, o['t_equip'] / np.where(tot > 0, tot, 1), 0.5)
    o['ct_kits'] = (kit & ct_m).sum(1)
    with np.errstate(invalid='ignore'):
        for c, m in (('bomb_dist_t', t_m), ('bomb_dist_ct', ct_m)):
            v = np.where(m, bomb_d, np.inf).min(1)
            o[c] = np.where(np.isfinite(v), v, np.nan)
    return o


def frame_state(tables, map_name):
    """(features, W, bomb_d): one feature row per frame (round_num, tick, FEATURES, y), the per-player arrays
    the team features came from (tracecore.models.wpa changes them to score what-if states) and each
    player's distance to the planted bomb."""
    ticks, rnd, W = _frames_wide(tables['frames'])
    if not len(ticks):
        return pd.DataFrame(columns=['round_num', 'tick', 'y'] + FEATURES), W, np.zeros((0, 10))
    rounds = tables['rounds'].set_index('round_num')
    out = pd.DataFrame({'round_num': rnd, 'tick': ticks})
    out['clock_s'] = W['clock']

    plant = pd.to_numeric(pd.Series(rnd).map(rounds['plant_tick']), errors='coerce').to_numpy(float)
    planted = np.isfinite(plant) & (ticks >= np.nan_to_num(plant, nan=np.inf))
    out['planted'] = planted.astype(int)
    out['time_left'] = np.where(planted, BOMB_TIME_S - (ticks - np.nan_to_num(plant)) / TICK_RATE,
                                ROUND_TIME_S - out.clock_s).clip(-5, ROUND_TIME_S)
    site = pd.Series(rnd).map(rounds['plant_site']).astype('string').fillna('')
    out['site_b'] = np.where(planted, (site.str.upper() == 'B').astype(int), -1)

    # where the bomb lies: the planter's position at the plant tick
    bx = np.full(len(ticks), np.nan)
    by, bz = bx.copy(), bx.copy()
    bomb = tables.get('bomb')
    if bomb is not None and len(bomb):
        for ev in bomb[bomb.event == 'plant'].itertuples():
            if pd.isna(ev.slot):
                continue
            rows = np.flatnonzero(rnd == ev.round_num)
            if not len(rows):
                continue
            at = rows[min(np.searchsorted(ticks[rows], ev.tick), len(rows) - 1)]
            s = int(ev.slot)
            sel = rows[ticks[rows] >= ev.tick]
            bx[sel], by[sel], bz[sel] = W['x'][at, s], W['y'][at, s], W['z'][at, s]
    bomb_d = np.sqrt((W['x'] - bx[:, None]) ** 2 + (W['y'] - by[:, None]) ** 2 + (W['z'] - bz[:, None]) ** 2)
    bomb_d = np.where(planted[:, None], bomb_d, np.nan)
    for c, v in team_block(W['alive'], W['side'], W['hp'], W['armor'], W['helmet'], W['kit'], W['equip'], bomb_d).items():
        out[c] = v
    out['map_code'] = MAPS.index(map_name) if map_name in MAPS else -1
    out['y'] = pd.Series(rnd).map(rounds['winner_side']).eq(0).astype(int).to_numpy()
    return out[['round_num', 'tick'] + FEATURES + ['y']], W, bomb_d


def frame_features(tables, map_name):
    """One row per frame: round_num, tick, the FEATURES and y (1 = T won the round)."""
    return frame_state(tables, map_name)[0]


# ---- training data ------------------------------------------------------------------------------
def corpus_index():
    """Corpus matches with their game build and split (train / val / test), duplicates left out."""
    from tracecore.analytics import scouting
    from tracecore.corpus import manifest as M
    ok = set(scouting.corpus_matches())
    df = M.load(M.MANIFEST)
    df = df[df.match_id.isin(ok)][['match_id', 'map_name', 'event', 'series', 'patch_version']].copy()
    df['build'] = pd.to_numeric(df.patch_version, errors='coerce').fillna(0).astype(int)
    lo, hi = SPLIT_BUILDS
    df['split'] = np.where(df.build < lo, 'train', np.where(df.build < hi, 'val', 'test'))
    return df.reset_index(drop=True)


TABLES = ('frames', 'rounds', 'bomb')


def load_tables(match_id):
    from tracecore.parse import store
    out = {}
    for t in TABLES:
        try:
            out[t] = store.load_table(match_id, t)
        except Exception:  # noqa: BLE001  (bomb may be missing on odd stores)
            if t != 'bomb':
                raise
    return out


def build_dataset(index, every=5, log=print):
    """Feature rows for every match in `index` (one frame in `every`, ~2 per second)."""
    parts, t0 = [], time.time()
    for i, r in enumerate(index.itertuples(), 1):
        try:
            f = frame_features(load_tables(r.match_id), r.map_name)
        except Exception as e:  # noqa: BLE001
            log('  skip %s: %s' % (r.match_id[:60], e))
            continue
        f = f[f.groupby('round_num').cumcount() % every == 0]
        f.insert(0, 'match_id', r.match_id)
        f['split'] = r.split
        parts.append(f)
        if i % 50 == 0:
            log('  %d/%d matches (%.0f s)' % (i, len(index), time.time() - t0))
    return pd.concat(parts, ignore_index=True)


# ---- metrics ------------------------------------------------------------------------------------
def ece(y, p, bins=10):
    """Expected calibration error: when the model says 70%, does it happen about 70% of the time?"""
    y, p = np.asarray(y, float), np.asarray(p, float)
    idx = np.clip((p * bins).astype(int), 0, bins - 1)
    return float(sum((idx == b).mean() * abs(y[idx == b].mean() - p[idx == b].mean())
                     for b in range(bins) if (idx == b).any()))


def metrics(y, p):
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return {'log_loss': round(float(log_loss(y, p, labels=[0, 1])), 4),
            'brier': round(float(brier_score_loss(y, p)), 4),
            'ece': round(ece(y, p), 4),
            'auc': round(float(roc_auc_score(y, p)), 4) if len(set(y)) > 1 else None,
            'rows': int(len(y))}


# ---- model --------------------------------------------------------------------------------------
# chosen on the validation split (log-loss 0.4510 vs 0.4561 for the first settings); more players,
# health or equipment on a side can never lower that side's chance (monotone constraints)
MONOTONE = {'t_alive': 1, 'ct_alive': -1, 'alive_diff': 1, 't_hp': 1, 'ct_hp': -1, 't_equip': 1, 'ct_equip': -1,
            'equip_share': 1, 'ct_kits': -1}
PARAMS = dict(objective='binary', metric='binary_logloss', num_leaves=31, learning_rate=0.03,
              feature_fraction=0.9, bagging_fraction=0.8, bagging_freq=1, min_child_samples=2000,
              lambda_l2=1.0, monotone_constraints=[MONOTONE.get(f, 0) for f in FEATURES], seed=42, verbose=-1)


def fit_booster(train, val, params=PARAMS):
    """LightGBM with early stopping on the validation split."""
    import lightgbm as lgb
    dtr = lgb.Dataset(train[FEATURES], train.y, categorical_feature=['map_code'], free_raw_data=False)
    dva = lgb.Dataset(val[FEATURES], val.y, reference=dtr)
    return lgb.train(params, dtr, 3000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])


def baseline(train):
    """Logistic regression on players alive, time left and the bomb (the classic simple model)."""
    from sklearn.linear_model import LogisticRegression
    cols = ['t_alive', 'ct_alive', 'alive_diff', 'time_left', 'planted']
    lr = LogisticRegression(max_iter=1000).fit(train[cols], train.y)
    return lambda d: lr.predict_proba(d[cols])[:, 1]


def alive_table(train):
    """Lookup baseline: how often T won from each (T alive, CT alive, bomb planted) state in training."""
    keys = ['t_alive', 'ct_alive', 'planted']
    g = train.groupby(keys).y.agg(['sum', 'count'])
    rate = ((g['sum'] + 1) / (g['count'] + 2)).rename('p')  # +1/+2 keeps unseen states near 50%
    return lambda d: d[keys].merge(rate, left_on=keys, right_index=True, how='left').p.fillna(0.5).to_numpy()


def save(booster, cal, meta, out=MODEL_DIR):
    import joblib
    out.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(out / 'model.txt'))
    joblib.dump(cal, out / 'calibrator.joblib')
    (out / 'meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')


@lru_cache(maxsize=1)
def load(path=MODEL_DIR):
    """(booster, calibrator, meta), or None when the model has not been trained."""
    import joblib
    import lightgbm as lgb
    if not (path / 'model.txt').exists():
        return None
    meta = json.loads((path / 'meta.json').read_text(encoding='utf-8'))
    return lgb.Booster(model_file=str(path / 'model.txt')), joblib.load(path / 'calibrator.joblib'), meta


def model_id(model):
    """Names one trained model: a series saved with another id is recomputed."""
    meta = model[2]
    return str(meta.get('id') or meta.get('version'))


def predict(feats, model=None):
    model = model or load()
    if model is None:
        raise FileNotFoundError('win probability model not trained (python -m tracecore.models winprob train)')
    booster, cal, _ = model
    raw = booster.predict(feats[FEATURES])
    return cal.transform(raw) if cal is not None else raw


# ---- per-match output ---------------------------------------------------------------------------
def match_series(tables, map_name, model=None, step_s=0.5):
    """P(T wins) through every round: rows round_num, tick, t (seconds since freeze end), p_t."""
    f = frame_features(tables, map_name)
    if f.empty:
        return pd.DataFrame(columns=['round_num', 'tick', 't', 'p_t'])
    f['p_t'] = predict(f, model)
    f['t'] = f.clock_s.round(2)
    # thin to about step_s apart, keeping each round's first and last frame
    keep = (f.groupby('round_num').t.transform(lambda s: (s // step_s).diff().fillna(1) != 0)
            | f.round_num.ne(f.round_num.shift(-1)))
    s = f[keep][['round_num', 'tick', 't', 'p_t']].reset_index(drop=True)
    s['p_t'] = s.p_t.round(4)
    return s


def kill_swings(series, kills):
    """Each kill with the T win probability just before and just after it (the swing it caused)."""
    if series.empty or kills is None or kills.empty:
        return pd.DataFrame(columns=['round_num', 'tick', 't', 'attacker_slot', 'victim_slot', 'p_before', 'p_after', 'swing'])
    post = kills['post_round'].fillna(False).astype(bool) if 'post_round' in kills else pd.Series(False, index=kills.index)
    out = []
    for r, g in series.groupby('round_num'):
        ks = kills[(kills.round_num == r) & ~post]
        ticks, p, ts = g.tick.to_numpy(), g.p_t.to_numpy(), g.t.to_numpy()
        for k in ks.itertuples():
            i = np.searchsorted(ticks, k.tick, side='right') - 1
            j = np.searchsorted(ticks, k.tick + TICK_RATE // 2, side='left')  # first point >= 0.5 s after
            if i < 0 or j >= len(ticks) or pd.isna(k.victim_slot):
                continue
            out.append({'round_num': int(r), 'tick': int(k.tick), 't': round(float(ts[i] + (k.tick - ticks[i]) / TICK_RATE), 2),
                        'attacker_slot': None if pd.isna(k.attacker_slot) else int(k.attacker_slot),
                        'victim_slot': int(k.victim_slot), 'p_before': float(p[i]), 'p_after': float(p[j])})
    d = pd.DataFrame(out)
    if len(d):
        d['swing'] = (d.p_after - d.p_before).round(4)
    return d
