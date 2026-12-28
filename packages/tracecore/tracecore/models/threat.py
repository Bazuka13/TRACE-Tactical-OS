# tracecore/models/threat.py
"""Player threat (M2, M3): for every living player in every frame, the chance of
- dying within the next 5 s (the main head, shown as danger rings and used for "not seen coming"),
- dying within 2 s, losing 25+ health within 2 s, and
- dying within 5 s to an attacker the player did not have in view in the last second (an ambush, M3).

Features come from the v2 store and the 3D visibility masks: who has a clear line to whom, who has whom in
their view cone, who the game says spots whom, distances in 3D, health, armour, weapons, team state, time
and the bomb. v3 adds aim angles (how close an enemy's crosshair is to the player, and the player's to the
enemy) and the last seconds (enemy sight in the last second, time since an enemy last had a line, closing
speed, recent team deaths, health lost in 5 s). Same time-based split by game build as the win model
(tracecore.models.winprob). The production model is the one models/registry.json names (threat_v2 until
a candidate passes the promotion gate in tracecore.models.evaluate).
"""
import json
import time
from functools import lru_cache

import numpy as np
import pandas as pd

from tracecore.config import MODELS
from tracecore.models import winprob as WP

VERSION = '3.0.0'
MODEL_DIR = MODELS / 'threat_v3'   # where training writes
V2_DIR = MODELS / 'threat_v2'      # production until the registry names another
HORIZON_S = 5.0
LABEL = 'player dies within 5 s'
HEADS = {'y': 'dies within 5 s', 'y2': 'dies within 2 s', 'dmg2': 'loses 25+ health within 2 s (or dies)',
         'amb': 'dies within 5 s to an attacker not in view in the last second'}
TICK_RATE = 64

SNIPERS = {'AWP', 'SSG 08', 'SCAR-20', 'G3SG1'}
RIFLES = {'AK-47', 'M4A1-S', 'M4A4', 'FAMAS', 'Galil AR', 'AUG', 'SG 553'}
SMGS = {'MAC-10', 'MP9', 'MP7', 'MP5-SD', 'UMP-45', 'P90', 'PP-Bizon'}
HEAVY = {'Nova', 'XM1014', 'MAG-7', 'Sawed-Off', 'M249', 'Negev'}
PISTOLS = {'Glock-18', 'USP-S', 'P2000', 'P250', 'Five-SeveN', 'Tec-9', 'CZ75-Auto', 'Desert Eagle',
           'Dual Berettas', 'R8 Revolver'}
GRENADES = {'Smoke Grenade', 'Flashbang', 'High Explosive Grenade', 'Molotov', 'Incendiary Grenade',
            'Decoy Grenade'}
# active weapon: 0 knife, 1 pistol, 2 smg, 3 rifle, 4 sniper, 5 heavy, 6 grenade, 7 bomb, 8 other
ACTIVE_CLASS = {**{w: 1 for w in PISTOLS}, **{w: 2 for w in SMGS}, **{w: 3 for w in RIFLES},
                **{w: 4 for w in SNIPERS}, **{w: 5 for w in HEAVY}, **{w: 6 for w in GRENADES},
                'C4 Explosive': 7, 'Zeus x27': 8}
# best gun carried: 0 none, 1 pistol, 2 smg / shotgun, 3 rifle, 4 sniper
CARRY_CLASS = {**{w: 1 for w in PISTOLS}, **{w: 2 for w in SMGS | HEAVY}, **{w: 3 for w in RIFLES},
               **{w: 4 for w in SNIPERS}}

