# TRACE

**TRACE** turns CS2 match data into second-by-second tactical analysis: a 2D replay
with live predictions, per-player risk and impact, round win probability, and
plain-language explanations. It is being built into a platform for three kinds of
users: **teams and organisations** (post-match analysis and scouting),
**broadcasters and streamers** (live overlays and predictions), and **individual
players** (personal improvement).

- Platform plan: [docs/TRACE_PLATFORM_PLAN.md](docs/TRACE_PLATFORM_PLAN.md)
- Project logbook (decisions, stages, results): [docs/LOGBOOK.md](docs/LOGBOOK.md)

> Status: Phase 3 (team web app MVP) of the plan: accounts and organisations, demo upload and
> processing, exact match analytics, 2D replay, win probability, player threat, scouting and a written
> match summary. Live broadcast (P5), video (P6) and the player product (P7) come next.

---

## Repository layout

```
packages/tracecore/   Python library: demo parsing (match store), map geometry and 3D visibility,
                      exact analytics, models (win probability, threat), insights (match summary), corpus
packages/traceplatform/ config, database models + migrations, object storage, job queue, accounts
services/api/         FastAPI server: accounts and the platform API v1; serves the built web app
services/worker/      background worker (arq on Redis): demo ingest jobs
apps/web/             React + Vite web app
infra/                Dockerfile, docker-compose (full stack + backing services), Caddy reverse proxy
notebooks/            Kaggle notebook that parses the pro corpus
tests/                pytest suite
data/                 learned callout indexes are tracked; demos, match stores and map assets are local
models/               trained models (winprob_v2, threat_v3, threat_v2) and registry.json (which is in production)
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
python -m tracecore.models threat train    # player threat, four heads -> models/threat_v3/, then the promotion gate
python -m tracecore.models threat dense    # every frame of the test matches: alerts, lead time, false alerts (v2 vs v3)
python -m tracecore.models threat report   # the saved evaluation (test metrics, by map and round phase)
python -m tracecore.models wpa evaluate    # WPA on every corpus map: per-kill check, outcomes, stability
python -m tracecore.models wpa moments     # highlights and mistakes on every corpus map, plus rating sheets
```

Both are trained on the 465-map pro corpus with a **time-based split by game build**: builds below 14141
train (325 maps), 14141-14164 validate (38 maps, early stopping and choices), 14165 and newer are the
test set (102 maps), which is only reported, never tuned on. Calibration is added only when it helps on
validation maps it was not fitted on; for both models it did not, so the raw LightGBM output is used.

| Model | Predicts | Test result (newest builds) | Baseline on the same test |
|---|---|---|---|
| `winprob` | P(T wins the round), every frame | log-loss 0.455, Brier 0.154, ECE 0.013, AUC 0.855 | players-alive table: log-loss 0.519, AUC 0.784 |
| `threat` v3 | P(player dies in the next 5 s), every living player every frame | log-loss 0.122, ECE 0.001, PR-AUC 0.385; top 5% alerts right 38.6% of the time | threat v2: PR-AUC 0.370, 37.5%; logistic: 0.197; base rate 4.4% |
| `threat` v3 heads | dies within 2 s; loses 25+ health within 2 s; dies within 5 s to an attacker not in view in the last second (ambush) | PR-AUC 0.360, 0.395, 0.217 | v2's risk re-fitted to each label: 0.321, 0.341, 0.127 |

- **Win probability** (`tracecore.models.winprob`): players alive, health, armour and helmets,
  equipment value, defuse kits, time left (round clock or bomb timer), bomb site and the distance of
  each side's nearest player to the planted bomb, map. Monotone: more players, health or equipment can
  never lower a side's chance. New matches get the series during processing; the match page shows it
  per round and over the whole match, with the kills that moved it most.
