# python -m tracecore.geometry fetch | visibility [match ...] [--fov 60] | evaluate [match ...]
"""Map geometry tools.

  fetch        download the pinned map asset release (meshes, radars, navs, callouts)
  visibility   write data/matches/<id>/visibility.parquet (3D line of sight + view cone + game spotting)
  evaluate     score 3D vs old 2D line of sight against the game's spotting signal
  places       build the learned callout index (data/maps/<map>_places.parquet) from stored matches
"""
import argparse
import json
import sys
import time

from tracecore.config import DATA
from tracecore.geometry import assets


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m tracecore.geometry')
    ap.add_argument('command', choices=['fetch', 'visibility', 'evaluate', 'places'])
    ap.add_argument('matches', nargs='*')
    ap.add_argument('--fov', type=float, default=None, help='view-cone half angle in degrees for sees_mask')
    a = ap.parse_args(argv)

    if a.command == 'fetch':
        assets.prefetch()
        return 0

    from tracecore.parse import store
    ids = a.matches or store.list_matches()

    if a.command == 'places':
        from tracecore.geometry import callouts
        maps_ = sorted({store.load_meta(m)['map_name'] for m in ids})
        for mp in maps_:
            ref = callouts.build_index(mp, ids)
            callouts.save_index(mp, ref)
            print('OK %-12s %d reference points from %d matches' % (mp, len(ref), ref.attrs['matches']))
        return 0

    if a.command == 'visibility':
        from tracecore.geometry.visibility import match_visibility, FOV_DEFAULT
        fov = a.fov if a.fov is not None else FOV_DEFAULT
        for mid in ids:
            t = time.time()
            meta = store.load_meta(mid)
            _, df = match_visibility(store.load_table(mid, 'frames'), store.load_table(mid, 'utility'),
                                     meta['map_name'], fov_half_angle=fov)
            df.to_parquet(store.match_dir(mid) / 'visibility.parquet', index=False)
            print('OK %-50s %d player-frames  %.1fs' % (mid, len(df), time.time() - t))
        return 0

    if a.command == 'evaluate':
        from tracecore.geometry.evaluate import evaluate
        rep = evaluate(ids)
        rep['asset_version'] = assets.version()
        out = DATA / 'reports'
        out.mkdir(exist_ok=True)
        (out / 'visibility_eval.json').write_text(json.dumps(rep, indent=2), encoding='utf-8')
        print('\n%-26s %9s %9s %7s' % ('method', 'precision', 'recall', 'F1'))
        for k, s in rep['overall'].items():
            print('%-26s %9.3f %9.3f %7.3f' % (k, s['precision'], s['recall'], s['f1']))
        print('report:', out / 'visibility_eval.json')
        return 0


if __name__ == '__main__':
    sys.exit(main())
