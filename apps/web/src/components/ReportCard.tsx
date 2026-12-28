import { Fragment, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, type ReportStatus } from '../api';
import { can, useAuth } from '../auth';
import { ErrorBox, Spinner, timeAgo } from './ui';

const INLINE = /(\[R\d{1,2}\]|\*\*[^*]+\*\*)/g;

/** Inline text: [R5] becomes a link to the round's replay, **x** bold. */
function inline(text: string, onRound: (r: number) => void): ReactNode[] {
  return text.split(INLINE).map((part, i) => {
    const cite = /^\[R(\d{1,2})\]$/.exec(part);
    if (cite)
      return (
        <button key={i} className="link faint cite" onClick={() => onRound(Number(cite[1]))} title={`Open round ${cite[1]} in the replay`}>
          R{cite[1]}
        </button>
      );
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** The small Markdown the report uses: ## headings, - lists, paragraphs. */
function Body({ text, onRound }: { text: string; onRound: (r: number) => void }) {
  const out: ReactNode[] = [];
  let list: string[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) out.push(<p key={out.length}>{inline(para.join(' '), onRound)}</p>);
    if (list.length)
      out.push(
        <ul key={out.length}>
          {list.map((l, i) => (
            <li key={i}>{inline(l, onRound)}</li>
          ))}
        </ul>,
      );
    para = [];
    list = [];
  };
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line) flush();
    else if (/^#{1,4}\s/.test(line)) {
      flush();
      out.push(<h4 key={out.length}>{line.replace(/^#{1,4}\s+/, '')}</h4>);
    } else if (/^[-*]\s/.test(line)) {
      if (para.length) flush();
      list.push(line.slice(2));
    } else {
      if (list.length) flush();
      para.push(line);
    }
  }
  flush();
  return <>{out}</>;
}

/** The AI match report: written on request by the configured LLM agent, every number checked against the match. */
export function ReportCard({ matchId, onRound }: { matchId: string; onRound: (r: number, at?: number) => void }) {
  const { org } = useAuth();
  const qc = useQueryClient();
  const key = ['report', org?.slug, matchId];
  const q = useQuery({ queryKey: key, queryFn: () => api<ReportStatus>(`/api/v1/matches/${matchId}/report`), staleTime: Infinity });
  const write = useMutation({
    mutationFn: (refresh: boolean) =>
      api<ReportStatus>(`/api/v1/matches/${matchId}/report${refresh ? '?refresh=true' : ''}`, { method: 'POST' }),
    onSuccess: (data) => {
      if (data.report?.source === 'llm') qc.setQueryData(key, data);
    },
  });
  if (!q.data) return null;
  const { available, report } = q.data;
  const failed = write.data?.report?.source === 'template' ? write.data.report : null;
  const mayWrite = available && can.upload(org);
  if (!report && !mayWrite) return null;
  const go = (r: number) => onRound(r, 0);
  const left = (report?.dropped?.length ?? 0) + (report?.verified?.dropped?.length ?? 0);
  return (
    <div className="card report">
      <div className="report-head">
        <h3>AI report</h3>
        {mayWrite && report && !write.isPending ? (
          <button className="ghost small" onClick={() => write.mutate(true)} title="Write the report again (uses the provider's quota)">
            Rewrite
          </button>
        ) : null}
      </div>
      {write.isPending ? (
        <p className="faint">
          <Spinner /> Reading the match and writing the report…
        </p>
      ) : report ? (
        <Body text={report.text} onRound={go} />
      ) : (
        <div>
          <p className="faint" style={{ marginTop: 0 }}>
            A coach's report: what decided the match, the key players and what each team should work on. A language model reads this
            match's statistics through TRACE's tools, and every number it writes is checked against them.
          </p>
          <button className="primary" onClick={() => write.mutate(false)}>
            Write AI report
          </button>
        </div>
      )}
      {failed ? <p className="error">{failed.error ?? 'The report could not be checked.'} The summary above is unchanged.</p> : null}
      {write.isError ? <ErrorBox error={write.error} /> : null}
      {report && !write.isPending ? (
        <p className="faint" style={{ margin: '10px 0 0', fontSize: 12 }}>
          Written by {report.model} ({report.provider}) {timeAgo(report.created_at)} in {report.seconds} s and {report.requests} requests;
          every number checked against the match data
          {left ? `; ${left} sentence${left === 1 ? '' : 's'} that failed the check left out` : ''}.
        </p>
      ) : null}
    </div>
  );
}
