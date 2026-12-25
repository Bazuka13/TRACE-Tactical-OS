# traceplatform/jobs.py
"""Background jobs. Each job is a row in the `jobs` table; the queue only carries its id.

With REDIS_URL set, jobs go to Redis and the worker (services/worker) runs them via arq.
Without it, enqueue() runs the job inline, so everything works without Redis (tests, CI).
"""
import asyncio
import logging
import traceback

from traceplatform.config import get_settings
from traceplatform.db import session_scope
from traceplatform.models import Job, Match, utcnow

log = logging.getLogger('trace.jobs')
HANDLERS = {}
ARQ_FUNCTION = 'run_job'


def handler(kind):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def run_job_sync(job_id):
    """Run one job to completion and record the outcome. Never raises for handler errors."""
    import uuid as _uuid
    job_id = _uuid.UUID(str(job_id))
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise LookupError('job %s not found' % job_id)
        if job.status == 'succeeded':
            return job.result
        job.status, job.started_at, job.attempts, job.error = 'running', utcnow(), job.attempts + 1, None
        kind, match_id = job.kind, job.match_id
    import traceplatform.ingest  # noqa: F401  (registers job handlers)
    fn = HANDLERS.get(kind)
    try:
        if fn is None:
            raise KeyError('no handler for job kind %r' % kind)
        result = fn(job_id)
        with session_scope() as s:
            job = s.get(Job, job_id)
            job.status, job.result, job.finished_at = 'succeeded', result, utcnow()
        return result
    except Exception as e:  # record the failure on the job (and its match)
        err = '%s: %s' % (type(e).__name__, e)
        log.error('job %s (%s) failed: %s\n%s', job_id, kind, err, traceback.format_exc())
        with session_scope() as s:
            job = s.get(Job, job_id)
            job.status, job.error, job.finished_at = 'failed', err[:4000], utcnow()
            if match_id is not None:
                m = s.get(Match, match_id)
                if m is not None:
                    m.status, m.error = 'failed', err[:4000]
        return None


async def enqueue_async(job_id):
    settings = get_settings()
    if settings.inline_jobs:
        await asyncio.to_thread(run_job_sync, job_id)
        return 'inline'
    from arq import create_pool
    from arq.connections import RedisSettings
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job(ARQ_FUNCTION, str(job_id), _job_id=str(job_id))
    finally:
        await pool.aclose()
    return 'queued'


def enqueue(job_id):
    """Synchronous enqueue (CLI, scripts). Inline mode runs the job before returning."""
    if get_settings().inline_jobs:
        run_job_sync(job_id)
        return 'inline'
    return asyncio.run(enqueue_async(job_id))


def create_job(session, kind, payload=None, org_id=None, match_id=None):
    job = Job(kind=kind, payload=payload or {}, org_id=org_id, match_id=match_id)
    session.add(job)
    session.flush()
    return job