FEATURES = [
    'side', 'hp', 'has_armor', 'helmet', 'kit', 'equip', 'weapon_active', 'weapon_best',
    'scoped', 'ducking', 'walking', 'defusing', 'flashed', 'speed', 'hp_lost_2s',
    'mates_alive', 'enemies_alive', 'mates_equip', 'enemies_equip',
    'enemy_los', 'enemy_seeing_me', 'enemy_i_see', 'enemy_unseen_seeing_me', 'spotted_by_enemies',
    'mate_los', 'nearest_enemy', 'nearest_mate', 'enemies_1000', 'mates_800',
    'clock_s', 'time_left', 'planted', 'bomb_dist', 'map_code',
]
FEATURES_V2 = list(FEATURES)
FEATURES = FEATURES_V2 + [
    'enemy_aim_err', 'enemy_aim_10', 'my_aim_err', 'enemy_sniper_los', 'enemy_los_1s', 'since_enemy_los',
    'closing_speed', 'mates_died_5s', 'enemies_died_5s', 'hp_lost_5s',
]
CATEGORICAL = ['weapon_active', 'map_code']
AIM_CLOSE = 10.0   # degrees: an enemy's crosshair this close to the player counts as aiming at them


def _bits(a):
    """(F, 10) bitmasks -> (F, 10, 10) booleans: [frame, i, j] = bit j of player i."""
    return ((a[:, :, None] >> np.arange(10)) & 1).astype(bool)


def _wide(frames, visibility):
    f = frames.sort_values(['tick', 'slot'])
    f = f[f.groupby('tick').slot.transform('size') == 10].reset_index(drop=True)
    n = len(f) // 10

    def a(col, dtype=float, fill=0):
        if col not in f:
            return np.full((n, 10), fill, dtype=dtype)
        return pd.to_numeric(f[col], errors='coerce').fillna(fill).to_numpy(dtype).reshape(n, 10)

    W = {'tick': f.tick.to_numpy()[::10], 'round_num': f.round_num.to_numpy()[::10],
         'clock': f.round_clock_s.to_numpy(float)[::10]}
    for col, dtype, fill in (('side', int, -1), ('is_alive', bool, False), ('health', float, 0), ('armor', float, 0),
                             ('has_helmet', bool, False), ('has_defuser', bool, False), ('equip_value', float, 0),
                             ('x', float, 0), ('y', float, 0), ('z', float, 0), ('is_scoped', bool, False),
                             ('is_ducking', bool, False), ('is_walking', bool, False), ('is_defusing', bool, False),
                             ('flash_duration', float, 0), ('yaw', float, 0), ('pitch', float, 0)):
        W[col] = a(col, dtype, fill)
    W['weapon_active'] = f.weapon.map(ACTIVE_CLASS).fillna(0).to_numpy(int).reshape(n, 10)
    # best gun carried; the store keeps the inventory as 'Knife|Glock-18|C4 Explosive'
    codes, uniq = pd.factorize(f['inventory'] if 'inventory' in f else pd.Series([''] * len(f)))
    best = np.array([max((CARRY_CLASS.get(w, 0) for w in str(u).split('|')), default=0) for u in uniq] + [0])
    W['weapon_best'] = best[codes].reshape(n, 10)  # code -1 (missing) -> the trailing 0

    z = np.zeros((n, 10), np.int64)
    W['los'], W['sees'], W['spotted'] = z, z, z
    if visibility is not None and len(visibility):
        v = f[['tick', 'slot']].merge(visibility[['tick', 'slot', 'los_mask', 'sees_mask', 'spotted_by']],
                                      on=['tick', 'slot'], how='left').fillna(0)
        W['los'] = v.los_mask.to_numpy(np.int64).reshape(n, 10)
        W['sees'] = v.sees_mask.to_numpy(np.int64).reshape(n, 10)
        W['spotted'] = v.spotted_by.to_numpy(np.int64).reshape(n, 10)
    return W


def _round_bounds(rnd):
    """Index of the first and last frame of each frame's round (frames sorted by tick)."""
    n = len(rnd)
    new = np.r_[True, rnd[1:] != rnd[:-1]]
    start = np.maximum.accumulate(np.where(new, np.arange(n), 0))
    end_new = np.r_[rnd[1:] != rnd[:-1], True]
    end = np.minimum.accumulate(np.where(end_new, np.arange(n), n - 1)[::-1])[::-1]
    return start, end


