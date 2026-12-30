import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ApiError, api, type MatchDetail, type MatchStats, type PlayerStats, type RoundStats, type TeamStats } from '../api';
import { useAuth } from '../auth';
import { Empty, ErrorBox, Loading, REASON, Stat, StatusBadge, fmt, mapLabel, sideClass, sideName } from '../components/ui';
import { RoundStrip } from '../components/RoundStrip';
import { HeatmapView } from '../components/Heatmap';
import { ReplayView } from '../replay/Replay';
import { MatchWinChart, useWinProb } from '../components/WinProbChart';
import { ThreatPanel } from '../components/ThreatPanel';
import { ReportCard } from '../components/ReportCard';
import { SummaryCard } from '../components/SummaryCard';
import { MomentsPanel, useImpact } from '../components/MomentsPanel';

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'players', label: 'Players' },
  { id: 'rounds', label: 'Rounds' },
  { id: 'replay', label: '2D replay' },
  { id: 'heatmap', label: 'Heatmaps' },
] as const;
type Tab = (typeof TABS)[number]['id'];

export function MatchPage() {
  const { id = '', tab = 'overview' } = useParams();
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const { org } = useAuth();
  const match = useQuery({
    queryKey: ['match', org?.slug, id],
    queryFn: () => api<MatchDetail>(`/api/v1/matches/${id}`),
    refetchInterval: (q) => (q.state.data && q.state.data.status !== 'ready' && q.state.data.status !== 'failed' ? 2000 : false),
  });
  const ready = match.data?.status === 'ready';
  const stats = useQuery({
    queryKey: ['stats', org?.slug, id],
    queryFn: () => api<MatchStats>(`/api/v1/matches/${id}/stats`),
    enabled: ready,
    staleTime: Infinity,
  });

  const round = Number(params.get('round')) || 1;
  const openRound = (r: number, at?: number) => nav(`/match/${id}/replay?round=${r}${at ? `&t=${Math.max(0, Math.floor(at))}` : ''}`);

  if (match.isLoading) return <Loading what="match" />;
  if (match.error instanceof ApiError && match.error.status === 404)
    return (
      <Empty>
        This match is not in {org?.name ?? 'this organisation'}. It may belong to another organisation you are a member of. <Link to="/">Back to matches</Link>
      </Empty>
    );
  if (match.error) return <ErrorBox error={match.error} />;
  const m = match.data!;
  const current = (TABS.some((t) => t.id === tab) ? tab : 'overview') as Tab;

  return (
    <>
      <div className="match-head">
        <Link to="/" className="dim" style={{ textDecoration: 'none' }}>
          ← Matches
        </Link>
        <div className="teams">
          <span>{m.teams[0] ?? 'Team A'}</span>
          <span className="big">
            {m.score[0] ?? '–'} : {m.score[1] ?? '–'}
          </span>
          <span>{m.teams[1] ?? 'Team B'}</span>
        </div>
        <span className="badge">{mapLabel(m.map)}</span>
        {m.rounds ? <span className="faint">{m.rounds} rounds</span> : null}
        <StatusBadge status={m.status} />
      </div>

      {!ready ? (
        <div className="card">
          {m.status === 'failed' ? (
            <ErrorBox error={m.error || 'processing failed'} />
          ) : (
            <span className="dim">This demo is still being processed; the page fills in when it is ready.</span>
          )}
        </div>
      ) : (
        <>
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={t.id === current}
                className={t.id === current ? 'on' : ''}
                onClick={() => nav(`/match/${id}/${t.id === 'overview' ? '' : t.id}${t.id === 'replay' ? `?round=${round}` : ''}`)}
              >
                {t.label}
              </button>
            ))}
          </div>
          {m.validation.warnings.length ? (
            <details className="faint">
              <summary>{m.validation.warnings.length} data warning(s) from the demo</summary>
              <ul>
                {m.validation.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </details>
          ) : null}
          <ErrorBox error={stats.error} />
          {current === 'replay' ? (
            <ReplayView
              matchId={id}
              map={m.map!}
              rounds={m.round_results}
              teams={m.teams}
              round={round}
              startAt={Number(params.get('t')) || 0}
              onRound={(r) => setParams({ round: String(r) }, { replace: true })}
            />
          ) : current === 'heatmap' ? (
            <HeatmapView matchId={id} map={m.map!} players={m.players} />
          ) : stats.isLoading ? (
            <Loading what="stats" />
          ) : stats.data ? (
            current === 'players' ? (
              <PlayersTable matchId={id} stats={stats.data} teams={m.teams} />
            ) : current === 'rounds' ? (
              <RoundsTable stats={stats.data} teams={m.teams} names={nameOf(stats.data.players)} onOpen={openRound} />
            ) : (
              <Overview matchId={id} stats={stats.data} teams={m.teams} onRound={openRound} />
            )
          ) : null}
        </>
      )}
    </>
  );
}

