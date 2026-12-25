"""TRACE exact analytics: stats computed from a match store, checked against the game's scoreboard."""
import json

from tracecore.parse import store

ANALYTICS_VERSION = '1.1.0'
OUTPUTS = ('player_rounds', 'players', 'rounds', 'teams')


def analytics_dir(match_id):
    return store.match_dir(match_id) / 'analytics'


def run(match_id, save=True):
    """Compute (and by default save) all analytics tables for one stored match."""
    from tracecore.analytics import match as A
    out = A.analyze(A.load(match_id))
    if save:
        d = analytics_dir(match_id)
        d.mkdir(parents=True, exist_ok=True)
        for name in OUTPUTS:
            out[name].to_parquet(d / (name + '.parquet'), index=False)
        (d / 'version.json').write_text(json.dumps({'analytics_version': ANALYTICS_VERSION}), encoding='utf-8')
    return out


def load(match_id, name):
    """A saved analytics table, computing all of them first if they are missing or stale."""
    import pandas as pd
    d = analytics_dir(match_id)
    v = d / 'version.json'
    fresh = v.exists() and json.loads(v.read_text(encoding='utf-8')).get('analytics_version') == ANALYTICS_VERSION
    if not fresh or not (d / (name + '.parquet')).exists():
        return run(match_id)[name]
    return pd.read_parquet(d / (name + '.parquet'))
