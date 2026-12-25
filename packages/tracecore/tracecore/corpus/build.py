# tracecore/corpus/build.py
"""Build, package and import the training corpus.

build():   source items -> download -> unpack -> per demo: dedupe, parse, validate, 3D visibility,
           match store, manifest row -> delete the demo. Stops cleanly at a time budget and resumes
           on the next run (items already in the manifest are skipped).
package(): zip the match stores + manifest for download (Kaggle output).
import_bundle(): merge such a zip into this machine's data/matches and data/corpus/manifest.csv.
"""
import hashlib
import json
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

from tracecore.corpus import manifest as M
from tracecore.corpus.extract import extract
from tracecore.parse.demo import file_sha256

SAFE = re.compile(r'[^A-Za-z0-9_-]+')


def corpus_match_id(series, inner_name):
    """Readable, filesystem/URL-safe id: <series>__<demo stem>, at most 128 chars."""
    stem = Path(inner_name).stem
    raw = '%s__%s' % (series, stem) if series and series not in stem else stem
    mid = SAFE.sub('-', raw).strip('-')
    if len(mid) > 128:
        h = hashlib.sha1(mid.encode()).hexdigest()[:10]
        mid = mid[:117] + '-' + h
    return mid


def known_shas(manifest_df):
    from tracecore.parse import store
    shas = set(manifest_df.sha256[manifest_df.sha256 != ''])
    for mid in store.list_matches():
        try:
            shas.add(store.load_meta(mid).get('source_sha256', ''))
        except Exception:  # noqa: BLE001
            pass
    shas.discard('')
    return shas


def process_demo(dem, match_id, visibility=True):
    """Parse one demo into the store; returns (meta, validation, store_dir)."""
    from tracecore.parse.demo import parse_demo
    from tracecore.parse.store import save_match
    from tracecore.parse.validate import validate_match
    md = parse_demo(dem, match_id=match_id)
    rep = validate_match(md)
    out = save_match(md, rep)
    if visibility and rep['ok']:
        try:
            from tracecore.geometry.visibility import match_visibility
            _, vis = match_visibility(md['frames'], md['utility'], md.meta['map_name'])
            vis.to_parquet(out / 'visibility.parquet', index=False)
        except Exception as e:  # noqa: BLE001  (unknown map etc.: keep the match, note it)
            rep.setdefault('warnings', []).append('visibility not computed: %s' % e)
            (out / 'validation.json').write_text(json.dumps(rep, indent=2, default=str), encoding='utf-8')
    return md.meta, rep, out


def build(items, manifest_path=M.MANIFEST, budget_s=None, workdir=None, visibility=True, log=print):
    t0 = time.time()
    df = M.load(manifest_path)
    done = set(df.source_path)
    shas = known_shas(df)
    stats = {'items': 0, 'maps': 0, 'duplicates': 0, 'failed': 0, 'skipped': 0}
    workdir = Path(workdir or tempfile.mkdtemp(prefix='trace-corpus-'))
    for item in items:
        if item.path in done:
            stats['skipped'] += 1
            continue
        if budget_s and time.time() - t0 > budget_s:
            log('time budget reached after %d items; run again to continue' % stats['items'])
            break
        tmp = workdir / ('item%d' % stats['items'])
        rows = []
        try:
            t1 = time.time()
            archive = item.fetch(tmp)
            log('[%s] fetched %s (%.0f MB, %.0fs)' % (item.event, Path(item.path).name,
                                                    archive.stat().st_size / 1e6, time.time() - t1))
            demos = extract(archive, tmp / 'x')
            if archive.parent == tmp:  # we own it: free the disk before parsing
                archive.unlink(missing_ok=True)
            if not demos:
                raise RuntimeError('archive contains no .dem files')
            for dem in demos:
                inner = dem.name
                try:
                    sha = file_sha256(dem)
                    if sha in shas:
                        stats['duplicates'] += 1
                        log('   duplicate, skipped: %s' % inner)
                        rows.append(M.failure_row(item.source, item.path, inner, 'duplicate', item.event, item.series)
                                    | {'sha256': sha, 'duplicate_of': 'known'})
                        continue
                    mid = corpus_match_id(item.series, inner)
                    t2 = time.time()
                    meta, rep, out = process_demo(dem, mid, visibility)
                    shas.add(sha)
                    rows.append(M.row_from_store(meta, rep, out, item.source, item.path, inner, item.event, item.series))
                    stats['maps'] += 1
                    log('   OK %-60s %-11s rounds=%-3s %.0fs%s' % (mid[:60], meta['map_name'], meta['n_rounds'],
                                                                  time.time() - t2, '' if rep['ok'] else ' INVALID'))
                except Exception as e:  # noqa: BLE001  (one bad demo must not stop the batch)
                    stats['failed'] += 1
                    log('   FAILED %s: %s' % (inner, e))
                    rows.append(M.failure_row(item.source, item.path, inner, e, item.event, item.series))
                finally:
                    if tmp in dem.parents:
                        dem.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001
            stats['failed'] += 1
            log('FAILED item %s: %s' % (item.path, e))
            rows.append(M.failure_row(item.source, item.path, '', e, item.event, item.series))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        stats['items'] += 1
        df = M.append(df, rows)
        M.save(df, manifest_path)  # after every item, so a crash loses at most one item
    shutil.rmtree(workdir, ignore_errors=True)
    stats['seconds'] = round(time.time() - t0)
    return stats


