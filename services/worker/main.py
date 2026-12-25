# services/worker/main.py   run: python services/worker/main.py
"""TRACE background worker: takes job ids from Redis (arq) and runs them (demo ingest, ...)."""
import asyncio
import logging

from arq import run_worker
from arq.connections import RedisSettings

from traceplatform import migrate
from traceplatform.config import get_settings
from traceplatform.jobs import ARQ_FUNCTION, run_job_sync
import traceplatform.ingest  # noqa: F401  (registers job handlers)


async def run_job(ctx, job_id):
    # parsing is CPU-heavy: run it in a thread so the worker keeps its Redis heartbeat
    return await asyncio.to_thread(run_job_sync, job_id)


run_job.__name__ = ARQ_FUNCTION


async def startup(ctx):
    migrate.upgrade()
    logging.getLogger('trace.worker').info('worker ready')


class WorkerSettings:
    functions = [run_job]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url or 'redis://127.0.0.1:6379/0')
    max_jobs = 2              # demo parsing uses ~1-2 GB RAM per job
    job_timeout = 1800        # seconds; a long demo + visibility takes ~2 minutes
    keep_result = 3600


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    run_worker(WorkerSettings)
