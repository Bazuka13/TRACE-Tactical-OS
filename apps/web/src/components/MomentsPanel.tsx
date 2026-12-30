import { useQuery } from '@tanstack/react-query';
import { ApiError, api, type Impact, type Moments } from '../api';
import { useAuth } from '../auth';

function optional<T>(path: string) {
  return async () => {
    try {
      return await api<T>(path);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null; // no win model on this server
      throw e;
    }
  };
}

export function useImpact(matchId: string) {
  const { org } = useAuth();
  return useQuery({ queryKey: ['impact', org?.slug, matchId], queryFn: optional<Impact>(`/api/v1/matches/${matchId}/impact`), staleTime: Infinity });
}

export function useMoments(matchId: string) {
  const { org } = useAuth();
  return useQuery({ queryKey: ['moments', org?.slug, matchId], queryFn: optional<Moments>(`/api/v1/matches/${matchId}/moments`), staleTime: Infinity });
}

const pts = (v: number) => `${v > 0 ? '+' : ''}${Math.round(v * 100)}`;

const MISTAKE_LABEL: Record<string, string> = {
  isolated_death: 'Died alone',
  trade_missed: 'Trade not taken',
  died_with_utility: 'Utility unused',
  lost_from_lead: 'Lead lost',
};

/**
 * Highlights (best moments by win chance swing, with clutches, multi-kills and rare kills) and the costliest
 * mistakes. Every row opens the replay just before the moment.
 */
export function MomentsPanel({ matchId, onOpen }: { matchId: string; onOpen: (round: number, at: number) => void }) {
  const q = useMoments(matchId);
  const mo = q.data;
  if (!mo || (!mo.highlights.length && !mo.mistakes.length)) return null;
  return (
    <div className="grid two">
      <div className="card">
        <h3>Highlights</h3>
        <div className="swings">
          {mo.highlights.map((h, i) => (
            <div key={i} className="s" onClick={() => onOpen(h.round_num, (h.t_start ?? 0) - 3)} title="Open the replay here">
              <span className="faint">R{h.round_num}</span>
              <span className={h.side === 0 ? 't' : 'ct'} style={{ color: 'inherit' }}>
                {h.text}
              </span>
              <span className="faint">{h.kind === 'clutch' ? 'clutch' : h.kind === 'multi_kill' ? `${h.kills}K` : h.kind}</span>
              <span className={`num ${h.side === 0 ? 't' : 'ct'}`} title="change in the team's round win chance, points">
                {pts(h.swing)}
              </span>
            </div>
          ))}
        </div>
        <p className="faint" style={{ margin: '6px 0 0' }}>
          Ranked by the swing in round win chance, with extra weight for clutches, quick multi-kills and rare kills.
        </p>
      </div>
      <div className="card">
        <h3>Costliest mistakes</h3>
        <div className="swings">
          {mo.mistakes.slice(0, 10).map((m, i) => (
            <div key={i} className="s" onClick={() => onOpen(m.round_num, m.t - 4)} title="Open the replay here">
              <span className="faint">R{m.round_num}</span>
              <span>{m.text}</span>
              <span className="faint">{MISTAKE_LABEL[m.kind] ?? m.kind}</span>
              <span className="num">{pts(-m.cost)}</span>
            </div>
          ))}
        </div>
        <p className="faint" style={{ margin: '6px 0 0' }}>
          Cost: the round win chance the team lost at that moment, in points. Untraded deaths in general are not listed; about half of all pro
          deaths are untraded.
        </p>
      </div>
    </div>
  );
}
