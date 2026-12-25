# tracecore/corpus/extract.py
"""Unpack demo archives (.rar, .zip, .7z, .gz, .bz2) with whatever tool the machine has.

RAR needs an external tool: 7z, unrar, or bsdtar (Windows 10+ ships bsdtar as tar.exe;
on Ubuntu/Kaggle: apt-get install -y libarchive-tools  or  unrar). Each available tool is tried in
turn, because a 7z built without the RAR codec cannot open RAR archives.
"""
import bz2
import gzip
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ARCHIVE_EXT = ('.rar', '.zip', '.7z', '.gz', '.bz2')


def _bsdtar():
    """A tar that is libarchive's bsdtar (can read RAR/7z), or None."""
    cands = ['bsdtar']
    if sys.platform == 'win32':
        cands.insert(0, os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'tar.exe'))
    for c in cands:
        exe = shutil.which(c) or (c if os.path.isfile(c) else None)
        if not exe:
            continue
        try:
            out = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        if 'bsdtar' in out:
            return exe
    return None


def available_tools():
    tools = {}
    for name in ('7z', '7zz', 'unrar'):
        exe = shutil.which(name)
        if exe:
            tools[name] = exe
    bt = _bsdtar()
    if bt:
        tools['bsdtar'] = bt
    return tools


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('%s failed: %s' % (Path(cmd[0]).name, (r.stderr or r.stdout)[-500:]))


def _commands(tools, archive, dest):
    """Unpack commands to try, best first: unrar for RAR, then 7-Zip, then bsdtar."""
    cmds = []
    if 'unrar' in tools and archive.name.lower().endswith('.rar'):
        cmds.append([tools['unrar'], 'x', '-o+', '-idq', str(archive), str(dest) + os.sep])
    for name in ('7zz', '7z'):
        if name in tools:
            cmds.append([tools[name], 'x', '-y', '-o%s' % dest, str(archive)])
    if 'bsdtar' in tools:
        cmds.append([tools['bsdtar'], '-xf', str(archive), '-C', str(dest)])
    return cmds


def _clear(dest, keep):
    """Remove a failed attempt's partial output (anything not in `keep`) before the next tool runs."""
    for p in Path(dest).iterdir():
        if p.name in keep:
            continue
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)


def extract(archive, dest, tools=None):
    """Extract `archive` into `dest`; returns the list of extracted .dem files."""
    archive, dest = Path(archive), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    name = archive.name.lower()
    if name.endswith('.dem'):
        return [archive]
    if name.endswith('.zip'):
        with zipfile.ZipFile(archive) as zf:
            for m in zf.infolist():  # refuse paths that would escape dest
                target = (dest / m.filename).resolve()
                if dest.resolve() not in target.parents and target != dest.resolve():
                    raise ValueError('unsafe path in archive: %s' % m.filename)
            zf.extractall(dest)
    elif name.endswith('.dem.gz') or name.endswith('.gz'):
        out = dest / archive.name[:-3]
        with gzip.open(archive, 'rb') as fi, open(out, 'wb') as fo:
            shutil.copyfileobj(fi, fo, 1 << 22)
    elif name.endswith('.bz2'):
        out = dest / archive.name[:-4]
        with bz2.open(archive, 'rb') as fi, open(out, 'wb') as fo:
            shutil.copyfileobj(fi, fo, 1 << 22)
    elif name.endswith(('.rar', '.7z')):
        tools = tools if tools is not None else available_tools()
        cmds = _commands(tools, archive, dest)
        if not cmds:
            raise RuntimeError('no tool to unpack %s: install 7z, unrar or bsdtar (libarchive-tools)' % archive.name)
        # A 7z built without the RAR codec fails with "Unsupported Method", so try each tool in turn.
        errors, before = [], {p.name for p in dest.iterdir()}
        for cmd in cmds:
            try:
                _run(cmd)
                break
            except RuntimeError as e:
                errors.append(str(e))
                _clear(dest, before)
        else:
            raise RuntimeError('could not unpack %s: %s' % (archive.name, ' | '.join(errors)))
    else:
        raise ValueError('not a supported archive: %s' % archive.name)
    return sorted(p for p in dest.rglob('*.dem') if p.is_file())
