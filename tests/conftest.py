"""Test isolation: the platform layer never touches the developer's .env services during tests.
Tests use a throwaway SQLite database, local storage in a temp folder, and inline jobs."""
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix='trace-tests-')
os.environ['TRACE_SKIP_DOTENV'] = '1'
os.environ['DATABASE_URL'] = 'sqlite:///%s/trace-test.db' % _TMP.replace('\\', '/')
os.environ['STORAGE_BACKEND'] = 'local'
os.environ['STORAGE_ROOT'] = os.path.join(_TMP, 'storage')
os.environ['REDIS_URL'] = ''
os.environ['KEEP_LOCAL_STORE'] = '0'  # don't leave test matches in data/matches
