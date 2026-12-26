# services/api/deps.py
"""Shared request handling for API v1: database setup, the signed-in user and the active organisation.

A request is signed in by the `trace_session` cookie (browser) or an `Authorization: Bearer <token>`
header (scripts). The organisation is chosen with the `X-Org` header (slug or id); without it, the
user's first organisation is used. Every match, job and upload query is limited to that organisation.
"""
import os
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache

from fastapi import HTTPException, Request
from sqlalchemy import select

from traceplatform import auth
from traceplatform.db import session_scope
from traceplatform.models import Organization

COOKIE = 'trace_session'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get(
    'ALLOWED_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000'
).split(',') if o.strip()]


@lru_cache(maxsize=1)
def ensure_db():
    from traceplatform import migrate
    migrate.upgrade()
    return True


@dataclass(frozen=True)
class Ctx:
    user_id: uuid.UUID
    email: str
    org_id: uuid.UUID
    org_slug: str
    role: str


def token_from(request: Request):
    h = request.headers.get('authorization', '')
    if h.lower().startswith('bearer '):
        return h[7:].strip(), 'bearer'
    return request.cookies.get(COOKIE), 'cookie'


def check_origin(request: Request, via):
    """Cookie-signed requests that change something must come from TRACE's own pages (CSRF guard on top of
    SameSite=Lax). Bearer-token requests are not sent by browsers on their own, so they skip this."""
    if via != 'cookie' or request.method in SAFE_METHODS:
        return
    origin = request.headers.get('origin')
    if origin is None:
        return
    own = '%s://%s' % (request.url.scheme, request.headers.get('host', ''))
    if origin != own and origin not in ALLOWED_ORIGINS and '*' not in ALLOWED_ORIGINS:
        raise HTTPException(403, 'request from an unknown origin')


def current_user(request: Request):
    """(user_id, email) of the signed-in user, or 401."""
    ensure_db()
    token, via = token_from(request)
    if not token:
        raise HTTPException(401, 'sign in first')
    check_origin(request, via)
    with session_scope() as s:
        u = auth.resolve_session(s, token)
        if u is None:
            raise HTTPException(401, 'session expired, sign in again')
        return u.id, u.email


def _pick_org(s, user_id, wanted):
    rows = auth.memberships(s, auth.get_user(s, user_id))
    if not rows:
        raise HTTPException(403, 'you are not a member of any organisation')
    if not wanted:
        return rows[0]
    for org, role in rows:
        if wanted in (org.slug, str(org.id)):
            return org, role
    raise HTTPException(404, 'organisation not found')


def org_ctx(action='view'):
    """Dependency: the signed-in user in the chosen organisation, allowed to do `action`."""
    def dep(request: Request) -> Ctx:
        user_id, email = current_user(request)
        with session_scope() as s:
            org, role = _pick_org(s, user_id, request.headers.get('x-org', '').strip())
            if not auth.can(role, action):
                raise HTTPException(403, 'your role (%s) cannot %s here' % (role, action))
            return Ctx(user_id=user_id, email=email, org_id=org.id, org_slug=org.slug, role=role)
    return dep


def org_by_key(s, key):
    q = select(Organization).where(Organization.slug == key)
    try:
        q = select(Organization).where((Organization.slug == key) | (Organization.id == uuid.UUID(key)))
    except ValueError:
        pass
    return s.scalar(q)


class RateLimit:
    """Failed sign-ins per key in a sliding window (in memory: one API process)."""

    def __init__(self, limit, window_s):
        self.limit, self.window = limit, window_s
        self.hits = defaultdict(deque)

    def blocked(self, key):
        q, now = self.hits[key], time.monotonic()
        while q and now - q[0] > self.window:
            q.popleft()
        return len(q) >= self.limit

    def fail(self, key):
        self.hits[key].append(time.monotonic())

    def clear(self, key):
        self.hits.pop(key, None)


LOGIN_BY_IP = RateLimit(20, 15 * 60)
LOGIN_BY_EMAIL = RateLimit(5, 15 * 60)
