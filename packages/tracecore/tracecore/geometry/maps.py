# tracecore/geometry/maps.py
"""Registry of every map the asset release supports: radar transform, vertical levels, assets."""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from tracecore.geometry import assets

RADAR_SIZE = 1024


@dataclass(frozen=True)
class MapInfo:
    name: str
    pos_x: float          # world X of the radar image's left edge
    pos_y: float          # world Y of the radar image's top edge
    scale: float          # world units per radar pixel
    lower_below_z: float | None  # 2-level maps: positions below this Z use the lower radar

    @property
    def units_per_norm(self):
        return self.scale * RADAR_SIZE

    def world_to_norm(self, x, y):
        """World (x, y) -> (0..1, 0..1) on the radar image (y flipped: images grow downward)."""
        px = (np.asarray(x, dtype=float) - self.pos_x) / self.scale
        py = (self.pos_y - np.asarray(y, dtype=float)) / self.scale
        return px / RADAR_SIZE, py / RADAR_SIZE

    def norm_to_world(self, nx, ny):
        x = np.asarray(nx, dtype=float) * RADAR_SIZE * self.scale + self.pos_x
        y = self.pos_y - np.asarray(ny, dtype=float) * RADAR_SIZE * self.scale
        return x, y

    def level(self, z):
        """0 = default (upper) radar, 1 = lower radar."""
        z = np.asarray(z, dtype=float)
        if self.lower_below_z is None:
            return np.zeros(z.shape, dtype=np.int8)
        return (z < self.lower_below_z).astype(np.int8)


def _lower_split(entry):
    vs = entry.get('verticalsections') or {}
    low = vs.get('lower')
    if not low:
        return None
    try:
        return float(low.get('AltitudeMax'))
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=None)
def registry():
    out = {}
    for name, e in assets.map_data().items():
        if e.get('pos_x') is None or e.get('pos_y') is None or not e.get('scale'):
            continue
        out[name] = MapInfo(name, float(e['pos_x']), float(e['pos_y']), float(e['scale']), _lower_split(e))
    return out


def get(map_name):
    reg = registry()
    if map_name not in reg:
        raise KeyError('map %s is not in asset release %s' % (map_name, assets.version()))
    return reg[map_name]


def supported_maps():
    return sorted(registry())
