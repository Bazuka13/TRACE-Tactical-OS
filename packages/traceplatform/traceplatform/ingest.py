# traceplatform/ingest.py
"""Demo upload -> match. register_demo() stores the file and queues an `ingest_demo` job;
the job parses, validates, computes visibility and exact analytics, uploads the match store and fills
the database."""
import shutil
import tempfile
import time
from pathlib import Path

from sqlalchemy import select

from traceplatform.config import get_settings
from traceplatform.db import session_scope
from traceplatform.jobs import create_job, handler
from traceplatform.models import DemoFile, Match, MatchPlayer, MatchRound, Organization, Player
from traceplatform.storage import demo_key, get_storage, match_prefix, sha256_file, upload_dir

DEV_ORG_SLUG = 'dev'


def ensure_dev_org(session):
    """Default organisation for command-line ingest without --org."""
    org = session.scalar(select(Organization).where(Organization.slug == DEV_ORG_SLUG))
    if org is None:
        org = Organization(name='Development', slug=DEV_ORG_SLUG)
        session.add(org)
        session.flush()
    return org


def register_demo(path, original_name=None, org_id=None, uploaded_by=None):
    """Store a demo file and queue it for processing.

    Returns dict(match_id, job_id, deduplicated). Re-registering the same file (same SHA-256 in the
    same organisation) returns the existing match; a previously failed match is queued again.
    """
    path = Path(path)
    sha = sha256_file(path)
    storage = get_storage()
    with session_scope() as s:
        org_id = org_id or ensure_dev_org(s).id
        demo = s.scalar(select(DemoFile).where(DemoFile.org_id == org_id, DemoFile.sha256 == sha))
        if demo is not None:
            match = s.scalar(select(Match).where(Match.demo_file_id == demo.id))
            if match.status != 'failed':
                return {'match_id': str(match.id), 'job_id': None, 'deduplicated': True, 'status': match.status}
            match.status, match.error = 'pending', None
            job = create_job(s, 'ingest_demo', {'retry': True}, org_id=org_id, match_id=match.id)
            return {'match_id': str(match.id), 'job_id': str(job.id), 'deduplicated': True, 'status': 'pending'}
        key = demo_key(org_id, sha)
        if not storage.exists(key):
            storage.put_file(key, path)
        demo = DemoFile(org_id=org_id, sha256=sha, size_bytes=path.stat().st_size,
                        original_name=(original_name or path.name)[:255], storage_key=key, uploaded_by=uploaded_by)
        s.add(demo)
        s.flush()
        match = Match(org_id=org_id, demo_file_id=demo.id, title=Path(demo.original_name).stem[:255])
        s.add(match)
        s.flush()
        job = create_job(s, 'ingest_demo', {}, org_id=org_id, match_id=match.id)
        return {'match_id': str(match.id), 'job_id': str(job.id), 'deduplicated': False, 'status': 'pending'}


STAGES = ('download', 'parse', 'validate', 'visibility', 'analytics', 'upload', 'save')


def _stage(job_id, name):
    """Record the step a running job is on (shown as progress in the web app)."""
    from traceplatform.models import Job
    with session_scope() as s:
        j = s.get(Job, job_id)
        if j is not None:
            j.result = {'stage': name, 'step': STAGES.index(name) + 1, 'steps': len(STAGES)}


