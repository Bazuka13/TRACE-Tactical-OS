# services/api/main.py  run: uvicorn main:app --app-dir services/api --port 8000
"""The TRACE API: accounts and organisations (accounts.py), the platform API v1 (v1.py) and the web app's
built files (apps/web/dist) with a fallback to index.html for the app's own pages."""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from tracecore.config import ROOT

from accounts import router as accounts_router
from v1 import router as v1_router

# Comma-separated list of browser origins allowed to call the API. '*' allows all (not for production).
ALLOWED = [o.strip() for o in os.environ.get(
    'ALLOWED_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000'
).split(',') if o.strip()]

app = FastAPI(title='TRACE API')
app.include_router(accounts_router)
app.include_router(v1_router)
app.add_middleware(GZipMiddleware, minimum_size=2048)  # replays and stats compress ~10x
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED if '*' not in ALLOWED else ['*'],
    allow_credentials='*' not in ALLOWED,  # the session cookie is sent only to listed origins
    allow_methods=['*'],
    allow_headers=['*'],
)


@app.get('/health')
def health():
    from tracecore.models import threat, winprob
    return {'status': 'ok', 'service': 'trace-api',
            'models': {'winprob': winprob.load() is not None, 'threat': threat.load() is not None}}


DIST_DIR = ROOT / 'apps' / 'web' / 'dist'  # the web app's production build, served when present


class SPAStaticFiles(StaticFiles):
    """The web app's files; any other page path (/match/<id>, /scouting, ...) gets index.html so the
    app's router can open it. API paths keep their 404."""

    async def get_response(self, path, scope):
        from starlette.exceptions import HTTPException as StarletteHTTPException
        try:
            resp = await super().get_response(path, scope)
        except StarletteHTTPException as e:
            p = path.replace('\\', '/')  # Starlette gives an OS path (backslashes on Windows)
            if e.status_code != 404 or p.startswith('api/') or '.' in p.rsplit('/', 1)[-1]:
                raise
            return await super().get_response('index.html', scope)
        return resp


if DIST_DIR.exists():
    app.mount('/', SPAStaticFiles(directory=str(DIST_DIR), html=True), name='frontend')
