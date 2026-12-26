# python -m traceplatform migrate | ingest | matches | jobs | user | org
"""TRACE platform tools.

  migrate                         create/upgrade the database schema
  ingest FILES [--org SLUG]       store demo files and queue them for processing (inline without Redis)
  matches                         list matches and their status
  jobs                            list recent jobs
  user add EMAIL --org NAME_OR_SLUG [--role owner] [--name NAME]
                                  create an account (password asked, or TRACE_NEW_PASSWORD) and add it to an
                                  organisation; a name that is not an existing slug creates that organisation
  user password EMAIL             set a new password (signs out every session)
  user disable EMAIL | enable EMAIL
  org list                        organisations, members and roles
"""
import argparse
import getpass
import os
import sys

from sqlalchemy import func, select


def _password():
    pw = os.environ.get('TRACE_NEW_PASSWORD')
    if pw:
        return pw
    pw = getpass.getpass('password: ')
    if pw != getpass.getpass('again: '):
        raise SystemExit('passwords differ')
    return pw


def _user_cmd(s, a):
    from traceplatform import auth
    from traceplatform.models import Organization, User
    if not a.args:
        raise SystemExit('user %s needs an EMAIL' % a.sub)
    email = auth.normalize_email(a.args[0])
    u = s.scalar(select(User).where(User.email == email))
    if a.sub == 'add':
        if not a.org:
            raise SystemExit('user add needs --org')
        if u is None:
            u = auth.create_user(s, email, _password(), a.name or '')
        org = s.scalar(select(Organization).where(Organization.slug == a.org))
        if org is None:
            org = auth.create_org(s, a.org)
        auth.set_member(s, org.id, u, a.role)
        print('%s is %s of %s (%s)' % (email, a.role, org.name, org.slug))
        return 0
    if u is None:
        raise SystemExit('no account %s' % email)
    if a.sub == 'password':
        auth.set_password(s, u, _password())
        print('password changed; all sessions signed out')
    elif a.sub in ('disable', 'enable'):
        u.is_active = a.sub == 'enable'
        if not u.is_active:
            auth.end_all_sessions(s, u)
        print('%s %sd' % (email, a.sub))
    else:
        raise SystemExit('unknown: user %s' % a.sub)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m traceplatform')
    ap.add_argument('command', choices=['migrate', 'ingest', 'matches', 'jobs', 'user', 'org'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--org', help='organisation slug (ingest, user add)')
    ap.add_argument('--role', default='owner', help='owner | analyst | player | broadcaster')
    ap.add_argument('--name', help='display name (user add)')
    a = ap.parse_args(argv)

    from traceplatform import migrate
    migrate.upgrade()
    if a.command == 'migrate':
        print('database is at the latest schema')
        return 0

    from traceplatform.auth import AuthError
    from traceplatform.db import session_scope
    from traceplatform.models import Job, Match, Organization

    if a.command == 'ingest':
        from traceplatform.ingest import register_demo
        from traceplatform.jobs import enqueue
        org_id = None
        if a.org:
            with session_scope() as s:
                org = s.scalar(select(Organization).where(Organization.slug == a.org))
                if org is None:
                    raise SystemExit('no organisation %s' % a.org)
                org_id = org.id
        for f in a.args:
            r = register_demo(f, org_id=org_id)
            if r['job_id']:
                mode = enqueue(r['job_id'])
                print('%-8s %s -> match %s (job %s)' % (mode, f, r['match_id'], r['job_id']))
            else:
                print('dedup    %s -> existing match %s (%s)' % (f, r['match_id'], r['status']))
        return 0

    if a.command == 'user':
        if not a.args:
            raise SystemExit('usage: user add|password|disable|enable EMAIL')
        a.sub, a.args = a.args[0], a.args[1:]
        try:
            with session_scope() as s:
                return _user_cmd(s, a)
        except AuthError as e:
            raise SystemExit(str(e))

    with session_scope() as s:
        if a.command == 'org':
            from traceplatform import auth
            for org in s.scalars(select(Organization).order_by(Organization.created_at)):
                n = s.scalar(select(func.count()).select_from(Match).where(Match.org_id == org.id))
                print('%-24s %-30s %d matches' % (org.slug, org.name, n))
                for u, role in auth.members(s, org.id):
                    print('    %-11s %s%s' % (role, u.email, '' if u.is_active else '  (disabled)'))
        elif a.command == 'matches':
            for m in s.scalars(select(Match).order_by(Match.created_at)):
                print('%s  %-10s %-45s %s-%s  %s' % (m.id, m.status, m.title[:45], m.score0, m.score1, m.error or ''))
        else:
            for j in s.scalars(select(Job).order_by(Job.created_at.desc()).limit(30)):
                dur = (j.finished_at - j.started_at).total_seconds() if j.finished_at and j.started_at else None
                print('%s  %-12s %-10s attempts=%d %s %s' % (j.id, j.kind, j.status, j.attempts,
                                                             '%.0fs' % dur if dur else '', j.error or ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
