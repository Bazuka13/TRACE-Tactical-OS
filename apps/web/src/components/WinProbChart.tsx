import { useQuery } from '@tanstack/react-query';
import { useId, useRef, type MouseEvent } from 'react';
import { ApiError, api, type WinProb } from '../api';
import { useAuth } from '../auth';

export function useWinProb(matchId: string) {
  const { org } = useAuth();
  return useQuery({
    queryKey: ['winprob', org?.slug, matchId],
    queryFn: async () => {
      try {
        return await api<WinProb>(`/api/v1/matches/${matchId}/winprob`);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null; // no model on this server
        throw e;
      }
    },
    staleTime: Infinity,
  });
}

export interface Marker {
  t: number;
  side: number; // side of the player who got the kill (0 T, 1 CT)
  label: string;
}

const W = 720;
const H = 140;
const PAD = { l: 34, r: 8, t: 8, b: 18 };

/**
 * Win probability through one round: the line is P(T wins); the area between the line and 50 % is
 * orange where T is favoured and blue where CT is. Click to seek.
 */
export function RoundWinChart({
  t,
  p,
  duration,
  cursor,
  markers = [],
  plantT,
  onSeek,
}: {
  t: number[];
  p: number[];
  duration: number;
  cursor?: number;
  markers?: Marker[];
  plantT?: number | null;
  onSeek?: (t: number) => void;
}) {
  const id = useId().replace(/:/g, '');
  const svg = useRef<SVGSVGElement>(null);
  const span = Math.max(duration, t[t.length - 1] ?? 1, 1);
  const x = (v: number) => PAD.l + (v / span) * (W - PAD.l - PAD.r);
  const y = (v: number) => PAD.t + (1 - v) * (H - PAD.t - PAD.b);
  const line = t.map((v, i) => `${i ? 'L' : 'M'}${x(v).toFixed(1)},${y(p[i]).toFixed(1)}`).join('');
  const area = t.length ? `${line}L${x(t[t.length - 1]).toFixed(1)},${y(0.5)}L${x(t[0]).toFixed(1)},${y(0.5)}Z` : '';
  const now = cursor != null && t.length ? p[Math.max(0, Math.min(p.length - 1, nearest(t, cursor)))] : null;

  function click(e: MouseEvent<SVGSVGElement>) {
    if (!onSeek || !svg.current) return;
    const r = svg.current.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    onSeek(Math.max(0, Math.min(span, ((px - PAD.l) / (W - PAD.l - PAD.r)) * span)));
  }

  const ticks = [];
  for (let s = 0; s <= span; s += span > 100 ? 30 : 15) ticks.push(s);
  return (
    <svg
      ref={svg}
      viewBox={`0 0 ${W} ${H}`}
      className="wpchart"
      role="img"
      aria-label={now != null ? `T win probability ${Math.round(now * 100)} percent` : 'Win probability'}
      onClick={click}
      style={{ cursor: onSeek ? 'pointer' : 'default' }}
    >
      <defs>
        <clipPath id={`${id}-top`}>
          <rect x={0} y={0} width={W} height={y(0.5)} />
        </clipPath>
        <clipPath id={`${id}-bottom`}>
          <rect x={0} y={y(0.5)} width={W} height={H} />
        </clipPath>
      </defs>
      {[0, 0.25, 0.5, 0.75, 1].map((v) => (
        <g key={v}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} className={v === 0.5 ? 'axis mid' : 'axis'} />
          <text x={PAD.l - 6} y={y(v) + 4} textAnchor="end" className="lbl">
            {Math.round(v * 100)}
          </text>
        </g>
      ))}
      {ticks.map((s) => (
        <text key={s} x={x(s)} y={H - 4} textAnchor="middle" className="lbl">
          {Math.floor(s / 60)}:{String(Math.round(s % 60)).padStart(2, '0')}
        </text>
      ))}
      {plantT != null ? <line x1={x(plantT)} x2={x(plantT)} y1={PAD.t} y2={H - PAD.b} className="plant" /> : null}
      <path d={area} className="area-t" clipPath={`url(#${id}-top)`} />
      <path d={area} className="area-ct" clipPath={`url(#${id}-bottom)`} />
      <path d={line} className="line" />
      {markers.map((m, i) => (
        <circle key={i} cx={x(m.t)} cy={H - PAD.b} r={3.5} className={m.side === 0 ? 'mk t' : 'mk ct'}>
          <title>{m.label}</title>
        </circle>
      ))}
      {cursor != null ? <line x1={x(cursor)} x2={x(cursor)} y1={PAD.t} y2={H - PAD.b} className="cursor" /> : null}
    </svg>
  );
}

function nearest(a: number[], v: number) {
  let lo = 0;
  let hi = a.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (a[mid] < v) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/**
 * The whole match: each round's probability for team A (the first team) side by side. A round is a
 * column; click one to open its replay.
 */
export function MatchWinChart({
  wp,
  tTeamOf,
  winnerOf,
  onRound,
}: {
  wp: WinProb;
  tTeamOf: (round: number) => number;
  winnerOf: (round: number) => number;
  onRound?: (round: number) => void;
}) {
  const rounds = Object.keys(wp.rounds)
    .map(Number)
    .sort((a, b) => a - b);
  const n = rounds.length || 1;
  const cw = (W - PAD.l - PAD.r) / n;
  const y = (v: number) => PAD.t + (1 - v) * (H - PAD.t - PAD.b);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="wpchart" role="img" aria-label="Win probability of the first team in every round">
      {[0, 0.5, 1].map((v) => (
        <g key={v}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} className={v === 0.5 ? 'axis mid' : 'axis'} />
          <text x={PAD.l - 6} y={y(v) + 4} textAnchor="end" className="lbl">
            {Math.round(v * 100)}
          </text>
        </g>
      ))}
      {rounds.map((r, i) => {
        const { t, p } = wp.rounds[String(r)];
        const span = Math.max(t[t.length - 1] ?? 1, 1);
        const x0 = PAD.l + i * cw;
        const teamAisT = tTeamOf(r) === 0;
        const d = t
          .map((v, k) => `${k ? 'L' : 'M'}${(x0 + 2 + (v / span) * (cw - 4)).toFixed(1)},${y(teamAisT ? p[k] : 1 - p[k]).toFixed(1)}`)
          .join('');
        const won = winnerOf(r) === 0;
        return (
          <g key={r} onClick={() => onRound?.(r)} style={{ cursor: onRound ? 'pointer' : 'default' }}>
            <rect x={x0} y={PAD.t} width={cw} height={H - PAD.t - PAD.b} className={i % 2 ? 'col odd' : 'col'}>
              <title>{`Round ${r}`}</title>
            </rect>
            <path d={d} className={won ? 'line won' : 'line lost'} />
            {n <= 30 || r % 5 === 0 ? (
              <text x={x0 + cw / 2} y={H - 4} textAnchor="middle" className="lbl">
                {r}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}
