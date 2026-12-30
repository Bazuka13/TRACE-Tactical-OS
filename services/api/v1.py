# services/api/v1.py
"""Platform API v1: demo upload -> background processing -> matches, stats, heatmaps, scouting.

Every endpoint needs a signed-in user (see deps.py) and works inside one organisation: a match,
job or upload of another organisation answers 404, as if it did not exist.
"""
import asyncio
import re
import tempfile
import uuid
from datetime import timezone
from functools import lru_cache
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


def _iso(dt):
    """ISO time with its UTC offset (SQLite hands back naive datetimes that are UTC)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def match_summary(m, progress=None):
    return {'id': str(m.id), 'status': m.status, 'title': m.title, 'map': m.map_name,
            'teams': [m.team0_name, m.team1_name], 'score': [m.score0, m.score1],
            'rounds': m.n_rounds, 'error': m.error, 'created_at': _iso(m.created_at),
            'progress': progress}


def _progress(s, matches):
    """{match_id: {'stage', 'step', 'steps'}} from the latest job of each match still being processed."""
    ids = [m.id for m in matches if m.status in ('pending', 'processing')]
    if not ids:
        return {}
    out = {}
    for j in s.scalars(select(Job).where(Job.match_id.in_(ids)).order_by(Job.created_at)):
        r = j.result if isinstance(j.result, dict) else {}
        out[j.match_id] = {'stage': r.get('stage') or j.status, 'step': r.get('step', 0), 'steps': r.get('steps', 7),
                           'job_status': j.status}
    return out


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
                'created_at': _iso(j.created_at), 'started_at': _iso(j.started_at), 'finished_at': _iso(j.finished_at)}


@router.get('/matches')
def list_matches(status: str | None = None, limit: int = 100, ctx: Ctx = Depends(org_ctx('view'))):
    with session_scope() as s:
        q = (select(Match).where(Match.org_id == ctx.org_id)
             .order_by(Match.created_at.desc()).limit(max(1, min(limit, 500))))
        if status:
            q = q.where(Match.status == status)
        ms = list(s.scalars(q))
        prog = _progress(s, ms)
        return {'matches': [match_summary(m, prog.get(m.id)) for m in ms]}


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


REPLAY_TABLES = ('frames', 'rounds', 'roster', 'kills', 'damage', 'utility', 'grenades', 'bomb', 'visibility')
REPLAY_REQUIRED = {'frames', 'rounds', 'roster'}


@lru_cache(maxsize=4)
def _replay_tables(match_id, store_prefix, parser_version):
    """The tables a replay needs, kept for the last few matches (stepping through rounds reads them once).
    Read like the stats: the local store when kept, else object storage; nothing is left on disk."""
    m = Match(id=uuid.UUID(match_id), store_prefix=store_prefix)
    tables = {}
    for t in REPLAY_TABLES:
        try:
            tables[t] = _store_table(m, t + '.parquet')
        except HTTPException:
            if t in REPLAY_REQUIRED:
                raise HTTPException(404, 'replay data not available for this match')
    return tables


@lru_cache(maxsize=16)
def _winprob(match_id, store_prefix, parser_version, map_name, model_version):
    """Win probability through the match: the series saved during processing (when it is from this
    model version), else computed now from the store. Returns (series, kill swings)."""
    from tracecore.models import winprob as W
    from tracecore.models import wpa as WPA
    m = Match(id=uuid.UUID(match_id), store_prefix=store_prefix)
    tables = _replay_tables(match_id, store_prefix, parser_version)
    series = None
    try:
        saved = _store_table(m, 'analytics/winprob.parquet')
        if 'model_version' in saved and len(saved) and str(saved.model_version.iloc[0]) == model_version:
            series = saved
    except HTTPException:
        pass
    if series is None:
        series = W.match_series(tables, map_name)
    return series, WPA.swings(_wpa(match_id, store_prefix, parser_version, map_name, model_version)['events'])


@lru_cache(maxsize=16)
def _wpa(match_id, store_prefix, parser_version, map_name, model_version):
    """Win probability added (tracecore.models.wpa): every kill, hit, plant and defuse with its exact change,
    credit per player and the parts of every round."""
    from tracecore.models import wpa as WPA
    return WPA.match_wpa(_replay_tables(match_id, store_prefix, parser_version), map_name)


def _names(tables):
    r = tables['roster']
    return dict(zip(r.slot.astype(int), r.name)), dict(zip(r.team_id, r.team_name)) if 'team_name' in r else {}


def _side_team(tables):
    """(round, side) -> team name, from the rounds table (sides swap at half time and in overtime)."""
    rounds = tables['rounds'].set_index('round_num')
    teams = _names(tables)[1]
    def f(rnd, side):
        col = 't_team_id' if side == 0 else 'ct_team_id'
        tid = rounds[col].get(rnd) if col in rounds else None
        return teams.get(tid, 'T' if side == 0 else 'CT')
    return f


@router.get('/matches/{match_id}/impact')
def match_impact(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """Win probability added per player (impact = points of round win chance added per round, with its parts:
    kills, deaths, assists, damage, plants, defuses) and what every round's events added for each side."""
    from tracecore.models import winprob as W
    model = W.load()
    if model is None:
        raise HTTPException(404, 'win probability model not trained on this server')
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        key = (str(m.id), m.store_prefix, m.parser_version, m.map_name)
    w = _wpa(*key, W.model_id(model))
    names = _names(_replay_tables(*key[:3]))[0]
    players = w['players'].assign(name=lambda d: d.slot.map(names)).sort_values('impact', ascending=False)
    return {'model': {'name': 'winprob', 'version': W.model_id(model)}, 'players': _records(players),
            'rounds': _records(w['rounds'])}


