# tracecore/geometry/visibility.py
"""3D line of sight between players, against the map's real collision mesh, plus smokes and view cones.

Conventions (world units, Z up, game yaw/pitch in degrees):
  observer i looks at target j; results are directed (F, 10, 10) arrays: [frame, observer, target].
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from tracecore.geometry import assets

EYE_STAND = 64.0    # eye height above the player origin when standing
EYE_CROUCH = 46.0   # ... when crouching
CHEST = 40.0        # a second target point on the body (seen if head OR chest is visible)
SMOKE_RADIUS = 144.0       # horizontal radius of a bloomed smoke
SMOKE_HALF_HEIGHT = 100.0  # vertical half-size of the smoke ellipsoid
SMOKE_CENTER_DZ = 60.0     # smoke centre above the detonation point
SMOKE_BLOOM_S = 1.0        # seconds after detonation before the smoke blocks sight
FOV_DEFAULT = 45.0         # view-cone half angle for sees_mask: CS2's 90 degree FOV; best F1 in P1b evaluation
BLIND_S = 0.5              # observers with a flash longer than this cannot see (best F1 in P1b evaluation)


@lru_cache(maxsize=8)
def checker(map_name):
    from awpy import VisibilityChecker
    return VisibilityChecker(assets.mesh_path(map_name))


def eye_heights(is_ducking):
    return np.where(np.asarray(is_ducking, dtype=bool), EYE_CROUCH, EYE_STAND)


def geometry_los(map_name, eyes, targets, alive, threads=None):
    """eyes, targets: (F, 10, 3); alive: (F, 10) -> directed (F, 10, 10) bool, True = clear line
    from observer i's eye to target j's point. Only living observer/target pairs are traced."""
    F = eyes.shape[0]
    oi, tj = np.where(~np.eye(10, dtype=bool))
    pair_alive = alive[:, oi] & alive[:, tj]          # (F, 90)
    fidx, pidx = np.nonzero(pair_alive)
    out = np.zeros((F, 10, 10), dtype=bool)
    if len(fidx) == 0:
        return out
    a = eyes[fidx, oi[pidx]].astype(np.float32)
    b = targets[fidx, tj[pidx]].astype(np.float32)
    vis = checker(map_name).is_visible_many(a, b, threads=threads).to_numpy()
    out[fidx, oi[pidx], tj[pidx]] = vis
    return out


def segments_hit_ellipsoid(a, b, center, radii):
    """Do segments a->b ((N, 3) each) pass through the axis-aligned ellipsoid? -> (N,) bool."""
    r = np.asarray(radii, dtype=float)
    A = (a - center) / r
    B = (b - center) / r
    d = B - A
    t = np.clip(-(A * d).sum(1) / ((d * d).sum(1) + 1e-12), 0.0, 1.0)
    closest = A + t[:, None] * d
    return (closest * closest).sum(1) < 1.0


def smoke_blocked(eyes, targets, frame_ticks, smokes, tick_rate=64):
    """Directed (F, 10, 10) bool: True when an active smoke sits between eye i and target j.
    smokes: DataFrame with start_tick, end_tick, x, y, z (the store's `utility` rows of type smoke)."""
    F = eyes.shape[0]
    blocked = np.zeros((F, 10, 10), dtype=bool)
    if smokes is None or len(smokes) == 0:
        return blocked
    oi, tj = np.where(~np.eye(10, dtype=bool))
    radii = (SMOKE_RADIUS, SMOKE_RADIUS, SMOKE_HALF_HEIGHT)
    bloom = SMOKE_BLOOM_S * tick_rate
    for s in smokes.itertuples():
        frames = np.flatnonzero((frame_ticks >= s.start_tick + bloom) & (frame_ticks < s.end_tick))
        if len(frames) == 0:
            continue
        a = eyes[frames][:, oi].reshape(-1, 3)
        b = targets[frames][:, tj].reshape(-1, 3)
        hit = segments_hit_ellipsoid(a, b, np.array([s.x, s.y, s.z + SMOKE_CENTER_DZ]), radii)
        hit = hit.reshape(len(frames), len(oi))
        blocked[frames[:, None], oi[None, :], tj[None, :]] |= hit
    return blocked


def view_dirs(yaw, pitch):
    """Game yaw/pitch (degrees; pitch > 0 looks down) -> unit view vectors (..., 3)."""
    y, p = np.radians(yaw), np.radians(pitch)
    return np.stack([np.cos(p) * np.cos(y), np.cos(p) * np.sin(y), -np.sin(p)], axis=-1)


def in_fov(eyes, targets, yaw, pitch, half_angle_deg):
    """Directed (F, 10, 10) bool: target j's point lies within observer i's view cone."""
    v = view_dirs(yaw, pitch)                                   # (F, 10, 3)
    d = targets[:, None, :, :] - eyes[:, :, None, :]            # (F, i, j, 3)
    n = np.linalg.norm(d, axis=-1) + 1e-9
    cos = (d * v[:, :, None, :]).sum(-1) / n
    return cos >= np.cos(np.radians(half_angle_deg))


def frame_arrays(frames):
    """Store `frames` table -> per-frame arrays shaped (F, 10, ...)."""
    fr = frames.sort_values(['round_num', 'tick', 'slot'])
    F = len(fr) // 10

    def c(name, dtype=float):
        return fr[name].to_numpy(dtype).reshape(F, 10)

    pos = np.stack([c('x'), c('y'), c('z')], axis=-1)
    duck = c('is_ducking', bool)
    eyes = pos.copy()
    eyes[..., 2] += eye_heights(duck)
    chest = pos.copy()
    chest[..., 2] += CHEST
    return dict(round_num=fr.round_num.to_numpy()[::10], tick=fr.tick.to_numpy()[::10],
                eyes=eyes, chest=chest, alive=c('is_alive', bool), side=c('side', int),
                yaw=c('yaw'), pitch=c('pitch'), spotted_by=c('spotted_by', np.int64),
                flash=c('flash_duration'))


def bits_to_matrix(masks):
    """(F, 10) int bitmasks -> (F, 10, 10) bool, [f, i, j] = bit j of player i's mask."""
    return ((np.asarray(masks, dtype=np.int64)[..., None] >> np.arange(10)) & 1).astype(bool)


def matrix_to_bits(m):
    return (m.astype(np.int64) << np.arange(10)).sum(-1)


def match_visibility(frames, utility, map_name, fov_half_angle=FOV_DEFAULT, threads=None):
    """All visibility products for one match.

    Returns (arrays dict, per-player-frame DataFrame) where the DataFrame has bitmasks:
      los_mask    observer -> targets with a clear 3D line (head or chest) not blocked by smoke
      sees_mask   los_mask restricted to the observer's view cone (if fov_half_angle is given),
                  and empty while the observer is flash-blinded
      spotted_by  copied from the store: who the game says spots this player
    """
    A = frame_arrays(frames)
    geo_head = geometry_los(map_name, A['eyes'], A['eyes'], A['alive'], threads)
    geo_chest = geometry_los(map_name, A['eyes'], A['chest'], A['alive'], threads)
    smokes = utility[utility.type == 'smoke'] if utility is not None and len(utility) else None
    sm_head = smoke_blocked(A['eyes'], A['eyes'], A['tick'], smokes)
    sm_chest = smoke_blocked(A['eyes'], A['chest'], A['tick'], smokes)
    los = (geo_head & ~sm_head) | (geo_chest & ~sm_chest)
    A.update(geo=geo_head | geo_chest, los=los)
    sees = los & ~(A['flash'] > BLIND_S)[:, :, None]
    if fov_half_angle:
        sees = sees & in_fov(A['eyes'], A['eyes'], A['yaw'], A['pitch'], fov_half_angle)
    A['sees'] = sees
    F = len(A['tick'])
    df = pd.DataFrame({
        'round_num': np.repeat(A['round_num'], 10),
        'tick': np.repeat(A['tick'], 10),
        'slot': np.tile(np.arange(10), F),
        'los_mask': matrix_to_bits(los).reshape(-1),
        'sees_mask': matrix_to_bits(A['sees']).reshape(-1),
        'spotted_by': A['spotted_by'].reshape(-1),
    })
    return A, df
