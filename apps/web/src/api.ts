// API v1 client. The browser is signed in by the httpOnly session cookie; the active organisation
// goes in the X-Org header.
const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? '';
const ORG_KEY = 'trace.org';

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function activeOrg(): string | null {
  return localStorage.getItem(ORG_KEY);
}

export function setActiveOrg(slug: string | null) {
  if (slug) localStorage.setItem(ORG_KEY, slug);
  else localStorage.removeItem(ORG_KEY);
}

function headers(extra?: Record<string, string>): Record<string, string> {
  const h: Record<string, string> = { ...extra };
  const org = activeOrg();
  if (org) h['X-Org'] = org;
  return h;
}

async function errorOf(res: Response): Promise<ApiError> {
  let msg = res.statusText || 'request failed';
  try {
    const body = await res.json();
    if (typeof body.detail === 'string') msg = body.detail;
    else if (Array.isArray(body.detail) && body.detail[0]?.msg) msg = body.detail[0].msg;
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, msg);
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init;
  const res = await fetch(BASE + path, {
    credentials: 'same-origin',
    ...rest,
    headers: headers(json !== undefined ? { 'Content-Type': 'application/json' } : undefined),
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!res.ok) throw await errorOf(res);
  return res.json() as Promise<T>;
}

/** Upload a .dem with progress (fetch has no upload progress). */
export function uploadDemo(file: File, onProgress: (fraction: number) => void): Promise<UploadResult> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', BASE + '/api/v1/demos');
    xhr.withCredentials = true;
    for (const [k, v] of Object.entries(headers({ 'X-Filename': file.name, 'Content-Type': 'application/octet-stream' })))
      xhr.setRequestHeader(k, v);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let body: any = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* not JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as UploadResult);
      else reject(new ApiError(xhr.status, typeof body?.detail === 'string' ? body.detail : 'upload failed'));
    };
    xhr.onerror = () => reject(new ApiError(0, 'network error during upload'));
    xhr.send(file);
  });
}

export function radarUrl(map: string, level: number) {
  return `${BASE}/api/v1/maps/${map}/radar/${level}`;
}

// ---- types --------------------------------------------------------------------------------------
export type Role = 'owner' | 'analyst' | 'player' | 'broadcaster';
export interface OrgRef { id: string; slug: string; name: string; role: Role }
export interface Me { user: { id: string; email: string; display_name: string }; orgs: OrgRef[] }

export type MatchStatus = 'pending' | 'processing' | 'ready' | 'failed';
export interface MatchSummary {
  id: string; status: MatchStatus; title: string | null; map: string | null;
  teams: [string | null, string | null]; score: [number | null, number | null];
  rounds: number | null; error: string | null; created_at: string;
  progress: null | { stage: string; step: number; steps: number; job_status: string };
}
export interface MatchDetail extends MatchSummary {
  parser_version: string | null;
  validation: { ok: boolean | null; warnings: string[] };
  players: { slot: number; name: string; team_id: number }[];
  round_results: { round: number; winner_team_id: number; winner_side: number; reason: string; plant_site: string | null }[];
}
export interface UploadResult { match_id: string; job_id: string | null; deduplicated: boolean; status: MatchStatus; queue?: string }

export interface PlayerStats {
  slot: number; name: string; team_id: number; rounds: number; kills: number; deaths: number; assists: number;
  hs_kills: number; damage: number; adr: number; kast_pct: number; hs_pct: number; kpr: number; dpr: number;
  kd_diff: number; opening_kills: number; opening_deaths: number; trade_kills: number; traded_deaths: number;
  awp_kills: number; enemies_flashed: number; flash_assists: number; utility_damage: number;
  k2: number; k3: number; k4: number; k5: number; clutches: number; clutches_won: number;
  smokes_thrown: number; flashes_thrown: number; hes_thrown: number; molotovs_thrown: number;
  [k: string]: number | string;
}
export interface TeamStats {
  team_id: number; team_name: string; rounds: number; rounds_won: number; t_rounds: number; t_won: number;
  ct_rounds: number; ct_won: number; pistols: number; pistols_won: number; plants: number; plants_a: number;
  plants_b: number; post_plant_won: number; retakes: number; retakes_won: number; opening_kills: number;
  won_after_opening_kill: number; eco_rounds: number; eco_won: number; full_rounds: number; full_won: number;
  [k: string]: number | string;
}
export interface RoundStats {
  round_num: number; winner_side: number; winner_team_id: number; t_team_id: number; ct_team_id: number;
  reason: string; plant_site: string | null; duration_s: number; pistol: boolean;
  t_buy_value: number; ct_buy_value: number; t_buy: string; ct_buy: string; planted: boolean; defused: boolean;
  plant_time_s: number | null; opening_kill_slot: number | null; opening_death_slot: number | null;
  opening_team_id: number | null; kills: number; t_alive_end: number; ct_alive_end: number;
  t_clutch_slot: number | null; t_clutch_vs: number | null; ct_clutch_slot: number | null; ct_clutch_vs: number | null;
}
export interface MatchStats {
  match_id: string; map: string; teams: [string, string];
  players: PlayerStats[]; teams_stats: TeamStats[]; rounds: RoundStats[];
}
export interface Heatmap { map: string; bins: number; frames: number; levels: Record<string, number[][]> }

