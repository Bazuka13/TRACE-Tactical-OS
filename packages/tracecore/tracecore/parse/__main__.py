# python -m tracecore.parse [demo.dem ...] [--legacy] [--force]
"""Parse demos into the TRACE match store (data/matches/<match_id>/) with a validation report.

  --legacy  also write the original data/ticks files (for features.py / labels.py / models)
  --force   re-parse even if a store with the current parser version exists
"""
import argparse
import logging
import sys
from pathlib import Path

from tracecore.config import DEMOS, ROOT
from tracecore.parse.demo import parse_demo, PARSER_VERSION
from tracecore.parse.store import save_match, match_dir, load_meta
from tracecore.parse.validate import validate_match


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m tracecore.parse')
    ap.add_argument('demos', nargs='*', help='demo files (default: every .dem in data/demos)')
    ap.add_argument('--legacy', action='store_true', help='also write data/ticks legacy files')
    ap.add_argument('--force', action='store_true', help='re-parse existing stores')
    a = ap.parse_args(argv)
    logging.basicConfig(filename=str(ROOT / 'parse_errors.log'), level=logging.INFO)

    paths = [Path(p) for p in a.demos] or sorted(DEMOS.glob('*.dem'))
    failed = 0
    for p in paths:
        mid = p.stem
        if not a.force and (match_dir(mid) / 'meta.json').exists() and \
                load_meta(mid).get('parser_version') == PARSER_VERSION and not a.legacy:
            print('SKIP %s (already parsed with v%s)' % (mid, PARSER_VERSION))
            continue
        try:
            md = parse_demo(p)
            rep = validate_match(md)
            save_match(md, rep)
            if a.legacy:
                from tracecore.parse.legacy import write_legacy
                write_legacy(md)
            s = rep['stats']
            print('%-4s %-50s rounds=%-3d frames=%-6d kills=%-4d %.0fs%s' % (
                'OK' if rep['ok'] else 'BAD', mid, s['rounds'], s['frames'], s.get('kills', 0),
                md.meta['parse_seconds'],
                ('  errors: ' + '; '.join(rep['errors'])) if rep['errors'] else
                ('  warnings: ' + '; '.join(rep['warnings'])) if rep['warnings'] else ''))
            failed += not rep['ok']
        except Exception as e:  # one bad demo must not stop the batch
            failed += 1
            print('FAILED', p.name, '->', e)
            logging.exception(p.name)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
