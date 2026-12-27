import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, radarUrl, type Replay } from '../api';
import { useAuth } from '../auth';
import { useImage, useMapInfo } from '../components/Heatmap';
import { RoundStrip } from '../components/RoundStrip';
import { ErrorBox, Loading, REASON, Seg, sideClass, sideName } from '../components/ui';
import { RoundWinChart, useWinProb } from '../components/WinProbChart';

const N = 10;
const S = 1024; // canvas resolution (the radar images are 1024 x 1024)
const ROUND_TIME_S = 115;
const BOMB_TIME_S = 40;
const SMOKE_RADIUS = 144; // world units
const FIRE_RADIUS = 110;
const COLORS = { t: '#f59e0b', ct: '#60a5fa', dead: '#4b5563', risk: '#f87171' };
const RISK_SHOWN = 0.15; // rings appear from this death risk up

interface RoundRef {
  round: number;
  winner_team_id: number;
  winner_side: number;
  reason: string;
}

function lowerBound(a: number[], v: number) {
  let lo = 0;
  let hi = a.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (a[mid] <= v) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

function clock(s: number) {
  const v = Math.max(0, Math.ceil(s));
  return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, '0')}`;
}

/** Player state at a tick, positions interpolated between the two surrounding frames. */
function stateAt(r: Replay, tick: number) {
  const i = lowerBound(r.ticks, tick);
  const j = Math.min(i + 1, r.ticks.length - 1);
  const span = r.ticks[j] - r.ticks[i];
  const f = span > 0 ? Math.min(1, Math.max(0, (tick - r.ticks[i]) / span)) : 0;
  const F = r.frames;
  const out = [];
  for (let s = 0; s < N; s++) {
    const a = i * N + s;
    const b = j * N + s;
    const both = F.alive[a] && F.alive[b] && F.level[a] === F.level[b];
    out.push({
      slot: s,
      x: both ? F.x[a] + (F.x[b] - F.x[a]) * f : F.x[a],
      y: both ? F.y[a] + (F.y[b] - F.y[a]) * f : F.y[a],
      level: F.level[a],
      side: F.side[a],
      hp: F.hp[a],
      armor: F.armor[a],
      alive: !!F.alive[a],
      yaw: F.yaw[a],
      weapon: r.weapons[F.weapon[a]] ?? '',
      flashed: !!F.flash[a],
      bomb: !!F.bomb[a],
      defuser: !!F.defuser[a],
      money: F.money[a],
      risk: F.risk ? F.risk[a] ?? null : null,
    });
  }
  return { frame: i, players: out };
}

export function ReplayView({
  matchId,
  map,
  rounds,
  teams,
  round,
  onRound,
  startAt = 0,
}: {
  matchId: string;
  map: string;
  rounds: RoundRef[];
  teams: (string | null)[];
  round: number;
  onRound: (r: number) => void;
  startAt?: number;
}) {
  const { org } = useAuth();
  const info = useMapInfo(map);
  const wp = useWinProb(matchId);
  const q = useQuery({
    queryKey: ['replay', org?.slug, matchId, round],
    queryFn: () => api<Replay>(`/api/v1/matches/${matchId}/rounds/${round}/replay`),
    staleTime: Infinity,
  });
  const lastRound = rounds.length ? rounds[rounds.length - 1].round : 1;
  // prefetch the next round so "next" is instant
  useQuery({
    queryKey: ['replay', org?.slug, matchId, round + 1],
    queryFn: () => api<Replay>(`/api/v1/matches/${matchId}/rounds/${round + 1}/replay`),
    staleTime: Infinity,
    enabled: q.isSuccess && round < lastRound,
  });

  const [view, setView] = useState(0);
  const radar0 = useImage(info.data ? radarUrl(map, 0) : null);
  const radar1 = useImage(info.data && info.data.levels.length > 1 ? radarUrl(map, 1) : null);
  const strip = rounds.map((r) => ({ round_num: r.round, winner_team_id: r.winner_team_id, winner_side: r.winner_side, reason: r.reason }));

  return (
    <>
      <div className="card">
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
          <div className="row">
            <button className="small" disabled={round <= 1} onClick={() => onRound(round - 1)}>
              ← Prev
            </button>
            <h2>Round {round}</h2>
            <button className="small" disabled={round >= lastRound} onClick={() => onRound(round + 1)}>
              Next →
            </button>
          </div>
          {info.data && info.data.levels.length > 1 ? (
            <Seg
              value={view}
              onChange={setView}
              options={[
                { value: 0, label: 'Upper level' },
                { value: 1, label: 'Lower level' },
              ]}
            />
          ) : null}
        </div>
        <RoundStrip rounds={strip} teams={teams} selected={round} onSelect={onRound} />
      </div>
      <ErrorBox error={q.error || info.error} />
      {q.isLoading || !info.data ? <Loading what="round" /> : null}
      {q.data && info.data ? (
        <Player
          key={`${round}-${startAt}`}
          r={q.data}
          scale={info.data.scale}
          radar={view === 1 ? radar1 : radar0}
          level={view}
          teams={teams}
          wp={wp.data?.rounds[String(round)] ?? null}
          startAt={startAt}
        />
      ) : null}
    </>
  );
}

function Player({
  r,
  scale,
  radar,
  level,
  teams,
  wp,
  startAt = 0,
}: {
  r: Replay;
  scale: number;
  radar: HTMLImageElement | null;
  level: number;
  teams: (string | null)[];
  wp: { t: number[]; p: number[] } | null;
  startAt?: number;
}) {
  const t0 = r.ticks[0] ?? r.start_tick;
  const t1 = r.ticks[r.ticks.length - 1] ?? r.end_tick;
  const first = Math.min(t1, t0 + startAt * r.tick_rate);
  const tickRef = useRef(first);
  const [tick, setTick] = useState(first);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(2);
  const hasRisk = !!r.frames.risk;
  const [showRisk, setShowRisk] = useState(true);
  const canvas = useRef<HTMLCanvasElement>(null);
  const toNorm = (units: number) => units / (scale * S);

  const plant = useMemo(() => {
    const ev = r.bomb.find((b) => b.event === 'plant');
    if (!ev) return null;
    const i = lowerBound(r.ticks, ev.tick);
    const s = ev.slot ?? -1;
    if (s < 0) return { tick: ev.tick, site: ev.site, x: NaN, y: NaN, level: 0 };
    const k = i * N + s;
    return { tick: ev.tick, site: ev.site, x: r.frames.x[k], y: r.frames.y[k], level: r.frames.level[k] };
  }, [r]);
  const defuse = r.bomb.find((b) => b.event === 'defuse');
  const explode = r.bomb.find((b) => b.event === 'explode');

  const draw = useCallback(() => {
    const c = canvas.current;
    if (!c) return;
    const ctx = c.getContext('2d')!;
    const now = tickRef.current;
    ctx.clearRect(0, 0, S, S);
    if (radar) ctx.drawImage(radar, 0, 0, S, S);
    const P = (v: number) => v * S;
    const fade = (lv: number) => (lv === level ? 1 : 0.25);

    // smokes and fires
    for (const u of r.utility) {
      if (now < u.start || now > u.end) continue;
      ctx.globalAlpha = fade(u.level);
      if (u.type === 'smoke') {
        ctx.fillStyle = 'rgba(203, 213, 225, 0.55)';
        ctx.strokeStyle = 'rgba(241, 245, 249, 0.8)';
        ctx.beginPath();
        ctx.arc(P(u.x), P(u.y), P(toNorm(SMOKE_RADIUS)), 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      } else if (u.type === 'molotov') {
        ctx.fillStyle = 'rgba(249, 115, 22, 0.45)';
        ctx.beginPath();
        ctx.arc(P(u.x), P(u.y), P(toNorm(FIRE_RADIUS)), 0, Math.PI * 2);
        ctx.fill();
      }
    }
    // flash / HE pops for half a second
    for (const d of r.detonations) {
      const age = (now - d.tick) / r.tick_rate;
      if (age < 0 || age > 0.5) continue;
      ctx.globalAlpha = fade(d.level) * (1 - age / 0.5);
      ctx.strokeStyle = d.type === 'flash' ? '#ffffff' : '#ef4444';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(P(d.x), P(d.y), 10 + age * 80, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    // where players died
    for (const k of r.kills) {
      if (k.tick > now) continue;
      ctx.globalAlpha = fade(k.level) * 0.8;
      const side = r.frames.side[lowerBound(r.ticks, k.tick) * N + k.victim];
      ctx.strokeStyle = side === 0 ? COLORS.t : COLORS.ct;
      ctx.lineWidth = 4;
      const x = P(k.x);
      const y = P(k.y);
      ctx.beginPath();
      ctx.moveTo(x - 9, y - 9);
      ctx.lineTo(x + 9, y + 9);
      ctx.moveTo(x + 9, y - 9);
      ctx.lineTo(x - 9, y + 9);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    // planted bomb
    if (plant && now >= plant.tick && Number.isFinite(plant.x)) {
      const blink = explode && now >= explode.tick ? 1 : Math.floor(now / 16) % 2;
      ctx.globalAlpha = fade(plant.level);
      ctx.fillStyle = defuse && now >= defuse.tick ? '#60a5fa' : blink ? '#ef4444' : '#7f1d1d';
      ctx.fillRect(P(plant.x) - 9, P(plant.y) - 9, 18, 18);
      ctx.globalAlpha = 1;
    }
    // players
    const st = stateAt(r, now);
    ctx.font = '600 17px Inter, system-ui, sans-serif';
    ctx.textAlign = 'center';
    for (const p of st.players) {
      if (!p.alive) continue;
      const x = P(p.x);
      const y = P(p.y);
      const color = p.side === 0 ? COLORS.t : COLORS.ct;
      ctx.globalAlpha = fade(p.level);
      // view direction (yaw: 0 = +x, counter-clockwise; the image y axis points down)
      const a = (-p.yaw * Math.PI) / 180;
      ctx.strokeStyle = color;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + Math.cos(a) * 30, y + Math.sin(a) * 30);
      ctx.stroke();
      // death risk in the next 5 s: a red ring that thickens with the risk (hidden below RISK_SHOWN)
      if (showRisk && p.risk != null && p.risk >= RISK_SHOWN) {
        ctx.strokeStyle = COLORS.risk;
        ctx.globalAlpha = fade(p.level) * (0.35 + 0.65 * p.risk);
        ctx.lineWidth = 2 + 5 * p.risk;
        ctx.beginPath();
        ctx.arc(x, y, 19 + 2 * p.risk, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = fade(p.level);
      }
      if (p.flashed) {
        ctx.fillStyle = 'rgba(255,255,255,0.75)';
        ctx.beginPath();
        ctx.arc(x, y, 20, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, 13, 0, Math.PI * 2);
      ctx.fill();
      // health ring
      ctx.strokeStyle = '#0b0e14';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(x, y, 13, -Math.PI / 2 + (p.hp / 100) * Math.PI * 2, (3 * Math.PI) / 2);
      ctx.stroke();
      if (p.bomb) {
        ctx.fillStyle = '#ef4444';
        ctx.fillRect(x + 8, y - 18, 9, 9);
      }
      const name = r.players.find((q) => q.slot === p.slot)?.name ?? '';
      ctx.fillStyle = '#e6ebf2';
      ctx.strokeStyle = 'rgba(0,0,0,0.85)';
      ctx.lineWidth = 4;
      ctx.strokeText(name, x, y - 22);
      ctx.fillText(name, x, y - 22);
    }
    ctx.globalAlpha = 1;
  }, [r, radar, level, plant, defuse, explode, scale, showRisk]);

  // playback loop
  useEffect(() => {
    let raf = 0;
    let last = performance.now();
    let lastUi = 0;
    const step = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      if (playing) {
        tickRef.current = Math.min(t1, tickRef.current + dt * r.tick_rate * speed);
        if (tickRef.current >= t1) setPlaying(false);
      }
      draw();
      if (now - lastUi > 80) {
        lastUi = now;
        setTick(tickRef.current);
      }
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, draw, t1, r.tick_rate]);

  const seek = (t: number) => {
    tickRef.current = Math.max(t0, Math.min(t1, t));
    setTick(tickRef.current);
  };

  // keyboard: space play/pause, arrows +-5 s
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
      if (e.code === 'Space') {
        e.preventDefault();
        if (tickRef.current >= t1) seek(t0);
        setPlaying((p) => !p);
      } else if (e.code === 'ArrowRight') seek(tickRef.current + 5 * r.tick_rate);
      else if (e.code === 'ArrowLeft') seek(tickRef.current - 5 * r.tick_rate);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const st = stateAt(r, tick);
  const elapsed = (tick - t0) / r.tick_rate;
  const bombLeft = plant && tick >= plant.tick ? BOMB_TIME_S - (tick - plant.tick) / r.tick_rate : null;
  const name = (slot: number | null) => (slot == null ? 'world' : r.players.find((p) => p.slot === slot)?.name ?? `#${slot}`);
  const sideOfSlot = (slot: number) => st.players[slot]?.side;
  const tTeam = r.players.find((p) => st.players[p.slot]?.side === 0)?.team_id;
  const ctTeam = tTeam === 0 ? 1 : 0;
  const pNow = wp && wp.t.length ? wp.p[Math.min(wp.p.length - 1, lowerBound(wp.t, elapsed))] : null;

  return (
    <div className="replay">
      <div className="grid" style={{ gap: 10 }}>
        <div className="radar">
          <canvas ref={canvas} width={S} height={S} />
        </div>
        <div className="controls">
          <button
            className="primary small"
            style={{ minWidth: 64 }}
            onClick={() => {
              if (tickRef.current >= t1) seek(t0);
              setPlaying((p) => !p);
            }}
          >
            {playing ? 'Pause' : 'Play'}
          </button>
          <input
            type="range"
            min={t0}
            max={t1}
            step={1}
            value={tick}
            aria-label="Round time"
            onChange={(e) => seek(Number(e.target.value))}
          />
          <span className="mono num" style={{ minWidth: 48 }}>
            {clock(elapsed)}
          </span>
          <Seg
            value={speed}
            onChange={setSpeed}
            options={[
              { value: 0.5, label: '½×' },
              { value: 1, label: '1×' },
              { value: 2, label: '2×' },
              { value: 4, label: '4×' },
            ]}
          />
          {hasRisk ? (
            <label className="row faint" style={{ gap: 6 }} title="Red rings: the threat model's chance that the player dies in the next 5 seconds">
              <input type="checkbox" checked={showRisk} onChange={(e) => setShowRisk(e.target.checked)} />
              danger rings
            </label>
          ) : null}
        </div>
        {wp ? (
          <div className="card" style={{ padding: '10px 12px' }}>
            <div className="row" style={{ justifyContent: 'space-between', marginBottom: 4 }}>
              <h3 style={{ margin: 0 }}>Win probability</h3>
              <span className="faint">click to jump · dots are kills</span>
            </div>
            <RoundWinChart
              t={wp.t}
              p={wp.p}
              duration={(t1 - t0) / r.tick_rate}
              cursor={elapsed}
              plantT={plant ? (plant.tick - t0) / r.tick_rate : null}
              markers={r.kills.map((k) => ({
                t: (k.tick - t0) / r.tick_rate,
                side: k.attacker != null ? sideOfSlot(k.attacker) : -1,
                label: `${name(k.attacker)} killed ${name(k.victim)}`,
              }))}
              onSeek={(s) => seek(t0 + s * r.tick_rate)}
            />
          </div>
        ) : null}
        <span className="faint">Space: play/pause · ← →: 5 seconds · ✕ where a player died · red square: bomb</span>
      </div>

      <div className="grid" style={{ gap: 12 }}>
        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <div className="stat">
              <span className="v">{bombLeft != null ? <span className="t">{clock(bombLeft)}</span> : clock(ROUND_TIME_S - elapsed)}</span>
              <span className="l">{bombLeft != null ? `bomb planted ${plant?.site ? 'at ' + plant.site : ''}` : 'round clock'}</span>
            </div>
            {pNow != null ? (
              <div className="stat" style={{ textAlign: 'center' }}>
                <span className="v">
                  <span className="t">{Math.round(pNow * 100)}%</span> <span className="faint">·</span>{' '}
                  <span className="ct">{100 - Math.round(pNow * 100)}%</span>
                </span>
                <span className="l">T · CT win chance</span>
              </div>
            ) : null}
            <div className="stat" style={{ textAlign: 'right' }}>
              <span className="v">
                {r.score_before[0]} : {r.score_before[1]}
              </span>
              <span className="l">score before the round</span>
            </div>
          </div>
          <div style={{ marginTop: 10 }}>
            <span className={`badge ${sideClass(r.winner_side)}`}>{sideName(r.winner_side)} win</span>{' '}
            <span className="dim">{REASON[r.reason] ?? r.reason}</span>
          </div>
        </div>

        {[0, 1].map((side) => {
          const team = side === 0 ? tTeam : ctTeam;
          const ps = st.players.filter((p) => p.side === side);
          return (
            <div className="card" key={side}>
              <h3>
                <span className={side === 0 ? 't' : 'ct'}>{side === 0 ? 'T' : 'CT'}</span> · {team != null ? teams[team] : ''}
              </h3>
              <div className="plist">
                {ps.map((p) => (
                  <div key={p.slot} className={`p ${p.alive ? '' : 'dead'}`}>
                    <div className="grid" style={{ gap: 3 }}>
                      <span>
                        {name(p.slot)} {p.bomb ? <span className="t" title="carrying the bomb">●</span> : null}
                        {p.defuser && side === 1 ? <span className="ct" title="defuse kit"> ⚒</span> : null}
                      </span>
                      <div className="hpbar">
                        <div style={{ width: `${p.alive ? p.hp : 0}%`, background: side === 0 ? COLORS.t : COLORS.ct }} />
                      </div>
                    </div>
                    <span className="num dim" style={{ textAlign: 'right' }}>
                      {p.alive ? p.hp : '✕'}
                      {p.alive && p.risk != null ? (
                        <span
                          className="num"
                          title="Chance of dying in the next 5 seconds"
                          style={{ display: 'block', fontSize: 11, color: p.risk >= 0.3 ? COLORS.risk : undefined }}
                        >
                          {Math.round(p.risk * 100)}% risk
                        </span>
                      ) : null}
                    </span>
                    <span className="faint" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {p.alive ? p.weapon : ''}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          );
        })}

        <div className="card">
          <h3>Kills</h3>
          <div className="feed">
            {r.kills.length === 0 ? <span className="faint">No kills</span> : null}
            {r.kills.map((k, i) => (
              <div key={i} className={`k ${k.tick > tick ? 'future' : ''}`} onClick={() => seek(k.tick - 3 * r.tick_rate)} style={{ cursor: 'pointer' }}>
                <span className="mono faint">{clock((k.tick - t0) / r.tick_rate)}</span>
                <span className={k.attacker != null ? sideClass(sideOfSlot(k.attacker)) : 'dim'}>{name(k.attacker)}</span>
                <span className="faint">
                  {k.weapon}
                  {k.headshot ? ' ◎' : ''}
                </span>
                <span className={sideClass(sideOfSlot(k.victim))}>{name(k.victim)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
