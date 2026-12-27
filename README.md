# TRACE

**TRACE** turns CS2 match data into second-by-second tactical analysis: a 2D replay
with live predictions, per-player risk and impact, round win probability, and
plain-language explanations. It is being built into a platform for three kinds of
users: **teams and organisations** (post-match analysis and scouting),
**broadcasters and streamers** (live overlays and predictions), and **individual
players** (personal improvement).

- Platform plan: [docs/TRACE_PLATFORM_PLAN.md](docs/TRACE_PLATFORM_PLAN.md)
- Project logbook (decisions, stages, results): [docs/LOGBOOK.md](docs/LOGBOOK.md)

> Status: Phase 0 (cleanup and restructure) of the plan. The current product is
> the demo replay analyser for de_mirage, plus an experimental video/minimap mode.

---

## Repository layout

```
packages/tracecore/   Python library: demo parsing, spatial features, labels, model loading + explanations
services/api/         FastAPI server: REST + WebSocket replay, platform API v1, video/CV, GSI
services/worker/      background worker (arq on Redis): demo ingest jobs
packages/traceplatform/ config, database models + migrations, object storage, job queue
ml/                   Training scripts for the current baseline models
apps/web/             React + Vite web app
infra/                Dockerfile, docker-compose (full stack + backing services), Caddy reverse proxy
tests/                pytest suite
data/                 maps + splits are tracked; demos, ticks, features, labels, videos are local only
models/               current baseline models (CatBoost threat, LightGBM win probability)
docs/                 plan and logbook
```

## Match store (parser v2)

`python -m tracecore.parse` writes one folder per match to `data/matches/<match_id>/`:

| File | Contents |
|---|---|
| `meta.json` | map, teams, final score, parser version, source file hash |
| `validation.json` | data-quality errors, warnings and stats |
| `rounds.parquet` | start/end, winner, end reason, bomb plant site, score, side per team, equipment value |
| `frames.parquet` | every 6th tick (10.67 Hz), 10 players: world position, angles, HP, armor, kit, money, equipment, weapon, inventory, callout place, flash, game spotting mask |
| `roster.parquet` | slot, Steam ID, name, team |
| `kills`, `damage`, `shots` | combat events with positions and modifiers (headshot, wallbang, through smoke, …) |
| `grenades`, `throws`, `utility`, `flashes` | grenade detonations, smoke/molotov areas with real durations, blinds |
| `bomb`, `purchases` | plant/defuse/explode/pickup/drop; every purchase with cost |
| `scoreboard` | the game's own scoreboard counters per player after every round (parser 2.1.0+), the reference for analytics |
| `analytics/` | exact analytics: `players`, `player_rounds`, `rounds`, `teams` (see below) |

## Exact analytics

```bash
python -m tracecore.analytics run          # analytics for every stored match -> data/matches/<id>/analytics/
python -m tracecore.analytics validate     # compare with the game's scoreboard on every match that has one
python -m tracecore.analytics show ID      # player table of one match
python -m tracecore.analytics scout NAVI --map de_mirage   # scouting report across stored matches
```

- **Players:** K/D/A, flash assists, ADR, KAST, HS%, opening duels, trade kills and traded deaths (5 s),
  2k–5k rounds, clutches (1vX, won), utility damage, enemies flashed and blind time, grenades used,
  time alive, distance, money spent, value lost and saved. Where the demo has the game's scoreboard,
  its own figures ride along (`damage_game`, `enemies_flashed_game`, `mvps`, `score`).
- **Rounds:** buy type per side (eco / semi-eco / semi-buy / full / pistol), plant site and time, end
  reason, opening kill, clutches, survivors. **Teams:** side win rates, pistols and conversions,
  results by buy type, anti-eco, post-plant and retakes.
- **Spatial:** heatmaps per player/side/round phase; utility landing spots (clustered, with callouts).
- **Scouting:** per team and map: site choice by buy type, CT setups and each player's CT spot, AWP spots,
  common T-side utility, and player numbers with a heuristic role.
- **Checked against the game:** on 466 matches (4,660 player-matches, every map pool), 3k/4k/ace rounds
  match the scoreboard for every player, kills for all but 2, headshots for all but 1, deaths for 4,620 and
  assists for 4,651; damage within 0.15% per match (median; fractional health). See logbook entries 017-020.

## Map geometry

```bash
python -m tracecore.geometry fetch        # map assets (collision meshes, radars, navs, callouts) -> data/awpy/
python -m tracecore.geometry visibility   # data/matches/<id>/visibility.parquet
python -m tracecore.geometry places       # learned callout index -> data/maps/<map>_places.parquet
python -m tracecore.geometry evaluate     # line of sight vs the game's own spotting -> data/reports/
```

- **Maps:** 18 maps with radar transforms (incl. lower levels on Nuke/Vertigo), from a pinned
  asset release (`tracecore.geometry.assets.ASSET_VERSION`).
