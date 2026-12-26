import { REASON, sideClass, sideName } from './ui';

interface R {
  round_num: number;
  winner_team_id: number;
  winner_side: number;
  reason: string;
}

const ICON: Record<string, string> = {
  t_killed: '✕',
  ct_killed: '✕',
  bomb_exploded: '✹',
  bomb_defused: '✓',
  time_ran_out: '⏱',
};

/** One row per team; a filled cell is a round that team won, coloured by the side it played. */
export function RoundStrip({
  rounds,
  teams,
  selected,
  onSelect,
}: {
  rounds: R[];
  teams: (string | null)[];
  selected?: number;
  onSelect?: (r: number) => void;
}) {
  return (
    <div className="grid" style={{ gap: 6 }}>
      {[0, 1].map((team) => (
        <div key={team} className="row" style={{ gap: 10, flexWrap: 'nowrap' }}>
          <span className="dim" style={{ width: 120, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {teams[team] ?? `Team ${team + 1}`}
          </span>
          <div className="rounds-strip">
            {rounds.map((r) => {
              const won = r.winner_team_id === team;
              return [
                r.round_num === 13 || (r.round_num > 24 && (r.round_num - 25) % 3 === 0) ? <span key={`h${r.round_num}`} className="half" /> : null,
                <div
                  key={r.round_num}
                  className={`r ${selected === r.round_num ? 'sel' : ''}`}
                  title={`Round ${r.round_num}: ${sideName(r.winner_side)} win · ${REASON[r.reason] ?? r.reason}`}
                  onClick={() => onSelect?.(r.round_num)}
                >
                  <div className={`cell ${won ? sideClass(r.winner_side) : ''}`}>{won ? ICON[r.reason] ?? '•' : ''}</div>
                  {team === 1 ? <span className="n">{r.round_num}</span> : null}
                </div>,
              ];
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
