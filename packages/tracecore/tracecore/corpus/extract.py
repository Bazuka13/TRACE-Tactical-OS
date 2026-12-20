# tracecore/corpus/extract.py
"""Unpack demo archives (.rar, .zip, .7z, .gz, .bz2) with whatever tool the machine has.

RAR needs an external tool: 7z, unrar, or bsdtar (Windows 10+ ships bsdtar as tar.exe;
on Ubuntu/Kaggle: apt-get install -y libarchive-tools  or  p7zip-full).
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
        if '7z' in tools or '7zz' in tools:
            _run([tools.get('7z') or tools['7zz'], 'x', '-y', '-o%s' % dest, str(archive)])
        elif 'unrar' in tools and name.endswith('.rar'):
            _run([tools['unrar'], 'x', '-o+', '-idq', str(archive), str(dest) + os.sep])
        elif 'bsdtar' in tools:
            _run([tools['bsdtar'], '-xf', str(archive), '-C', str(dest)])
        else:
            raise RuntimeError('no tool to unpack %s: install 7z, unrar or bsdtar (libarchive-tools)' % archive.name)
    else:
        raise ValueError('not a supported archive: %s' % archive.name)
    return sorted(p for p in dest.rglob('*.dem') if p.is_file())