- **Visibility:** 3D line of sight from each player's eye to every other player's head/chest
  against the map's collision mesh, with smokes, a 45° view cone and flash blindness.
  It agrees with the game's own spotting at F1 0.535 vs 0.010 for the old 2D wall model.
  `visibility.parquet` holds per player-frame bitmasks: `los_mask`, `sees_mask`, `spotted_by`.
- **Callouts:** `tracecore.geometry.callouts.places(map, xs, ys, zs)` names any position
  (92–99% agreement with the game on held-out matches, depending on the map).

## Models

```bash
python -m tracecore.models winprob train   # round win probability -> models/winprob_v2/
python -m tracecore.models threat train    # player death risk (next 5 s) -> models/threat_v2/
python -m tracecore.models threat report   # the saved evaluation (test metrics, by map and round phase)
```

Both are trained on the 465-map pro corpus with a **time-based split by game build**: builds below 14141
train (325 maps), 14141-14164 validate (38 maps, early stopping and choices), 14165 and newer are the
test set (102 maps), which is only reported, never tuned on. Calibration is added only when it helps on
validation maps it was not fitted on; for both models it did not, so the raw LightGBM output is used.

| Model | Predicts | Test result (newest builds) | Baseline on the same test |
|---|---|---|---|
| `winprob` | P(T wins the round), every frame | log-loss 0.455, Brier 0.154, ECE 0.013, AUC 0.855 | players-alive table: log-loss 0.519, AUC 0.784 |
| `threat` | P(player dies in the next 5 s), every living player every frame | log-loss 0.124, ECE 0.001, PR-AUC 0.370; top 5% alerts right 37.5% of the time | logistic: PR-AUC 0.197, 23.6%; base rate 4.6% |

- **Win probability** (`tracecore.models.winprob`): players alive, health, armour and helmets,
  equipment value, defuse kits, time left (round clock or bomb timer), bomb site and the distance of
  each side's nearest player to the planted bomb, map. Monotone: more players, health or equipment can
  never lower a side's chance. New matches get the series during processing; the match page shows it
  per round and over the whole match, with the kills that moved it most.
- **Threat** (`tracecore.models.threat`): the player's health, armour, weapons, movement and recent
  damage, both teams' state, time and bomb, plus 3D sight lines (enemies with a clear line, enemies
  with the player in view, enemies the player cannot see but who see them, the game's spotting) and
  3D distances. The replay draws it as red rings; the match page lists deaths with low risk one second
  before (caught off guard).
- Older models (`models/win_*`, `models/ambush_*`, `ml/`) belong to the legacy dashboard below.

## How it works (legacy dashboard)

```
.dem demo ─► tracecore.ingest ─► ticks (10.67 Hz, 10 players) + smokes / damage / rounds
                │
                ▼
         tracecore.features ─► 28 per-player features (line of sight, territory,
                │              support/crossfire graph, kinematics, economy)
                │              + per-frame team features
                ▼
   models: CatBoost threat (+ isotonic calibration), LightGBM win probability (+ calibration)
                │
                ▼
   services/api ─► WebSocket replay: positions, threat, win %, SHAP reasons,
                   danger + territory grids, smokes, kills ─► apps/web radar dashboard
```

## Quick start (local development)

Prerequisites: Python 3.11+, Node.js 20+.

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt          # installs tracecore in editable mode + API deps
```

Put `.dem` files in `data/demos/`, then build the data and models:

```bash
python -m tracecore.parse --legacy       # demos -> data/matches/<id>/ (v2 store + validation)
                                         #   and data/ticks (format used by the models below)
python -m tracecore.features             # ticks -> data/features
python -m tracecore.labels               # features -> data/labels (ambush labels)
python ml/train_ambush.py final T4       # threat model -> models/
python ml/train_win.py                   # win-probability model -> models/
pytest -q
```

Run the API and the web app:

```bash
uvicorn main:app --app-dir services/api --port 8000
cd apps/web && npm install && npm run dev  # http://localhost:5173 (proxies /api to :8000)
```

### Web app (`apps/web`)

React 18 + TypeScript + Vite, React Router and TanStack Query. Sign in (the first account creates the
organisation), then:

- **Matches**: drag-and-drop `.dem` upload with progress; each demo shows its processing step live
  (reading the demo, lines of sight, stats, ...) and opens when ready.
- **Match page**: overview (round-by-round strip, team results by side, pistols, plants, retakes, buys),
  players table (sortable), rounds table, **2D replay** (any round: players with view direction, health,
  weapon, flashes, bomb, smokes and fires, grenade pops, kill feed; ½-4x speed, upper/lower level on
  two-level maps; space / arrow keys) and **heatmaps** (by side, player, part of the round, level).
- **Scouting**: a team's tendencies from this organisation's matches or the pro corpus (team names are
  matched across spellings, e.g. "Team Vitality" / "Vitality", "NAVI" / "Natus Vincere").
- **Settings**: members and roles (owners), password, new organisation; an organisation switcher sits in
  the header when you belong to several.

The previous single-page radar dashboard is kept at `/legacy` until P3c/P3d replace its threat overlay.

### Configuration (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| `TRACE_HOME` | repo root | Folder containing `data/` and `models/` |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000` | Browser origins allowed by CORS and WebSockets |
| `MAX_CLIENTS` | `5` | Concurrent replay WebSocket streams |
| `MAX_UPLOAD_MB` | `2048` | Maximum video upload size |

