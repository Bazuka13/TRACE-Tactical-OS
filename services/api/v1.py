# services/api/v1.py
"""Platform API v1: demo upload -> background processing -> matches.

No accounts yet (P3): everything belongs to the default development organisation.
"""
import asyncio
import re
import tempfile
import uuid
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from traceplatform.config import get_settings
from traceplatform.db import session_scope
from traceplatform.models import Job, Match

router = APIRouter(prefix='/api/v1', tags=['v1'])


@lru_cache(maxsize=1)
def ensure_db():
    from traceplatform import migrate
    migrate.upgrade()
    return True


def _uuid(value, what):
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(404, '%s not found' % what)


def match_summary(m):
    return {'id': str(m.id), 'status': m.status, 'title': m.title, 'map': m.map_name,
            'teams': [m.team0_name, m.team1_name], 'score': [m.score0, m.score1],
            'rounds': m.n_rounds, 'error': m.error, 'created_at': m.created_at.isoformat()}


@router.post('/demos', status_code=202)
async def upload_demo(request: Request):
    """Upload a .dem file as the raw request body (file name in the X-Filename header).

    The file is stored, deduplicated by SHA-256, and queued for processing.
    Poll GET /api/v1/jobs/{job_id} or GET /api/v1/matches/{match_id} for progress."""
    await asyncio.to_thread(ensure_db)
    name = Path(request.headers.get('x-filename', 'upload.dem')).name
    name = re.sub(r'[^A-Za-z0-9_.-]', '_', name)[:200] or 'upload.dem'
    if not name.lower().endswith('.dem'):
        raise HTTPException(415, 'only CS2 .dem files are accepted')
    limit = get_settings().max_upload_mb * 1024 * 1024
    declared = request.headers.get('content-length')
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, 'file larger than %d MB' % get_settings().max_upload_mb)

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        size = 0
        with open(path, 'wb') as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, 'file larger than %d MB' % get_settings().max_upload_mb)
                f.write(chunk)
        with open(path, 'rb') as f:
            magic = f.read(8)
        if not magic.startswith(b'PBDEMS2'):
            raise HTTPException(415, 'not a CS2 demo file')
        from traceplatform.ingest import register_demo
        result = await asyncio.to_thread(register_demo, path, name)

    if result['job_id']:
        from traceplatform.jobs import enqueue_async
        if get_settings().inline_jobs:
            # no queue configured: process in the background of this server process
            asyncio.get_running_loop().create_task(enqueue_async(result['job_id']))
            result['queue'] = 'inline'
        else:
            await enqueue_async(result['job_id'])
            result['queue'] = 'redis'
    return result


@router.get('/jobs/{job_id}')
def get_job(job_id: str):
    ensure_db()
    with session_scope() as s:
        j = s.get(Job, _uuid(job_id, 'job'))
        if j is None:
            raise HTTPException(404, 'job not found')
        return {'id': str(j.id), 'kind': j.kind, 'status': j.status, 'attempts': j.attempts,
                'match_id': str(j.match_id) if j.match_id else None, 'result': j.result, 'error': j.error,
                'created_at': j.created_at.isoformat(),
                'started_at': j.started_at.isoformat() if j.started_at else None,
                'finished_at': j.finished_at.isoformat() if j.finished_at else None}


@router.get('/matches')
def list_matches(status: str | None = None, limit: int = 100):
    ensure_db()
    with session_scope() as s:
        q = select(Match).order_by(Match.created_at.desc()).limit(max(1, min(limit, 500)))
        if status:
            q = q.where(Match.status == status)
        return {'matches': [match_summary(m) for m in s.scalars(q)]}


def _ready_match(s, match_id):
    m = s.get(Match, _uuid(match_id, 'match'))
    if m is None:
        raise HTTPException(404, 'match not found')
    if m.status != 'ready':
        raise HTTPException(409, 'match is %s' % m.status)
    return m


def _store_table(m, rel):
    """One parquet file of a match store: the local copy when it is kept, else from object storage."""
    import pandas as pd
    from tracecore.parse import store
    from traceplatform.storage import get_storage
    local = store.match_dir(str(m.id)) / rel
    if local.exists():
        return pd.read_parquet(local)
    if not m.store_prefix:
        raise HTTPException(404, '%s not available' % rel)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / Path(rel).name
        try:
            get_storage().get_file(m.store_prefix + rel, p)
        except Exception:
            raise HTTPException(404, '%s not available for this match (processed before analytics existed?)' % rel)
        return pd.read_parquet(p)


def _records(df):
    import json
    return json.loads(df.to_json(orient='records'))


@router.get('/matches/{match_id}/stats')
def match_stats(match_id: str):
    """Exact analytics of a match: per-player totals, per-team results and the round list."""
    ensure_db()
    with session_scope() as s:
        m = _ready_match(s, match_id)
        return {'match_id': str(m.id), 'map': m.map_name, 'teams': [m.team0_name, m.team1_name],
                'players': _records(_store_table(m, 'analytics/players.parquet')),
                'teams_stats': _records(_store_table(m, 'analytics/teams.parquet')),
                'rounds': _records(_store_table(m, 'analytics/rounds.parquet'))}


@router.get('/matches/{match_id}/heatmap')
def match_heatmap(match_id: str, side: int | None = None, slot: int | None = None, phase: str | None = None,
                  bins: int = 64):
    """Alive-player position counts on a bins x bins radar grid (rows = image y), per vertical level."""
    from tracecore.analytics import spatial
    if not 8 <= bins <= 256:
        raise HTTPException(422, 'bins must be between 8 and 256')
    if phase is not None and phase not in spatial.PHASES:
        raise HTTPException(422, 'phase must be one of %s' % ', '.join(spatial.PHASES))
    ensure_db()
    with session_scope() as s:
        m = _ready_match(s, match_id)
        frames = _store_table(m, 'frames.parquet')
        rounds = _store_table(m, 'rounds.parquet')
        map_name = m.map_name
    cells = spatial.match_heatmaps(frames, rounds, map_name, bins=bins)
    for col, val in (('side', side), ('slot', slot), ('phase', phase)):
        if val is not None:
            cells = cells[cells[col] == val]
    levels = sorted(int(v) for v in cells.level.unique()) or [0]
    return {'map': map_name, 'bins': bins, 'frames': int(cells.frames.sum()),
            'levels': {str(lv): spatial.to_grid(cells, bins, lv).astype(int).tolist() for lv in levels}}


@router.get('/scouting')
def scouting_report(team: str, map: str | None = None):
    """Scouting report for a team across the stored matches it appears in."""
    from tracecore.analytics import scouting
    if not team.strip():
        raise HTTPException(422, 'team is required')
    rep = scouting.report(team, map_name=map)
    if not rep['matches']:
        raise HTTPException(404, 'no stored matches for this team')
    return rep


@router.get('/matches/{match_id}')
def get_match(match_id: str):
    ensure_db()
    with session_scope() as s:
        m = s.get(Match, _uuid(match_id, 'match'))
        if m is None:
            raise HTTPException(404, 'match not found')
        out = match_summary(m)
        out.update({
            'parser_version': m.parser_version,
            'validation': {'ok': m.validation_ok, 'warnings': (m.validation or {}).get('warnings', [])},
            'players': [{'slot': p.slot, 'name': p.name, 'team_id': p.team_id} for p in m.players],
            'round_results': [{'round': r.round_num, 'winner_team_id': r.winner_team_id, 'winner_side': r.winner_side,
                               'reason': r.reason, 'plant_site': r.plant_site} for r in m.rounds],
        })
        return out