def _aim(W, pos):
    """[f, i, j]: degrees between player i's view direction and the line from i's eyes to j's chest."""
    from tracecore.geometry import visibility as VIS
    eyes, chest = pos.copy(), pos.copy()
    eyes[..., 2] += VIS.eye_heights(W['is_ducking'])
    chest[..., 2] += VIS.CHEST
    v = VIS.view_dirs(W['yaw'], W['pitch'])
    d = chest[:, None, :, :] - eyes[:, :, None, :]
    cos = (d * v[:, :, None, :]).sum(-1) / (np.linalg.norm(d, axis=-1) + 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1))).astype(np.float32)


def _labels(W, kills, alive, start, end):
    """(F, 10) labels from exact event times: y (dies within 5 s), y2, dmg2, amb (see HEADS)."""
    n = len(W['tick'])
    tick, rnd = W['tick'], W['round_num']
    death_tick = np.full((n, 10), np.nan)
    ambush = np.zeros((n, 10), bool)
    if kills is not None and len(kills):
        k = kills.dropna(subset=['victim_slot']).sort_values('tick')
        k = k.assign(slot=k.victim_slot.astype(int)).groupby(['round_num', 'slot'], as_index=False).first()
        sees = W['sees']
        for x in k.itertuples():
            rows = np.flatnonzero(rnd == x.round_num)
            if not len(rows):
                continue
            death_tick[rows, x.slot] = x.tick
            a = getattr(x, 'attacker_slot', None)
            if a is None or pd.isna(a) or int(a) == x.slot or not 0 <= int(a) < 10:
                continue  # the world, the bomb or a fall: not an ambush
            last = rows[(tick[rows] >= x.tick - TICK_RATE) & (tick[rows] <= x.tick)]
            ambush[rows, x.slot] = len(last) > 0 and not ((sees[last, x.slot] >> int(a)) & 1).any()
    dt = (death_tick - tick[:, None]) / TICK_RATE
    y = (dt > 0) & (dt <= HORIZON_S)
    y2 = (dt > 0) & (dt <= 2.0)
    # lowest health in the next 2 s of the same round (frames are 6 ticks apart; dead players have 0)
    H = np.where(alive, W['health'], 0.0)
    low = H.copy()
    for k in range(1, 2 * TICK_RATE // 6 + 1):
        j = np.minimum(np.arange(n) + k, end)
        ok = (tick[j] - tick) <= 2 * TICK_RATE
        low = np.where(ok[:, None], np.minimum(low, H[j]), low)
    dmg2 = ((H - low) >= 25) | y2
    return {'y': y, 'y2': y2, 'dmg2': dmg2, 'amb': y & ambush}


def player_features(tables, map_name, every=1, labels=False):
    """One row per living player per frame (one frame in `every`): round_num, tick, slot, FEATURES, and the
    HEADS labels when `labels` (from exact event times on every frame, before thinning)."""
    frames = tables['frames']
    W = _wide(frames, tables.get('visibility'))
    n = len(W['tick'])
    if not n:
        return pd.DataFrame(columns=['round_num', 'tick', 'slot'] + FEATURES + (list(HEADS) if labels else []))
    alive, side = W['is_alive'], W['side']
    pos = np.stack([W['x'], W['y'], W['z']], -1)
    D = np.linalg.norm(pos[:, :, None] - pos[:, None, :], axis=-1)
    both = alive[:, :, None] & alive[:, None, :]
    eye = np.eye(10, dtype=bool)[None]
    E = both & (side[:, :, None] != side[:, None, :])
    M = both & (side[:, :, None] == side[:, None, :]) & ~eye
    los, sees, spotted = _bits(W['los']), _bits(W['sees']), _bits(W['spotted'])
    los_any = los | los.transpose(0, 2, 1)
    seen_by = sees.transpose(0, 2, 1)  # [f, i, j]: j has i in view

    # team state and bomb, shared with the win model (T is side 0)
    team = WP.frame_features({k: tables[k] for k in ('frames', 'rounds') if k in tables} | {'bomb': tables.get('bomb')}, map_name)
    team = team.set_index('tick').reindex(W['tick'])
    t_alive, ct_alive = team.t_alive.to_numpy(), team.ct_alive.to_numpy()
    t_equip, ct_equip = team.t_equip.to_numpy(), team.ct_equip.to_numpy()
    is_t = side == 0

    # speed and health lost in the last 2 s, inside each round
    rnd = W['round_num']
    dt = np.diff(W['tick'], prepend=W['tick'][0]) / TICK_RATE
    same = np.r_[False, rnd[1:] == rnd[:-1]]
    step = np.where(same[:, None], np.hypot(*(np.diff(pos[:, :, :2], axis=0, prepend=pos[:1, :, :2]).transpose(2, 0, 1))), 0)
    speed = np.where(same[:, None] & (dt[:, None] > 0), step / np.maximum(dt[:, None], 1e-6), 0).clip(0, 400)
    lag = 21  # frames in about 2 s
    hp_prev = np.vstack([np.repeat(W['health'][:1], lag, 0), W['health'][:-lag]])[:n] if n > lag else W['health'].copy()
    rnd_prev = np.r_[np.repeat(rnd[:1], lag), rnd[:-lag]][:n] if n > lag else rnd.copy()
    hp_lost = np.where((rnd_prev == rnd)[:, None], (hp_prev - W['health']).clip(0, 100), 0)

    # bomb position (as in the win model) -> distance of this player to it
    bomb_d = np.full((n, 10), np.nan)
    planted = team.planted.to_numpy() == 1
    bomb = tables.get('bomb')
    if bomb is not None and len(bomb) and planted.any():
        for ev in bomb[bomb.event == 'plant'].itertuples():
            if pd.isna(ev.slot):
                continue
            rows = np.flatnonzero((rnd == ev.round_num) & (W['tick'] >= ev.tick))
            if not len(rows):
                continue
            bp = pos[rows[0], int(ev.slot)]
            bomb_d[rows] = np.linalg.norm(pos[rows] - bp, axis=-1)

    def inf_min(m):
        return np.where(m, D, np.inf).min(-1)

    # v3: aim angles and the last seconds (frames are 6 ticks apart: about 11 a second)
    start, end = _round_bounds(rnd)
    back = lambda k: np.maximum(np.arange(n) - k, start)  # noqa: E731  (k frames back, not before the round)
    ang = _aim(W, pos)
    seen_line = los_any & E
    enemy_aim = np.where(seen_line, ang.transpose(0, 2, 1), np.inf)  # [f, i, j]: j's aim off i
    my_aim = np.where(seen_line, ang, np.inf)
    e_los = seen_line.sum(-1)
    e_los_1s = e_los.copy()
    for k in range(1, 11):
        e_los_1s = np.maximum(e_los_1s, e_los[back(k)])
    last = np.maximum.accumulate(np.where(e_los > 0, np.arange(n)[:, None], -1), axis=0)
    seen_this_round = last >= start[:, None]
    since = np.where(seen_this_round, (W['tick'][:, None] - W['tick'][np.maximum(last, 0)]) / TICK_RATE,
                     W['clock'][:, None]).clip(0, 60)
    near = inf_min(E)
    near_1s = near[back(11)]
    with np.errstate(invalid='ignore'):
        closing = np.where(np.isfinite(near) & np.isfinite(near_1s), near - near_1s, np.nan)
    my_alive = np.where(is_t, t_alive[:, None], ct_alive[:, None])
    their_alive = np.where(is_t, ct_alive[:, None], t_alive[:, None])
    b5 = back(53)
    sniper = (W['weapon_active'] == 4)[:, None, :]
    fin = lambda a: np.where(np.isfinite(a), a, np.nan)  # noqa: E731

    feats = {
        'side': side, 'hp': W['health'], 'has_armor': (W['armor'] > 0).astype(int), 'helmet': W['has_helmet'].astype(int),
        'kit': W['has_defuser'].astype(int), 'equip': W['equip_value'], 'weapon_active': W['weapon_active'],
        'weapon_best': W['weapon_best'], 'scoped': W['is_scoped'].astype(int), 'ducking': W['is_ducking'].astype(int),
        'walking': W['is_walking'].astype(int), 'defusing': W['is_defusing'].astype(int),
        'flashed': W['flash_duration'].clip(0, 5), 'speed': speed, 'hp_lost_2s': hp_lost,
        'mates_alive': np.where(is_t, t_alive[:, None], ct_alive[:, None]) - 1,
        'enemies_alive': np.where(is_t, ct_alive[:, None], t_alive[:, None]),
        'mates_equip': np.where(is_t, t_equip[:, None], ct_equip[:, None]) - W['equip_value'],
        'enemies_equip': np.where(is_t, ct_equip[:, None], t_equip[:, None]),
        'enemy_los': (los_any & E).sum(-1), 'enemy_seeing_me': (seen_by & E).sum(-1),
        'enemy_i_see': (sees & E).sum(-1), 'enemy_unseen_seeing_me': (seen_by & ~sees & E).sum(-1),
        'spotted_by_enemies': (spotted & E).sum(-1), 'mate_los': (los_any & M).sum(-1),
        'nearest_enemy': inf_min(E), 'nearest_mate': inf_min(M),
        'enemies_1000': (E & (D < 1000)).sum(-1), 'mates_800': (M & (D < 800)).sum(-1),
        'clock_s': np.repeat(W['clock'][:, None], 10, 1), 'time_left': np.repeat(team.time_left.to_numpy()[:, None], 10, 1),
        'planted': np.repeat(planted[:, None].astype(int), 10, 1), 'bomb_dist': bomb_d,
        'map_code': np.full((n, 10), WP.MAPS.index(map_name) if map_name in WP.MAPS else -1),
        'enemy_aim_err': fin(enemy_aim.min(-1)), 'enemy_aim_10': (enemy_aim < AIM_CLOSE).sum(-1),
        'my_aim_err': fin(my_aim.min(-1)), 'enemy_sniper_los': (seen_line & sniper).sum(-1),
        'enemy_los_1s': e_los_1s, 'since_enemy_los': since, 'closing_speed': closing,
        'mates_died_5s': (my_alive[b5] - my_alive).clip(0, None), 'enemies_died_5s': (their_alive[b5] - their_alive).clip(0, None),
        'hp_lost_5s': (W['health'][b5] - W['health']).clip(0, 100),
    }
    keep = np.zeros(n, bool)
    keep[np.flatnonzero(pd.Series(rnd).groupby(rnd).cumcount().to_numpy() % every == 0)] = True
    sel = keep[:, None] & alive
    fi, si = np.nonzero(sel)
    out = pd.DataFrame({'round_num': rnd[fi], 'tick': W['tick'][fi], 'slot': si})
    for k in FEATURES:
        v = np.asarray(feats[k], dtype=float)[fi, si]
        out[k] = np.where(np.isfinite(v), v, np.nan).astype(np.float32)
    if labels:
        for k, v in _labels(W, tables.get('kills'), alive, start, end).items():
            out[k] = v[fi, si].astype(np.int8)
    return out


def add_labels(rows, kills, horizon_s=HORIZON_S):
    """y = 1 when the player dies within horizon_s after the frame (any cause the game records as a kill)."""
    rows = rows.copy()
    rows['y'] = 0
    if kills is None or kills.empty:
        return rows
    k = kills.dropna(subset=['victim_slot'])
    death = (k.assign(slot=k.victim_slot.astype(int)).groupby(['round_num', 'slot']).tick.min()
             .rename('death_tick').reset_index())
    d = rows[['round_num', 'slot']].merge(death, on=['round_num', 'slot'], how='left').death_tick.to_numpy(float)
    dt = (d - rows.tick.to_numpy()) / TICK_RATE
    rows['y'] = ((dt > 0) & (dt <= horizon_s)).astype(int)
    return rows


TABLES = ('frames', 'rounds', 'bomb', 'kills', 'visibility')


def load_tables(match_id):
    from tracecore.parse import store
    out = {}
    for t in TABLES:
        try:
            out[t] = store.load_table(match_id, t)
        except Exception:  # noqa: BLE001
            if t in ('frames', 'rounds'):
                raise
    return out


def build_dataset(index, every=10, log=print):
    """Rows at one frame in `every` (about one a second) with every HEADS label."""
    parts, t0 = [], time.time()
    for i, r in enumerate(index.itertuples(), 1):
        try:
            tb = load_tables(r.match_id)
            f = player_features(tb, r.map_name, every, labels=True)
        except Exception as e:  # noqa: BLE001
            log('  skip %s: %s' % (r.match_id[:60], e))
            continue
        f.insert(0, 'match_id', r.match_id)
        f['split'] = r.split
        parts.append(f)
        if i % 50 == 0:
            log('  %d/%d matches (%.0f s)' % (i, len(index), time.time() - t0))
    return pd.concat(parts, ignore_index=True)


def metrics(y, p):
    from sklearn.metrics import average_precision_score
    m = WP.metrics(y, p)
    m['pr_auc'] = round(float(average_precision_score(y, p)), 4)
    m['base_rate'] = round(float(np.mean(y)), 4)
    # precision when the 5% riskiest player-frames raise an alert
    thr = np.quantile(p, 0.95)
    m['precision_top5pct'] = round(float(np.mean(np.asarray(y)[np.asarray(p) >= thr])), 4)
    return m


PARAMS = dict(objective='binary', metric='binary_logloss', num_leaves=63, learning_rate=0.05,
              feature_fraction=0.9, bagging_fraction=0.8, bagging_freq=1, min_child_samples=1000,
              lambda_l2=1.0, seed=42, verbose=-1)


def baseline(train, label='y'):
    """Logistic regression on health, enemies alive, enemies with a line to the player and distance."""
    from sklearn.linear_model import LogisticRegression
    cols = ['hp', 'enemies_alive', 'mates_alive', 'enemy_los', 'enemy_seeing_me', 'nearest_enemy', 'planted']
    fill = lambda d: d[cols].fillna({'nearest_enemy': 5000})  # noqa: E731
    lr = LogisticRegression(max_iter=1000).fit(fill(train), train[label])
    return lambda d: lr.predict_proba(fill(d))[:, 1]


def fit(train, val, params=PARAMS, label='y', features=None):
    import lightgbm as lgb
    features = features or FEATURES
    dtr = lgb.Dataset(train[features], train[label], categorical_feature=CATEGORICAL, free_raw_data=False)
    dva = lgb.Dataset(val[features], val[label], reference=dtr)
    return lgb.train(params, dtr, 3000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])