## Platform services (database, storage, jobs)

Uploading a demo stores it (deduplicated by SHA-256), queues a background job, and the worker
parses it, validates it, computes 3D visibility, uploads the match store to object storage and
writes the match, players and round summaries to the database.

| Piece | Development (Docker) | Without Docker (fallback) |
|---|---|---|
| Database | Postgres 17 on `127.0.0.1:15432` | SQLite `data/trace.db` |
| Job queue | Redis 7 on `127.0.0.1:6379` + `services/worker` | jobs run inline |
| Object storage | SeaweedFS (S3 API) on `127.0.0.1:8333` | `data/storage/` |

```bash
cp .env.example .env                       # then set real passwords
docker compose -f infra/docker-compose.services.yml --env-file .env up -d
python -m traceplatform migrate            # create/upgrade the schema
python services/worker/main.py             # background worker (separate terminal)
python -m traceplatform ingest data/demos/some_match.dem
python -m traceplatform matches            # list matches and status
python -m traceplatform user add you@team.gg --org "My Team"   # account + organisation (asks a password)
python -m traceplatform org                # organisations, members, roles
```

### Accounts and organisations

Every match, upload and job belongs to an organisation. Members have a role: **owner** (everything,
incl. members), **analyst** (upload and analyse), **player** and **broadcaster** (view). A request is
signed in with the `trace_session` cookie (web app) or `Authorization: Bearer <token>` (scripts; the
token is returned by sign-in). With several organisations, pick one with the `X-Org: <slug>` header.

- The first account on a fresh install creates its organisation in the web app; after that, sign-up is
  closed (`TRACE_OPEN_SIGNUP=1` opens it) and owners add members.
- Passwords are hashed with scrypt; sessions last `TRACE_SESSION_DAYS` (14) and only their hash is stored;
  5 failed sign-ins for one email (20 per address) lock sign-in for 15 minutes.
- Behind HTTPS set `TRACE_COOKIE_SECURE=1`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/auth/config` | whether sign-up is open |
| `POST` | `/api/v1/auth/signup` | first account + organisation (`email`, `password`, `display_name`, `org_name`) |
| `POST` | `/api/v1/auth/login` / `logout` | sign in (sets the cookie, returns a token) / out |
| `GET` | `/api/v1/auth/me` | current user and their organisations with roles |
| `POST` | `/api/v1/auth/password` | change password (signs out other sessions) |
| `POST` | `/api/v1/orgs` | create another organisation |
| `GET` `POST` | `/api/v1/org/members` | list members / add one (existing account, or new with an initial password) |
| `PATCH` `DELETE` | `/api/v1/org/members/{user_id}` | change role / remove (an organisation keeps at least one owner) |

### Match API (inside the chosen organisation)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/demos` | upload a `.dem` as the raw body (`X-Filename` header) -> `match_id`, `job_id` |
| `GET` | `/api/v1/jobs/{id}` | job status, result, error |
| `GET` | `/api/v1/matches` | list matches |
| `GET` | `/api/v1/matches/{id}` | match detail: teams, score, players, round results, validation |
| `GET` | `/api/v1/matches/{id}/stats` | exact analytics: players, team results, rounds |
| `GET` | `/api/v1/matches/{id}/heatmap` | position heatmap grid (`side`, `slot`, `phase`, `bins`) |
| `GET` | `/api/v1/matches/{id}/rounds/{n}/replay` | one round for the 2D replay (radar positions and state of the 10 players every frame, kills, utility, bomb; `frames.risk` = each player's death risk when the threat model is installed) |
| `GET` | `/api/v1/matches/{id}/winprob` | T win probability through every round (about two points a second) and the kills that moved it most |
| `GET` | `/api/v1/matches/{id}/threat` | every death with the risk the threat model gave one second before; per player average risk and deaths not seen coming |
| `GET` | `/api/v1/scouting/teams?source=` | teams that can be scouted, with their maps |
| `GET` | `/api/v1/scouting?team=&map=&source=` | scouting report: `source=org` (this organisation's matches) or `pro` (the pro corpus) |
| `GET` | `/api/v1/maps/{map}` and `/maps/{map}/radar/{level}` | radar transform and image (no sign-in needed) |

While a match is processed, `GET /matches` and `/matches/{id}` include `progress`
(`stage`, `step`, `steps`: download, parse, validate, visibility, analytics, upload, save).

## Deployment (single server)

```bash
cd apps/web && npm ci && npm run build && cd ../..
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
```
Runs Caddy (web app + reverse proxy on port 80, or `HTTP_PORT`), the API, the worker, Postgres,
Redis and S3 storage. `data/` and `models/` are mounted from the host.

## License
MIT