export interface Replay {
  map: string; round: number; tick_rate: number; start_tick: number; end_tick: number;
  winner_side: number; reason: string; plant_site: string | null; score_before: [number, number];
  players: { slot: number; name: string; team_id: number }[];
  ticks: number[]; weapons: string[];
  frames: {
    x: number[]; y: number[]; level: number[]; side: number[]; hp: number[]; armor: number[]; alive: number[];
    yaw: number[]; weapon: number[]; flash: number[]; bomb: number[]; defuser: number[]; money: number[];
    /** death risk in the next 5 s (threat model), slot-major; null when not available */
    risk?: (number | null)[] | null;
  };
  kills: { tick: number; attacker: number | null; victim: number; weapon: string; headshot: boolean; x: number; y: number; level: number }[];
  utility: { type: string; start: number; end: number; thrower: number | null; x: number; y: number; level: number }[];
  detonations: { tick: number; type: string; x: number; y: number; level: number }[];
  bomb: { tick: number; event: string; slot: number | null; site: string | null }[];
}
export interface MapInfo { name: string; levels: number[]; radars: string[]; scale: number; radar_size: number }

export interface ScoutTeam { team: string; matches: number; maps: Record<string, number> }
export interface ScoutPlayer {
  name: string; maps: number; rounds: number; kills: number; deaths: number; adr: number; kast_pct: number;
  awp_kill_share: number; t_entry_rate: number; role: string; ct_spots: { place: string; share: number }[];
}
export interface ScoutMap {
  map: string; record: { maps: number; won: number; rounds: number; rounds_won: number };
  t_side: null | {
    rounds: number; won: number; plant_rate: number; site_share: Record<string, number>;
    median_plant_time_s: number | null; by_buy: Record<string, { rounds: number; won: number; sites: Record<string, number> }>;
  };
  ct_setups: { setup: string; rounds: number; share: number }[];
  awp_spots: { place: string; share: number }[];
  t_utility: { type: string; place: string; count: number; matches: number; share: number }[];
  players: ScoutPlayer[];
}
export interface ScoutReport { query: string; team: string; matches: number; maps: ScoutMap[]; source: string }

export interface Swing {
  round_num: number; tick: number; t: number; attacker_slot: number | null; victim_slot: number;
  p_before: number; p_after: number; swing: number;
}
export interface WinProb {
  model: { name: string; version: string; test?: { log_loss: number; brier: number; ece: number; auc: number } };
  rounds: Record<string, { t: number[]; p: number[] }>;
  swings: Swing[];
  top_swings: Swing[];
}

export interface ImpactPlayer {
  slot: number; name: string; wpa: number; impact: number;
  wpa_kill?: number; wpa_death?: number; wpa_assist?: number; wpa_damage?: number; wpa_plant?: number; wpa_defuse?: number;
}
export interface Impact {
  model: { name: string; version: string };
  players: ImpactPlayer[];
  rounds: { round_num: number; side: number; start: number; result: number; kill: number; damage: number; plant: number; defuse: number; other: number }[];
}
export interface Highlight {
  round_num: number; kind: 'multi_kill' | 'kill' | 'clutch' | 'defuse'; slot: number; name: string; side: number;
  t_start: number | null; kills: number; swing: number; score: number; tags: string[]; vs: number | null; text: string;
}
export interface Mistake {
  round_num: number; tick: number; t: number; kind: 'isolated_death' | 'trade_missed' | 'died_with_utility' | 'lost_from_lead';
  slot: number | null; name: string | null; side: number; cost: number; text: string; detail: Record<string, number>;
}
export interface Moments { highlights: Highlight[]; mistakes: Mistake[]; mistake_counts: { slot: number; kind: string; count: number }[] }

export interface ThreatDeath {
  round_num: number; tick: number; t: number; victim_slot: number; attacker_slot: number | null;
  weapon: string | null; risk_before: number; risk_peak_5s: number;
}
export interface Threat {
  model: { name: string; version: string; label?: string; test?: { pr_auc: number; brier: number; ece: number } };
  surprise_below: number;
  deaths: ThreatDeath[];
  players: { slot: number; avg_risk: number; deaths: number; surprise_deaths: number }[];
}

export interface FindingPoint {
  id: string; title: string; text: string; rounds: number[]; moment: { round: number; t: number } | null;
}
export interface Finding extends FindingPoint {
  kind: 'match' | 'team' | 'player' | 'moment'; importance: number; team_id: number | null; slot: number | null;
  facts: Record<string, string | number>;
}
export interface AiReport {
  source: 'llm' | 'template';
  text: string;
  rounds_cited: number[];
  error?: string;
  provider: string;
  model: string;
  requests: number;
  tool_calls: { tool: string; args: Record<string, unknown> }[];
  retried: boolean;
  /** sentences left out because they failed the number check */
  dropped?: string[];
  /** the model's optional fact check (TRACE_LLM_VERIFY) */
  verified?: { problems: { quote: string; evidence: string; why: string }[] | null; dropped: string[] } | null;
  tokens: { prompt_tokens: number; completion_tokens: number };
  seconds: number;
  created_at: string;
}
export interface ReportStatus {
  available: boolean;
  provider: string | null;
  model: string | null;
  report: AiReport | null;
}
export interface MatchSummaryText {
  summary: { headline: string; points: FindingPoint[]; text: string; source: 'template' | 'llm'; narration_error?: string };
  findings: Finding[];
}
