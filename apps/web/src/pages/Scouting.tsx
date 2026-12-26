import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, type ScoutMap, type ScoutReport, type ScoutTeam } from '../api';
import { useAuth } from '../auth';
import { Empty, ErrorBox, Loading, Seg, Stat, fmt, mapLabel, pct } from '../components/ui';

type Source = 'org' | 'pro';

export function Scouting() {
  const { org } = useAuth();
  const [params, setParams] = useSearchParams();
  const source = (params.get('source') as Source) || 'pro';
  const team = params.get('team') || '';
  const map = params.get('map') || '';
  const [text, setText] = useState(team);

  const teams = useQuery({
    queryKey: ['scout-teams', org?.slug, source],
    queryFn: () => api<{ teams: ScoutTeam[] }>(`/api/v1/scouting/teams?source=${source}`),
    staleTime: 5 * 60_000,
  });
  const qs = new URLSearchParams({ team, source });
  if (map) qs.set('map', map);
  const report = useQuery({
    queryKey: ['scout', org?.slug, qs.toString()],
    queryFn: () => api<ScoutReport>(`/api/v1/scouting?${qs}`),
    enabled: !!team,
    staleTime: 5 * 60_000,
  });

  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    setParams(next);
  };
  const known = teams.data?.teams ?? [];
  const picked = known.find((t) => t.team.toLowerCase() === team.toLowerCase());

  return (
    <>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h1>Scouting</h1>
        <Seg<Source>
          value={source}
          onChange={(v) => {
            setText('');
            set({ source: v, team: '', map: '' });
          }}
          options={[
            { value: 'pro', label: 'Pro matches' },
            { value: 'org', label: 'Our matches' },
          ]}
        />
      </div>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          set({ team: text.trim(), map: '' });
        }}
      >
        <input
          list="scout-teams"
          placeholder={teams.isLoading ? 'Loading teams…' : `Team name (${known.length} teams)`}
          value={text}
          onChange={(e) => setText(e.target.value)}
          style={{ minWidth: 280 }}
        />
        <datalist id="scout-teams">
          {known.map((t) => (
            <option key={t.team} value={t.team}>
              {t.matches} maps
            </option>
          ))}
        </datalist>
        <button className="primary" type="submit" disabled={!text.trim()}>
          Scout
        </button>
        {picked ? (
          <select value={map} onChange={(e) => set({ map: e.target.value })}>
            <option value="">All maps</option>
            {Object.entries(picked.maps).map(([m, n]) => (
              <option key={m} value={m}>
                {mapLabel(m)} ({n})
              </option>
            ))}
          </select>
        ) : null}
      </form>

      {!team ? (
        <>
          <ErrorBox error={teams.error} />
          {known.length ? (
            <div className="card">
              <h3>Most-played teams{source === 'pro' ? ' in the pro corpus' : ''}</h3>
              <div className="row">
                {known.slice(0, 24).map((t) => (
                  <button
                    key={t.team}
                    className="small"
                    onClick={() => {
                      setText(t.team);
                      set({ team: t.team, map: '' });
                    }}
                  >
                    {t.team} <span className="faint">{t.matches}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : teams.isSuccess ? (
            <Empty>{source === 'org' ? 'No processed matches in this organisation yet.' : 'The pro corpus is empty on this server.'}</Empty>
          ) : null}
        </>
      ) : report.isLoading ? (
        <Loading what={`report for ${team} (the first report over the pro corpus can take ~30 s)`} />
      ) : report.error ? (
        <ErrorBox error={report.error} />
      ) : report.data ? (
        <Report rep={report.data} />
      ) : null}
    </>
  );
}

function Report({ rep }: { rep: ScoutReport }) {
  return (
    <>
      <div className="row">
        <h2>{rep.team}</h2>
        <span className="dim">{rep.matches} maps</span>
      </div>
      {rep.maps.map((m) => (
        <MapReport key={m.map} m={m} />
      ))}
    </>
  );
}

function MapReport({ m }: { m: ScoutMap }) {
  const rc = m.record;
  const ts = m.t_side;
  return (
    <div className="card grid" style={{ gap: 16 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h2>{mapLabel(m.map)}</h2>
        <span className="dim">
          {rc.won}–{rc.maps - rc.won} in maps · rounds {rc.rounds_won}/{rc.rounds}
        </span>
      </div>
      {ts ? (
        <div className="grid cards">
          <Stat label="T rounds won" value={<span className="t">{pct(ts.won / Math.max(1, ts.rounds))}</span>} sub={`${ts.won}/${ts.rounds}`} />
          <Stat label="Plant rate" value={pct(ts.plant_rate)} />
          <Stat
            label="Site choice"
            value={Object.entries(ts.site_share)
              .map(([s, v]) => `${s} ${pct(v)}`)
              .join(' · ') || '—'}
          />
          <Stat label="Median plant" value={ts.median_plant_time_s != null ? `${fmt(ts.median_plant_time_s)} s` : '—'} />
        </div>
      ) : null}
      <div className="grid two">
        {ts ? (
          <div>
            <h3>T side by buy</h3>
            <table>
              <thead>
                <tr>
                  <th>Buy</th>
                  <th>Rounds</th>
                  <th>Won</th>
                  <th>Plants by site</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(ts.by_buy).map(([b, v]) => (
                  <tr key={b}>
                    <td>{b}</td>
                    <td>{v.rounds}</td>
                    <td>{v.won}</td>
                    <td>
                      {Object.entries(v.sites)
                        .map(([s, n]) => `${s} ${n}`)
                        .join(' · ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        <div>
          <h3>CT setups 15 s into the round</h3>
          <table>
            <tbody>
              {m.ct_setups.map((s) => (
                <tr key={s.setup}>
                  <td style={{ whiteSpace: 'normal' }}>{s.setup}</td>
                  <td>{pct(s.share)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {m.awp_spots.length ? (
            <p className="dim">
              CT AWP: {m.awp_spots.map((s) => `${s.place} ${pct(s.share)}`).join(', ')}
            </p>
          ) : null}
        </div>
      </div>
      {m.t_utility.length ? (
        <div>
          <h3>T-side utility (first 45 s)</h3>
          <div className="row">
            {m.t_utility.map((u) => (
              <span key={`${u.type}${u.place}`} className="badge">
                {u.type} · {u.place} <span className="faint">×{u.count}</span>
              </span>
            ))}
          </div>
        </div>
      ) : null}
      <div style={{ overflowX: 'auto' }}>
        <h3>Players</h3>
        <table>
          <thead>
            <tr>
              <th>Player</th>
              <th>Role</th>
              <th>Rounds</th>
              <th>K–D</th>
              <th>ADR</th>
              <th>KAST %</th>
              <th>AWP kills</th>
              <th>T entry rate</th>
              <th style={{ textAlign: 'left' }}>CT positions</th>
            </tr>
          </thead>
          <tbody>
            {m.players.map((p) => (
              <tr key={p.name}>
                <td>{p.name}</td>
                <td className="dim">{p.role}</td>
                <td>{p.rounds}</td>
                <td>
                  {p.kills}–{p.deaths}
                </td>
                <td>{fmt(p.adr, 1)}</td>
                <td>{fmt(p.kast_pct, 1)}</td>
                <td>{pct(p.awp_kill_share)}</td>
                <td>{fmt(p.t_entry_rate, 2)}</td>
                <td style={{ textAlign: 'left' }} className="dim">
                  {p.ct_spots.map((s) => `${s.place} ${pct(s.share)}`).join(', ')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
