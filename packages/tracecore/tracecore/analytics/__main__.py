"""python -m tracecore.analytics COMMAND

  run [IDS...]       compute and save analytics for the given (default: all) stored matches
  validate [IDS...]  compare computed stats with the game's scoreboard on every match that has one
  show ID            print the player table of one match
  scout TEAM         scouting report for a team across stored matches (--map to restrict)
"""
import argparse
import sys
import time

import pandas as pd

from tracecore import analytics
from tracecore.parse import store


def _ids(given):
    return given or store.list_matches()


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m tracecore.analytics')
    ap.add_argument('command', choices=['run', 'validate', 'show', 'scout'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--map', default=None)
    a = ap.parse_args(argv)
    pd.set_option('display.width', 250)
    pd.set_option('display.max_columns', 40)

    if a.command == 'run':
        t0, fails = time.time(), []
        ids = _ids(a.args)
        for m in ids:
            try:
                analytics.run(m)
            except Exception as e:  # report and continue: one bad store must not stop the batch
                fails.append((m, repr(e)))
        print('analytics for %d matches in %.0fs, %d failed' % (len(ids) - len(fails), time.time() - t0, len(fails)))
        for m, e in fails:
            print('  FAILED', m, e)
        return 1 if fails else 0

    if a.command == 'validate':
        from tracecore.analytics import reference as R
        parts = []
        for m in _ids(a.args):
            sb = store.load_table(m, 'scoreboard')
            if sb.empty:
                continue
            c = R.compare(analytics.run(m, save=False)['players'], sb, R.patch_of(store.load_meta(m)))
            parts.append(c.assign(match_id=m))
        if not parts:
            print('no stored match has a scoreboard (parser 2.1.0+, or back-fill with a local demo)')
            return 1
        allc = pd.concat(parts, ignore_index=True)
        print('%d matches with a scoreboard' % allc.match_id.nunique())
        print(R.summary(allc).to_string(index=False))
        return 0

    if a.command == 'show':
        p = analytics.run(a.args[0], save=False)['players']
        cols = ['name', 'team_id', 'kills', 'deaths', 'assists', 'adr', 'kast_pct', 'hs_pct', 'opening_kills',
                'opening_deaths', 'trade_kills', 'traded_deaths', 'k3', 'k4', 'k5', 'clutches_won', 'utility_damage',
                'enemies_flashed']
        print(p.sort_values(['team_id', 'kills'], ascending=[True, False])[cols].to_string(index=False))
        return 0

    if a.command == 'scout':
        from tracecore.analytics import scouting
        rep = scouting.report(' '.join(a.args), map_name=a.map)
        print(scouting.format_report(rep))
        return 0


if __name__ == '__main__':
    sys.exit(main())