def rebuild_from_stores(manifest_path=M.MANIFEST, source='local'):
    """Add every local match store not yet in the manifest (e.g. the original 18 demos)."""
    from tracecore.parse import store
    df = M.load(manifest_path)
    have = set(df.match_id)
    rows = []
    for mid in store.list_matches():
        if mid in have:
            continue
        meta = store.load_meta(mid)
        rows.append(M.row_from_store(meta, store.load_validation(mid), store.match_dir(mid), source=source,
                                     source_path='data/demos/' + meta.get('source_file', mid)))
    df = M.mark_duplicates(M.append(df, rows))
    M.save(df, manifest_path)
    return len(rows)


def package(out_zip, manifest_path=M.MANIFEST, match_ids=None):
    """Zip manifest + match stores (only valid, non-duplicate rows) for download."""
    from tracecore.parse import store
    df = M.load(manifest_path)
    ok = df[(df.valid == 'True') & (df.duplicate_of == '') & (df.match_id != '')]
    if match_ids is not None:
        ok = ok[ok.match_id.isin(match_ids)]
    n = 0
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_STORED) as zf:  # parquet is already compressed
        zf.write(manifest_path, 'manifest.csv')
        for mid in ok.match_id:
            d = store.match_dir(mid)
            if not (d / 'meta.json').exists():  # a row carried over from an earlier run's manifest
                continue
            for f in sorted(p for p in d.glob('*') if p.is_file()):
                zf.write(f, 'matches/%s/%s' % (mid, f.name))
            n += 1
    return n


def _version(v):
    try:
        return tuple(int(x) for x in str(v).split('.'))
    except ValueError:
        return (0,)


def _stored_version(mid):
    from tracecore.parse import store
    p = store.match_dir(mid) / 'meta.json'
    return _version(json.loads(p.read_text()).get('parser_version', '0')) if p.exists() else None


def import_bundle(bundle, manifest_path=M.MANIFEST, log=print):
    """Merge a corpus zip (from package()) into local data/matches + manifest, skipping known demos.

    A demo that is already stored is replaced when the bundle's copy was built by a newer parser
    (a refresh run); otherwise it is skipped."""
    from tracecore.parse import store
    local = M.load(manifest_path)
    shas = known_shas(local)
    by_sha = {s: m for s, m in zip(local.sha256, local.match_id) if s and m}
    added, dupes, upgraded = [], 0, 0
    with zipfile.ZipFile(bundle) as zf:
        names = zf.namelist()
        with zf.open('manifest.csv') as f:
            import pandas as pd
            inc = pd.read_csv(f, dtype=str, keep_default_na=False)
        for c in M.COLUMNS:
            if c not in inc:
                inc[c] = ''
        rows = []
        for r in inc.to_dict('records'):
            mid = r['match_id']
            if not mid or r['valid'] != 'True' or r['duplicate_of']:
                continue
            prefix = 'matches/%s/' % mid
            members = [n for n in names if n.startswith(prefix) and not n.endswith('/')]
            if not members:
                continue
            old = mid if (store.match_dir(mid) / 'meta.json').exists() else by_sha.get(r['sha256'])
            if old is not None or r['sha256'] in shas:
                old_v = _stored_version(old) if old is not None else None
                new_v = (_version(json.loads(zf.read(prefix + 'meta.json')).get('parser_version', '0'))
                         if prefix + 'meta.json' in names else (0,))
                if old_v is None or new_v <= old_v:
                    dupes += 1
                    continue
                shutil.rmtree(store.match_dir(old))       # older parser output, replaced below
                local = local[local.match_id != old]
                upgraded += 1
            d = store.match_dir(mid)
            d.mkdir(parents=True, exist_ok=True)
            for n in members:
                rel = n[len(prefix):]
                if '/' in rel or '..' in rel:
                    raise ValueError('unsafe path in bundle: %s' % n)
                with zf.open(n) as src, open(d / rel, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
            shas.add(r['sha256'])
            rows.append({c: r.get(c, '') for c in M.COLUMNS})
            added.append(mid)
    M.save(M.mark_duplicates(M.append(local, rows)), manifest_path)
    log('imported %d matches (%d replaced an older parse, %d already present)' % (len(added), upgraded, dupes))
    return added