function nameOf(players: PlayerStats[]) {
  const map = new Map<number, string>();
  players.forEach((p) => map.set(p.slot, p.name));
  return (slot: number | null | undefined) => (slot == null ? '—' : map.get(slot) ?? `#${slot}`);
}

// ---- overview -----------------------------------------------------------------------------------
function Overview({
  matchId,
  stats,
  teams,
  onRound,
}: {
  matchId: string;
  stats: MatchStats;
  teams: (string | null)[];
  onRound: (r: number, at?: number) => void;
}) {
  const byTeam = [0, 1].map((t) => stats.teams_stats.find((x) => x.team_id === t));
  const top = [...stats.players].sort((a, b) => b.adr - a.adr).slice(0, 3);
  const wp = useWinProb(matchId);
  const impact = useImpact(matchId).data;
  const topImpact = impact ? impact.players.slice(0, 3) : [];
  const statOf = new Map(stats.players.map((p) => [p.slot, p]));
  const roundOf = new Map(stats.rounds.map((r) => [r.round_num, r]));
  const names = nameOf(stats.players);
  return (
    <>
      <SummaryCard matchId={matchId} onRound={onRound} />
      <ReportCard matchId={matchId} onRound={onRound} />
      <div className="card">
        <h3>Rounds</h3>
        <RoundStrip rounds={stats.rounds} teams={teams} onSelect={(r) => onRound(r)} />
      </div>
      {wp.data ? (
        <div className="grid two">
          <div className="card">
            <h3>
              {teams[0] ?? 'Team A'} win chance, round by round
            </h3>
            <MatchWinChart
              wp={wp.data}
              tTeamOf={(r) => roundOf.get(r)?.t_team_id ?? 0}
              winnerOf={(r) => roundOf.get(r)?.winner_team_id ?? -1}
              onRound={(r) => onRound(r)}
            />
            <p className="faint" style={{ margin: '6px 0 0' }}>
              Each column is a round: green when {teams[0] ?? 'Team A'} won it. Model {wp.data.model.version}
              {wp.data.model.test ? `, test log-loss ${wp.data.model.test.log_loss}` : ''}.
            </p>
          </div>
          <div className="card">
            <h3>Biggest swings</h3>
            <div className="swings">
              {wp.data.top_swings.slice(0, 8).map((s, i) => {
                const rr = roundOf.get(s.round_num);
                const tSide = rr ? (s.attacker_slot != null && stats.players.find((p) => p.slot === s.attacker_slot)?.team_id === rr.t_team_id) : false;
                return (
                  <div key={i} className="s" onClick={() => onRound(s.round_num, s.t - 3)} title="Open the replay here">
                    <span className="faint">R{s.round_num}</span>
                    <span>
                      <span className={tSide ? 't' : 'ct'}>{names(s.attacker_slot)}</span> <span className="faint">killed</span> {names(s.victim_slot)}
                    </span>
                    <span className="faint num">
                      T {Math.round(s.p_before * 100)}% → {Math.round(s.p_after * 100)}%
                    </span>
                    <span className={`num ${s.swing > 0 ? 't' : 'ct'}`}>
                      {s.swing > 0 ? '+' : ''}
                      {Math.round(s.swing * 100)}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      ) : null}
      <MomentsPanel matchId={matchId} onOpen={(rn, at) => onRound(rn, at)} />
      <ThreatPanel
        matchId={matchId}
        name={(s) => names(s)}
        sideClassOf={(slot, rn) => {
          const rr = roundOf.get(rn);
          const team = stats.players.find((p) => p.slot === slot)?.team_id;
          if (!rr || team == null) return '';
          return team === rr.t_team_id ? 't' : 'ct';
        }}
        onOpen={(rn, at) => onRound(rn, at)}
      />
      <div className="grid two">
        {byTeam.map((t, i) => (t ? <TeamCard key={i} t={t} name={teams[i] ?? `Team ${i + 1}`} /> : null))}
      </div>
      {topImpact.length ? (
        <div className="card">
          <h3>Top performers (impact)</h3>
          <div className="grid cards">
            {topImpact.map((p) => {
              const s = statOf.get(p.slot);
              return (
                <div key={p.slot} className="stat">
                  <span className="v">
                    {p.impact > 0 ? '+' : ''}
                    {fmt(p.impact, 1)}
                  </span>
                  <span className="l">
                    {p.name}
                    {s ? ` · ${s.kills}-${s.deaths} · ADR ${fmt(s.adr, 0)}` : ''}
                  </span>
                </div>
              );
            })}
          </div>
          <p className="faint" style={{ margin: '6px 0 0' }}>
            Impact: points of round win chance a player added per round, from the win model (kills, deaths, damage, plants and defuses).
          </p>
        </div>
      ) : (
        <div className="card">
          <h3>Top performers (ADR)</h3>
          <div className="grid cards">
            {top.map((p) => (
              <div key={p.slot} className="stat">
                <span className="v">{fmt(p.adr, 1)}</span>
                <span className="l">
                  {p.name} · {p.kills}-{p.deaths} · KAST {fmt(p.kast_pct, 0)}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}

function ratio(won: number, total: number) {
  return total ? `${won}/${total}` : '—';
}

function TeamCard({ t, name }: { t: TeamStats; name: string }) {
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 12 }}>
        <h2>{name}</h2>
        <span className="score">{t.rounds_won} rounds won</span>
      </div>
      <div className="grid cards">
        <Stat label="T side" value={<span className="t">{ratio(t.t_won, t.t_rounds)}</span>} />
        <Stat label="CT side" value={<span className="ct">{ratio(t.ct_won, t.ct_rounds)}</span>} />
        <Stat label="Pistols" value={ratio(t.pistols_won, t.pistols)} />
        <Stat label="Opening kills" value={t.opening_kills} sub={`won ${t.won_after_opening_kill}`} />
        <Stat label="Plants" value={t.plants} sub={`A ${t.plants_a} · B ${t.plants_b}`} />
        <Stat label="Post-plant won" value={ratio(t.post_plant_won, t.plants)} />
        <Stat label="Retakes" value={ratio(t.retakes_won, t.retakes)} />
        <Stat label="Full buys" value={ratio(t.full_won, t.full_rounds)} />
        <Stat label="Ecos" value={ratio(t.eco_won, t.eco_rounds)} />
      </div>
    </div>
  );
}

// ---- players ------------------------------------------------------------------------------------
type Col = { key: keyof PlayerStats; label: string; title?: string; digits?: number };
const IMPACT_COL: Col = { key: 'impact', label: 'Impact', title: 'round win chance added per round, in points (WPA)', digits: 1 };
const COLS: Col[] = [
  { key: 'kills', label: 'K' },
  { key: 'deaths', label: 'D' },
  { key: 'assists', label: 'A' },
  { key: 'kd_diff', label: '+/-' },
  { key: 'adr', label: 'ADR', digits: 1 },
  { key: 'kast_pct', label: 'KAST %', digits: 1 },
  { key: 'hs_pct', label: 'HS %', digits: 0 },
  { key: 'opening_kills', label: 'OK', title: 'opening kills' },
  { key: 'opening_deaths', label: 'OD', title: 'opening deaths' },
  { key: 'trade_kills', label: 'Trades' },
  { key: 'awp_kills', label: 'AWP K' },
  { key: 'k3', label: '3K' },
  { key: 'k4', label: '4K' },
  { key: 'k5', label: 'Ace' },
  { key: 'clutches_won', label: 'Clutch', title: 'clutches won / played' },
  { key: 'enemies_flashed', label: 'Flashed', title: 'enemies flashed' },
  { key: 'flash_assists', label: 'FA', title: 'flash assists' },
  { key: 'utility_damage', label: 'Util dmg', digits: 0 },
];

function PlayersTable({ matchId, stats, teams }: { matchId: string; stats: MatchStats; teams: (string | null)[] }) {
  const impact = useImpact(matchId).data;
  const [chosen, setSort] = useState<keyof PlayerStats | null>(null);
  const sort = chosen ?? (impact ? 'impact' : 'adr');
  const cols = impact ? [IMPACT_COL, ...COLS] : COLS;
  const groups = useMemo(() => {
    const imp = new Map((impact?.players ?? []).map((p) => [p.slot, p.impact]));
    const players = stats.players.map((p) => (imp.has(p.slot) ? { ...p, impact: imp.get(p.slot)! } : p));
    return [0, 1].map((t) => ({
      team: t,
      rows: players.filter((p) => p.team_id === t).sort((a, b) => Number(b[sort] ?? 0) - Number(a[sort] ?? 0)),
    }));
  }, [stats, sort, impact]);
  return (
    <div className="card flush" style={{ overflowX: 'auto' }}>
      <table>
        <thead>
          <tr>
            <th>Player</th>
            {cols.map((c) => (
              <th key={String(c.key)} title={c.title} className={`sortable ${sort === c.key ? 'sorted' : ''}`} onClick={() => setSort(c.key)}>
                {c.label}
                {sort === c.key ? ' ↓' : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {groups.map((g) => [
            <tr key={`h${g.team}`} className="team-head">
              <td colSpan={cols.length + 1}>{teams[g.team] ?? `Team ${g.team + 1}`}</td>
            </tr>,
            ...g.rows.map((p) => (
              <tr key={p.slot}>
                <td>{p.name}</td>
                {cols.map((c) => (
                  <td key={String(c.key)} className={c.key === 'kd_diff' ? (p.kd_diff > 0 ? 'ct' : p.kd_diff < 0 ? 't' : '') : ''}>
                    {c.key === 'clutches_won'
                      ? `${p.clutches_won}/${p.clutches}`
                      : (c.key === 'kd_diff' || c.key === 'impact') && Number(p[c.key]) > 0
                        ? `+${fmt(Number(p[c.key]), c.digits ?? 0)}`
                        : p[c.key] == null
                          ? '—'
                          : fmt(Number(p[c.key]), c.digits ?? 0)}
                  </td>
                ))}
              </tr>
            )),
          ])}
        </tbody>
      </table>
    </div>
  );
}

// ---- rounds -------------------------------------------------------------------------------------
function RoundsTable({
  stats,
  teams,
  names,
  onOpen,
}: {
  stats: MatchStats;
  teams: (string | null)[];
  names: (slot: number | null | undefined) => string;
  onOpen: (r: number) => void;
}) {
  return (
    <div className="card flush" style={{ overflowX: 'auto' }}>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th style={{ textAlign: 'left' }}>Winner</th>
            <th style={{ textAlign: 'left' }}>How</th>
            <th>T buy</th>
            <th>CT buy</th>
            <th>Plant</th>
            <th style={{ textAlign: 'left' }}>Opening kill</th>
            <th>Alive at end (T–CT)</th>
            <th>Clutch</th>
            <th>Length</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {stats.rounds.map((r: RoundStats) => {
            const clutch =
              r.t_clutch_slot != null ? `${names(r.t_clutch_slot)} 1v${r.t_clutch_vs}` : r.ct_clutch_slot != null ? `${names(r.ct_clutch_slot)} 1v${r.ct_clutch_vs}` : '';
            return (
              <tr key={r.round_num}>
                <td>{r.round_num}</td>
                <td style={{ textAlign: 'left' }}>
                  <span className={`badge ${sideClass(r.winner_side)}`}>{sideName(r.winner_side)}</span> {teams[r.winner_team_id]}
                </td>
                <td style={{ textAlign: 'left' }} className="dim">
                  {REASON[r.reason] ?? r.reason}
                </td>
                <td>
                  <span className="t">{r.t_buy}</span> <span className="faint">${Math.round(r.t_buy_value / 100) / 10}k</span>
                </td>
                <td>
                  <span className="ct">{r.ct_buy}</span> <span className="faint">${Math.round(r.ct_buy_value / 100) / 10}k</span>
                </td>
                <td>{r.planted ? `${r.plant_site ?? '?'} @ ${fmt(r.plant_time_s, 0)}s${r.defused ? ' · defused' : ''}` : ''}</td>
                <td style={{ textAlign: 'left' }}>
                  {r.opening_kill_slot != null ? (
                    <>
                      {names(r.opening_kill_slot)} <span className="faint">→ {names(r.opening_death_slot)}</span>
                    </>
                  ) : (
                    ''
                  )}
                </td>
                <td>
                  <span className="t">{r.t_alive_end}</span>–<span className="ct">{r.ct_alive_end}</span>
                </td>
                <td>{clutch}</td>
                <td>{fmt(r.duration_s, 0)}s</td>
                <td>
                  <button className="small" onClick={() => onOpen(r.round_num)}>
                    Replay
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
