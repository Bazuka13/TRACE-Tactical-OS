from pathlib import Path

import numpy as np
import pytest

from tracecore.geometry import visibility as V
from tracecore.geometry.assets import ASSET_DIR, ASSET_VERSION


def test_segment_through_ellipsoid():
    a = np.array([[-200.0, 0, 0], [-200.0, 300, 0], [-200.0, 0, 0]])
    b = np.array([[200.0, 0, 0], [200.0, 300, 0], [-150.0, 0, 0]])
    hit = V.segments_hit_ellipsoid(a, b, np.zeros(3), (144, 144, 100))
    assert hit.tolist() == [True, False, False]  # through the middle / passes beside / stops short


def test_view_cone():
    eyes = np.zeros((1, 10, 3))
    targets = np.zeros((1, 10, 3))
    targets[0, 1] = [100, 0, 0]     # straight ahead of player 0 (yaw 0 looks along +X)
    targets[0, 2] = [0, 100, 0]     # 90 degrees to the left
    targets[0, 3] = [-100, 0, 0]    # behind
    yaw = np.zeros((1, 10))
    pitch = np.zeros((1, 10))
    f = V.in_fov(eyes, targets, yaw, pitch, 60)
    assert f[0, 0, 1] and not f[0, 0, 2] and not f[0, 0, 3]
    assert V.in_fov(eyes, targets, yaw, pitch, 91)[0, 0, 2]


def test_bitmask_roundtrip():
    rng = np.random.default_rng(0)
    m = rng.random((5, 10, 10)) > 0.5
    assert (V.bits_to_matrix(V.matrix_to_bits(m)) == m).all()


ASSETS = (ASSET_DIR / str(ASSET_VERSION) / '.geometry.zip.done').exists()


@pytest.mark.skipif(not ASSETS, reason='map assets not downloaded (python -m tracecore.geometry fetch)')
def test_mirage_registry_matches_legacy_transform():
    from tracecore.geometry import maps
    from tracecore.maps import MAP_DATA
    m = maps.get('de_mirage')
    assert (m.pos_x, m.pos_y, m.scale) == (MAP_DATA['de_mirage']['pos_x'], MAP_DATA['de_mirage']['pos_y'],
                                           MAP_DATA['de_mirage']['scale'])
    x, y = m.norm_to_world(*m.world_to_norm(100.0, -250.0))
    assert abs(x - 100) < 1e-9 and abs(y + 250) < 1e-9


@pytest.mark.skipif(not ASSETS, reason='map assets not downloaded')
def test_wall_blocks_and_open_line_is_clear():
    c = V.checker('de_mirage')
    # same point -> trivially clear; a line straight through the whole map from far below is blocked
    assert c.is_visible((0.0, 0.0, 100.0), (0.0, 0.0, 100.0))
    assert not c.is_visible((-3000.0, -2000.0, -500.0), (1500.0, 0.0, 500.0))


INDEX = (Path(__file__).resolve().parents[1] / 'data' / 'maps' / 'de_mirage_places.parquet').exists()


@pytest.mark.skipif(not INDEX, reason='no learned callout index for de_mirage')
def test_learned_callouts_return_known_names():
    import pandas as pd
    from tracecore.geometry import callouts
    ref = pd.read_parquet(callouts.index_path('de_mirage'))
    dense = ref[ref.n >= 50].sample(200, random_state=0)  # well-populated reference cells
    got = callouts.places('de_mirage', dense.x, dense.y, dense.z, backend='learned')
    agree = (pd.Series(got, index=dense.index) == dense.place).mean()
    assert agree > 0.9
