# traceplatform/db.py
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from traceplatform.config import get_settings


@lru_cache(maxsize=4)
def get_engine(url=None):
    url = url or get_settings().database_url
    kw = {'pool_pre_ping': True}
    if url.startswith('sqlite'):
        kw['connect_args'] = {'check_same_thread': False}
    eng = create_engine(url, **kw)
    if url.startswith('sqlite'):
        @event.listens_for(eng, 'connect')
        def _fk_on(conn, _):  # SQLite needs foreign keys switched on per connection
            conn.execute('PRAGMA foreign_keys=ON')
    return eng


def session_factory(url=None):
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)


@contextmanager
def session_scope(url=None):
    s = session_factory(url)()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