def save(booster, cal, meta, out=MODEL_DIR, heads=None):
    """The main head as model.txt (+ calibrator), other heads as head_<name>.txt."""
    import joblib
    out.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(out / 'model.txt'))
    joblib.dump(cal, out / 'calibrator.joblib')
    for name, b in (heads or {}).items():
        b.save_model(str(out / ('head_%s.txt' % name)))
    (out / 'meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')


def production_dir():
    from tracecore.models import evaluate
    return evaluate.production_dir('threat', V2_DIR)


@lru_cache(maxsize=4)
def load(path=None):
    """(booster, calibrator, meta) of the main head: the production model unless `path` is given."""
    import joblib
    import lightgbm as lgb
    path = path or production_dir()
    if not (path / 'model.txt').exists():
        return None
    meta = json.loads((path / 'meta.json').read_text(encoding='utf-8'))
    return lgb.Booster(model_file=str(path / 'model.txt')), joblib.load(path / 'calibrator.joblib'), meta


@lru_cache(maxsize=4)
def load_heads(path=None):
    """{head: booster} of the other heads (empty for v2)."""
    import lightgbm as lgb
    path = path or production_dir()
    return {f.stem[5:]: lgb.Booster(model_file=str(f)) for f in sorted(path.glob('head_*.txt'))}