- **Threat** (`tracecore.models.threat`): the player's health, armour, weapons, movement and recent
  damage, both teams' state, time and bomb, plus 3D sight lines (enemies with a clear line, enemies
  with the player in view, enemies the player cannot see but who see them, the game's spotting) and
  3D distances. v3 adds aim angles (how close the nearest enemy's crosshair is to the player) and the
  last seconds (enemy sight in the last second, time since an enemy last had a line, closing speed,
  recent team deaths). The replay draws it as red rings; the match page lists deaths with low risk one
  second before (caught off guard).
- **On every frame** of the 102 test matches (16.9 million player-frames), with alerts at the risk that 5%
  of validation player-frames reach: v3 warns before 80.8% of deaths (v2 80.6%), a median 1.9 s ahead,
  with 17.0 false alerts per round against v2's 19.8.

### Win probability added (WPA), highlights and mistakes

- **WPA** (`tracecore.models.wpa`): every kill, damage hit, plant, defuse and explosion gets the exact change
  it made to the round win chance. The win model scores the state just before the event and the same state with
  the event applied; events in the same frame gap are applied one after another, so two kills in the same half
  second each get their own change. A kill's change goes 75% to the killer and 25% to the assister (100% with no
  assist); the victim takes their team's change; damage goes to the attacker, a plant to the planter, a defuse to
  the defuser. **Impact** is a player's WPA per round, in points of round win chance.
- **Highlights** (`tracecore.insights.moments`): multi-kills and big single kills ranked by WPA, with extra weight
  for quick sequences and rare kills (no-scope, wallbang, through smoke, blind, in the air, collateral, knife, zeus,
  ace); clutches won (the clutch kills count only for the clutch); defuses with under 3 s left.
- **Mistakes**, each costed by the win chance lost: died alone (no teammate within 1,000 units, not traded, with
  the threat model's risk with a teammate close), trade not taken (a teammate had a clear line to the killer within
  3 s and did not take the trade), died with 2+ grenades unused in a lost round, and rounds lost from 85%+ after the team
  gained 20+ points in the round. These are moments to review, not proven errors: on the corpus they fire about
  56 times a map, and isolated deaths cost no more win chance than other deaths (18.6 vs 18.5 points).
- **On the corpus** (465 maps, `data/model_data/wpa_eval.json`): a kill alone in its half second gets the old
  swing (correlation 0.941); of kill pairs under half a second apart, the old 0.5 s series gave both the same
  swing 50% of the time, WPA 7.6%. Impact is **not** a better cross-match rating: over 200 random split halves of
  166 players with 6+ maps it is less stable than kills per round (Spearman 0.29 vs 0.43), and at team level it
  tracks round-win share no better than kills minus deaths (0.927 vs 0.937). It describes what a player added in
  one match; scouting keeps the box-score stats. The kill (0.45) and damage (0.55) parts are stable; the death
  share (0.17) is where the noise is.

### Evaluation harness and registry

`tracecore.models.evaluate` holds the metrics (log-loss, Brier, ECE, reliability, PR-AUC, alerts with
lead time and false alerts per round), the slices by map and round phase, and the promotion gate: a
candidate replaces the production model only if it beats it on the test builds in its main metric and
does not raise ECE by more than 0.005. `models/registry.json` records every decision and names the
production folder, which the API loads. Calibration targets: ECE under 0.03 overall; on each map, no worse
than what a perfectly calibrated model gets in 90% of simulated seasons with the same rounds (every frame
of a round shares one outcome, so a map with 200 rounds has an ECE near 0.05 even for a perfect model).
The win model meets both (`models/winprob_v2/meta.json`, `calibration_check`).

## Match summary

`GET /api/v1/matches/{id}/summary` (and the top of the match page) gives a headline and up to six key
points, each linked to its rounds and a replay moment, plus every finding behind them
(`tracecore.insights`). Rules read the exact analytics, the win-probability series and the threat
report: side splits, opening duels, pistols, buys and anti-ecos, plants and retakes, trades, streaks,
utility, the player of the match (with their impact), clutches, multi-kills, the biggest swing, rounds
lost from a winning position, deaths not seen coming, the costliest mistakes and mistakes a player repeats. Each finding states
only numbers it carries.

A plain template writes the summary, so it needs no LLM and viewing a match never calls one.

## AI match report

On request (owners and analysts, **Write AI report** on the match page), an LLM agent writes a coach's report: what
decided the match, the key players, what each team should work on (`tracecore.insights.report`).

- It gets the result, who won each round, every team's and player's stats and every finding, and can call
  read-only tools for more: any round in detail, the biggest win-probability swings, the highlights and
  costliest mistakes, the threat report, and a team's past matches (this organisation's or the pro corpus).
