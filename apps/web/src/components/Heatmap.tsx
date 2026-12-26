import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, radarUrl, type Heatmap, type MapInfo } from '../api';
import { useAuth } from '../auth';
import { ErrorBox, Loading, Seg } from './ui';

const PHASES = [
  { value: '', label: 'Whole round' },
  { value: 'early', label: 'First 20 s' },
  { value: 'mid', label: '20–60 s' },
  { value: 'late', label: 'After 60 s' },
  { value: 'post_plant', label: 'After plant' },
];

export function useMapInfo(map: string) {
  return useQuery({ queryKey: ['map', map], queryFn: () => api<MapInfo>(`/api/v1/maps/${map}`), staleTime: Infinity });
}

export function useImage(src: string | null) {
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  useEffect(() => {
    if (!src) return;
    const i = new Image();
    i.onload = () => setImg(i);
    i.src = src;
    return () => {
      i.onload = null;
    };
  }, [src]);
  return img;
}

// perceptual ramp: transparent blue -> teal -> yellow -> red
function ramp(t: number): [number, number, number, number] {
  const stops: [number, number, number, number][] = [
    [30, 64, 175, 0],
    [20, 184, 166, 150],
    [250, 204, 21, 200],
    [239, 68, 68, 230],
  ];
  const x = Math.min(0.999, Math.max(0, t)) * (stops.length - 1);
  const i = Math.floor(x);
  const f = x - i;
  const a = stops[i];
  const b = stops[i + 1];
  return [0, 1, 2, 3].map((k) => a[k] + (b[k] - a[k]) * f) as [number, number, number, number];
}

export function HeatmapView({ matchId, map, players }: { matchId: string; map: string; players: { slot: number; name: string; team_id: number }[] }) {
  const { org } = useAuth();
  const [side, setSide] = useState<'' | '0' | '1'>('');
  const [slot, setSlot] = useState<string>('');
  const [phase, setPhase] = useState('');
  const [level, setLevel] = useState(0);
  const info = useMapInfo(map);
  const qs = new URLSearchParams({ bins: '96' });
  if (side) qs.set('side', side);
  if (slot) qs.set('slot', slot);
  if (phase) qs.set('phase', phase);
  const heat = useQuery({
    queryKey: ['heatmap', org?.slug, matchId, qs.toString()],
    queryFn: () => api<Heatmap>(`/api/v1/matches/${matchId}/heatmap?${qs}`),
    placeholderData: (prev) => prev,
    staleTime: Infinity,
  });
  const img = useImage(info.data ? radarUrl(map, level) : null);
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const c = canvas.current;
    if (!c || !img) return;
    const ctx = c.getContext('2d')!;
    const S = 1024;
    c.width = S;
    c.height = S;
    ctx.clearRect(0, 0, S, S);
    ctx.globalAlpha = 0.55;
    ctx.drawImage(img, 0, 0, S, S);
    ctx.globalAlpha = 1;
    const grid = heat.data?.levels[String(level)];
    if (!grid) return;
    const bins = heat.data!.bins;
    let max = 0;
    for (const row of grid) for (const v of row) if (v > max) max = v;
    if (!max) return;
    const off = document.createElement('canvas');
    off.width = bins;
    off.height = bins;
    const octx = off.getContext('2d')!;
    const data = octx.createImageData(bins, bins);
    const lmax = Math.log1p(max);
    for (let y = 0; y < bins; y++)
      for (let x = 0; x < bins; x++) {
        const v = grid[y][x];
        if (!v) continue;
        const [r, g, b, a] = ramp(Math.log1p(v) / lmax);
        const k = (y * bins + x) * 4;
        data.data[k] = r;
        data.data[k + 1] = g;
        data.data[k + 2] = b;
        data.data[k + 3] = a;
      }
    octx.putImageData(data, 0, 0);
    ctx.imageSmoothingEnabled = true;
    ctx.filter = 'blur(6px)';
    ctx.drawImage(off, 0, 0, S, S);
    ctx.filter = 'none';
  }, [img, heat.data, level]);

  const levels = info.data?.levels ?? [0];
  return (
    <div className="replay">
      <div className="radar">
        <canvas ref={canvas} />
        {heat.isFetching ? (
          <div style={{ position: 'absolute', top: 10, right: 10 }}>
            <Loading />
          </div>
        ) : null}
      </div>
      <div className="card grid" style={{ gap: 14 }}>
        <h3>Filters</h3>
        <label>
          Side
          <Seg
            value={side}
            onChange={(v) => setSide(v)}
            options={[
              { value: '', label: 'Both' },
              { value: '0', label: 'T' },
              { value: '1', label: 'CT' },
            ]}
          />
        </label>
        <label>
          Player
          <select value={slot} onChange={(e) => setSlot(e.target.value)}>
            <option value="">Everyone</option>
            {[...players]
              .sort((a, b) => a.team_id - b.team_id || a.name.localeCompare(b.name))
              .map((p) => (
                <option key={p.slot} value={p.slot}>
                  {p.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Part of the round
          <select value={phase} onChange={(e) => setPhase(e.target.value)}>
            {PHASES.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        {levels.length > 1 ? (
          <label>
            Level
            <Seg
              value={level}
              onChange={setLevel}
              options={[
                { value: 0, label: 'Upper' },
                { value: 1, label: 'Lower' },
              ]}
            />
          </label>
        ) : null}
        <ErrorBox error={heat.error} />
        {heat.data ? <span className="faint">{heat.data.frames.toLocaleString()} player positions (alive players, sampled about 10 times a second)</span> : null}
      </div>
    </div>
  );
}