def model_id(model):
    meta = model[2]
    return str(meta.get('id') or meta.get('version'))


def predict(rows, model=None):
    model = model or load()
    if model is None:
        raise FileNotFoundError('threat model not trained (python -m tracecore.models threat train)')
    booster, cal, _ = model
    raw = booster.predict(rows[booster.feature_name()])  # v2 and v3 models read their own columns
    return cal.transform(raw) if cal is not None else raw


def predict_heads(rows, path=None):
    """{head: probability} for the other heads of the model at `path` (production by default)."""
    return {h: b.predict(rows[b.feature_name()]) for h, b in load_heads(path).items()}


def round_risk(tables, map_name, round_num, model=None):
    """Death risk of every player in every frame of one round: (ticks, risk[frame, slot]), dead = NaN."""
    fr = tables['frames']
    sub = {k: v for k, v in tables.items() if v is not None}
    sub['frames'] = fr[fr.round_num == round_num]
    if 'visibility' in sub:
        sub['visibility'] = sub['visibility'][sub['visibility'].round_num == round_num]
    rows = player_features(sub, map_name)
    ticks = np.sort(sub['frames'].tick.unique())
    risk = np.full((len(ticks), 10), np.nan)
    if len(rows):
        p = predict(rows, model)
        risk[np.searchsorted(ticks, rows.tick.to_numpy()), rows.slot.to_numpy()] = p
    return ticks, risk


