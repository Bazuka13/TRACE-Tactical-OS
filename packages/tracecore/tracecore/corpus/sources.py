# tracecore/corpus/sources.py
"""Where demos come from: a Hugging Face dataset (e.g. PriceWang/cs2dem) or a local folder."""
import os
import random
import shutil
from dataclasses import dataclass
from pathlib import Path

from tracecore.corpus.extract import ARCHIVE_EXT

HF_DEFAULT_REPO = 'PriceWang/cs2dem'


@dataclass
class Item:
    source: str        # 'hf:<repo>' or 'local'
    path: str          # path inside the source (archive or demo)
    event: str
    series: str

    def fetch(self, workdir):
        raise NotImplementedError


@dataclass
class HFItem(Item):
    repo: str = HF_DEFAULT_REPO
    token: str | None = None

    def fetch(self, workdir):
        from huggingface_hub import hf_hub_download
        Path(workdir).mkdir(parents=True, exist_ok=True)
        p = hf_hub_download(self.repo, self.path, repo_type='dataset', token=self.token, local_dir=str(workdir))
        return Path(p)


@dataclass
class LocalItem(Item):
    root: str = ''

    def fetch(self, workdir):
        src = Path(self.root) / self.path
        if src.suffix.lower() == '.dem':
            return src  # used in place; the builder never deletes files it did not create
        Path(workdir).mkdir(parents=True, exist_ok=True)
        dst = Path(workdir) / src.name
        shutil.copyfile(src, dst)
        return dst


def _event_series(path):
    parts = path.replace('\\', '/').split('/')
    event = parts[-2] if len(parts) > 1 else ''
    series = Path(parts[-1]).name
    for ext in ARCHIVE_EXT + ('.dem',):
        if series.lower().endswith(ext):
            series = series[: -len(ext)]
    return event, series


def spread(items, limit=None, seed=0):
    """Order items round-robin across events (diverse tournaments/years first), shuffled per event."""
    rng = random.Random(seed)
    by_event = {}
    for it in items:
        by_event.setdefault(it.event, []).append(it)
    for v in by_event.values():
        rng.shuffle(v)
    events = sorted(by_event)
    rng.shuffle(events)
    out = []
    while any(by_event.values()):
        for e in events:
            if by_event[e]:
                out.append(by_event[e].pop())
    return out[:limit] if limit else out


def hf_items(repo=HF_DEFAULT_REPO, token=None, events=None):
    from huggingface_hub import list_repo_files
    token = token or os.environ.get('HF_TOKEN')
    files = list_repo_files(repo, repo_type='dataset', token=token)
    out = []
    for f in files:
        if not f.lower().endswith(ARCHIVE_EXT + ('.dem',)):
            continue
        ev, se = _event_series(f)
        if events and not any(e in ev for e in events):
            continue
        out.append(HFItem(source='hf:%s' % repo, path=f, event=ev, series=se, repo=repo, token=token))
    return out


def local_items(root):
    root = Path(root)
    out = []
    for p in sorted(root.rglob('*')):
        if p.is_file() and p.name.lower().endswith(ARCHIVE_EXT + ('.dem',)):
            rel = p.relative_to(root).as_posix()
            ev, se = _event_series(rel)
            out.append(LocalItem(source='local', path=rel, event=ev, series=se, root=str(root)))
    return out
