import { useRef, useState, type DragEvent } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, uploadDemo, type MatchSummary } from '../api';
import { can, useAuth } from '../auth';
import { Empty, ErrorBox, Loading, StatusBadge, mapLabel, timeAgo } from '../components/ui';

const STAGE_LABEL: Record<string, string> = {
  queued: 'Waiting for a worker',
  download: 'Fetching the demo',
  parse: 'Reading the demo',
  validate: 'Checking the data',
  visibility: 'Computing lines of sight',
  analytics: 'Computing stats',
  upload: 'Saving',
  save: 'Finishing',
  running: 'Starting',
};

interface Upload {
  id: number;
  name: string;
  progress: number;
  error?: string;
  done?: boolean;
  note?: string;
}

export function Library() {
  const { org } = useAuth();
  const qc = useQueryClient();
  const matches = useQuery({
    queryKey: ['matches', org?.slug],
    queryFn: () => api<{ matches: MatchSummary[] }>('/api/v1/matches'),
    enabled: !!org,
    // fast while something is processing, slowly otherwise (uploads by other members appear)
    refetchInterval: (q) => (q.state.data?.matches.some((m) => m.status === 'pending' || m.status === 'processing') ? 2000 : 30_000),
  });
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const nextId = useRef(0);

  async function send(files: FileList | File[]) {
    for (const file of Array.from(files)) {
      if (!file.name.toLowerCase().endsWith('.dem')) {
        setUploads((u) => [{ id: nextId.current++, name: file.name, progress: 0, error: 'only .dem files are accepted' }, ...u]);
        continue;
      }
      const id = nextId.current++;
      setUploads((u) => [{ id, name: file.name, progress: 0 }, ...u]);
      const update = (patch: Partial<Upload>) => setUploads((u) => u.map((x) => (x.id === id ? { ...x, ...patch } : x)));
      try {
        const res = await uploadDemo(file, (p) => update({ progress: p }));
        update({ progress: 1, done: true, note: res.deduplicated && !res.job_id ? 'already uploaded' : undefined });
        qc.invalidateQueries({ queryKey: ['matches'] });
      } catch (e) {
        update({ error: e instanceof Error ? e.message : String(e) });
      }
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (e.dataTransfer.files.length) send(e.dataTransfer.files);
  }

  const list = matches.data?.matches ?? [];
  return (
    <>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>Matches</h1>
        {can.upload(org) ? (
          <button className="primary" onClick={() => input.current?.click()}>
            Upload demo
          </button>
        ) : null}
      </div>

      {can.upload(org) ? (
        <div
          className={`dropzone ${over ? 'over' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={onDrop}
        >
          Drop CS2 <span className="mono">.dem</span> files here, or{' '}
          <button className="small" onClick={() => input.current?.click()}>
            choose files
          </button>
          <input
            ref={input}
            type="file"
            accept=".dem"
            multiple
            hidden
            onChange={(e) => {
              if (e.target.files) send(e.target.files);
              e.target.value = '';
            }}
          />
          {uploads.length ? (
            <div className="grid" style={{ marginTop: 14, textAlign: 'left' }}>
              {uploads.slice(0, 6).map((u) => (
                <div key={u.id} className="grid" style={{ gap: 4 }}>
                  <div className="row" style={{ justifyContent: 'space-between' }}>
                    <span className="mono">{u.name}</span>
                    <span className={u.error ? 't' : 'dim'}>
                      {u.error ? u.error : u.done ? u.note || 'uploaded, processing below' : `${Math.round(u.progress * 100)}%`}
                    </span>
                  </div>
                  {!u.error && !u.done ? (
                    <div className="progress">
                      <div style={{ width: `${u.progress * 100}%` }} />
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <ErrorBox error={matches.error} />
      {matches.isLoading ? <Loading what="matches" /> : null}
      {matches.isSuccess && list.length === 0 ? (
        <Empty>No matches yet. {can.upload(org) ? 'Upload a demo to get started.' : 'An analyst or owner can upload demos.'}</Empty>
      ) : null}
      {list.length ? (
        <div className="card flush">
          {list.map((m) => (
            <MatchRow key={m.id} m={m} />
          ))}
        </div>
      ) : null}
    </>
  );
}

function MatchRow({ m }: { m: MatchSummary }) {
  const ready = m.status === 'ready';
  const body = (
    <>
      <div className="grid" style={{ gap: 2 }}>
        <span style={{ fontWeight: 600 }}>
          {m.teams[0] && m.teams[1] ? `${m.teams[0]} vs ${m.teams[1]}` : m.title || 'Uploaded demo'}
        </span>
        <span className="faint">
          {mapLabel(m.map)} · {timeAgo(m.created_at)}
          {m.status === 'failed' && m.error ? <span className="t"> · {m.error.slice(0, 140)}</span> : null}
          {m.progress && !ready && m.status !== 'failed' ? (
            <span>
              {' '}
              · {STAGE_LABEL[m.progress.stage] ?? m.progress.stage}
              {m.progress.step ? ` (${m.progress.step}/${m.progress.steps})` : ''}
            </span>
          ) : null}
        </span>
      </div>
      <span className="score">{ready ? `${m.score[0]} : ${m.score[1]}` : ''}</span>
      <span className="faint num">{m.rounds ? `${m.rounds} rounds` : ''}</span>
      <StatusBadge status={m.status} />
    </>
  );
  return ready ? (
    <Link className="match-row" to={`/match/${m.id}`}>
      {body}
    </Link>
  ) : (
    <div className="match-row">{body}</div>
  );
}
