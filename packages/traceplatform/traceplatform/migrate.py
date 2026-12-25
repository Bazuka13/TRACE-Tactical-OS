# traceplatform/migrate.py
"""Apply database migrations: python -m traceplatform migrate (also called on service start)."""
from pathlib import Path

from alembic import command
from alembic.config import Config

from traceplatform.config import get_settings

HERE = Path(__file__).resolve().parent


def alembic_config(url=None):
    cfg = Config(str(HERE / 'alembic.ini'))
    cfg.set_main_option('script_location', str(HERE / 'migrations'))
    cfg.set_main_option('sqlalchemy.url', (url or get_settings().database_url).replace('%', '%%'))
    return cfg


def upgrade(url=None, revision='head'):
    url = url or get_settings().database_url
    if url.startswith('sqlite:///'):
        Path(url[len('sqlite:///'):]).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(url), revision)


def revision(message, url=None):
    command.revision(alembic_config(url), message=message, autogenerate=True)
