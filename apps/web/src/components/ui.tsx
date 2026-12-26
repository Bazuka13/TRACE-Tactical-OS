import type { ReactNode } from 'react';
import type { MatchStatus } from '../api';

export function Spinner() {
  return <span className="spinner" aria-label="loading" />;
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <div className="error">{error instanceof Error ? error.message : String(error)}</div>;
}

export function Loading({ what }: { what?: string }) {
  return (
    <div className="row dim">
      <Spinner /> {what ? `Loading ${what}…` : 'Loading…'}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="notice">{children}</div>;
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="stat">
      <span className="v">{value}</span>
      <span className="l">
        {label}
        {sub ? <span className="faint"> · {sub}</span> : null}
      </span>
    </div>
  );
}

const STATUS_LABEL: Record<MatchStatus, string> = {
  pending: 'Queued',
  processing: 'Processing',
  ready: 'Ready',
  failed: 'Failed',
};

export function StatusBadge({ status }: { status: MatchStatus }) {
  return (
    <span className={`badge ${status}`}>
      {status === 'processing' || status === 'pending' ? <Spinner /> : null}
      {STATUS_LABEL[status]}
    </span>
  );
}

export function Seg<T extends string | number>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="seg" role="group">
      {options.map((o) => (
        <button key={String(o.value)} className={o.value === value ? 'on' : ''} onClick={() => onChange(o.value)} type="button">
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** "de_mirage" -> "Mirage" */
export function mapLabel(map: string | null | undefined) {
  if (!map) return '—';
  const s = map.replace(/^(de|cs|ar)_/, '');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function pct(v: number | null | undefined, digits = 0) {
  return v == null || Number.isNaN(v) ? '—' : `${(v * 100).toFixed(digits)}%`;
}

export function fmt(v: number | null | undefined, digits = 0) {
  return v == null || Number.isNaN(v) ? '—' : v.toFixed(digits);
}

export function timeAgo(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export const REASON: Record<string, string> = {
  t_killed: 'T eliminated',
  ct_killed: 'CT eliminated',
  bomb_exploded: 'Bomb exploded',
  bomb_defused: 'Bomb defused',
  time_ran_out: 'Time ran out',
};

/** Sides as stored by the parser: 0 = T, 1 = CT. */
export const SIDE = { T: 0, CT: 1 } as const;
export const sideName = (side: number) => (side === 0 ? 'T' : side === 1 ? 'CT' : '?');
export const sideClass = (side: number) => (side === 0 ? 't' : side === 1 ? 'ct' : '');
