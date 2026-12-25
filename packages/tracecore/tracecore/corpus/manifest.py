# tracecore/corpus/manifest.py
"""The corpus manifest: one row per parsed map, used to dedupe, audit and split the training data."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from tracecore.config import DATA

CORPUS = DATA / 'corpus'
MANIFEST = CORPUS / 'manifest.csv'
COLUMNS = ['match_id', 'sha256', 'source', 'source_path', 'inner_name', 'event', 'event_year', 'series',
           'map_name', 'team0', 'team1', 'score0', 'score1', 'n_rounds', 'patch_version', 'parser_version',
           'valid', 'n_warnings', 'warnings', 'error', 'duplicate_of', 'store_mb', 'built_at']


def load(path=MANIFEST):
    p = Path(path)
    if not p.exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(p, dtype=str, keep_default_na=False)
    for c in COLUMNS:
        if c not in df:
            df[c] = ''
    return df[COLUMNS]


def save(df, path=MANIFEST):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    df[COLUMNS].to_csv(tmp, index=False)
    tmp.replace(p)


def event_year(event):
    m = re.search(r'(20\d\d)', event or '')
    return m.group(1) if m else ''


def row_from_store(meta, validation, store_dir, source='', source_path='', inner_name='', event='', series=''):
    v = validation or {}
    size = sum(f.stat().st_size for f in Path(store_dir).glob('*') if f.is_file()) if store_dir else 0
    return {
        'match_id': meta['match_id'], 'sha256': meta.get('source_sha256', ''), 'source': source,
        'source_path': source_path, 'inner_name': inner_name or meta.get('source_file', ''),
        'event': event, 'event_year': event_year(event or source_path), 'series': series,
        'map_name': meta.get('map_name', ''), 'team0': meta.get('teams', {}).get('0', ''),
        'team1': meta.get('teams', {}).get('1', ''), 'score0': meta.get('final_score', {}).get('0', ''),
        'score1': meta.get('final_score', {}).get('1', ''), 'n_rounds': meta.get('n_rounds', ''),
        'patch_version': (meta.get('header') or {}).get('patch_version', ''),
        'parser_version': meta.get('parser_version', ''), 'valid': bool(v.get('ok', False)),
        'n_warnings': len(v.get('warnings', [])), 'warnings': json.dumps(v.get('warnings', [])),
        'error': '', 'duplicate_of': '', 'store_mb': round(size / 1e6, 2),
        'built_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
    }


def failure_row(source, source_path, inner_name, error, event='', series=''):
    return {c: '' for c in COLUMNS} | {
        'source': source, 'source_path': source_path, 'inner_name': inner_name, 'event': event,
        'event_year': event_year(event or source_path), 'series': series, 'valid': False,
        'error': str(error)[:500], 'built_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}


def append(df, rows):
    if not rows:
        return df
    new = pd.DataFrame(rows).astype(str)
    return pd.concat([df, new], ignore_index=True)[COLUMNS]


def mark_duplicates(df):
    """Same SHA-256 = same demo file: keep the first row, point later ones at it."""
    df = df.copy()
    first = {}
    for i, r in df.iterrows():
        sha = r['sha256']
        if not sha:
            continue
        if sha in first and first[sha] != r['match_id']:
            df.at[i, 'duplicate_of'] = first[sha]
        else:
            first.setdefault(sha, r['match_id'])
    return df