@lru_cache(maxsize=16)
def _moments(match_id, store_prefix, parser_version, map_name, win_id, threat_id):
    """Highlights and mistakes (tracecore.insights.moments) with their one-line descriptions."""
    from tracecore.insights import moments as MO
    from tracecore.models import threat
    tables = _replay_tables(match_id, store_prefix, parser_version)
    w = _wpa(match_id, store_prefix, parser_version, map_name, win_id)
    m = Match(id=uuid.UUID(match_id), store_prefix=store_prefix)
    try:
        pr = _store_table(m, 'analytics/player_rounds.parquet')
    except HTTPException:
        pr = None
    names = _names(tables)[0]
    h = MO.highlights(tables, w, player_rounds=pr)
    mi = MO.mistakes(tables, w, threat.load() if threat_id and 'visibility' in tables else None, map_name)
    return MO.annotate(h, mi, lambda s: names.get(int(s), 'slot %s' % s), _side_team(tables))


@router.get('/matches/{match_id}/moments')
def match_moments(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """The best moments of the match (multi-kills, clutches, rare kills, close defuses) and the costliest
    mistakes (isolated deaths, trades not taken, grenades left unused, rounds lost from a lead), each with its
    round, time in the round and the change in round win chance."""
    from tracecore.models import threat, winprob as W
    model = W.load()
    if model is None:
        raise HTTPException(404, 'win probability model not trained on this server')
    tm = threat.load()
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        key = (str(m.id), m.store_prefix, m.parser_version, m.map_name)
    h, mi = _moments(*key, W.model_id(model), threat.model_id(tm) if tm else None)
    return {'highlights': _records(h), 'mistakes': _records(mi.head(40)), 'mistake_counts': _records(
        mi.groupby(['slot', 'kind']).size().rename('count').reset_index()) if len(mi) else []}


@router.get('/matches/{match_id}/winprob')
def match_winprob(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """P(T wins the round) through every round (about two points a second) and the kills that moved it most."""
    from tracecore.models import winprob as W
    model = W.load()
    if model is None:
        raise HTTPException(404, 'win probability model not trained on this server')
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        key = (str(m.id), m.store_prefix, m.parser_version, m.map_name)
    series, swings = _winprob(*key, W.model_id(model))
    rounds = {}
    for r, g in series.groupby('round_num'):
        rounds[str(int(r))] = {'t': g.t.round(2).tolist(), 'p': g.p_t.round(4).tolist()}
    top = swings.reindex(swings.swing.abs().sort_values(ascending=False).index).head(10) if len(swings) else swings
    return {'model': {'name': 'winprob', 'version': W.model_id(model), 'test': model[2].get('test', {}).get(model[2].get('chosen', 'lightgbm + isotonic'))},
            'rounds': rounds, 'swings': _records(swings), 'top_swings': _records(top)}


@lru_cache(maxsize=16)
def _match_data(match_id, store_prefix, parser_version, map_name, team_names, model_ids):
    """What the findings and the AI report read: the match analytics plus the win-probability and threat outputs
    when those models are installed."""
    m = Match(id=uuid.UUID(match_id), store_prefix=store_prefix)
    data = {'map_name': map_name, 'team_names': list(team_names)}
    for name in ('players', 'rounds', 'teams', 'player_rounds'):
        try:
            data[name] = _store_table(m, 'analytics/%s.parquet' % name)
        except HTTPException:
            if name != 'player_rounds':
                raise
    win_id, threat_id = model_ids
    if win_id:
        data['series'], data['swings'] = _winprob(match_id, store_prefix, parser_version, map_name, win_id)
        try:
            data['impact'] = _wpa(match_id, store_prefix, parser_version, map_name, win_id)['players']
            data['highlights'], data['mistakes'] = _moments(match_id, store_prefix, parser_version, map_name, win_id, threat_id)
        except HTTPException:
            pass  # no replay tables for this match
    if threat_id:
        try:
            data['deaths'] = _threat(match_id, store_prefix, parser_version, map_name, threat_id)[0]
        except HTTPException:
            pass  # no line-of-sight data for this match
    return data


def _data_key(m):
    from tracecore.models import threat, winprob
    wm, tm = winprob.load(), threat.load()
    ids = (winprob.model_id(wm) if wm else None, threat.model_id(tm) if tm else None)
    return (str(m.id), m.store_prefix, m.parser_version, m.map_name, (m.team0_name, m.team1_name), ids)


@lru_cache(maxsize=16)
def _summary(*key):
    """Findings and the written summary of a match (tracecore.insights). The template only: an LLM is used for the
    AI report, which someone asks for, so viewing matches never spends a provider's quota."""
    from tracecore.insights import match_findings, summarize
    findings = match_findings(_match_data(*key))
    return summarize(findings), [f.to_dict() for f in findings]


@router.get('/matches/{match_id}/summary')
def match_summary_text(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """The written match summary (headline and key points, each with its rounds and replay moment) and every
    finding behind it, written by a plain template from the findings."""
    with session_scope() as s:
        key = _data_key(_ready_match(s, match_id, ctx))
    summary, findings = _summary(*key)
    return {'summary': summary, 'findings': findings}


REPORT_FILE = 'analytics/ai_report.json'
_report_locks = {}


def _saved_report(m):
    """The AI report saved with the match store, or None."""
    import json
    from tracecore.parse import store
    from traceplatform.storage import get_storage
    local = store.match_dir(str(m.id)) / REPORT_FILE
    if local.exists():
        return json.loads(local.read_text(encoding='utf-8'))
    if m.store_prefix:
        st = get_storage()
        if st.exists(m.store_prefix + REPORT_FILE):
            return json.loads(st.get_bytes(m.store_prefix + REPORT_FILE).decode('utf-8'))
    return None


def _save_report(m, report):
    import json
    from tracecore.parse import store
    from traceplatform.storage import get_storage
    raw = json.dumps(report, ensure_ascii=False, indent=1).encode('utf-8')
    if m.store_prefix:
        get_storage().put_bytes(m.store_prefix + REPORT_FILE, raw)
    d = store.match_dir(str(m.id))
    if (d / 'meta.json').exists() or not m.store_prefix:
        (d / 'analytics').mkdir(parents=True, exist_ok=True)
        (d / REPORT_FILE).write_bytes(raw)


def _report_status():
    from tracecore.insights import llm
    s = llm.settings()
    return {'available': s is not None, 'provider': s[0] if s else None, 'model': s[2] if s else None}


@router.get('/matches/{match_id}/report')
def match_report(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """The AI match report if one was written, and whether an LLM provider is configured to write one."""
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        s.expunge(m)
    return {**_report_status(), 'report': _saved_report(m)}


@router.post('/matches/{match_id}/report')
async def write_match_report(match_id: str, refresh: bool = False, ctx: Ctx = Depends(org_ctx('upload'))):
    """Write the AI match report (owners and analysts): an LLM agent reads the match through read-only tools,
    every number in its text is checked against the data, and the report is saved with the match. Sends the
    match's statistics (team and player names included) to the configured provider; nothing else."""
    import threading
    from tracecore.analytics import scouting
    from tracecore.insights import llm, match_findings
    from tracecore.insights.report import MatchTools, write_report
    chat = llm.client()
    if chat is None:
        raise HTTPException(409, 'no LLM provider is configured (TRACE_LLM_PROVIDER); the summary uses the template')
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        key = _data_key(m)
        s.expunge(m)
        org_ids = [str(x.id) for x in s.scalars(select(Match).where(Match.org_id == ctx.org_id, Match.status == 'ready',
                                                                     Match.id != m.id))]
    if not refresh:
        saved = _saved_report(m)
        if saved:
            return {**_report_status(), 'report': saved}

    def history(team, map_name, source):
        if source == 'pro':
            return _pro_report(team.strip().lower(), map_name, len(scouting.corpus_matches()))
        ids = []
        with session_scope() as s:
            for x in s.scalars(select(Match).where(Match.id.in_([uuid.UUID(i) for i in org_ids]))):
                try:
                    local_store(x)
                    ids.append(str(x.id))
                except Exception:  # noqa: BLE001  (a match whose files are gone is left out)
                    continue
        return scouting.report(team, map_name=map_name, match_ids=ids) if ids else None

    def run():
        lock = _report_locks.setdefault(str(m.id), threading.Lock())
        with lock:  # one report at a time per match: a double click must not spend the quota twice
            if not refresh and (saved := _saved_report(m)):
                return saved
            data = _match_data(*key)
            tools = MatchTools(data, match_findings(data), history=history)
            rep = write_report(tools, chat)
            if rep['source'] == 'llm':
                _save_report(m, rep)
            return rep

    try:
        rep = await asyncio.to_thread(run)
    except llm.RateLimited as e:
        wait = (' Try again in %d s.' % e.retry_after) if e.retry_after else ' Try again later.'
        raise HTTPException(429, "The AI provider's free quota is used up for now." + wait)
    except llm.LLMError as e:
        raise HTTPException(502, 'The AI provider failed: %s' % e)
    return {**_report_status(), 'report': rep}


@router.get('/matches/{match_id}/rounds/{round_num}/replay')
def round_replay(match_id: str, round_num: int, ctx: Ctx = Depends(org_ctx('view'))):
    """One round for the 2D replay: radar positions and state of the 10 players every frame, plus kills,
    smokes/molotovs, flash/HE detonations and bomb events (see tracecore.analytics.replay)."""
    from tracecore.analytics.replay import round_replay as build
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        key = (str(m.id), m.store_prefix, m.parser_version)
        map_name = m.map_name
    tables = _replay_tables(*key)
    try:
        out = build(tables, map_name, round_num)
    except KeyError:
        raise HTTPException(404, 'round not found')
    out['frames']['risk'] = _round_risk(tables, map_name, round_num, out['ticks'])
    return out


def _round_risk(tables, map_name, round_num, ticks):
    """Each player's death risk (next 5 s) in every replay frame, slot-major like the other frame arrays;
    None for dead players, or for the whole round when no threat model or visibility is available."""
    import numpy as np
    from tracecore.models import threat
    model = threat.load()
    if model is None or 'visibility' not in tables:
        return None
    try:
        rt, risk = threat.round_risk(tables, map_name, round_num, model)
    except Exception:  # noqa: BLE001  (the replay must not fail because of the model)
        return None
    out = []
    for tk in ticks:
        i = int(np.searchsorted(rt, tk))
        row = risk[i] if i < len(rt) and rt[i] == tk else [np.nan] * 10
        out.extend(None if not np.isfinite(v) else round(float(v), 3) for v in row)
    return out


@lru_cache(maxsize=16)
def _threat(match_id, store_prefix, parser_version, map_name, model_id):
    from tracecore.models import threat
    tables = _replay_tables(match_id, store_prefix, parser_version)
    if 'visibility' not in tables:
        raise HTTPException(404, 'no line-of-sight data for this match')
    risk = threat.match_risk(tables, map_name)
    deaths = threat.death_report(risk, tables.get('kills'))
    return deaths, threat.player_summary(risk, deaths)


@router.get('/matches/{match_id}/threat')
def match_threat(match_id: str, ctx: Ctx = Depends(org_ctx('view'))):
    """Death risk (the threat model, next 5 s): every death with the risk one second before it, and per
    player the average risk while alive and the deaths the model did not see coming."""
    from tracecore.models import threat
    model = threat.load()
    if model is None:
        raise HTTPException(404, 'threat model not trained on this server')
    with session_scope() as s:
        m = _ready_match(s, match_id, ctx)
        key = (str(m.id), m.store_prefix, m.parser_version, m.map_name)
    deaths, players = _threat(*key, threat.model_id(model))
    meta = model[2]
    return {'model': {'name': 'threat', 'version': threat.model_id(model), 'label': meta.get('label'),
                      'test': meta.get('test', {}).get(meta.get('chosen', 'lightgbm'))},
            'surprise_below': threat.SURPRISE, 'deaths': _records(deaths), 'players': _records(players)}


MAP_NAME = re.compile(r'^[a-z0-9_]{2,40}$')


def _map_or_404(map_name):
    from tracecore.geometry import maps
    if not MAP_NAME.match(map_name) or map_name not in maps.registry():
        raise HTTPException(404, 'unknown map')
    return map_name


@router.get('/maps/{map_name}')
def map_info(map_name: str):
    """Radar transform and levels of a map (public game data: no sign-in needed)."""
    from tracecore.analytics.replay import map_payload
    p = map_payload(_map_or_404(map_name))
    p['radars'] = ['/api/v1/maps/%s/radar/%d' % (map_name, lv) for lv in p['levels']]
    return p


@router.get('/maps/{map_name}/radar/{level}')
def map_radar(map_name: str, level: int):
    """The map's radar image (level 1 = lower radar of a two-level map)."""
    from fastapi.responses import FileResponse
    from tracecore.geometry import assets
    _map_or_404(map_name)
    if level not in (0, 1):
        raise HTTPException(404, 'unknown level')
    try:
        p = assets.radar_path(map_name, lower=level == 1)
    except Exception:  # noqa: BLE001
        raise HTTPException(404, 'no radar for this level')
    if not p.exists():
        raise HTTPException(404, 'radar not downloaded (python -m tracecore.geometry fetch)')
    return FileResponse(p, media_type='image/png', headers={'Cache-Control': 'public, max-age=604800'})


@lru_cache(maxsize=1)
def _pro_teams(n_matches):
    from tracecore.analytics import scouting
    return scouting.team_names(scouting.corpus_matches())


@lru_cache(maxsize=64)
def _pro_report(team, map_name, n_matches):
    """The pro corpus changes only when bundles are imported, so reports are kept per corpus size."""
    from tracecore.analytics import scouting
    return scouting.report(team, map_name=map_name, match_ids=scouting.corpus_matches())


@router.get('/scouting/teams')
def scouting_teams(source: str = 'org', ctx: Ctx = Depends(org_ctx('view'))):
    """Teams that can be scouted, with how many matches (and on which maps) each has."""
    from collections import Counter
    from tracecore.analytics import scouting
    if source == 'pro':
        return {'source': source, 'teams': _pro_teams(len(scouting.corpus_matches()))}
    if source != 'org':
        raise HTTPException(422, 'source must be org or pro')
    count, maps = Counter(), {}
    with session_scope() as s:
        for m in s.scalars(select(Match).where(Match.org_id == ctx.org_id, Match.status == 'ready')):
            for n in {m.team0_name, m.team1_name} - {None, ''}:
                count[n] += 1
                maps.setdefault(n, Counter())[m.map_name] += 1
    return {'source': source, 'teams': [{'team': n, 'matches': c, 'maps': dict(maps[n].most_common())}
                                        for n, c in count.most_common()]}


@router.get('/scouting')
def scouting_report(team: str, map: str | None = None, source: str = 'org', ctx: Ctx = Depends(org_ctx('view'))):
    """Scouting report for a team: across this organisation's matches (`source=org`) or the pro corpus (`pro`)."""
    from tracecore.analytics import scouting
    if not team.strip():
        raise HTTPException(422, 'team is required')
    if source == 'pro':
        rep = dict(_pro_report(team.strip().lower(), map, len(scouting.corpus_matches())))
        if not rep['matches']:
            raise HTTPException(404, 'no matches for this team')
        rep['source'] = source
        return rep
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
        out = match_summary(m, _progress(s, [m]).get(m.id))
        out.update({
            'parser_version': m.parser_version,
            'validation': {'ok': m.validation_ok, 'warnings': (m.validation or {}).get('warnings', [])},
            'players': [{'slot': p.slot, 'name': p.name, 'team_id': p.team_id} for p in m.players],
            'round_results': [{'round': r.round_num, 'winner_team_id': r.winner_team_id, 'winner_side': r.winner_side,
                               'reason': r.reason, 'plant_site': r.plant_site} for r in m.rounds],
        })
        return out


__all__ = ['router', 'ensure_db', 'local_store']
