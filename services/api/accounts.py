# services/api/accounts.py
"""Accounts API: sign-up, sign-in/out, the current user, organisations and their members."""
import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from deps import (COOKIE, LOGIN_BY_EMAIL, LOGIN_BY_IP, Ctx, current_user, ensure_db, org_ctx, token_from)
from traceplatform import auth
from traceplatform.db import session_scope

router = APIRouter(prefix='/api/v1', tags=['accounts'])


class SignUp(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=auth.MAX_PASSWORD)
    display_name: str = Field('', max_length=120)
    org_name: str = Field(max_length=120)


class SignIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=auth.MAX_PASSWORD)


class PasswordChange(BaseModel):
    current: str = Field(max_length=auth.MAX_PASSWORD)
    new: str = Field(max_length=auth.MAX_PASSWORD)


class NewOrg(BaseModel):
    name: str = Field(max_length=120)


class NewMember(BaseModel):
    email: str = Field(max_length=254)
    role: str
    password: str | None = Field(None, max_length=auth.MAX_PASSWORD)  # needed when the account is new
    display_name: str = Field('', max_length=120)


class RoleChange(BaseModel):
    role: str


def _set_cookie(resp: Response, token):
    resp.set_cookie(COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True, samesite='lax',
                    secure=os.environ.get('TRACE_COOKIE_SECURE') == '1', path='/')


def _me(s, user, token=None):
    out = {'user': {'id': str(user.id), 'email': user.email, 'display_name': user.display_name},
           'orgs': [{'id': str(o.id), 'slug': o.slug, 'name': o.name, 'role': r} for o, r in auth.memberships(s, user)]}
    if token:
        out['token'] = token  # for scripts using the Bearer header; browsers use the cookie
    return out


def _bad(e):
    return HTTPException(422, str(e))


@router.get('/auth/config')
def auth_config():
    ensure_db()
    with session_scope() as s:
        return {'signup_open': auth.signup_open(s)}


@router.post('/auth/signup', status_code=201)
def signup(body: SignUp, request: Request, response: Response):
    ensure_db()
    with session_scope() as s:
        if not auth.signup_open(s):
            raise HTTPException(403, 'sign-up is closed: ask an organisation owner to add you')
        try:
            u = auth.create_user(s, body.email, body.password, body.display_name)
            auth.create_org(s, body.org_name, owner=u)
        except auth.AuthError as e:
            raise _bad(e)
        token = auth.start_session(s, u, request.headers.get('user-agent', ''))
        _set_cookie(response, token)
        return _me(s, u, token)


@router.post('/auth/login')
def login(body: SignIn, request: Request, response: Response):
    ensure_db()
    ip = request.client.host if request.client else '?'
    email = (body.email or '').strip().lower()
    if LOGIN_BY_IP.blocked(ip) or LOGIN_BY_EMAIL.blocked(email):
        raise HTTPException(429, 'too many failed sign-ins, try again in 15 minutes')
    with session_scope() as s:
        u = auth.authenticate(s, body.email, body.password)
        if u is None:
            LOGIN_BY_IP.fail(ip)
            LOGIN_BY_EMAIL.fail(email)
            raise HTTPException(401, 'wrong email or password')
        LOGIN_BY_EMAIL.clear(email)
        token = auth.start_session(s, u, request.headers.get('user-agent', ''))
        _set_cookie(response, token)
        return _me(s, u, token)


@router.post('/auth/logout')
def logout(request: Request, response: Response):
    ensure_db()
    token, _ = token_from(request)
    if token:
        with session_scope() as s:
            auth.end_session(s, token)
    response.delete_cookie(COOKIE, path='/')
    return {'ok': True}


@router.get('/auth/me')
def me(request: Request):
    user_id, _ = current_user(request)
    with session_scope() as s:
        return _me(s, auth.get_user(s, user_id))


@router.post('/auth/password')
def change_password(body: PasswordChange, request: Request, response: Response):
    user_id, email = current_user(request)
    with session_scope() as s:
        u = auth.authenticate(s, email, body.current)
        if u is None or u.id != user_id:
            raise HTTPException(401, 'current password is wrong')
        try:
            auth.set_password(s, u, body.new)  # signs out every session
        except auth.AuthError as e:
            raise _bad(e)
        token = auth.start_session(s, u, request.headers.get('user-agent', ''))
        _set_cookie(response, token)
        return {'ok': True}


@router.post('/orgs', status_code=201)
def create_org(body: NewOrg, request: Request):
    user_id, _ = current_user(request)
    with session_scope() as s:
        try:
            org = auth.create_org(s, body.name, owner=auth.get_user(s, user_id))
        except auth.AuthError as e:
            raise _bad(e)
        return {'id': str(org.id), 'slug': org.slug, 'name': org.name, 'role': 'owner'}


def _member_rows(s, org_id):
    return [{'user_id': str(u.id), 'email': u.email, 'display_name': u.display_name, 'role': r}
            for u, r in auth.members(s, org_id)]


@router.get('/org/members')
def list_members(ctx: Ctx = Depends(org_ctx('view'))):
    with session_scope() as s:
        return {'org': ctx.org_slug, 'members': _member_rows(s, ctx.org_id)}


@router.post('/org/members', status_code=201)
def add_member(body: NewMember, ctx: Ctx = Depends(org_ctx('manage'))):
    """Add an existing account to the organisation, or create the account (with an initial password)."""
    from sqlalchemy import select
    from traceplatform.models import User
    with session_scope() as s:
        try:
            email = auth.normalize_email(body.email)
            u = s.scalar(select(User).where(User.email == email))
            if u is None:
                if not body.password:
                    raise auth.AuthError('no account with this email: give an initial password to create it')
                u = auth.create_user(s, email, body.password, body.display_name)
            elif auth.membership(s, u.id, ctx.org_id) is not None:
                raise auth.AuthError('already a member')
            auth.set_member(s, ctx.org_id, u, body.role)
        except auth.AuthError as e:
            raise _bad(e)
        return {'org': ctx.org_slug, 'members': _member_rows(s, ctx.org_id)}


@router.patch('/org/members/{user_id}')
def change_role(user_id: str, body: RoleChange, ctx: Ctx = Depends(org_ctx('manage'))):
    with session_scope() as s:
        u = auth.get_user(s, user_id)
        if u is None or auth.membership(s, u.id, ctx.org_id) is None:
            raise HTTPException(404, 'member not found')
        try:
            auth.set_member(s, ctx.org_id, u, body.role)
        except auth.AuthError as e:
            raise _bad(e)
        return {'org': ctx.org_slug, 'members': _member_rows(s, ctx.org_id)}


@router.delete('/org/members/{user_id}')
def remove_member(user_id: str, ctx: Ctx = Depends(org_ctx('manage'))):
    with session_scope() as s:
        u = auth.get_user(s, user_id)
        if u is None:
            raise HTTPException(404, 'member not found')
        try:
            auth.remove_member(s, ctx.org_id, u.id)
        except auth.AuthError as e:
            raise _bad(e)
        return {'org': ctx.org_slug, 'members': _member_rows(s, ctx.org_id)}