def match_risk(tables, map_name, model=None, every=1):
    """Death risk of every living player (one frame in `every`): round_num, tick, slot, clock_s, risk."""
    rows = player_features(tables, map_name, every)
    rows['risk'] = predict(rows, model) if len(rows) else []
    return rows[['round_num', 'tick', 'slot', 'clock_s', 'risk']]


# a death with less risk than this one second before was not seen coming: 11% of deaths on 12 test maps
# (1,705 deaths; median risk one second before a death 0.23)
SURPRISE = 0.05
SURPRISE_TYPICAL_PCT = 11


def death_report(risk, kills, before_s=1.0):
    """Each death with the risk the model gave the victim `before_s` seconds earlier and its peak in the
    5 s before. Low risk one second before = the player was caught off guard (an ambush, a lurk, a wallbang)."""
    cols = ['round_num', 'tick', 't', 'victim_slot', 'attacker_slot', 'weapon', 'risk_before', 'risk_peak_5s']
    if risk is None or risk.empty or kills is None or kills.empty:
        return pd.DataFrame(columns=cols)
    k = kills.dropna(subset=['victim_slot']).copy()
    k['slot'] = k.victim_slot.astype(int)
    k = k.sort_values('tick').groupby(['round_num', 'slot'], as_index=False).first()  # a player dies once
    k['at'] = k.tick - int(before_s * TICK_RATE)
    r = risk.sort_values('tick')
    m = pd.merge_asof(k.sort_values('at'), r.rename(columns={'tick': 'risk_tick'}), left_on='at', right_on='risk_tick',
                      by=['round_num', 'slot'], direction='backward', tolerance=2 * TICK_RATE)
    m = m.dropna(subset=['risk'])
    by_player = {key: (g.tick.to_numpy(), g.risk.to_numpy()) for key, g in r.groupby(['round_num', 'slot'])}
    peak = []
    for x in m.itertuples():
        ticks, vals = by_player[(x.round_num, x.slot)]
        w = vals[(ticks >= x.tick - 5 * TICK_RATE) & (ticks <= x.tick)]
        peak.append(float(w.max()) if len(w) else float(x.risk))
    out = pd.DataFrame({
        'round_num': m.round_num.astype(int), 'tick': m.tick.astype(int),
        't': (m.clock_s + (m.tick - m.risk_tick) / TICK_RATE).round(2),
        'victim_slot': m.slot.astype(int),
        'attacker_slot': m.attacker_slot.astype('Int64') if 'attacker_slot' in m else pd.NA,
        'weapon': m.weapon if 'weapon' in m else None,
        'risk_before': m.risk.round(4), 'risk_peak_5s': np.round(peak, 4),
    })
    return out.sort_values(['round_num', 'tick']).reset_index(drop=True)


def player_summary(risk, deaths):
    """Per player: average risk while alive, deaths, and deaths not seen coming (risk_before < SURPRISE)."""
    g = risk.groupby('slot').risk.mean().rename('avg_risk')
    d = deaths.groupby('victim_slot').agg(deaths=('tick', 'size'), surprise_deaths=('risk_before', lambda s: int((s < SURPRISE).sum())))
    out = pd.concat([g, d], axis=1).fillna({'deaths': 0, 'surprise_deaths': 0}).reset_index().rename(columns={'index': 'slot'})
    out['avg_risk'] = out.avg_risk.round(4)
    return out.astype({'slot': int, 'deaths': int, 'surprise_deaths': int})
