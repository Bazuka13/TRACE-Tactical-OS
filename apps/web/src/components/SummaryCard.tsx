import { useQuery } from '@tanstack/react-query';
import { api, type FindingPoint, type MatchSummaryText } from '../api';
import { useAuth } from '../auth';

export function useSummary(matchId: string) {
  const { org } = useAuth();
  return useQuery({
    queryKey: ['summary', org?.slug, matchId],
    queryFn: () => api<MatchSummaryText>(`/api/v1/matches/${matchId}/summary`),
    staleTime: Infinity,
  });
}

function Rounds({ p, onRound }: { p: FindingPoint; onRound: (r: number, at?: number) => void }) {
  if (!p.rounds.length && !p.moment) return null;
  const shown = p.rounds.slice(0, 8);
  return (
    <span className="refs">
      {p.moment ? (
        <button className="link" onClick={() => onRound(p.moment!.round, p.moment!.t)} title="Open the replay at this moment">
          replay R{p.moment.round}
        </button>
      ) : null}
      {shown
        .filter((r) => !p.moment || r !== p.moment.round)
        .map((r) => (
          <button key={r} className="link faint" onClick={() => onRound(r)}>
            R{r}
          </button>
        ))}
      {p.rounds.length > shown.length ? <span className="faint">+{p.rounds.length - shown.length}</span> : null}
    </span>
  );
}

/** The written match summary: headline, key points (each linked to its rounds and replay moment), all findings. */
export function SummaryCard({ matchId, onRound }: { matchId: string; onRound: (r: number, at?: number) => void }) {
  const q = useSummary(matchId);
  if (!q.data) return null;
  const { summary, findings } = q.data;
  const rest = findings.filter((f) => f.id !== 'result' && !summary.points.some((p) => p.text === f.text));
  return (
    <div className="card summary">
      <h3>Summary</h3>
      <p className="headline">{summary.headline}</p>
      {summary.source === 'llm' ? <p>{summary.text}</p> : null}
      <ul className="points">
        {summary.points.map((p) => (
          <li key={p.id + p.text}>
            <span>{p.text}</span> <Rounds p={p} onRound={onRound} />
          </li>
        ))}
      </ul>
      {rest.length ? (
        <details>
          <summary className="faint">{rest.length} more findings</summary>
          <ul className="points">
            {rest.map((f) => (
              <li key={f.id + f.text}>
                <span>{f.text}</span> <Rounds p={f} onRound={onRound} />
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <p className="faint" style={{ margin: '8px 0 0', fontSize: 12 }}>
        Written from the match statistics{summary.source === 'llm' ? ', phrased by a language model and checked against them' : ''}.
      </p>
    </div>
  );
}
