# tracecore/geometry/callouts.py
"""Callout (place) names for any world position.

Two backends:
  learned  (preferred) nearest-neighbour vote over where players actually stood in parsed demos
           and the place name the game recorded for them. Built per map with build_index();
           stored at data/maps/<map>_places.parquet. 92-99% agreement with the game on held-out
           matches across 9 maps (logbook entries 009 and 015).
  volumes  (fallback) the game's place volumes from the asset release; 79% agreement because the
           assets come from a newer patch and 12% of positions fall between volumes.
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from tracecore.config import MAPS
from tracecore.geometry import assets

VOXEL = 16.0      # world units; reference points are deduplicated on this grid
Z_WEIGHT = 2.0    # height counts double so stacked floors don't mix
K = 15


def index_path(map_name):
    return MAPS / (map_name + '_places.parquet')


def build_index(map_name, match_ids=None, exclude=()):
    """Build the learned place index for one map from stored match frames. Returns the table."""
    from tracecore.parse import store
    ids = [m for m in (match_ids or store.list_matches()) if m not in exclude
           and store.load_meta(m).get('map_name') == map_name]
    parts = []
    for m in ids:
        f = store.load_table(m, 'frames', columns=['x', 'y', 'z', 'place', 'is_alive'])
        f = f[f.is_alive & f.place.notna() & (f.place != '')]
        parts.append(f[['x', 'y', 'z', 'place']])
    if not parts:
        raise ValueError('no stored matches on %s' % map_name)
    pts = pd.concat(parts, ignore_index=True)
    vox = np.floor(pts[['x', 'y', 'z']].to_numpy() / VOXEL).astype(np.int64)
    pts['vx'], pts['vy'], pts['vz'] = vox[:, 0], vox[:, 1], vox[:, 2]
    g = pts.groupby(['vx', 'vy', 'vz'])
    ref = g[['x', 'y', 'z']].mean()
    ref['place'] = g.place.agg(lambda s: s.value_counts().index[0])
    ref['n'] = g.size()
    ref = ref.reset_index(drop=True)
    ref.attrs['matches'] = len(ids)
    return ref


def save_index(map_name, ref):
    MAPS.mkdir(parents=True, exist_ok=True)
    ref.to_parquet(index_path(map_name), index=False)
    _learned.cache_clear()


@lru_cache(maxsize=16)
def _learned(map_name):
    p = index_path(map_name)
    if not p.exists():
        return None
    from scipy.spatial import cKDTree
    ref = pd.read_parquet(p)
    w = np.array([1.0, 1.0, Z_WEIGHT])
    return cKDTree(ref[['x', 'y', 'z']].to_numpy() * w), ref.place.to_numpy(), w


@lru_cache(maxsize=16)
def _volumes(map_name):
    from awpy.callouts import Callouts
    assets.callouts_path()
    return Callouts(map_name, version=assets.version())


def places(map_name, xs, ys, zs, backend='auto'):
    """Callout names for many positions (list; None where unknown)."""
    pts = np.c_[np.asarray(xs, float), np.asarray(ys, float), np.asarray(zs, float)]
    learned = _learned(map_name) if backend in ('auto', 'learned') else None
    if learned is not None:
        tree, labels, w = learned
        ok = np.isfinite(pts).all(1)
        out = [None] * len(pts)
        if ok.any():
            _, idx = tree.query(pts[ok] * w, k=K)
            votes = labels[idx]
            for o, row in zip(np.flatnonzero(ok), votes):
                vals, counts = np.unique(row, return_counts=True)
                out[o] = str(vals[counts.argmax()])
        return out
    if backend == 'learned':
        raise FileNotFoundError('no learned place index for %s; run build_index' % map_name)
    lk = _volumes(map_name)
    return [lk.place_name(tuple(p)) if np.isfinite(p).all() else None for p in pts]


def place(map_name, x, y, z, backend='auto'):
    return places(map_name, [x], [y], [z], backend)[0]