- The check: every number must appear in the data, with the team or player the data gives it to, and no comparison
  word (double, twice as) the data does not use; every round it cites as `[R5]` must exist and becomes a link to the
  replay. A sentence that fails is left out when the rest still makes a report; otherwise the report is sent back
  once, then the template is used.
- `TRACE_LLM_VERIFY=1` adds a fact-check request: the model lists claims the data shows wrong, and those it backs
  with the data's own words are left out. It is off by default because on `gpt-oss-120b` most of what it flagged
  was right (logbook entry 033).
- It is written once and saved with the match (`analytics/ai_report.json`); **Rewrite** asks again.
- It uses 1-4 requests and about 8,000 tokens. Groq's free plan for `gpt-oss-120b` allows 8,000 tokens a minute and
  200,000 a day, so about 25 reports a day. Any provider with an OpenAI-compatible API works:

| `TRACE_LLM_PROVIDER` | Key | Model |
|---|---|---|
| `groq` (free tier, default model) | `GROQ_API_KEY` | `openai/gpt-oss-120b` unless `TRACE_LLM_MODEL` is set |
| `nvidia` (free for prototyping) | `NVIDIA_API_KEY` | `TRACE_LLM_MODEL` (an open model from build.nvidia.com) |
| `openrouter` (free models) | `OPENROUTER_API_KEY` | `openrouter/free` (picks a free model that can call tools) unless set |
| `gemini` | `GEMINI_API_KEY` | `TRACE_LLM_MODEL` (the free tier may use prompts to improve Google's products) |
| `ollama` (local, no key) | none | `TRACE_LLM_MODEL` |
| `openai_compatible` | `TRACE_LLM_API_KEY` | `TRACE_LLM_MODEL`, with `TRACE_LLM_BASE_URL` |

Put these in `.env` (see `.env.example`). Only the match's statistics, with team and player names, are sent. To
measure a provider on local matches: `python -m tracecore.insights report --n 6` (pass rate, sentences left out,
requests, time, tokens, and each report beside the template for a blind read in `data/report_eval/`; `--transcripts`
also writes every request and reply).

## Quick start (local development)

Prerequisites: Python 3.11+, Node.js 20+.

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt          # installs tracecore in editable mode + API deps
```

Put `.dem` files in `data/demos/` (or upload them in the web app), then:

```bash
python -m tracecore.geometry fetch       # map assets (collision meshes, radars) -> data/awpy/
python -m tracecore.parse                # demos -> data/matches/<id>/ (match store + validation)
python -m tracecore.analytics run        # exact analytics for every stored match
pytest -q
```

The trained models are in `models/`; to retrain them on a parsed corpus see [Models](#models).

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

The old single-page radar dashboard and its API (replay over WebSocket, the video/minimap prototype and
the GSI live feed) were removed in P3d. They are kept in history at commit `b72f530` and are the starting
point for the live (P5) and video (P6) phases.

### Configuration (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| `TRACE_HOME` | repo root | Folder containing `data/` and `models/` |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000` | Browser origins allowed by CORS |
| `MAX_UPLOAD_MB` | `2048` | Maximum demo upload size |
| `TRACE_LLM_PROVIDER`, `TRACE_LLM_MODEL`, key | unset | LLM for the AI match report (see AI match report); off when unset |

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
| `GET` | `/api/v1/matches/{id}/impact` | win probability added per player (impact per round, with kills, deaths, assists, damage, plants, defuses) and what each round's events added per side |
| `GET` | `/api/v1/matches/{id}/moments` | highlights and the costliest mistakes, each with round, time, change in win chance and a one-line text |
| `GET` | `/api/v1/matches/{id}/threat` | every death with the risk the threat model gave one second before; per player average risk and deaths not seen coming |
| `GET` | `/api/v1/matches/{id}/report` | the saved AI report, and whether a provider is configured |
| `POST` | `/api/v1/matches/{id}/report` | write the AI report (owners, analysts); `?refresh=true` writes it again |
| `GET` | `/api/v1/matches/{id}/summary` | the written summary (headline, key points with rounds and replay moments) and every finding behind it |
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
