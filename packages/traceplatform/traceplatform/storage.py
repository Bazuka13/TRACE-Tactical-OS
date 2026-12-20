# traceplatform/storage.py
"""Object storage behind one small interface: local disk (dev/tests) or any S3-compatible service
(SeaweedFS locally; AWS S3 / Cloudflare R2 in production).

Key layout:
  demos/<org_id>/<sha256>.dem          uploaded demo files (deduplicated per organisation)
  matches/<match_id>/<file>            the match store (meta.json, *.parquet, validation.json)
"""
import hashlib
import shutil
from functools import lru_cache
from pathlib import Path

from traceplatform.config import get_settings


def demo_key(org_id, sha256):
    return 'demos/%s/%s.dem' % (org_id, sha256)


def match_prefix(match_id):
    return 'matches/%s/' % match_id


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class LocalStorage:
    backend = 'local'

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key):
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError('key escapes storage root: %s' % key)
        return p

    def put_file(self, key, path):
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)

    def put_bytes(self, key, data):
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)

    def get_file(self, key, dest):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self._path(key), dest)
        return Path(dest)

    def get_bytes(self, key):
        return self._path(key).read_bytes()

    def exists(self, key):
        return self._path(key).exists()

    def delete(self, key):
        self._path(key).unlink(missing_ok=True)

    def list(self, prefix):
        base = self._path(prefix.rstrip('/') or '.')
        if base.is_file():
            return [prefix]
        if not base.exists():
            return []
        return sorted(p.relative_to(self.root).as_posix() for p in base.rglob('*') if p.is_file())


class S3Storage:
    backend = 's3'

    def __init__(self, endpoint_url, bucket, access_key, secret_key, region):
        import boto3
        from botocore.config import Config
        self.bucket = bucket
        self.s3 = boto3.client('s3', endpoint_url=endpoint_url or None, aws_access_key_id=access_key,
                               aws_secret_access_key=secret_key, region_name=region,
                               config=Config(s3={'addressing_style': 'path'}, retries={'max_attempts': 5}))
        self._ensure_bucket()

    def _ensure_bucket(self):
        from botocore.exceptions import ClientError
        try:
            self.s3.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.s3.create_bucket(Bucket=self.bucket)

    def put_file(self, key, path):
        self.s3.upload_file(str(path), self.bucket, key)

    def put_bytes(self, key, data):
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get_file(self, key, dest):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        self.s3.download_file(self.bucket, key, str(dest))
        return Path(dest)

    def get_bytes(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=key)['Body'].read()

    def exists(self, key):
        from botocore.exceptions import ClientError
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def delete(self, key):
        self.s3.delete_object(Bucket=self.bucket, Key=key)

    def list(self, prefix):
        out = []
        for page in self.s3.get_paginator('list_objects_v2').paginate(Bucket=self.bucket, Prefix=prefix):
            out.extend(o['Key'] for o in page.get('Contents', []))
        return sorted(out)


def make_storage(settings=None):
    s = settings or get_settings()
    if s.storage_backend == 's3':
        return S3Storage(s.s3_endpoint_url, s.s3_bucket, s.s3_access_key, s.s3_secret_key, s.s3_region)
    if s.storage_backend == 'local':
        return LocalStorage(s.storage_root)
    raise ValueError('unknown STORAGE_BACKEND %r (use local or s3)' % s.storage_backend)


@lru_cache(maxsize=1)
def get_storage():
    return make_storage()


def upload_dir(storage, local_dir, prefix):
    """Upload every file under local_dir to prefix; returns the keys."""
    keys = []
    for p in sorted(Path(local_dir).rglob('*')):
        if p.is_file():
            k = prefix + p.relative_to(local_dir).as_posix()
            storage.put_file(k, p)
            keys.append(k)
    return keys


def download_prefix(storage, prefix, local_dir):
    """Download every object under prefix into local_dir (used to rebuild a local store cache)."""
    for k in storage.list(prefix):
        storage.get_file(k, Path(local_dir) / k[len(prefix):])
    return Path(local_dir)
