# python -m tracecore.corpus <command>
"""Training corpus tools.

  list    --source hf|DIR [--events X] [--limit N]   show what would be processed
  build   --source hf|DIR [--limit N] [--hours H]     parse demos into match stores + manifest
  package OUT.zip                                    zip valid stores + manifest (for download)
  import  BUNDLE.zip                                 merge a bundle into data/matches + manifest
  index                                              add existing local stores to the manifest
  stats                                              corpus summary (maps, events, validity)
  places                                             rebuild learned callout indexes for every map
"""
import argparse
import sys

from tracecore.corpus import manifest as M


def items_for(a):
    from tracecore.corpus import sources
    if a.source == 'hf':
        items = sources.hf_items(a.repo, events=a.events)
    else:
        items = sources.local_items(a.source)
    return sources.spread(items, limit=a.limit, seed=a.seed)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m tracecore.corpus')
    ap.add_argument('command', choices=['list', 'build', 'package', 'import', 'index', 'stats', 'places'])
    ap.add_argument('target', nargs='?', help='zip path for package/import')
    ap.add_argument('--source', default='hf', help="'hf' or a local folder")
    ap.add_argument('--repo', default='PriceWang/cs2dem')
    ap.add_argument('--events', nargs='*', help='only events whose folder name contains one of these')
    ap.add_argument('--limit', type=int, default=None, help='max archives/demos to take')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--hours', type=float, default=None, help='stop cleanly after this many hours')
    ap.add_argument('--no-visibility', action='store_true')
    ap.add_argument('--manifest', default=str(M.MANIFEST))
    a = ap.parse_args(argv)

    if a.command == 'list':
        its = items_for(a)
        for it in its:
            print('%-40s %s' % (it.event[:40], it.path))
        print('%d items' % len(its))
    elif a.command == 'build':
        from tracecore.corpus.build import build
        st = build(items_for(a), a.manifest, budget_s=a.hours * 3600 if a.hours else None,
                   visibility=not a.no_visibility)
        print('done:', st)
    elif a.command == 'package':
        from tracecore.corpus.build import package
        n = package(a.target or 'trace_corpus.zip', a.manifest)
        print('packaged %d matches -> %s' % (n, a.target or 'trace_corpus.zip'))
    elif a.command == 'import':
        from tracecore.corpus.build import import_bundle
        import_bundle(a.target, a.manifest)
    elif a.command == 'index':
        from tracecore.corpus.build import rebuild_from_stores
        print('added %d local stores to the manifest' % rebuild_from_stores(a.manifest))
    elif a.command == 'places':
        from tracecore.geometry import callouts
        df = M.load(a.manifest)
        ok = df[(df.valid == 'True') & (df.duplicate_of == '')]
        for mp, g in ok.groupby('map_name'):
            ref = callouts.build_index(mp, list(g.match_id))
            callouts.save_index(mp, ref)
            print('%-12s %d reference points from %d matches' % (mp, len(ref), ref.attrs['matches']))
    else:
        df = M.load(a.manifest)
        ok = df[(df.valid == 'True') & (df.duplicate_of == '')]
        print('rows %d | usable maps %d | duplicates %d | failed %d' % (
            len(df), len(ok), (df.duplicate_of != '').sum(), ((df.valid != 'True') & (df.duplicate_of == '')).sum()))
        print('\nby map:\n%s' % ok.map_name.value_counts().to_string())
        print('\nby event year:\n%s' % ok.event_year.replace('', 'unknown').value_counts().sort_index().to_string())
        print('\nrounds: %d | events: %d | store size: %.0f MB' % (
            ok.n_rounds.replace('', '0').astype(int).sum(), ok.event.replace('', None).nunique(),
            ok.store_mb.replace('', '0').astype(float).sum()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
