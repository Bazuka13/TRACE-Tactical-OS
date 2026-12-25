# tracecore/parse/store.py
"""Read and write the per-match store: data/matches/<match_id>/{meta.json, <table>.parquet, validation.json}."""
import json
from pathlib import Path

import pandas as pd

from tracecore.config import DATA

MATCHES = DATA / 'matches'
TABLES = ('rounds', 'frames', 'roster', 'kills', 'damage', 'shots', 'grenades', 'throws',
          'utility', 'flashes', 'bomb', 'purchases', 'scoreboard')  # scoreboard: parser 2.1.0+


def match_dir(match_id):
    return MATCHES / match_id


def save_match(md, validation=None):
    d = match_dir(md.match_id)
    d.mkdir(parents=True, exist_ok=True)
    for name, df in md.tables.items():
        df.to_parquet(d / (name + '.parquet'), index=False)
    (d / 'meta.json').write_text(json.dumps(md.meta, indent=2, default=str), encoding='utf-8')
    if validation is not None:
        (d / 'validation.json').write_text(json.dumps(validation, indent=2, default=str), encoding='utf-8')
    return d


def list_matches():
    if not MATCHES.exists():
        return []
    return sorted(p.name for p in MATCHES.iterdir() if (p / 'meta.json').exists())


def load_meta(match_id):
    return json.loads((match_dir(match_id) / 'meta.json').read_text(encoding='utf-8'))


def load_table(match_id, name, columns=None):
    p = match_dir(match_id) / (name + '.parquet')
    if not p.exists():
        return pd.DataFrame()
    return pd.read_parquet(p, columns=columns)


def save_table(match_id, name, df):
    """Write (or replace) one table of an existing store."""
    d = match_dir(match_id)
    if not (d / 'meta.json').exists():
        raise FileNotFoundError('no store for %s' % match_id)
    df.to_parquet(d / (name + '.parquet'), index=False)


def load_validation(match_id):
    p = match_dir(match_id) / 'validation.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None
