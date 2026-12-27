# tracecore/config.py
import os
from pathlib import Path

# TRACE_HOME = the folder that holds data/ and models/. Defaults to the repo root
# (packages/tracecore/tracecore/config.py -> 3 levels up); set it in Docker or when
# the package is installed outside the repo.
ROOT = Path(os.environ.get('TRACE_HOME') or Path(__file__).resolve().parents[3]).resolve()
DATA = ROOT / 'data'
DEMOS = DATA / 'demos'
MAPS = DATA / 'maps'
MODELS = ROOT / 'models'

for p in (DEMOS, MAPS, MODELS):
    p.mkdir(parents=True, exist_ok=True)

TICK_RATE = 64  # CS2 demo ticks per second
STEP = 6  # the match store keeps every 6th tick (about 10.7 frames a second)
ROUND_SECONDS = 115.0