@handler('ingest_demo')
def ingest_demo(job_id):
    from tracecore.parse.demo import parse_demo
    from tracecore.parse.store import match_dir, save_match
    from tracecore.parse.validate import validate_match
    from traceplatform.models import Job

    t0 = time.time()
    settings = get_settings()
    storage = get_storage()
    with session_scope() as s:
        job = s.get(Job, job_id)
        match = s.get(Match, job.match_id)
        demo = s.get(DemoFile, match.demo_file_id)
        match.status, match.error = 'processing', None
        match_id, store_id = match.id, str(match.id)
        demo_storage_key, original_name = demo.storage_key, demo.original_name

    _stage(job_id, 'download')
    with tempfile.TemporaryDirectory() as tmp:
        local_demo = Path(tmp) / 'demo.dem'
        storage.get_file(demo_storage_key, local_demo)
        _stage(job_id, 'parse')
        md = parse_demo(local_demo, match_id=store_id)
    md.meta['source_file'] = original_name
    _stage(job_id, 'validate')
    report = validate_match(md)
    if not report['ok']:
        with session_scope() as s:
            m = s.get(Match, match_id)
            m.validation_ok, m.validation = False, report
        raise ValueError('validation failed: ' + '; '.join(report['errors']))

    out_dir = save_match(md, report)
    visibility = 'skipped'
    _stage(job_id, 'visibility')
    try:  # 3D visibility needs the map's collision mesh; a missing map must not fail the match
        from tracecore.geometry.visibility import match_visibility
        _, vis = match_visibility(md['frames'], md['utility'], md.meta['map_name'])
        vis.to_parquet(out_dir / 'visibility.parquet', index=False)
        visibility = 'ok'
    except Exception as e:  # noqa: BLE001
        visibility = 'failed: %s' % e
    analytics_status = 'ok'
    _stage(job_id, 'analytics')
    try:  # exact analytics (tracecore.analytics) are written into the store's analytics/ folder
        from tracecore import analytics
        analytics.run(store_id)
    except Exception as e:  # noqa: BLE001
        analytics_status = 'failed: %s' % e
    winprob_status = 'skipped'
    try:  # round win probability (tracecore.models.winprob), when a trained model is installed
        from tracecore.models import winprob
        model = winprob.load()
        if model is not None:
            series = winprob.match_series(winprob.load_tables(store_id), md.meta['map_name'], model)
            series['model_version'] = winprob.model_id(model)
            (out_dir / 'analytics').mkdir(exist_ok=True)
            series.to_parquet(out_dir / 'analytics' / 'winprob.parquet', index=False)
            winprob_status = 'ok'
    except Exception as e:  # noqa: BLE001
        winprob_status = 'failed: %s' % e
    _stage(job_id, 'upload')
    keys = upload_dir(storage, out_dir, match_prefix(store_id))
    if not settings.keep_local_store:
        shutil.rmtree(out_dir, ignore_errors=True)

    meta, rounds, roster = md.meta, md['rounds'], md['roster']
    _stage(job_id, 'save')
    with session_scope() as s:
        m = s.get(Match, match_id)
        m.map_name = meta['map_name']
        m.team0_name, m.team1_name = meta['teams']['0'], meta['teams']['1']
        m.score0, m.score1 = meta['final_score']['0'], meta['final_score']['1']
        m.n_rounds = meta['n_rounds']
        m.parser_version = meta['parser_version']
        m.validation_ok, m.validation = True, report
        m.meta = meta
        m.store_prefix = match_prefix(store_id)
        m.title = '%s vs %s on %s' % (m.team0_name, m.team1_name, m.map_name)
        m.players.clear()
        m.rounds.clear()
        s.flush()
        for r in roster.itertuples():
            p = s.scalar(select(Player).where(Player.steamid == int(r.steamid)))
            if p is None:
                p = Player(steamid=int(r.steamid), name=str(r.name))
                s.add(p)
                s.flush()
            elif r.name:
                p.name = str(r.name)
            m.players.append(MatchPlayer(slot=int(r.slot), player_id=p.id, team_id=int(r.team_id), name=str(r.name)))
        for r in rounds.itertuples():
            m.rounds.append(MatchRound(
                round_num=int(r.round_num), winner_team_id=int(r.winner_team_id), winner_side=int(r.winner_side),
                t_team_id=None if r.t_team_id is None or str(r.t_team_id) == '<NA>' else int(r.t_team_id),
                reason=str(r.reason), plant_site=None if str(r.plant_site) in ('<NA>', 'nan', 'None') else str(r.plant_site),
                team0_score_before=int(r.team0_score_before), team1_score_before=int(r.team1_score_before),
                t_equip_value=float(r.t_equip_value), ct_equip_value=float(r.ct_equip_value)))
        m.status = 'ready'
    return {'match_id': store_id, 'rounds': int(meta['n_rounds']), 'files': len(keys), 'visibility': visibility,
            'analytics': analytics_status, 'winprob': winprob_status,
            'warnings': report['warnings'], 'seconds': round(time.time() - t0, 1)}

