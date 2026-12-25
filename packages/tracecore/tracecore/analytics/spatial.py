# tracecore/analytics/spatial.py
"""Where things happen: position heatmaps and utility landing clusters, on the radar grid.

Heatmaps count alive-player frames per cell of a BINS x BINS grid over the radar image
(coordinates normalised 0..1, as in tracecore.geometry.maps), split by vertical level on
two-level maps (Nuke, Vertigo). Round phases:
  early       first 20 s after freeze end
  mid         20-60 s
  late        after 60 s, bomb not planted
  post_plant  after the bomb is planted
"""
import numpy as np
import pandas as pd

BINS = 64
PHASES = ('early', 'mid', 'late', 'post_plant')
CLUSTER_RADIUS = 150.0  # world units: grenades landing closer than this belong to the same spot


def phase(round_clock_s, tick, plant_tick):
    """Round phase for each frame (vectorised)."""
    c = np.asarray(round_clock_s, float)
    planted = np.asarray(pd.Series(plant_tick).astype('Float64').fillna(np.inf).to_numpy(float)) <= np.asarray(tick, float)
    return np.select([planted, c < 20, c < 60], ['post_plant', 'early', 'mid'], default='late')


def grid_cells(map_name, x, y, z, bins=BINS):
    """(ix, iy, level) cell for each world position; positions off the radar are clipped to its edge."""
    from tracecore.geometry import maps
    info = maps.get(map_name)
    nx, ny = info.world_to_norm(x, y)
    ix = np.clip((np.asarray(nx) * bins).astype(int), 0, bins - 1)
    iy = np.clip((np.asarray(ny) * bins).astype(int), 0, bins - 1)
    return ix, iy, info.level(z)


def match_heatmaps(frames, rounds, map_name, bins=BINS):
    """Long table: slot, side, phase, level, ix, iy, frames (count of alive frames in the cell)."""
    f = frames[frames.is_alive & ~frames.filled].copy()
    if f.empty:
        return pd.DataFrame(columns=['slot', 'side', 'phase', 'level', 'ix', 'iy', 'frames'])
    plant = f.round_num.map(rounds.set_index('round_num').plant_tick)
    f['phase'] = phase(f.round_clock_s, f.tick, plant)
    f['ix'], f['iy'], f['level'] = grid_cells(map_name, f.x, f.y, f.z, bins)
    out = f.groupby(['slot', 'side', 'phase', 'level', 'ix', 'iy']).size().rename('frames').reset_index()
    return out


def to_grid(cells, bins=BINS, level=0):
    """Dense BINS x BINS array (rows = iy, columns = ix) from heatmap rows of one level."""
    g = np.zeros((bins, bins), dtype=float)
    c = cells[cells.level == level]
    np.add.at(g, (c.iy.to_numpy(int), c.ix.to_numpy(int)), c.frames.to_numpy(float))
    return g


def utility_clusters(grenades, map_name, radius=CLUSTER_RADIUS, min_count=2):
    """Group grenade landings of each type into spots (DBSCAN on world x, y, z).

    `grenades` needs columns type, x, y, z (and optionally match_id, round_num). Returns one row per spot:
    type, count, matches, x, y, z (centroid), place (callout), share of that type's grenades.
    """
    from sklearn.cluster import DBSCAN
    rows = []
    g = grenades.dropna(subset=['x', 'y', 'z'])
    for kind, gk in g.groupby('type'):
        if len(gk) < min_count:
            continue
        xyz = gk[['x', 'y', 'z']].to_numpy(float) * np.array([1.0, 1.0, 2.0])  # floors apart, as for callouts
        lab = DBSCAN(eps=radius, min_samples=min_count).fit_predict(xyz)
        for c in sorted(set(lab) - {-1}):
            m = gk[lab == c]
            rows.append({'type': kind, 'count': len(m),
                         'matches': int(m.match_id.nunique()) if 'match_id' in m else 1,
                         'x': float(m.x.mean()), 'y': float(m.y.mean()), 'z': float(m.z.mean()),
                         'share': round(len(m) / len(gk), 3)})
    out = pd.DataFrame(rows, columns=['type', 'count', 'matches', 'x', 'y', 'z', 'share'])
    if len(out):
        from tracecore.geometry import callouts
        out['place'] = callouts.places(map_name, out.x, out.y, out.z)
        out = out.sort_values(['type', 'count'], ascending=[True, False]).reset_index(drop=True)
    else:
        out['place'] = pd.Series(dtype=object)
    return out
