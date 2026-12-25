import gzip
import json
import zipfile

import pandas as pd
import pytest

from tracecore.corpus import manifest as M
from tracecore.corpus.build import build, corpus_match_id, import_bundle
from tracecore.corpus.extract import extract
from tracecore.corpus.sources import Item, local_items, spread


def test_match_id_is_safe_and_bounded():
    mid = corpus_match_id('iem-cologne-2026-navi-vs-g2-bo3-Abc_123', 'navi vs g2 (m1) mirage.dem')
    assert all(c.isalnum() or c in '-_' for c in mid)
    long = corpus_match_id('x' * 200, 'y.dem')
    assert len(long) <= 128 and long != corpus_match_id('x' * 199, 'y.dem')


def test_spread_alternates_events():
    items = [Item('local', '%s/%d.dem' % (e, i), e, str(i)) for e in 'ab' for i in range(3)]
    order = [it.event for it in spread(items, seed=1)]
    assert sorted(order) == ['a', 'a', 'a', 'b', 'b', 'b']
    assert order[0] != order[1]  # round-robin, not one event at a time


def test_extract_zip_gz_and_rejects_unsafe_paths(tmp_path):
    z = tmp_path / 'series.zip'
    with zipfile.ZipFile(z, 'w') as zf:
        zf.writestr('a/m1-mirage.dem', b'x')
        zf.writestr('readme.txt', b'y')
    assert [p.name for p in extract(z, tmp_path / 'out')] == ['m1-mirage.dem']
    g = tmp_path / 'm2.dem.gz'
    with gzip.open(g, 'wb') as f:
        f.write(b'z')
    assert [p.name for p in extract(g, tmp_path / 'out2')] == ['m2.dem']
    bad = tmp_path / 'bad.zip'
    with zipfile.ZipFile(bad, 'w') as zf:
        zf.writestr('../escape.dem', b'x')
    with pytest.raises(ValueError):
        extract(bad, tmp_path / 'out3')


def test_extract_falls_through_to_next_tool(tmp_path):
    import subprocess
    import sys
    from tracecore.corpus.extract import _bsdtar
    bt = _bsdtar()
    if not bt:
        pytest.skip('bsdtar not available')
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'm1-inferno.dem').write_bytes(b'x')
    arc = tmp_path / 'series.7z'
    subprocess.run([bt, '--format', '7zip', '-cf', str(arc), '-C', str(tmp_path / 'src'), '.'], check=True)
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'keep.txt').write_text('mine')
    # the first "tool" always fails (python cannot run a file called "x"); bsdtar must then succeed
    demos = extract(arc, out, tools={'7z': sys.executable, 'bsdtar': bt})
    assert [p.name for p in demos] == ['m1-inferno.dem']
    assert (out / 'keep.txt').read_text() == 'mine'
    with pytest.raises(RuntimeError, match='could not unpack'):
        extract(arc, tmp_path / 'out2', tools={'7z': sys.executable})


def test_mark_duplicates_keeps_first():
    df = pd.DataFrame([{c: '' for c in M.COLUMNS} | {'match_id': m, 'sha256': s} for m, s in
                       [('a', '1'), ('b', '2'), ('c', '1')]])
    out = M.mark_duplicates(df)
    assert out.duplicate_of.tolist() == ['', '', 'a']


def test_build_records_failures_without_stopping(tmp_path):
    src = tmp_path / 'src' / 'some-event-2025'
    src.mkdir(parents=True)
    (src / 'broken.dem').write_bytes(b'PBDEMS2\x00' + b'\x00' * 32)
    with zipfile.ZipFile(src / 'empty-series.zip', 'w') as zf:
        zf.writestr('notes.txt', b'no demos here')
    man = tmp_path / 'manifest.csv'
    st = build(local_items(tmp_path / 'src'), man, visibility=False, log=lambda *a: None)
    assert st['items'] == 2 and st['failed'] == 2 and st['maps'] == 0
    df = M.load(man)
    assert len(df) == 2 and (df.valid == 'False').all() and (df.error != '').all()
    assert set(df.event_year) == {'2025'}
    assert (tmp_path / 'src' / 'some-event-2025' / 'broken.dem').exists()  # sources are never deleted
    again = build(local_items(tmp_path / 'src'), man, visibility=False, log=lambda *a: None)
    assert again['skipped'] == 2  # resume: already-processed items are skipped


def test_import_bundle_adds_once(tmp_path, monkeypatch):
    from tracecore.parse import store
    monkeypatch.setattr(store, 'MATCHES', tmp_path / 'matches')
    row = {c: '' for c in M.COLUMNS} | {'match_id': 'ev__m1', 'sha256': 'f' * 64, 'valid': 'True', 'map_name': 'de_nuke'}
    bundle = tmp_path / 'b.zip'
    with zipfile.ZipFile(bundle, 'w') as zf:
        zf.writestr('manifest.csv', pd.DataFrame([row]).to_csv(index=False))
        zf.writestr('matches/ev__m1/meta.json', json.dumps({'match_id': 'ev__m1', 'source_sha256': 'f' * 64}))
    man = tmp_path / 'manifest.csv'
    assert import_bundle(bundle, man, log=lambda *a: None) == ['ev__m1']
    assert (tmp_path / 'matches' / 'ev__m1' / 'meta.json').exists()
    assert import_bundle(bundle, man, log=lambda *a: None) == []
    assert len(M.load(man)) == 1

    # a refresh run (same demo, newer parser) replaces the stored copy; an older or equal one does not
    (tmp_path / 'matches' / 'ev__m1' / 'stale.parquet').write_bytes(b'x')
    newer = tmp_path / 'newer.zip'
    with zipfile.ZipFile(newer, 'w') as zf:
        zf.writestr('manifest.csv', pd.DataFrame([row]).to_csv(index=False))
        zf.writestr('matches/ev__m1/meta.json', json.dumps({'match_id': 'ev__m1', 'parser_version': '2.1.0'}))
        zf.writestr('matches/ev__m1/scoreboard.parquet', b'sb')
    assert import_bundle(newer, man, log=lambda *a: None) == ['ev__m1']
    d = tmp_path / 'matches' / 'ev__m1'
    assert (d / 'scoreboard.parquet').exists() and not (d / 'stale.parquet').exists()
    assert len(M.load(man)) == 1
    assert import_bundle(newer, man, log=lambda *a: None) == []
