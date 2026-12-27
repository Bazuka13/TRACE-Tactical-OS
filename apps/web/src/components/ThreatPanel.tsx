import { useQuery } from '@tanstack/react-query';
import { ApiError, api, type Threat } from '../api';
import { useAuth } from '../auth';

export function useThreat(matchId: string) {
  const { org } = useAuth();
  return useQuery({
    queryKey: ['threat', org?.slug, matchId],
    queryFn: async () => {
      try {
        return await api<Threat>(`/api/v1/matches/${matchId}/threat`);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null; // no model or no line-of-sight data
        throw e;
      }
    },
    staleTime: Infinity,
  });
}

const pctOf = (v: number) => `${Math.round(v * 100)}%`;

/**
 * Deaths the threat model did not see coming (lowest risk one second before), and per player how much
 * danger they were in while alive. Clicking a death opens the replay a few seconds before it.
 */
export function ThreatPanel({
  matchId,
  name,
  sideClassOf,
  onOpen,
}: {
  matchId: string;
  name: (slot: number | null) => string;
  sideClassOf: (slot: number | null, round: number) => string;
  onOpen: (round: number, at: number) => void;
}) {
  const q = useThreat(matchId);
  const th = q.data;
  if (!th || !th.deaths.length) return null;
  const caught = [...th.deaths].sort((a, b) => a.risk_before - b.risk_before).slice(0, 8);
  const players = [...th.players].sort((a, b) => b.surprise_deaths - a.surprise_deaths || b.avg_risk - a.avg_risk);
  const surprise = th.deaths.filter((d) => d.risk_before < th.surprise_below).length;
  return (
    <div className="grid two">
      <div className="card">
        <h3>Caught off guard</h3>
        <p className="faint" style={{ margin: '0 0 8px' }}>
          {surprise} of {th.deaths.length} deaths came when the model gave the player under {pctOf(th.surprise_below)} risk one
          second before.
        </p>
        <div className="swings">
          {caught.map((d, i) => (
            <div key={i} className="s" onClick={() => onOpen(d.round_num, d.t - 4)} title="Open the replay here">
              <span className="faint">R{d.round_num}</span>
              <span>
                <span className={sideClassOf(d.victim_slot, d.round_num)}>{name(d.victim_slot)}</span>{' '}
                <span className="faint">by</span>{' '}
                <span className={sideClassOf(d.attacker_slot, d.round_num)}>{name(d.attacker_slot)}</span>
                {d.weapon ? <span className="faint"> · {d.weapon}</span> : null}
              </span>
              <span className="faint num">{pctOf(d.risk_before)} risk 1 s before</span>
              <span className="num faint">{Math.floor(d.t / 60)}:{String(Math.floor(d.t % 60)).padStart(2, '0')}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="card">
        <h3>Danger by player</h3>
        <table>
          <thead>
            <tr>
              <th>Player</th>
              <th className="num" title="Average chance of dying in the next 5 s while alive">Avg risk</th>
              <th className="num">Deaths</th>
              <th className="num" title={`Deaths with under ${pctOf(th.surprise_below)} risk one second before`}>
                Off guard
              </th>
            </tr>
          </thead>
          <tbody>
            {players.map((p) => (
              <tr key={p.slot}>
                <td>{name(p.slot)}</td>
                <td className="num">{pctOf(p.avg_risk)}</td>
                <td className="num">{p.deaths}</td>
                <td className="num">{p.surprise_deaths}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="faint" style={{ margin: '8px 0 0' }}>
          Threat model {th.model.version}
          {th.model.test ? ` · test PR-AUC ${th.model.test.pr_auc}` : ''}. Red rings in the replay show the same risk live.
        </p>
      </div>
    </div>
  );
}
