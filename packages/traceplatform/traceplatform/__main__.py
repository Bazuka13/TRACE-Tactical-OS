# python -m traceplatform migrate | ingest <demo.dem ...> | matches | jobs
"""TRACE platform tools.

  migrate          create/upgrade the database schema
  ingest FILES     store demo files and queue them for processing (runs inline without Redis)
  matches          list matches and their status
  jobs             list recent jobs
"""
import argparse
import sys

from sqlalchemy import select


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m traceplatform')
    ap.add_argument('command', choices=['migrate', 'ingest', 'matches', 'jobs'])
    ap.add_argument('files', nargs='*')
    a = ap.parse_args(argv)

    from traceplatform import migrate
    migrate.upgrade()
    if a.command == 'migrate':
        print('database is at the latest schema')
        return 0

    from traceplatform.db import session_scope
    from traceplatform.models import Job, Match

    if a.command == 'ingest':
        from traceplatform.ingest import register_demo
        from traceplatform.jobs import enqueue
        bad = 0
        for f in a.files:
            r = register_demo(f)
            if r['job_id']:
                mode = enqueue(r['job_id'])
                print('%-8s %s -> match %s (job %s)' % (mode, f, r['match_id'], r['job_id']))
            else:
                print('dedup    %s -> existing match %s (%s)' % (f, r['match_id'], r['status']))
        return 1 if bad else 0

    with session_scope() as s:
        if a.command == 'matches':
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
