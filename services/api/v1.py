# services/api/v1.py
"""Platform API v1: demo upload -> background processing -> matches, stats, heatmaps, scouting.

Every endpoint needs a signed-in user (see deps.py) and works inside one organisation: a match,
job or upload of another organisation answers 404, as if it did not exist.
"""
import asyncio
import re
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from deps import Ctx, ensure_db, org_ctx
from traceplatform.config import get_settings
from traceplatform.db import session_scope
from traceplatform.models import Job, Match

router = APIRouter(prefix='/api/v1', tags=['v1'])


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
async def upload_demo(request: Request, ctx: Ctx = Depends(org_ctx('upload'))):
    """Upload a .dem file as the raw request body (file name in the X-Filename header).

    The file is stored, deduplicated by SHA-256 within the organisation, and queued for processing.
    Poll GET /api/v1/jobs/{job_id} or GET /api/v1/matches/{match_id} for progress."""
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
        result = await asyncio.to_thread(register_demo, path, name, ctx.org_id, ctx.user_id)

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
def get_job(job_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    with session_scope() as s:
        j = s.get(Job, _uuid(job_id, 'job'))
        if j is None or j.org_id != ctx.org_id:
            raise HTTPException(404, 'job not found')
        return {'id': str(j.id), 'kind': j.kind, 'status': j.status, 'attempts': j.attempts,
                'match_id': str(j.match_id) if j.match_id else None, 'result': j.result, 'error': j.error,
                'created_at': j.created_at.isoformat(),
                'started_at': j.started_at.isoformat() if j.started_at else None,
                'finished_at': j.finished_at.isoformat() if j.finished_at else None}


@router.get('/matches')
def list_matches(status: str | None = None, limit: int = 100, ctx: Ctx = Depends(org_ctx('view'))):
    with session_scope() as s:
        q = (select(Match).where(Match.org_id == ctx.org_id)
             .order_by(Match.created_at.desc()).limit(max(1, min(limit, 500))))
        if status:
            q = q.where(Match.status == status)
        return {'matches': [match_summary(m) for m in s.scalars(q)]}


def _org_match(s, match_id, ctx):
    m = s.get(Match, _uuid(match_id, 'match'))
    if m is None or m.org_id != ctx.org_id:
        raise HTTPException(404, 'match not found')
    return m


def _ready_match(s, match_id, ctx):
    m = _org_match(s, match_id, ctx)
    if m.status != 'ready':
        raise HTTPException(409, 'match is %s' % m.status)
    return m


def local_store(m):
    """The match store on local disk (data/matches/<id>), fetched from object storage if it is not kept there."""
    from tracecore.parse import store
    from traceplatform.storage import download_prefix, get_storage
    d = store.match_dir(str(m.id))
    if not (d / 'meta.json').exists():
        if not m.store_prefix:
            raise HTTPException(404, 'match data not available')
        download_prefix(get_storage(), m.store_prefix, d)
    return d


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
def match_stats(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """Exact analytics of a match: per-player totals, per-team results and the round list."""
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        return {'match_id': str(m.id), 'map': m.map_name, 'teams': [m.team0_name, m.team1_name],
                'players': _records(_store_table(m, 'analytics/players.parquet')),
                'teams_stats': _records(_store_table(m, 'analytics/teams.parquet')),
                'rounds': _records(_store_table(m, 'analytics/rounds.parquet'))}


@router.get('/matches/{match_id}/heatmap')
def match_heatmap(match_id: str, side: int | None = None, slot: int | None = None, phase: str | None = None,
                  bins: int = 64, ctx: Ctx = Depends(org_ctx('view'))):
    """Alive-player position counts on a bins x bins radar grid (rows = image y), per vertical level."""
    from tracecore.analytics import spatial
    if not 8 <= bins <= 256:
        raise HTTPException(422, 'bins must be between 8 and 256')
    if phase is not None and phase not in spatial.PHASES:
        raise HTTPException(422, 'phase must be one of %s' % ', '.join(spatial.PHASES))
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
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
def scouting_report(team: str, map: str | None = None, source: str = 'org', ctx: Ctx = Depends(org_ctx('view'))):
    """Scouting report for a team: across this organisation's matches (`source=org`) or the pro corpus (`pro`)."""
    from tracecore.analytics import scouting
    if not team.strip():
        raise HTTPException(422, 'team is required')
    if source == 'org':
        with session_scope() as s:
            ms = list(s.scalars(select(Match).where(Match.org_id == ctx.org_id, Match.status == 'ready')))
            ids = []
            for m in ms:
                try:
                    local_store(m)
                    ids.append(str(m.id))
                except Exception:  # noqa: BLE001  (a match whose files are gone is left out)
                    continue
    elif source == 'pro':
        ids = scouting.corpus_matches()
    else:
        raise HTTPException(422, 'source must be org or pro')
    rep = scouting.report(team, map_name=map, match_ids=ids)
    if not rep['matches']:
        raise HTTPException(404, 'no matches for this team')
    rep['source'] = source
    return rep


@router.get('/matches/{match_id}')
def get_match(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    with session_scope() as s:
        m = _org_match(s, match_id, ctx)
        out = match_summary(m)
        out.update({
            'parser_version': m.parser_version,
            'validation': {'ok': m.validation_ok, 'warnings': (m.validation or {}).get('warnings', [])},
            'players': [{'slot': p.slot, 'name': p.name, 'team_id': p.team_id} for p in m.players],
            'round_results': [{'round': r.round_num, 'winner_team_id': r.winner_team_id, 'winner_side': r.winner_side,
                               'reason': r.reason, 'plant_site': r.plant_site} for r in m.rounds],
        })
        return out


__all__ = ['router', 'ensure_db', 'local_store']
