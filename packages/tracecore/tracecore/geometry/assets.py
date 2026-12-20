# tracecore/geometry/assets.py
"""Map assets (collision meshes, radar images, nav meshes, callout volumes) from awpy-data.

Assets are cached under data/awpy/<version>/ (override with AWPY_DATA_DIR). The release is
pinned so every visibility result is reproducible; bump ASSET_VERSION deliberately and log it.
"""
import os

from tracecore.config import DATA

ASSET_VERSION = 2000955  # awpy-data ClientVersion (CS2 patch 1.42.0.2, Dec 16 2026)
ASSET_DIR = DATA / 'awpy'

os.environ.setdefault('AWPY_DATA_DIR', str(ASSET_DIR))

try:  # use the operating system's certificate store for HTTPS downloads
    import truststore
    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover - optional dependency
    pass

from awpy import data as _awpy_data  # noqa: E402  (must follow AWPY_DATA_DIR)


ARCHIVES = {  # asset archives TRACE uses (movement.zip, 157 MB, is not needed)
    'geometry': 'geometry.zip',
    'radar': 'images.zip',
    'nav': 'navs.zip',
}
JSON_FILES = ('manifest.json', 'map_data.json', 'callouts.json')


def _fetch(url, dest, retries=8, timeout=60, log=print):
    """Download with resume (HTTP Range) and retries; replaces dest only when complete."""
    import time
    import urllib.request
    import urllib.error

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + '.part')
    for attempt in range(1, retries + 1):
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(url, headers={'User-Agent': 'trace-assets',
                                                   **({'Range': 'bytes=%d-' % have} if have else {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if have and r.status != 206:  # server ignored the range: start over
                    have = 0
                    part.unlink(missing_ok=True)
                total = have + int(r.headers.get('Content-Length') or 0)
                with open(part, 'ab') as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
            if total and part.stat().st_size < total:
                raise IOError('incomplete download')
            part.replace(dest)
            return dest
        except (urllib.error.URLError, OSError, IOError) as e:
            log('  attempt %d/%d failed for %s: %s' % (attempt, retries, dest.name, e))
            time.sleep(min(60, 5 * attempt))
    raise RuntimeError('could not download %s after %d attempts' % (url, retries))


def prefetch(kinds=tuple(ARCHIVES), log=print):
    """Download and unpack the pinned asset release into the awpy cache layout."""
    import zipfile
    base = 'https://github.com/%s/releases/download/%s/' % (_awpy_data.DATA_REPO, ASSET_VERSION)
    vdir = ASSET_DIR / str(ASSET_VERSION)
    for name in JSON_FILES:
        if not (vdir / name).exists():
            log('downloading', name)
            _fetch(base + name, vdir / name, log=log)
    for kind in kinds:
        spec = _awpy_data._KIND[kind]
        marker = vdir / ('.%s.done' % spec['zip'])
        if marker.exists():
            continue
        log('downloading', spec['zip'])
        z = _fetch(base + spec['zip'], ASSET_DIR / '_downloads' / spec['zip'], log=log)
        root = vdir if spec['zip'] in _awpy_data._ZIP_HAS_PREFIX else vdir / spec['subdir']
        root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z) as zf:
            _awpy_data._safe_extract(zf, root)
        marker.touch()
        z.unlink()
    log('assets ready in', vdir)
    return vdir


def version():
    return ASSET_VERSION


def manifest():
    return _awpy_data.manifest(ASSET_VERSION)


def available_maps():
    return list(_awpy_data.available_maps(ASSET_VERSION))


def map_data():
    return _awpy_data.map_data(ASSET_VERSION)


def mesh_path(map_name):
    return _awpy_data.mesh_path(map_name, ASSET_VERSION)


def nav_path(map_name):
    return _awpy_data.nav_path(map_name, ASSET_VERSION)


def radar_path(map_name, lower=False):
    return _awpy_data.radar_path(map_name, ASSET_VERSION, lower=lower)


def callouts_path():
    return _awpy_data.callouts_path(ASSET_VERSION)
