# traceplatform/config.py
"""Settings from environment variables, with the repo-root .env loaded if present.

Every service has a local fallback so TRACE runs (and tests pass) without Docker:
  DATABASE_URL empty -> SQLite at data/trace.db
  REDIS_URL empty    -> jobs run inline in the calling process
  STORAGE_BACKEND    -> 'local' (data/storage/) unless set to 's3'
"""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tracecore.config import ROOT, DATA


def load_dotenv(path=ROOT / '.env'):
    """Minimal .env reader: KEY=VALUE lines; existing environment variables win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    storage_backend: str
    storage_root: Path
    s3_endpoint_url: str
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: str
    s3_region: str
    keep_local_store: bool
    max_upload_mb: int

    @property
    def inline_jobs(self):
        return not self.redis_url


@lru_cache(maxsize=1)
def get_settings():
    if os.environ.get('TRACE_SKIP_DOTENV') != '1':
        load_dotenv()
    env = os.environ.get
    return Settings(
        database_url=env('DATABASE_URL') or 'sqlite:///%s' % (DATA / 'trace.db').as_posix(),
        redis_url=env('REDIS_URL', ''),
        storage_backend=(env('STORAGE_BACKEND') or 'local').lower(),
        storage_root=Path(env('STORAGE_ROOT') or DATA / 'storage'),
        s3_endpoint_url=env('S3_ENDPOINT_URL', ''),
        s3_bucket=env('S3_BUCKET', 'trace'),
        s3_access_key=env('S3_ACCESS_KEY', ''),
        s3_secret_key=env('S3_SECRET_KEY', ''),
        s3_region=env('S3_REGION', 'us-east-1'),
        keep_local_store=env('KEEP_LOCAL_STORE', '1') != '0',
        max_upload_mb=int(env('MAX_UPLOAD_MB', '2048')),
    )
