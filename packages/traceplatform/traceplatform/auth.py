# traceplatform/auth.py
"""Accounts, organisations, roles and sessions (no web code; the API and the CLI both use this).

- Passwords: scrypt from the Python standard library, a random salt per password, stored as
  `scrypt$n$r$p$salt$hash` (base64). Checked in constant time.
- Sessions: a random 256-bit token goes to the client (cookie or Bearer header); the database keeps
  only its SHA-256, so a leaked database does not give working sessions.
- Roles per organisation: owner (everything), analyst (upload and analyse), player and broadcaster (view).
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from traceplatform.models import ROLES, AuthSession, Membership, Organization, User

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
MIN_PASSWORD, MAX_PASSWORD = 10, 256
SESSION_DAYS = int(os.environ.get('TRACE_SESSION_DAYS', '14'))
TOUCH_EVERY = timedelta(minutes=5)  # how often last_seen_at is written
EMAIL_RE = re.compile(r'^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$')

PERMISSIONS = {
    'view': {'owner', 'analyst', 'player', 'broadcaster'},
    'upload': {'owner', 'analyst'},
    'manage': {'owner'},
}


class AuthError(ValueError):
    """A request that cannot be done (bad input, taken email, last owner, ...). The message is safe to show."""


def utcnow():
    return datetime.now(timezone.utc)


def _aware(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite returns naive datetimes


# ---------- passwords ----------
def _b64(b):
    return base64.b64encode(b).decode('ascii')


def hash_password(password):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return 'scrypt$%d$%d$%d$%s$%s' % (SCRYPT_N, SCRYPT_R, SCRYPT_P, _b64(salt), _b64(h))


def verify_password(password, stored):
    try:
        algo, n, r, p, salt, want = stored.split('$')
        if algo != 'scrypt':
            return False
        got = hashlib.scrypt(password.encode('utf-8'), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(want)))
        return hmac.compare_digest(got, base64.b64decode(want))
    except (ValueError, TypeError, AttributeError):
        return False


_DUMMY_HASH = None


def _dummy_hash():  # used when the email is unknown, so a miss takes as long as a wrong password
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_hex(16))
    return _DUMMY_HASH


def check_password_rules(password):
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AuthError('password must be %d to %d characters' % (MIN_PASSWORD, MAX_PASSWORD))


def normalize_email(email):
    e = (email or '').strip().lower()
    if not EMAIL_RE.match(e) or len(e) > 254:
        raise AuthError('enter a valid email address')
    return e


# ---------- users and organisations ----------
def signup_open(s):
    """Sign-up is open on a fresh install (the first account) or when TRACE_OPEN_SIGNUP=1."""
    return os.environ.get('TRACE_OPEN_SIGNUP') == '1' or not s.scalar(select(func.count()).select_from(User))


def create_user(s, email, password, display_name=''):
    email = normalize_email(email)
    check_password_rules(password)
    if s.scalar(select(User).where(User.email == email)) is not None:
        raise AuthError('an account with this email already exists')
    u = User(email=email, display_name=(display_name or '').strip()[:120] or email.split('@')[0],
             password_hash=hash_password(password))
    s.add(u)
    s.flush()
    return u


def set_password(s, user, password):
    check_password_rules(password)
    user.password_hash = hash_password(password)
    end_all_sessions(s, user)


def _slug(name):
    base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:48] or 'org'
    return base


def create_org(s, name, owner=None):
    name = (name or '').strip()[:120]
    if not name:
        raise AuthError('organisation name is required')
    base = slug = _slug(name)
    while s.scalar(select(Organization).where(Organization.slug == slug)) is not None:
        slug = '%s-%s' % (base, secrets.token_hex(2))
    org = Organization(name=name, slug=slug)
    s.add(org)
    s.flush()
    if owner is not None:
        s.add(Membership(org_id=org.id, user_id=owner.id, role='owner'))
        s.flush()
    return org


def membership(s, user_id, org_id):
    return s.get(Membership, {'org_id': org_id, 'user_id': user_id})


def memberships(s, user):
    rows = s.execute(select(Organization, Membership.role).join(Membership, Membership.org_id == Organization.id)
                     .where(Membership.user_id == user.id).order_by(Organization.created_at)).all()
    return [(org, role) for org, role in rows]


def members(s, org_id):
    rows = s.execute(select(User, Membership.role).join(Membership, Membership.user_id == User.id)
                     .where(Membership.org_id == org_id).order_by(User.email)).all()
    return [(u, role) for u, role in rows]


def _owners(s, org_id):
    return s.scalar(select(func.count()).select_from(Membership)
                    .where(Membership.org_id == org_id, Membership.role == 'owner'))


def set_member(s, org_id, user, role):
    """Add a user to an organisation or change their role."""
    if role not in ROLES:
        raise AuthError('role must be one of %s' % ', '.join(ROLES))
    m = membership(s, user.id, org_id)
    if m is None:
        s.add(Membership(org_id=org_id, user_id=user.id, role=role))
    else:
        if m.role == 'owner' and role != 'owner' and _owners(s, org_id) <= 1:
            raise AuthError('an organisation needs at least one owner')
        m.role = role
    s.flush()


def remove_member(s, org_id, user_id):
    m = membership(s, user_id, org_id)
    if m is None:
        raise AuthError('not a member')
    if m.role == 'owner' and _owners(s, org_id) <= 1:
        raise AuthError('an organisation needs at least one owner')
    s.delete(m)
    s.flush()


def can(role, action):
    return role in PERMISSIONS[action]


# ---------- sessions ----------
def _token_hash(token):
    return hashlib.sha256(token.encode('ascii', 'ignore')).hexdigest()


def authenticate(s, email, password):
    """The user for a correct email + password, else None (same work either way)."""
    try:
        email = normalize_email(email)
    except AuthError:
        verify_password(password or '', _dummy_hash())
        return None
    u = s.scalar(select(User).where(User.email == email))
    ok = verify_password(password or '', u.password_hash if u is not None and u.password_hash else _dummy_hash())
    return u if ok and u is not None and u.is_active and u.password_hash else None


def start_session(s, user, user_agent=''):
    token = secrets.token_urlsafe(32)
    now = utcnow()
    s.add(AuthSession(token_hash=_token_hash(token), user_id=user.id, created_at=now, last_seen_at=now,
                      expires_at=now + timedelta(days=SESSION_DAYS), user_agent=(user_agent or '')[:255]))
    s.flush()
    return token


def resolve_session(s, token):
    """The signed-in user for a session token, or None if it is unknown, expired or the user is disabled."""
    if not token or len(token) > 128:
        return None
    sess = s.get(AuthSession, _token_hash(token))
    if sess is None:
        return None
    now = utcnow()
    if _aware(sess.expires_at) <= now:
        s.delete(sess)
        return None
    user = s.get(User, sess.user_id)
    if user is None or not user.is_active:
        return None
    if now - _aware(sess.last_seen_at) > TOUCH_EVERY:
        sess.last_seen_at = now
    return user


def end_session(s, token):
    sess = s.get(AuthSession, _token_hash(token or ''))
    if sess is not None:
        s.delete(sess)


def end_all_sessions(s, user):
    for sess in s.scalars(select(AuthSession).where(AuthSession.user_id == user.id)):
        s.delete(sess)


def get_user(s, user_id):
    try:
        return s.get(User, uuid.UUID(str(user_id)))
    except ValueError:
        return None
