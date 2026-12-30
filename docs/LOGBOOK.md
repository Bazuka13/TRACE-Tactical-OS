# TRACE — Project Logbook

A running record of what TRACE was, what we decided, what we changed, and why.
It lets us compare what we first thought against where we are now.

## How this logbook is kept

- **A new entry goes in *before* every major stage starts** (what we're about to do,
  why, expected outcome) and **after it ends** (what actually happened, numbers,
  deviations from plan).
- **Any significant change of direction** (architecture, model choice, scope,
  tooling) gets its own entry with the reason, even mid-phase.
- Entries are **append-only**. Past entries are never rewritten. If something turns
  out wrong, a new entry corrects it and refers back to the old one by number.
- Each entry has: number, date, phase, type (`BASELINE`, `PLAN`, `STAGE-START`,
  `STAGE-END`, `DECISION`, `CHANGE`, `ISSUE`), summary, details, and links to commits or files.
- The full plan lives in [TRACE_PLATFORM_PLAN.md](TRACE_PLATFORM_PLAN.md). This
  logbook records how it evolves.

## Index

| # | Date | Phase | Type | Title |
|---|---|---|---|---|
| 001 | 2026-12-19 | — | BASELINE | Initial system: architecture, workflow, technologies, specs |
| 002 | 2026-12-19 | — | PLAN | Initial plan of execution for the TRACE platform |
| 003 | 2026-12-19 | P0 | STAGE-START | Phase 0: clean up, rebrand, restructure |
| 004 | 2026-12-19 | P0 | STAGE-END | Phase 0 done: TRACE-only monorepo, fixes, CI |
| 005 | 2026-12-20 | P0 | ISSUE | Pushed Phase 0 (PR #1); GitHub CI blocked by account billing lock; paused |
| 006 | 2026-12-20 | P1 | STAGE-START | Phase 1: data foundation (sub-stages P1a–P1d) |
| 007 | 2026-12-20 | P1a | STAGE-END | Parser v2 + match store + validation + legacy adapter done |
| 008 | 2026-12-20 | P1b | STAGE-START | 3D visibility, all maps, callouts; LOS checked against game spotting |
| 009 | 2026-12-20 | P1b | STAGE-END | 3D visibility (F1 0.535 vs 0.010 old), 18 maps, learned callouts 92.7% |
| 010 | 2026-12-20 | — | CHANGE | Commit history rewritten: single author identity, co-author trailers removed |
| 011 | 2026-12-20 | P1c | STAGE-START | Database, object storage and background jobs |
| 012 | 2026-12-20 | P1c | STAGE-END | Postgres + S3 + Redis jobs; upload -> worker -> ready, verified in containers |
| 013 | 2026-12-20 | P1d | STAGE-START | Corpus growth: Kaggle builder over the gated HF cs2dem dataset |
| 014 | 2026-12-20 | P1d | PROGRESS | Corpus tooling + Kaggle notebook done and tested; waiting on account setup |
| 015 | 2026-12-25 | P1d | STAGE-END | First Kaggle run: 102 new pro maps, 0 failed; corpus 119 maps over 10 maps; callouts 92–99% |
| 016 | 2026-12-25 | P2 | STAGE-START | Exact match analytics; correction: P1 corpus target (300) not yet met |
| 017 | 2026-12-25 | P2 | STAGE-END | Analytics + parser 2.1.0; kills/HS/multi-kills equal the game's scoreboard on all 180 players |
| 018 | 2026-12-25 | P1/P2 | CHANGE | P1 + P2 merged into master; Kaggle run 2 = refresh of run 1 with parser 2.1.0 + new series toward 300 maps |
| 019 | 2026-12-26 | P1d | STAGE-END | Kaggle run 2: corpus 241 maps; 2024 demos failed on a missing field (fixed); bomb-death rule by game build; run 3 set up |
| 020 | 2026-12-26 | P1d | STAGE-END | Kaggle run 3: 246 maps, 0 failed; corpus 465 maps (P1 target of 300 met); scoreboard check on 466 matches |
| 021 | 2026-12-26 | P3 | STAGE-START + DECISION | Platform + team app MVP in 4 sub-stages; built-in accounts first (Keycloak later); LLM provider decided at P3d |
| 022 | 2026-12-26 | P3a | STAGE-END + ISSUE | Accounts, sessions, roles; every v1 endpoint org-scoped; dev Postgres port moved (Windows reserved range) |
| 023 | 2026-12-26 | P3b | STAGE-START | Team web app: routed React app on API v1, replay from the v2 match store |
| 024 | 2026-12-26 | P3b | STAGE-END + ISSUE | Team web app live: sign-in, library with live progress, match page, 2D replay, heatmaps, scouting, settings; 202 MB demo ready in 18 s |
| 025 | 2026-12-26 | Plan | CHANGE | New phase P8 Design & UX overhaul after the functional phases (research-led, no "AI slop"); hardening becomes P9 |
| 026 | 2026-12-26 | P3c | STAGE-START + DECISION | Win probability v2 on the 465-map corpus (time-based split by game build), per-round graph; threat model on v2 features next |
| 027 | 2026-12-27 | P3c | STAGE-END | Win probability v2 (test log-loss 0.455 vs 0.519) and threat model v2 (PR-AUC 0.370 vs 0.197) on the corpus; match page gets win chart, swings, danger rings, off-guard deaths |
| 028 | 2026-12-27 | P3d | STAGE-START + DECISION | Match summary from rule-based findings (plain template, optional LLM that may only rephrase them); legacy API, web app and old pipeline removed (tag `legacy-dashboard`); MVP timing check |
| 029 | 2026-12-27 | P3d | STAGE-END | Match summary live (20 finding types, template text, guarded LLM hook); legacy code removed (last at `b72f530`); MVP: 303 MB demo to full match page in 33 s |
| 030 | 2026-12-27 | P3e | STAGE-START + DECISION | AI match report: LLM agent with read-only tools over the match data and retrieval over past matches, number and citation guard; provider to be chosen by the owner |
| 031 | 2026-12-27 | P3e | DECISION + CHANGE | Free LLM provider through one OpenAI-compatible client (Groq gpt-oss-120b by default); report agent, guard, endpoints and web card built; real-model evaluation waits for a key |
| 032 | 2026-12-27 | P3e | ISSUE + CHANGE | Gemini key on the free tier (Pro models blocked, free models overloaded); free providers surveyed; nvidia and openrouter/free presets added; Groq stays the default |
| 033 | 2026-12-28 | P3e | ISSUE + CHANGE | Groq evaluation: reports passed the number check but held 1-3 errors each; facts per team and player, ownership check, sentence drop, opt-in fact check; 6/6 from the model at 0.8 errors a report, 14 s, 2.2 requests |
| 034 | 2026-12-28 | P4 | STAGE-START + DECISION | Models v2 in 5 sub-stages: evaluation harness and dense threat labels, WPA/highlights/mistakes, roles, TRACE-ST on Kaggle GPU, ONNX; P3e merged as PR #9 |
| 035 | 2026-12-29 | P4a | STAGE-END + CHANGE | Evaluation harness and registry; threat v3 (4 heads, aim and history features) promoted, PR-AUC 0.385 vs 0.370, ambush 0.217 vs 0.127; win per-map ECE is sampling noise; target changed to a noise floor |
| 036 | 2026-12-29 | P4b | STAGE-START + DECISION + ISSUE | WPA with exact per-event credit, impact rating, highlights, mistakes; P4a merged as PR #10; correction: the store does have a damage table |
| 037 | 2026-12-30 | P4b | STAGE-END + CHANGE + ISSUE | WPA with exact per-event credit, impact, highlights and mistakes on the API, match page, findings and AI report; impact fails both rating checks (less stable than KPR, no better than K-D on outcomes): kept as a per-match description |

---

## Entry 001 — Initial system baseline

**Date:** 2026-12-19  **Type:** BASELINE  **Commit at time of entry:** `454ee0c` on `master`
(origin: `github.com/Bazuka13/TRACE-Tactical-OS`, public)

### 1.1 What the system was

"Esports Tactical OS" began as a machine-learning course project, built under a
constraint of classical ML only. It analyses **CS2 matches on de_mirage** from
demo files (`.dem`), and replays rounds on a web dashboard with:
- per-player ambush/threat risk
- round win probability
- SHAP-based explanations

It also had an experimental video mode that reads player dots from a gameplay
video's minimap.

### 1.2 Architecture (as found)

```
 .dem demos ──► ingest.py ──► data/ticks/*.parquet (+ aux: smokes, hurt, rounds)
                                   │
                                   ▼
                             features.py ──► data/features/*_players.parquet (28 feats/player/frame)
                                   │                    *_team.parquet    (12 team feats/frame)
                                   ▼
                              labels.py ──► data/labels/*.parquet (ambush positives + 19x negatives)
                                   │
                    ┌──────────────┴──────────────┐
                    ▼                             ▼
          train_ambush.py (CatBoost)      train_win.py (LightGBM)
          + isotonic calibration          + isotonic calibration
                    └──────────────┬──────────────┘
                                   ▼
                    models/*.cbm, *.txt, *.joblib, *_cols.json
                                   │
                                   ▼
   server.py (FastAPI) ── explain.py (SHAP → plain-language reasons, coach directives)
     ├─ REST: /matches, /matches/{id}/rounds, /{round}/summary, /{round}/initial_frame
     ├─ WS  : /ws/replay/{match}/{round}  (10.67 Hz frames, speed + seek control)
     ├─ demo processing: /api/available_demos, /api/demos/process
     ├─ CV  : /api/cv/predict_frame, /ws/cv_stream  (cv_radar_engine.py)
     ├─ GSI : /api/gsi/live, /api/gsi/status, /api/gsi/cfg  (stores latest payload only)
     ├─ video: /api/videos/list|upload|generate_sample, static /videos
     ├─ academic: /api/ml/metrics, /api/ml/plots
     └─ serves frontend/dist at /
                                   │
                                   ▼
   frontend (React + Vite): App.tsx (replay suite, canvas radar, telemetry, XAI, metrics modal)
                            VideoHub.tsx (video upload, minimap color detection, ROI calibration, sync view)
```

### 1.3 Workflow (pipeline run order)

1. `python backend/ingest.py`: parses every demo in `data/demos/`. It keeps every
   6th tick (64 → 10.67 Hz) from freeze-time end to round end, maps world
   coordinates to 0..1 radar space, computes the team power index, forward-fills
   dropped ticks and validates. It writes ticks plus smokes, damage and round tables.
2. `python backend/features.py`: computes, per frame, 2D line of sight against
   71 hand-drawn wall segments plus smokes, Voronoi territory on a 64×64 grid, the
   support/crossfire graph (teammates within 800 units and in LOS), hidden-danger
   score, and kinematics. It writes player and team feature tables.
3. `python backend/labels.py`: an ambush is a damage-fight onset where (1) nobody on
   the victim's team saw the attacker in the previous 2 s, (2) the attacker was
   behind the victim (more than 90° off their facing), and (3) the victim lost at
   least 50 HP within 3 s. Negatives are sampled at 19 per positive, never within
   ±5 s of a positive.
4. `train_ambush.py final T4` and `train_win.py`: train, then fit isotonic
   calibration **on the validation set**.
5. `pytest -q`: 4 test files (ingest, features, labels, splits).
6. `uvicorn server:app --app-dir backend --port 8000` plus `npm run dev` in
   `frontend/` (port 5173).
7. Production: `make_bundle.py` copies selected matches and models to
   `deploy_data/`, `npm run build`, then `docker compose -f docker-compose.prod.yml up`
   (Caddy + API).

### 1.4 Technologies

| Layer | Tech (versions in local `.venv`) |
|---|---|
| Language | Python 3.12.7 (Dockerfile uses 3.11), TypeScript 5.5, Node 22 |
| Parsing | demoparser2; awpy listed but unused |
| Data | pandas 3.0.6, numpy 2.5.4, pyarrow, scipy (cKDTree, cdist, ndimage), duckdb |
| ML | CatBoost 1.2.10, LightGBM 4.7.0, scikit-learn 1.9.1 (isotonic), SHAP 0.54.1 |
| Deep learning | none installed (a PyTorch GNN stub exists but is not part of the pipeline); no NVIDIA GPU detected on this machine |
| CV | Pure numpy/scipy color thresholding + greedy matching; OpenCV used only by the sample-video generator |
| API | FastAPI 0.156.8, uvicorn, orjson |
| Frontend | React 18.3, Vite 5.4, plain HTML5 Canvas, no router or state library; 1 JS bundle of about 260 KB |
| Infra | Docker (python:3.11-slim), Docker Compose (dev + prod), Caddy 2 |
| Storage | Local filesystem parquet; no database |

### 1.5 Specs and numbers

**Data**
| Item | Value |
|---|---|
| Map coverage | de_mirage only (map metadata exists for 7 maps) |
| Demos on disk | 18 (15 in `splits.csv`; Match16, kappa-bar and regain are not in any split) |
| Rounds ingested | 378 |
| Player-tick rows | 3,389,510 |
| Team frames | 338,951 |
| Split | 9 train / 3 val / 3 test matches (by match; tournament names separated) |
| Labelled ambush rows | 740 total, **37 positives** (about 21 train / 5 val / 11 test); Match11 produced none |
| Sizes | ticks 56 MB, features 294 MB, models 2.3 MB; local `.git` 4.9 GB of loose objects (GitHub: about 276 MB) |

**Models**
| Model | Features | Reported results |
|---|---|---|
| Ambush (CatBoost, depth 6, 1,500 iters, early stop, `scale_pos_weight` 19) | 28 (tier T4) | Val PR-AUC by tier: T1 0.559, T2 0.701, **T3 0.877**, T4 0.730. **Test:** PR-AUC 0.259 (base rate 0.05), ROC-AUC 0.783, Brier 0.042, ECE 0.027, F1 0.40 at threshold 0.21 (4 TP / 7 FN / 5 FP) |
| Win probability (LightGBM, 31 leaves, `min_child_samples` 200) | 12 team features | Val log-loss 0.466 / ROC-AUC 0.832 (val ECE ≈ 0, meaningless because calibration was fitted on val). **Test:** log-loss 0.629, Brier 0.209, ROC-AUC 0.754, accuracy 0.662, ECE 0.070 |

**Serving:** replay at 10.67 Hz per WebSocket client. SHAP is recomputed every
5 frames in a thread. There is a 32×32 danger grid and a 64×64 territory grid per
frame, and `MAX_CLIENTS` defaults to 5.

**Tests:** 25 passed (2026-12-19).

### 1.6 Known issues at baseline
1. The README ablation table (0.284 → 0.518) contradicts the measured report, and its tier names don't match the code.
2. The ambush dataset is far too small for reliable evaluation; the full feature set scores below T3 on validation.
3. Win model: there is a large val→test gap (log-loss 0.466 → 0.629); calibration was fitted on the same val set that was used for early stopping.
4. Line of sight is 2D with hand-drawn walls and Mirage only; it ignores height, boxes and windows.
5. The video path fills unobservable features with constants (armor 1.0, team power 0.8, acceleration 0, bomb 0, …), and its explanations are canned text.
6. Site prediction, retake odds, clutch odds and economy tiers in `server.py` are hand-written rules, not models.
7. GSI only stores the last payload; no live inference.
8. Security: `/api/demos/process` accepts any file path; uploads have no size limit; CORS defaults to `*`.
9. Production: Caddy proxies only `/ws`, `/matches` and `/health`, so `/api/*` and `/videos` break behind it.
10. Frontend: two single files (about 2,300 and 2,700 lines); academic "Faculty Proof" UI built in.
11. Uncommitted work: 4 report scripts, 2 extra matches' ticks and features, comparison plots and JSON.

---

## Entry 002 — Initial plan of execution

**Date:** 2026-12-19  **Type:** PLAN  **Full document:** [TRACE_PLATFORM_PLAN.md](TRACE_PLATFORM_PLAN.md)

### 2.1 Direction change
The project drops the "classical ML only" course constraint and becomes a
**standalone product named TRACE**: a multi-service platform for three user types.
Any suitable technique is allowed (deep learning, computer vision, OCR, LLM
narration), as long as it earns its place against a baseline. We build on the
existing codebase; we don't restart.

### 2.2 Target users
- **Teams / orgs:** upload demos or VODs and get full second-by-second match analysis, per-player insight, scouting and reports.
- **Broadcasters / streamers:** a live observer feed (CS2 GSI) drives predictions and overlays for OBS/vMix, plus a control room and a viewer second-screen page.
- **Individual players:** post-match personal analysis, trends and mistakes. No live in-match help (against game and league rules).

### 2.3 Target architecture (summary)
- Monorepo: `packages/tracecore` (parsing, features, analytics and inference library),
  `services/api`, `services/worker`, `services/live`, `ml/`, `apps/web`,
  `apps/overlay`, `infra/`.
- Stack: FastAPI; PostgreSQL; Redis (jobs and pub/sub); S3/MinIO object storage;
  parquet + DuckDB for analytics; PyTorch for training; ONNX Runtime for serving;
  MLflow + DVC; React + TanStack Query + PixiJS + ECharts; OIDC auth (Keycloak
  default); Docker Compose first.

### 2.4 Models and analytics planned
- **Exact analytics (no ML):** full player, round and team stats, trades, utility, economy, heatmaps, scouting.
- **M1** win probability (rich-state GBDT), **M2** dense death/damage risk (replaces the sparse ambush label), **M3** ambush as an event subtype, **M4** site prediction, **M5 TRACE-ST** multi-task spatio-temporal transformer (shared backbone), **M6** trajectory forecast, **M7** roles, **M8** win-probability-added impact rating, **M9** highlight scoring, **M10** mistake detection.
- Current CatBoost and LightGBM models are kept as **baselines**; a new model ships only if it beats them on a time-based held-out test.
- **CV v2:** a minimap icon detector trained on synthetic radar renders plus real VOD frames auto-labelled from matching demos; tracking; automatic calibration; HUD OCR; linking analysis events to VOD timestamps.
- **LLM** only phrases structured findings, and every claim links to its rounds and ticks.

### 2.5 Phases (initial estimates)
| Phase | Scope | Est. |
|---|---|---|
| P0 | Clean up (remove academic code and UI, dev leftovers), rebrand to TRACE, monorepo restructure, security and proxy fixes, git gc, CI | ~1 wk |
| P1 | Data foundation: rich parser, 3D visibility, all maps, event model, Postgres + storage, worker queue, ~300 matches | 2–3 wks |
| P2 | Exact analytics engine | ~2 wks |
| P3 | Platform + team app **MVP** (upload demo → full analysis in < 3 min) | 3–4 wks |
| P4 | Models v2 (TRACE-ST, WPA, roles, highlights, mistakes) + evaluation harness | 3–4 wks (overlaps P3) |
| P5 | Live and broadcast (GSI → live inference → overlays, p95 < 250 ms) | ~3 wks |
| P6 | Video CV v2 | ~4 wks (needs GPU) |
| P7 | Individual player product (FACEIT import, dashboard) | 2–3 wks |
| P8 | Hardening and scale | ongoing |

Execution order: P0 → P1 → P2 → P3 (MVP), with P4 starting once P1 data exists, then P5, P6, P7.

### 2.6 Assumptions recorded at start
- CS2 only; the schema stays game-agnostic.
- Single-server Docker Compose deployment first.
- **No GPU on the current dev machine**, so P4 deep-model training and P6 CV need a GPU (local or rented) when we reach them.
- Commercial-safe licences only (avoid AGPL components).
- Demo sources are limited to user uploads and sources whose terms allow automated download.
- The GitHub repo will be renamed to `TRACE` (that's an action for you to do on GitHub).

### 2.7 Status
Plan written; **no code changed yet.** Waiting for your go-ahead to start P0.

---

## Entry 003 — Phase 0 start: clean up, rebrand, restructure

**Date:** 2026-12-19  **Type:** STAGE-START  **Phase:** P0  **Base commit:** `454ee0c`

### 3.1 Goal
Turn the course-project repo into a clean, TRACE-only codebase with the monorepo
layout from the plan, **without breaking the working replay product**.

### 3.2 Planned work
1. Work on a new branch `phase0-cleanup`. Nothing is committed or pushed without your approval.
2. Untracked academic and scratch files are **moved** (not deleted) to
   `C:\Projects\TRACE\_archive_phase0\`, outside the repo. Tracked files removed
   from the repo stay recoverable from git history (`454ee0c`).
3. Remove academic code and UI: faculty report and metrics, the proof and report
   scripts, `/api/ml/metrics`, `/api/ml/plots`, and the "Faculty Proof" modal.
4. Remove dev leftovers: fake server, mock data, ad-hoc check scripts, old GNN
   stub, hand-drawn wall editor, deploy bundle script.
5. Restructure:
   - `backend/` → `packages/tracecore/tracecore/` (an installable library) +
     `services/api/` (FastAPI app) + `ml/` (training)
   - `frontend/` → `apps/web/`
   - Docker, Compose and Caddy → `infra/`
6. Rebrand every "Esports Tactical OS" or "Tactical OS" string to **TRACE**; rewrite the README.
7. Fixes:
   - `/api/demos/process` accepts only demo file names inside the demos folder
   - upload size limit
   - explicit CORS origins
   - Caddy routes the full API (`/api/*`, `/videos/*`)
   - Docker on Python 3.12
8. Stop tracking generated data in git (`data/ticks`, `data/features`,
   `data/labels`). Keep `data/maps` and `data/splits.csv`. Keep the current
   models as baselines.
9. Add GitHub Actions CI: Python tests + frontend type-check/build.
10. `git gc` to reclaim the 4.9 GB of loose objects, after checking what they are.

### 3.3 Decisions taken at start
- Python package name is `tracecore` (not `trace`, which clashes with the standard library).
- Data and model locations are resolved from the repo root, with an override env
  var `TRACE_HOME`, so the library works from any working directory and in Docker.
- The local folder stays `tactical_os/` for now: renaming it would break the
  absolute paths inside `.venv`. Renaming the folder and the GitHub repo is left to
  you, after merge.
- Known model weaknesses (Entry 001 §1.6, items 2–7) are **not** addressed in
  P0; they belong to P1, P4, P5 and P6.

### 3.4 Exit criteria
- No academic, faculty or "Tactical OS" references remain in code or UI.
- Tests pass.
- Frontend type-checks and builds.
- The API serves the replay for Match01 round 7 end to end.

---

## Entry 004 — Phase 0 complete

**Date:** 2026-12-19  **Type:** STAGE-END  **Phase:** P0  **Branch:** `phase0-cleanup` (staged, **not committed yet**)

### 4.1 What was done
**Removed**
- Tracked files (still in git history at `454ee0c`):
  - the faculty evaluation report and metrics JSON
  - 4 evaluation plots
  - 13 backend scripts: proof, test-evaluation, fake server, mock data, check and
    explore tools, stream demo, wall editor, bundle maker, GNN stub (3 files),
    replay test
  - the walls preview image
  - the old dev compose file
- Endpoints: `/api/ml/metrics` and `/api/ml/plots`.
- UI: the "Faculty Proof & ML Metrics" button, its modal and its state.
  `App.tsx` went from 2,286 to 1,828 lines.
- GNN/T5 code paths in the dataset loader, training script, explainer and server.
- Untracked files **moved** to `C:\Projects\TRACE\_archive_phase0\`: 4 report
  scripts, comparison plots and JSON, `scratch/`, `deploy_data/`, `catboost_info/`,
  the ingest log, and the dangling git blobs (see 4.4).

**Restructured (monorepo)**
| From | To |
|---|---|
| `backend/{config,maps,ingest,features,labels,dataset,explain}.py` | `packages/tracecore/tracecore/` (pip-installable library `tracecore` 0.1.0) |
| `backend/universal_tick.py`, `cv_radar_engine.py`, `generate_sample_video.py` | `tracecore/schema.py`, `cv_radar.py`, `sample_video.py` |
| `backend/server.py` | `services/api/main.py` |
| `backend/train_ambush.py`, `train_win.py`, `check_map.py` | `ml/` |
| `frontend/` | `apps/web/` |
| `Dockerfile`, `docker-compose.prod.yml`, `Caddyfile` | `infra/Dockerfile.api`, `infra/docker-compose.yml`, `infra/Caddyfile` (+ new `infra/docker-compose.dev.yml`) |
| `requirements-prod.txt` | `services/api/requirements.txt` (adds pinned `demoparser2`) |

Other structural changes:
- All imports are now `tracecore.*`; the `sys.path` hacks in tests are gone.
- Data and model locations resolve from the repo root, or `TRACE_HOME` if set.
- Generated data (`data/ticks`, `data/features`, `data/labels`) is no longer
  tracked; local files are untouched. `.gitattributes` enforces LF line endings.

**Rebranded:** every "Esports Tactical OS", "Tactical OS", "Pathway 1/3" and
"4 PM match" string is now TRACE wording in the API, web app, HTML title, CV
module, GSI config (`gamestate_integration_trace.cfg`) and README (rewritten).

**Fixes**
- `/api/demos/process` accepts only a plain `.dem` file name inside `data/demos/`; paths are rejected.
- `match_id` is validated on all REST endpoints.
- The video upload is streamed to disk with a `MAX_UPLOAD_MB` limit (default 2048) and returns 413 when too large.
- CORS defaults to localhost dev origins instead of `*`; the origin check applies to both WebSockets (`/ws/replay`, `/ws/cv_stream`).
- `/health` now returns JSON instead of a 100-line HTML page.
- Caddy routes `/api/*`, `/ws/*`, `/matches*`, `/videos/*` and `/health` to the API.
- The production web build now calls the API on the same origin. Previously an empty `VITE_API_URL` fell back to `:8000`, which isn't exposed behind Caddy.
- Docker uses Python 3.12 (matching dev), installs `tracecore` and sets `TRACE_HOME=/app`.

**Added**
- GitHub Actions CI (`.github/workflows/ci.yml`): Python tests + API import check; web `npm ci && npm run build`.
- `tests/test_api.py`: 10 tests covering health, removed endpoints, path rejection, unsafe IDs, the foreign-origin WebSocket block, and a replay streaming smoke test.

### 4.2 Verification results
- `pytest`: **35 passed** (25 original + 10 new API tests).
- `npm run build` (tsc + vite): passes; bundle 242 KB (was 260 KB).
- The built app was served by the API at `http://localhost:8000` and checked in a
  browser: it shows the TRACE header, loads Match01 round 7, and the replay streams
  (players move, threat and SHAP panels update).

### 4.3 Not verified
- Docker build and Caddy routing: Docker isn't installed on this machine.
- CI on GitHub: it runs once the branch is pushed.
- The sample-video generator needs `opencv-python-headless`, which isn't installed (optional dependency).

### 4.4 Repository size
The local `.git` held 4.93 GB of loose objects: 32 unreachable blobs.
- The 17 large ones (200–945 MB) were confirmed byte-identical (`git hash-object`)
  to demo files still in `data/demos/`.
- The 15 small ones were saved to `_archive_phase0/git_dangling_blobs/` before pruning.

After `git gc --prune=now`, `.git` is **271 MB**.

### 4.5 Deviations from the plan
- The local folder is still `tactical_os/` (renaming it would break `.venv`), and the GitHub repo is not renamed yet. Both are your actions.
- `services/worker` and `services/live` aren't created yet; they arrive with P1 and P5.
- Known model and data weaknesses (Entry 001 §1.6, items 2–7) are unchanged, as planned.

### 4.6 Next
1. You review and commit the `phase0-cleanup` branch.
2. Push and open a PR so CI runs.
3. Start **P1 — Data foundation** with a STAGE-START entry.

---

## Entry 005 — Phase 0 pushed; CI blocked; work paused

**Date:** 2026-12-20  **Type:** ISSUE  **Phase:** P0 → P1

### 5.1 Status
- Phase 0 is committed as `1517392` on branch `phase0-cleanup` and pushed.
- Pull request: https://github.com/Bazuka13/TRACE-Tactical-OS/pull/1 (not merged).
- **GitHub Actions did not run.** Both jobs were refused with *"The job was not
  started because your account is locked due to a billing issue."* This is a
  GitHub account setting; you need to resolve it under GitHub → Settings →
  Billing. It isn't a code failure.
- As a substitute, the CI steps were started locally in a clean clone with a fresh
  virtual environment (`pip install -r requirements.txt`, `pytest`, API import);
  the result will be recorded when we resume.
- You asked to pause here.

### 5.2 Next when resumed
1. Record the result of the local clean-clone CI check.
2. Decide whether to merge PR #1.
3. Start P1 (Data foundation) with a STAGE-START entry.

### 5.3 Update — local clean-clone CI result
The CI Python job passed in a fresh clone of `phase0-cleanup` with a new Python
3.12.7 virtual environment:
- `pip install -r requirements.txt`, which builds `tracecore` from `pyproject.toml`
- `pytest`: **17 passed, 1 skipped**. The clone has no match data, so the
  data-dependent tests use their placeholders and the replay test is skipped.
- API import: `TRACE API`

The web job (`npm run build`) was already verified locally in Entry 004. Phase 0
is verified; only GitHub's own CI run is still pending on the billing lock.

---

## Entry 006 — Phase 1 start: data foundation

**Date:** 2026-12-20  **Type:** STAGE-START  **Phase:** P1  **Base:** `master` @ `3833437` (PR #1 merged)  **Branch:** `phase1-data-foundation`

### 6.1 What we found in the demo files (exploration with demoparser2 0.42)
Probing Match01 showed much more usable data than the current pipeline keeps.
- **Events available:**
  - kills: weapon, headshot, wallbang, through smoke, flash-assisted, no-scope, attacker in air or blind, distance
  - damage, every shot fired, grenade throws
  - smoke detonate **and expire** (real duration instead of a fixed 18 s)
  - molotov burn start/expire
  - flash and HE detonation positions
  - bomb plant (with site), explode, pickup and drop
  - **every purchase** with cost
  - round end **reason**
- **Per-tick properties available:**
  - Z height and pitch
  - helmet, defuse kit
  - current and round-start equipment value
  - flash duration (there is no `player_blind` event)
  - scoped, ducking, walking
  - full inventory
  - team clan name, player name
  - **callout name** (`last_place_name`, e.g. "BombsiteA", "House")
  - bomb zone, defusing
  - scoreboard totals
- **The game's own visibility signal:** `approximate_spotted_by` / `spotted` list,
  for every player, which enemies currently spot them. It's sparse (about 1% of
  player-frames), but it's ground truth we can use to **check our line-of-sight
  model** and as a training signal.
- Not available: player velocity props (they come back empty), so velocity stays derived from positions.

### 6.2 Sub-stages
| Sub-stage | Scope | Depends on |
|---|---|---|
| **P1a** (now) | **Parser v2:** a per-match store `data/matches/<match_id>/` with `meta.json`, roster, rounds (winner, reason, plant/defuse/explode, score, equipment), rich frames, kills, damage, shots, grenades, smoke/molotov areas with real durations, flashes, bomb events, purchases, spotting. Plus a validation report per match, a **legacy adapter** that rebuilds the current `data/ticks` format so the existing features and models keep working, a CLI, and tests. | — |
| P1b | 3D visibility from map geometry, all active-duty maps (radar images + metadata), callout areas; check LOS against the game's spotting signal | P1a; network download of map geometry |
| P1c | Storage and jobs: DB schema (SQLAlchemy, SQLite for dev / Postgres for prod), storage abstraction (local / S3), background job runner for uploads | P1a; Docker/Postgres/Redis available, or dev fallbacks |
| P1d | Corpus growth: a dataset manifest and batch ingest for hundreds of demos | P1a; a **demo source you choose** |

### 6.3 Design decisions
- The v2 store is **additive**: the existing `data/ticks`, `data/features` and the
  models keep working unchanged through the legacy adapter. That adapter is
  regression-checked against the current tick files.
- The frame rate stays at 10.67 Hz (every 6th tick) for frames, while events keep
  full 64-tick precision, as planned in §4.2.
- Coordinates are stored in **world units** (X, Y, Z) in v2. Radar-normalised
  coordinates are derived on demand, so multi-map and 3D work isn't locked to 2D.
- Every match gets a `parser_version`, so stores can be rebuilt when the parser changes.

### 6.4 P1a exit criteria
- All 18 local demos parse into v2 stores.
- Validation reports have no errors.
- The legacy adapter reproduces the existing tick files for the checked matches.
- Tests pass.

---

## Entry 007 — P1a complete: parser v2, match store, validation, legacy adapter

**Date:** 2026-12-20  **Type:** STAGE-END  **Phase:** P1a  **Branch:** `phase1-data-foundation`

### 7.1 What was built
New subpackage `tracecore.parse`:
- `demo.py`: `parse_demo(path)` → `MatchData` with 12 tables:
  - rounds, frames, roster
  - kills, damage, shots
  - grenades, throws, utility, flashes
  - bomb, purchases
- `store.py`: writes and reads `data/matches/<match_id>/` (`meta.json`, `<table>.parquet`, `validation.json`).
- `validate.py`: per-match errors, warnings and stats. Checks:
  - every frame has 10 players and frame ticks are evenly spaced
  - positions and angles are finite, HP and armor in range, positions inside the radar
  - round sequence, team/side mapping and final score
  - kill ↔ frame agreement and utility end detection
- `legacy.py`: rebuilds the original `data/ticks` + aux files from the store, so features, labels, models and the replay server run unchanged.
- CLI: `python -m tracecore.parse [demos] [--legacy] [--force]`. It skips matches already parsed with the current parser version.
- Tests: `tests/test_parse.py` covers round windows, purchase lead time, exact Steam ID mapping, the spotting bitmask, every stored match being valid, and the legacy adapter reproducing the tick files.

Every match `meta.json` carries: parser version `2.0.0`, the source file's SHA-256 (used for dedupe), real team names, final score, and parse time.

### 7.2 Results on the 18 local demos
- **18/18 parsed, 0 errors.** Total 903 s (28–83 s per demo). The store is 81 MB.
- **Totals:**

  | Item | Count |
  |---|---|
  | Rounds | 378 |
  | Frames | 338,951 |
  | Kills | 2,489 |
  | Damage events | 9,763 |
  | Shots | 52,986 |
  | Grenade detonations | 7,839 |
  | Blinds | 4,069 |
  | Purchases | 25,322 |
  | Smoke/molotov areas | 4,275 |
- **Legacy adapter: 18/18 matches reproduce the original tick files exactly**
  (within float rounding, max diff 1.5e-5 on yaw).
- Kill ↔ frame agreement: 100% of checkable kills show the victim dead in the
  next frame. 227 kills (9%) end a round before the next frame and aren't checkable.
- Real smoke duration median is **22.06 s**; the old pipeline assumed 18 s.
  Molotovs run 0.8–7 s (put out by smokes).
- The game's spotting signal is present in 6.1% of player-frames on average.
- Full test suite: **60 passed**.

### 7.3 Data findings
- **Duplicate demo:** `Match16_new_kappa-bar-vs-megoshort-m2-mirage.dem` is byte-identical
  (same SHA-256) to `kappa-bar-vs-megoshort-m2-mirage.dem`. Neither is in
  `splits.csv`, so the models weren't affected. P1d must dedupe by hash.
- **Incomplete matches:**
  - Match06 ends 12–6 and Match13 ends 9–12, so their demos stop before the final round.
  - `regain-vs-wanted-goons` has only 15 rounds.
  
  They're flagged as warnings and remain usable.

### 7.4 Bugs found and fixed during P1a
1. Steam IDs in events were converted through float, which loses digits on 17-digit
   IDs, so about 26% of damage events lost their attacker or victim. Fixed with
   exact string mapping and a regression test.
2. Gap filling filled *every* missing value: dead players inherited their last
   weapon. It now fills only rebuilt rows and copies the previous real row as-is,
   the same semantics as the original ingest.
3. Smoke/molotov end matching picked up later events because the game reuses entity
   IDs (one smoke "lasted" 1,153 s). Matching is now limited to 30 s for smokes and
   12 s for molotovs, and capped at round end.

### 7.5 Incident: local generated data deleted, then restored
Phase 0 untracked `data/ticks`, `data/features` and `data/labels`. Pulling the
merged `master` therefore deleted those files from disk (git removes files that a
pulled commit stops tracking). Demos and videos were not affected (never tracked).
All 64 tick, 32 feature and 14 label files were restored from commit `454ee0c` with
`git restore --source=454ee0c --worktree`. They are still untracked/ignored.
**Lesson:** before checking out or pulling a commit that untracks files, back them
up or restore them right after.

### 7.6 Next (remaining P1 sub-stages)
- **P1b:** 3D visibility from map geometry + all active-duty maps; measure LOS against the game's spotting signal.
- **P1c:** DB schema + storage abstraction + background jobs. Docker/Postgres/Redis
  aren't installed locally, so dev fallbacks (SQLite, local disk, in-process jobs) are needed.
- **P1d:** corpus growth. A demo source needs your decision.

---

## Entry 008 — P1b start: 3D visibility, all maps, callouts

**Date:** 2026-12-20  **Type:** STAGE-START  **Phase:** P1b  **Branch:** `phase1-data-foundation`

### 8.1 Decisions recorded before starting
- **Phase-by-phase pace (your instruction):** P1b is done fully before P1c. P1c
  (database/storage/jobs) waits for Docker Desktop, which you're installing; your PC
  is AMD64. P1d (more matches) will use **Kaggle** notebooks: download → parse →
  keep only the ~4.5 MB store → delete the demo.
- **Geometry source: awpy 3.7.0** (MIT licence; deps `polars`, `typer`). It includes:
  - a compiled, multi-threaded line-of-sight checker (`VisibilityChecker.is_visible_many`) over each map's real collision mesh
  - versioned map assets from the `awpy-data` releases: collision meshes, nav meshes,
    radar images, radar coordinate tables, callout volumes
  
  Assets are cached under `data/awpy/` (gitignored) via `AWPY_DATA_DIR`.

### 8.2 Planned work
1. **Map registry** (`tracecore.geometry.maps`): one place for every supported map's
   radar transform (pos_x, pos_y, scale, lower-level split for 2-level maps), radar
   image, and available assets. It replaces the hard-coded 7-map table, which is
   kept as a fallback. The current Mirage values are checked against awpy's.
2. **3D visibility engine** (`tracecore.geometry.visibility`): eye positions
   (standing/crouching eye height), batch LOS between all player pairs per frame
   against the collision mesh, plus smoke occlusion (3D spheres from the store's real
   smoke durations) and an optional field-of-view test.
3. **Measure against ground truth:** compare the new 3D LOS and the old 2D-walls LOS
   with the game's own spotting signal (`spotted_by` in the store). Report
   precision/recall, and pick the FOV/smoke settings that agree best.
4. **Derived store table** `visibility.parquet` per match: for every player-frame, bitmasks of
   - who they have a clear line to (3D + smokes)
   - who is also inside their view cone
   - who the game says spots them
5. **Callouts:** map any position (grenade landing, kill spot) to a callout name;
   check against the game's own `place` field.
6. Tests, logbook results, commit and push.

### 8.3 Exit criteria
- Visibility computed for all 18 stored matches.
- 3D LOS agrees with game spotting clearly better than 2D LOS (numbers reported here).
- Every map awpy supports is registered.
- Tests pass.

---

## Entry 009 — P1b complete: 3D visibility, all maps, callouts

**Date:** 2026-12-20  **Type:** STAGE-END  **Phase:** P1b  **Branch:** `phase1-data-foundation`

### 9.1 What was built
New subpackage `tracecore.geometry`:
- **`assets.py`:** pinned map asset release `2000955` (CS2 patch 1.42.0.2, Dec 16 2026),
  cached in `data/awpy/` (132 MB: collision meshes, radar images, nav meshes, callout
  volumes; the 157 MB movement pack is skipped). Includes a resumable, retrying
  downloader (`prefetch`) that uses the OS certificate store (`truststore`).
- **`maps.py`:** registry of **18 maps**:
  - 11 de_ maps: ancient, ancient_night, anubis, cache, cbble, dust2, inferno, mirage, nuke, overpass, train, vertigo
  - plus cs_office, cs_italy and arms-race maps

  Each entry has its radar transform and lower-level split (Nuke below z = −495,
  Vertigo below z = 11700). Mirage matches the old hard-coded values exactly.
- **`visibility.py`:** directed 3D line of sight per frame, from each observer's eye
  (64 u standing / 46 u crouching) to each target's head or chest, against the
  collision mesh. Also smoke occlusion (an ellipsoid using the real smoke times from
  the store), a view cone, and flash blindness.
- **`evaluate.py`:** scores every method against the game's spotting signal.
- **`callouts.py`:** place name for any position, by **learned** nearest-neighbour vote over
  where players stood in parsed demos (index `data/maps/de_mirage_places.parquet`,
  1.5 MB, tracked in git), with the asset place volumes as fallback.
- **CLI:** `python -m tracecore.geometry fetch | visibility | places | evaluate`.
- **New store file** `data/matches/<id>/visibility.parquet` per player-frame: `los_mask`,
  `sees_mask`, `spotted_by` bitmasks. Written for all 18 matches.
- **Tests:** ellipsoid/segment hits, view cone, bitmask round trip, Mirage transform,
  the mesh blocking a line, and the learned callouts. Full suite: **66 passed**.

### 9.2 Results
**Line of sight vs the game's own spotting** (18 matches; living enemy pairs; truth = "observer spots target"):

| Method | Precision | Recall | F1 |
|---|---|---|---|
| Old 2D hand-drawn walls + smoke (features.py) | 0.005 | 0.709 | **0.010** |
| 3D collision mesh | 0.188 | 0.794 | 0.303 |
| 3D + smoke | 0.326 | 0.768 | 0.458 |
| 3D + smoke + 45° half-angle view cone | 0.373 | 0.753 | 0.499 |
| **3D + smoke + 45° cone + not flash-blinded (default `sees_mask`)** | **0.416** | **0.749** | **0.535** |

- The old 2D model claimed sight about 200× more often than the game.
- Speed: 3D visibility for a full match (about 3.6M sight lines) takes **1–4 s** with the compiled, multi-threaded checker.

**Tuning experiments** (4 matches):
- Larger smoke ellipsoids (180–200 u radius) didn't help, so 144 u is kept.
- A 0.5 s smoke bloom delay made no difference.
- Excluding flash-blinded observers gave F1 +0.04, so it was adopted.
- A 45° half-angle cone is best, which matches CS2's 90° horizontal FOV.

**Ceiling of the ground truth:** the game's spotting signal lags and is "approximate".
Allowing ±3 frames of timing raises precision from 0.31 to 0.50. Part of the remaining
disagreement is noise in the signal itself, not error in our model.

**Callouts:**

| Method | Agreement with the game's recorded place (held-out Match01) |
|---|---|
| Asset place volumes | 79.4% (12.5% of positions fall between volumes) |
| **Learned kNN (k = 15, height weighted ×2, 16 u voxels)** | **92.7%** |

The remaining disagreement is mostly at area borders, because the game's `place` is "last known place".

### 9.3 Known limits and notes
- The assets are from a **newer game patch** (Dec 2026) than some demos (e.g. Match01:
  patch 14129). Map changes between patches can cause LOS errors near altered geometry.
  We'll check per-patch effects once the corpus grows (P1d).
- Doors and other moving objects, glass, and bullet-penetrable walls aren't modelled (static mesh only).
- The duplicate demo (Match16 = kappa-bar) is counted twice in the totals; the effect is negligible.
- **The baseline models still use the old 2D line of sight**, because they were trained on it.
  Switching features to `visibility.parquet` belongs to P4 (models v2), where models get retrained.
- Learned callouts exist only for Mirage (the only map with parsed matches). Other maps
  fall back to the asset volumes until P1d adds matches.
- The network on this machine intermittently can't reach GitHub's asset host
  (`release-assets.githubusercontent.com`); the retrying downloader handled it.

### 9.4 Next
P1c (database, storage, jobs) once Docker Desktop is installed, then P1d (Kaggle corpus).

---

## Entry 010 — Commit history cleanup

**Date:** 2026-12-20  **Type:** CHANGE

- **Your decision:** every commit, past and future, is authored and committed only as
  **Bazuka13 <vasu6355380@gmail.com>**, with no co-author or tool-attribution trailers.
- History was rewritten with `git filter-repo` on all branches (`master`,
  `phase0-cleanup`, `phase1-data-foundation`), then force-pushed:
  - **Authors:** three identities were merged into one. Before: `vasu63553802@gmail.com`,
    the malformed `vasu63553802gmail.com`, and the GitHub merge identity.
  - **Messages:** co-author and "generated with" trailers removed.
  - **File contents:** the plan's LLM row now reads "A hosted LLM (provider chosen
    later)", and a local tool folder moved from `.gitignore` to `.git/info/exclude`.
- The PR #1 description was edited to match.
- **Commit IDs changed.** `master` is now `7cd56a7` (was `3833437`), and the Phase 1b
  commit is `4272ca9` (was `2280a8a`). Earlier entries that quote commit IDs refer to the old IDs.
- **Backup of the pre-rewrite repo:** `C:\Projects\TRACE\_backup_before_history_rewrite.bundle` (local only).
- **Limit:** GitHub permanently keeps PR #1's original commits under its pull-request
  ref; only GitHub Support can purge those. The branches, `master` and the contributor
  list no longer show them (verified via the GitHub API: 17/17 commits on `master` are
  clean; contributors: Bazuka13 only).

---

## Entry 011 — P1c start: database, object storage, background jobs

**Date:** 2026-12-20  **Type:** STAGE-START  **Phase:** P1c  **Branch:** `phase1-data-foundation`

### 11.1 Environment
Docker Desktop is installed: engine 29.10.2, Compose v5.8.1, Linux/amd64 containers,
18 CPUs and 8 GB RAM available to containers.

### 11.2 Design
- **New package `packages/traceplatform`** (shared by the API and the worker; `tracecore` stays free of web/DB code):
  - `config.py`: settings from environment variables (`DATABASE_URL`, `REDIS_URL`, `STORAGE_*`).
  - `db.py` + `models.py`: SQLAlchemy 2.0. Tables:
    - organizations, users, memberships (roles: owner/analyst/player/broadcaster)
    - demo_files (deduplicated by SHA-256 per organization)
    - matches (status pending → processing → ready/failed, teams, score, map, parser version, validation)
    - players, match_players, match_rounds (summaries for cross-match scouting queries)
    - jobs (queued/running/succeeded/failed, attempts, error, timings)
  - `migrations/`: Alembic.
  - `storage.py`: one interface, two backends: local disk (dev/tests) and
    S3-compatible (MinIO locally, any S3/R2 in production). Keys:
    `demos/<org>/<sha256>.dem`, `matches/<match_id>/<table>.parquet`.
  - `jobs.py`: background job queue on Redis using **arq** (asyncio; works on Windows
    and Linux). When no Redis is configured it runs jobs **inline**, so tests and CI need no services.
- **New `services/worker`:** the `ingest_demo` job does: fetch demo from storage → parse (parser v2) →
  validate → 3D visibility → upload the store files → write match, players and rounds to the DB → mark ready/failed.
- **API:** minimal v1 endpoints for the upload flow: create upload, upload the demo,
  start processing, job status, list matches. **No login yet:** auth and organisation
  access control come in P3, and until then everything belongs to a default dev organisation.
- **Dev stack** (`infra/docker-compose.services.yml`): Postgres 17, Redis 7, MinIO,
  with health checks and named volumes. Credentials go in a local `.env` (never committed); `.env.example` documents them.
- **Fallbacks** keep everything runnable without Docker: SQLite at `data/trace.db`,
  local storage at `data/storage/`, inline jobs.

### 11.3 Exit criteria
- Migrations create the schema on both Postgres and SQLite.
- One demo goes through upload → queued job → worker → match `ready`, with the
  store in MinIO and summaries in Postgres, all on the Docker services.
- Re-uploading the same file is deduplicated.
- Tests pass without Docker (SQLite + local storage + inline jobs).

---

## Entry 012 — P1c complete: database, object storage, background jobs

**Date:** 2026-12-20  **Type:** STAGE-END  **Phase:** P1c  **Branch:** `phase1-data-foundation`

### 12.1 What was built
- **`packages/traceplatform`** (new installable package):
  - `config.py`: environment settings + repo-root `.env`, with fallbacks (SQLite / local disk / inline jobs).
  - `db.py`, `models.py`: SQLAlchemy 2.1, **9 tables**: organizations, users, memberships,
    demo_files (unique per org + SHA-256), matches, players (global, by Steam ID), match_players,
    match_rounds, jobs.
  - `migrate.py` + `migrations/`: Alembic; initial revision `0001_initial_schema`. Batch mode, so SQLite works too.
  - `storage.py`: `LocalStorage` (path-escape protected) and `S3Storage` (boto3, path-style, auto-creates the bucket).
  - `jobs.py`: job rows + arq queue; inline mode without Redis; failures are recorded on the job and its match.
  - `ingest.py`: `register_demo` (stores the file, dedupes, re-queues failed matches) and
    the `ingest_demo` job (parse → validate → 3D visibility → upload store → DB rows → `ready`).
  - CLI: `python -m traceplatform migrate | ingest FILES | matches | jobs`.
- **`services/worker/main.py`:** arq worker. CPU work runs in a thread, at most 2 jobs at a time, 30 min timeout; it migrates on start.
- **API v1** (`services/api/v1.py`):
  - `POST /api/v1/demos`: streamed upload with size limit and CS2 demo magic-byte check
  - `GET /api/v1/jobs/{id}`, `GET /api/v1/matches`, `GET /api/v1/matches/{id}`
- **Infra:**
  - `infra/docker-compose.services.yml`: Postgres 17, Redis 7, SeaweedFS (S3), with health checks and volumes.
  - `infra/docker-compose.yml` now runs the **full stack** (includes the services, plus API, worker and Caddy) under project name `trace`.
  - `infra/docker-compose.dev.yml` was removed, replaced by services compose + local API/worker.
  - Docker image `trace-app` (2.0 GB) is shared by the API and the worker.
  - `.env.example` documents all settings; the real `.env` has generated passwords and is gitignored.
- **Tests:** `tests/conftest.py` isolates every test run (temp SQLite, temp local storage,
  inline jobs; the developer `.env` is never read). New `tests/test_platform.py` covers
  settings isolation, storage, a broken demo failing cleanly and being retried, API
  upload validation, and a real demo end to end. **73 passed.**

### 12.2 Verification
1. **Host processes + Docker services:** CLI ingest of Match14 → Redis → worker → `ready`
   in 39 s. Postgres had 10 players and 17 rounds; S3 had 15 store files + the demo.
   Re-ingest was deduplicated.
2. **HTTP upload** via `POST /api/v1/demos`: Match03 → `ready` in 29 s. Non-demo files were rejected with 415.
3. **Fully containerised** (Caddy :8080 → API → Redis → container worker → Postgres/S3):
   - `/health` returns 200 and the web app 200
   - Match04 uploaded through Caddy was processed by the container worker in **22 s**
   - Memory: API 284 MB, worker 484 MB, Postgres 48 MB, Redis 14 MB, Caddy 14 MB, **SeaweedFS 1.5 GB**

**This is the first time the Docker/Caddy deployment has been verified;** Entry 004 had left it untested.

### 12.3 Deviations and issues
- **MinIO → SeaweedFS:** the `minio/minio` image is no longer published (Docker Hub
  and quay.io), so SeaweedFS (Apache-2.0) provides the S3 API. TRACE code is plain S3, so
  AWS S3 or Cloudflare R2 work unchanged in production.
- **Postgres port 55432:** this PC already runs a local PostgreSQL on 5432, which was left untouched.
- **Compose project name:** an included file loses its own `name:`; fixed by naming the full-stack project `trace`.
- **SeaweedFS memory (1.5 GB):** to tune later (volume preallocation / `-volume.max`)
  or replace with managed S3 in production.
- **No accounts yet:** everything belongs to the default `dev` organisation; auth arrives in P3.
- Platform-ingested matches use their database UUID as the store id; the store is cached
  locally in `data/matches/<uuid>/` (`KEEP_LOCAL_STORE`). The 3 test uploads (Match14, Match03,
  Match04) therefore exist twice locally: by file name from P1a and by UUID.

### 12.4 Next
**P1d:** grow the corpus with Kaggle notebooks (download → parse → keep the store → delete the demo).

---

## Entry 013 — P1d start: corpus growth (Kaggle)

**Date:** 2026-12-20  **Type:** STAGE-START  **Phase:** P1d  **Branch:** `phase1-data-foundation`

### 13.1 Source investigation
- `KEDevO/CounterQuant-CS2-Demos` (suggested earlier) **no longer exists**: the
  author's only remaining dataset is unrelated. That search result was stale.
- **Chosen source: Hugging Face `PriceWang/cs2dem`** ("CS2 Tournament Demo Dataset"):
  - 1,678 `.rar` archives, one per series (bo1/bo3/bo5), grouped by event folder
    (e.g. `betboom-dacha-belgrade-2024/...`)
  - covers S-tier tournaments (per Liquipedia), sourced from HLTV.org; over 1 TB in total
  - last updated 2026-12-15; about 10k downloads
  - **Gated, manual approval:** you must request access with your Hugging Face account.
  - **Licence: unknown.** The demos are HLTV/Valve GOTV recordings. Using them to build an
    internal training corpus is the norm in CS analytics research, but **commercial use of
    models trained on them needs a legal check** before launch. Recorded as an open risk.

### 13.2 Design
- **New `tracecore.corpus` package:**
  - Sources: Hugging Face dataset (via `huggingface_hub`, resumable, token from `HF_TOKEN`) or a local folder.
  - Archive extraction: `.rar`/`.zip`/`.7z`/`.gz`/`.bz2`, using whichever tool exists (`7z`, `unrar`, `bsdtar`/Windows `tar`, Python for zip/gz/bz2).
  - Builder: archive → demos → for each demo: SHA-256 dedupe → parse → validate → 3D visibility → store →
    manifest row → **delete the demo**. It has a time budget so a Kaggle session stops cleanly and can resume on the next run.
  - **Corpus manifest** (`manifest.csv`), one row per map, with source, event, series,
    map, teams, score, rounds, game patch, parser version, validation, store size and SHA-256.
    P4 will use event/date for leak-free and time-based splits.
  - **Import:** an output zip from Kaggle → `data/matches/` + merged manifest (deduped by SHA-256) → learned callout indexes rebuilt per map.
- **Kaggle notebook** (`notebooks/kaggle_corpus_builder.ipynb`): installs TRACE from GitHub,
  fetches map assets, reads `HF_TOKEN` from Kaggle Secrets, builds N series with a time budget,
  and zips the stores (about 5 MB per map) for download.
- **Target:** about 100 maps first, spread across the map pool (pro series naturally cover all maps).

### 13.3 Your one-time setup (can't be automated)
1. Request access on https://huggingface.co/datasets/PriceWang/cs2dem and wait for approval.
2. Create a Hugging Face **read** token.
3. Kaggle account with **phone verification** (needed for notebook internet access). Add
   the token as a Kaggle Secret named `HF_TOKEN`.

### 13.4 Exit criteria
- The builder and import are tested locally on real demos, including archive extraction and
  dedupe against the 18 existing matches.
- The notebook is ready to run on Kaggle.
- The corpus manifest includes the existing 18 local matches.

---

## Entry 014 — P1d progress: corpus tooling and Kaggle notebook ready

**Date:** 2026-12-20  **Type:** PROGRESS  **Phase:** P1d

### 14.1 Built
- **`tracecore.corpus`:**
  - `extract.py`: .rar/.7z via `7z`/`unrar`/`bsdtar` (Windows `tar.exe` is bsdtar); .zip/.gz/.bz2 in Python; rejects unsafe archive paths.
  - `sources.py`: Hugging Face dataset items (resumable `hf_hub_download`, `HF_TOKEN`) and local
    folders; `spread()` orders series round-robin across events for diversity.
  - `build.py`: builder with SHA-256 dedupe, per-demo failure isolation, a time budget, resume
    via the manifest, and demo deletion. Also `package()` (zip of valid stores + manifest),
    `import_bundle()` (dedupe on import), and `rebuild_from_stores()`.
  - `manifest.py`: one row per map (23 columns: source, event, year, series, map, teams, score,
    rounds, patch, parser version, validity, warnings, error, duplicate_of, store size).
  - CLI: `python -m tracecore.corpus list | build | package | import | index | stats | places`.
- **`notebooks/kaggle_corpus_builder.ipynb`** (8 cells): installs TRACE from GitHub plus
  `libarchive-tools`, reads `HF_TOKEN` from Kaggle Secrets, fetches meshes, takes `N_SERIES`
  archives spread across events, builds with a 10.5 h budget, and writes `trace_corpus_<stamp>.zip`
  + `manifest.csv` to the Output tab (resumable). `notebooks/kernel-metadata.json` is for pushing via the Kaggle CLI.
- New optional extra `tracecore[corpus]` (`huggingface_hub`). The Kaggle CLI is installed locally.

### 14.2 Tested
- **Builder on local archives:**
  - a 7z unpacked via bsdtar and a zip, each parsed with 3D visibility (12–14 s per map)
  - a duplicate demo was detected by SHA-256 and skipped; source files were left untouched
- **Package → import:** 2 maps = 6.4 MB (about 3.2 MB per map). Import into an empty home adds
  both; importing again adds 0; importing into the real data dedupes both against the
  existing stores.
- **Manifest of local data:** 21 stores = **17 unique usable Mirage maps** + 4 duplicates
  (Match16 and the 3 platform test uploads).
- Tests: `tests/test_corpus.py` (6 new). Full suite: **80 passed**.

### 14.3 Blocked on your account steps
1. Hugging Face access to `PriceWang/cs2dem` (manual approval by the dataset owner)
2. A Hugging Face read token
3. Kaggle phone verification
4. Kaggle Secret `HF_TOKEN`
5. Kaggle API key at `%USERPROFILE%\.kaggle\kaggle.json`

After that, the notebook is pushed and run via the Kaggle CLI from this machine, and its output imported.

---

## Entry 015 — P1d complete: first Kaggle corpus run

**Date:** 2026-12-25  **Type:** STAGE-END  **Phase:** P1d  **Branch:** `phase1-data-foundation`

### 15.1 Account setup (done)
- Hugging Face access to `PriceWang/cs2dem` approved; read token stored only as the Kaggle Secret `HF_TOKEN`.
- Kaggle: phone verified, notebook `trace-corpus-builder` (private).
- **Kaggle API changed:** it now issues an API *token* instead of a `kaggle.json` download. The CLI
  (kaggle 2.2.5) reads it from `%USERPROFILE%\.kaggle\access_token`. This replaces step 5 of Entry 014.

### 15.2 Issues on the way
1. **Secrets are not given to runs started from the CLI.** `kaggle kernels push` runs failed at
   `get_secret('HF_TOKEN')` with HTTP 400, even with the secret attached. Runs started from the website
   (*Save Version → Save & Run All*) do get it. **Workflow:** the notebook version is pushed from this
   machine; each batch is started with one click on the website; results are downloaded and imported from here.
2. **Kaggle's `7z` has no RAR codec** ("Unsupported Method"), and extraction stopped at the first tool.
   Fixed in `d502228`: extraction now tries `unrar` → `7z`/`7zz` → `bsdtar` in turn, removing a failed
   attempt's partial output (and nothing else); the notebook also installs `unrar` (present on Kaggle).
3. Kaggle usernames are kept out of the repo: the notebook is pushed from a temporary copy with the
   username filled in; `notebooks/kernel-metadata.json` keeps the `KAGGLE_USERNAME` placeholder.

### 15.3 Run result (notebook version 6, CPU, internet on)
- **40 series → 103 maps, 103 valid, 0 failed, 0 duplicates**, in **1 h 42 min** (budget 10.5 h).
  Downloads ran at about 200–400 MB/s (a 1.3 GB bo5 archive in 3–4 s); each map took **23–124 s**
  (parse + validation + 3D visibility); most of the time is parsing.
- Output zip: **564 MB** for 103 maps (about 5.5 MB per map, pro matches run longer than the old local ones).
- Events: 40 different events, 2024–2026 (ESL Pro League S19–S24, IEM Cologne/Chengdu/Melbourne/Rio/Kraków,
  BLAST Bounty/Open/World Final, PGL Major Singapore 2026, PGL Astana, Esports World Cup 2025/2026, …).
- Two maps came as two demo files each (`…-p1`/`…-p2`, a restarted server); they are stored as separate matches.

### 15.4 Imported corpus (local)
- `python -m tracecore.corpus import` added **102** matches; the 103rd is the same demo (SHA-256) as local
  `Match02_legacy-vs-parivision-m2-mirage` (Thunderpick World Championship 2026), so dedupe worked across sources.
- **Corpus now: 119 unique usable maps, 2,530 rounds, 638 MB of stores** (manifest has 123 rows: 4 duplicates).

| Map | Matches |
|---|---|
| Mirage | 41 |
| Dust2 | 17 |
| Ancient | 14 |
| Inferno | 14 |
| Anubis | 11 |
| Nuke | 10 |
| Overpass | 6 |
| Vertigo | 3 |
| Cache | 2 |
| Train | 1 |

- **Event year:** 2024: 17, 2025: 26, 2026: 38. 21 pro maps have no year because their event names carry
  none (ESL Pro League seasons, Fissure Playground); together with the 17 local maps that makes 38 unknown.
  For P4's time-based splits, a match date should come from the demo itself or the patch version.

### 15.5 Learned callouts for every map
- `python -m tracecore.corpus places` rebuilt `data/maps/<map>_places.parquet` for all 10 maps (21k–88k reference points each; 13 MB in total, tracked in git).
- **Held-out check** (build on about 75% of matches, test 60k positions from the rest):

| Map | Train / test matches | Agreement with the game |
|---|---|---|
| Dust2 | 13 / 4 | 98.7% |
| Cache | 1 / 1 | 98.0% |
| Inferno | 11 / 3 | 97.5% |
| Anubis | 9 / 2 | 97.3% |
| Nuke | 8 / 2 | 96.9% |
| Ancient | 11 / 3 | 96.0% |
| Overpass | 5 / 1 | 94.7% |
| Vertigo | 2 / 1 | 93.9% |
| Mirage | 31 / 10 | 92.4% |
| Train | 1 / 0 | not testable |

  Compared with the 79% of the asset place volumes (Entry 009), every map is now well above it.
- Tests: **183 passed** (the suite grew because some tests run once per stored match; 1 new extraction test).

### 15.6 Open items carried forward
- Grow the corpus in more batches (one click each; resume via the previous run's `manifest.csv`),
  especially Vertigo, Train and Overpass, which are thin.
- Match date for matches whose event name has no year.
- Licence of `PriceWang/cs2dem` is unknown: legal check before any commercial use (Entry 013).
- Store size grows about 5.5 MB per map: fine locally; object storage (P1c) takes over in production.

### 15.7 Phase 1 status
P1a–P1d are complete. **Phase 1 (data foundation) is done**; next is P2 (exact match analytics).

---

## Entry 016 — P2 start: exact match analytics

**Date:** 2026-12-25  **Type:** STAGE-START  **Phase:** P2  **Branch:** `phase2-analytics` (from `phase1-data-foundation`; Phase 1 is in PR #2)

### 16.1 Correction to Entry 015
Entry 015 called Phase 1 done. The plan's P1 exit criterion was **300+ matches processed**; the corpus
has **119**. All P1 *tooling* is done and verified, so P2 starts now, and the remaining corpus batches
(about two more Kaggle runs, one click each) run alongside P2. P1 counts as fully done once the corpus passes 300.

### 16.2 Goal
Everything in plan §5.1 that can be computed exactly, with no model: per-player, per-round and per-team stats,
economy, trades, utility, heatmaps and cross-match scouting. Plan exit check: **stats match a trusted
reference on sampled matches.**

### 16.3 The reference: the game's own scoreboard
- HLTV forbids scraping, so HLTV pages are not used.
- Every demo records the in-game scoreboard counters per player (`kills_total`, `deaths_total`,
  `assists_total`, `headshot_kills_total`, `damage_total`, `utility_damage_total`, `enemies_flashed_total`,
  `alive_time_total`, `3k/4k/ace_rounds_total`, `mvps`, `cash_earned_total`, …). demoparser2 reads them.
- First check, on Match01: kills computed from the kills table equal the scoreboard for **all 10 players**.
- **Parser 2.1.0** will snapshot these counters after every round into a new `scoreboard` table. That gives a
  reference per round, not only per match. Existing stores with a local demo (the 17 local matches) are
  back-filled; new Kaggle batches get it automatically. The 102 Kaggle stores from Entry 015 have no
  demo any more; they still get full analytics, but no reference check unless a later batch re-parses them.

### 16.4 Design: `tracecore.analytics`
- **Players** (per round, then per match): K/D/A, flash assists, ADR (damage capped at the victim's
  remaining health), KAST, HS%, opening duels, trade kills and traded deaths (5 s window), multi-kills,
  clutches (1vX and result), utility damage, enemies flashed and blind time, grenades used by type,
  time alive, distance moved, economy (start money, spent, equipment value, value lost on death, saved).
- **Rounds:** buy type per side from equipment value, plant/defuse timing and site, end reason, opening kill,
  man-advantage timeline, clutch, post-plant outcome.
- **Teams:** T/CT win rates, pistol rounds and conversions, win rate by buy type (eco/force/full, anti-eco),
  retakes, plant-site split.
- **Spatial:** heatmaps per player/side/round phase; utility landing clusters with callout names.
- **Scouting** (across matches by team): site preferences by buy type, CT setups at fixed round times, AWP positions,
  common utility, heuristic player roles (role *models* are M7 in P4).
- **Validation:** compare with the scoreboard per match and per round, and report every mismatch.
- **Outputs:** parquet tables in each match store under `analytics/`; the platform ingest job computes them;
  API v1 gets stats endpoints. The web front end is P3.

### 16.5 Exit criteria
- On every match that has a scoreboard: kills, deaths, assists, headshots, damage, utility damage, enemies flashed and
  multi-kill rounds **equal the scoreboard exactly**, or any difference is explained and documented.
- Analytics run on all 119 stores without errors.
- Scouting queries answer for any team with 2 or more matches.
- Tests cover the definitions on small hand-made cases.

---

## Entry 017 — P2 complete: exact match analytics

**Date:** 2026-12-25  **Type:** STAGE-END  **Phase:** P2  **Branch:** `phase2-analytics`

### 17.1 Parser 2.1.0: fixes found by checking against the scoreboard
| Issue | Effect before | Fix |
|---|---|---|
| **Knife round counted as round 1** (`regain-vs-wanted-goons`: knife kills, then warmup and `begin_new_match`) | wrong round 1, wrong score (Match15 now 3–13 over 16 rounds) | the match starts after the last `begin_new_match` |
| **Post-round events dropped** (bomb deaths a tick after round end, "world" deaths after the last round, exit frags) | missing deaths and damage | kills/damage up to 7 s after round end belong to the round, flagged `post_round` |
| **No reference** | nothing to check stats against | new `scoreboard` table: the game's counters per player after every round |

Scoreboard timing: counters such as damage update at `round_officially_ended` (about 5 s after round end),
so each snapshot is one tick before the next round starts. A **round-0 baseline** is taken just before the
first live round, because 3 demos (Match06, 07, 13) start partway into the match with counters already non-zero.
The 18 local demos were re-parsed (and visibility redone); the 102 Kaggle stores are still 2.0.0 (see 17.5).

### 17.2 Built: `tracecore.analytics`
- `match.py`: `player_rounds`, `players`, `rounds`, `teams` tables (definitions in the module docstring):
  K/D/A, flash assists, ADR, KAST, HS%, opening duels, trades (5 s), 2k–5k, clutches 1vX, utility damage,
  enemies flashed and blind time, grenades by type, time alive, distance, spent / value lost / saved;
  buy type per side (team equipment at the end of buy time: eco < 5k, semi-eco < 10k, semi-buy < 20k, full; pistol
  rounds named apart), plant site and time, opening kill, clutches, survivors; team side win rates, pistols and
  conversions, results by buy type, anti-eco, post-plant and retakes.
- `reference.py`: comparison with the scoreboard (match totals = final − baseline; per-round values).
- `spatial.py`: heatmaps (64×64 radar grid, per player/side/phase/level); utility landing spots (DBSCAN, with callouts).
- `scouting.py`: per team and map: record, T-side site choice by buy type and plant timing, CT setups, each player's
  CT spot, AWP spots, common T-side utility, player numbers and a heuristic role (AWPer / entry / lurker / rifler).
- CLI `python -m tracecore.analytics run | validate | show | scout`; outputs go to `data/matches/<id>/analytics/`.
- Platform: the ingest job computes analytics (a failure does not fail the match). API v1:
  `GET /matches/{id}/stats`, `GET /matches/{id}/heatmap`, `GET /scouting?team=&map=`.
  The endpoints read the store from object storage when no local copy is kept.

### 17.3 Check against the game's scoreboard (17 unique matches, 180 player-matches)
| Stat | Exact | Difference |
|---|---|---|
| Kills | **180/180** | 0 |
| Headshot kills | **180/180** | 0 |
| 3k / 4k / ace rounds | **180/180** each | 0 |
| Deaths | 178/180 | 2 deaths in total |
| Assists | 179/180 | 1 |
| Damage | ±1 HP per player-round | **0.2–0.4% per match** (Match12: 2.0%, see below) |
| Utility damage | — | 3.6% under the game's figure, always under |
| Enemies flashed | 54/180 | the game's rule is not recoverable from the demo |

Findings along the way:
- **Damage rule:** the game counts each hit's reported damage capped at *100 minus the damage the victim already
  took that round*, not the rounded `health` after the hit (Match01: 173 → 53 HP off). The ±1 that remains is
  fractional health, which whole-number events cannot reproduce.
- **Kills:** team kills, bomb deaths, fall/"world" deaths and dying in your own molotov take **nothing** away from
  the scoreboard's kills (the -1 rule assumed at first was wrong).
- **Utility damage** is always slightly under: burn damage arrives in fractional ticks that events report as whole numbers.
- **Enemies flashed:** the closest rule (alive enemy, blinded > 1.0 s) is 14% off per player; no threshold
  reproduces the game. TRACE keeps its documented rule, and stores with a scoreboard also carry the game's own
  figure (`enemies_flashed_game`, also `damage_game`, `utility_damage_game`, `mvps`, `score`) for reports.
- **Match12 round 7:** the game's damage counter jumped by 357 for one player while the event log has 313 raw
  (200 capped), with no reconnect or bot takeover. A scoreboard anomaly, left as is.

### 17.4 Runs and tests
- Analytics on **all 123 stores in 67 s, 0 failures** (about 0.5 s per match).
- Scouting works for any team with 2+ maps; e.g. MOUZ (17 maps) correctly shows torzsi as AWPer (53% of kills by AWP)
  and xertioN as entry; NAVI on Mirage shows Aleksib anchoring Truck in 59% of CT rounds.
- Tests: `tests/test_analytics.py` (definitions on hand-made matches, scoreboard check on real stores, scouting);
  platform end-to-end now checks analytics in storage and the stats/heatmap endpoints. **199 passed.**
- The Kaggle notebook now installs from `phase2-analytics`, so new batches get parser 2.1.0.

### 17.5 Limits and carried forward
- The 102 Kaggle stores from Entry 015 are parser 2.0.0: no scoreboard and no post-round events (about one death
  per match missing). A refresh run on Kaggle with 2.1.0 fixes them; new batches are 2.1.0 already.
- Corpus is still 119 maps (P1 target 300, Entry 016).
- Roles are rules, not a model (M7 in P4). CT setups use fine callouts, so whole-team setups are fragmented;
  per-player CT spots are the more useful view.
- Scouting reads the local match stores; P3 moves it onto the platform database per organisation.
- HLTV-style Rating and impact (WPA) are not computed here: impact needs the win-probability model (M8, P4).

### 17.6 Next
P3: platform + team app MVP (accounts, upload flow, the team match page on top of these analytics, M1 retrained on the
new corpus, LLM match summary). In parallel: Kaggle batches to reach 300+ maps with parser 2.1.0.

---

## Entry 018 — P1 and P2 merged; Kaggle run 2 planned

**Date:** 2026-12-25  **Type:** CHANGE  **Phase:** P1/P2

- Phase 1 (PR #2) and Phase 2 (`phase2-analytics`) are merged into `master`; new work branches from `master`.
- The Kaggle notebook installs from `master` and takes **120 series** in one run, without attaching run 1's
  output. With the same seed the spread lists the same series first, so the run (a) re-parses run 1's 40 series with
  parser 2.1.0 (scoreboard, post-round events) and (b) adds about 80 new series, aiming at the 300-map target.
  Estimated 5 h (run 1: 40 series in 1 h 42 min), inside the 10.5 h budget.
- `corpus import` now **replaces** a stored match when the bundle's copy comes from a newer parser
  (matched by match id or demo hash); same or older versions are still skipped. Local demos are already 2.1.0.
- After import: analytics for every store and `analytics validate` on all stores with a scoreboard
  (from now on including the Kaggle maps of every map pool, not only Mirage).

---

## Entry 019 — Kaggle run 2 imported; parser and scoreboard fixes; run 3 set up

**Date:** 2026-12-26  **Type:** STAGE-END  **Phase:** P1d (corpus), checks from P2

### 19.1 Run 2
- 120 series, **300 maps tried in 5 h 26 min: 203 parsed, 97 failed**; 1.1 GB bundle.
- Import: **202 maps** (80 of them replaced run 1's parser-2.0.0 copies, 1 already present as local Match02).
- Corpus now **245 stores = 241 usable unique maps** (4 duplicates) over 10 maps: Mirage 63, Dust2 40, Inferno 34,
  Nuke 30, Ancient 26, Anubis 19, Overpass 10, Cache 9, Train 7, Vertigo 3. Still short of the 300 target (Entry 016).
- 25 stores are still parser 2.0.0: almost all belong to series that failed in run 2, so run 3 refreshes them.

### 19.2 ISSUE: 97 maps failed on fields older demos lack (fixed)
- 94 maps: `KeyError 'cash_earned_total'`; 3 maps: no `ducking` field. All from **2024 events**: older game builds do not
  have these fields, and demoparser2 leaves the column out instead of returning empty values.
- Fix: missing optional player fields get a neutral value (not crouching, no flash, no place, ...), a missing scoreboard
  counter stays empty; only position, health, team and alive are required. The store's `meta.json` lists them under
  `missing_fields`. Test: a real demo parsed with those fields removed. The parser version stays **2.1.0**: output for
  every demo that parsed before is unchanged.
- `package()` now counts only stores present in that session (the manifest can carry rows from an earlier run).

### 19.3 Scoreboard check on 220 matches (2,200 player-matches, all map pools)
| Stat | Exact | Difference |
|---|---|---|
| Kills, headshots, 3k / 4k / ace | **2,200 / 2,200** each | 0 |
| Deaths | 2,174 / 2,200 | 26 in total (104 before the rule below) |
| Assists | 2,194 / 2,200 | 6 |
| Damage | — | per match: median 0.27%, 90% under 0.46%, 99% under 1.85% |

- **Bomb deaths, by game build:** on builds up to **14107** the scoreboard does not count dying to the bomb as a death;
  from **14117** on it does (91 matches with bomb deaths: 34 vs 57, no exception). TRACE's own `deaths` keeps every
  death; the check uses `reference.scoreboard_deaths(players, patch)` with the build from `meta.header.patch_version`.
  New per-player column `bomb_deaths`. Analytics version 1.1.0.
- **Damage outlier:** NAVI vs 3DMAX (EWC 2025, Ancient) is 14.6% under, all of it in rounds 1-12, while kills are exact:
  the demo is missing hit events for that half. A data problem in that file, not a rule; left as is.
- Analytics on all 245 stores: 152 s, 0 failures. Tests: **322 passed** (more real stores are now parametrised).

### 19.4 Run 3 (set up)
- Run 2's manifest is uploaded as a private Kaggle dataset (`trace-corpus-manifest`) and attached to the notebook.
- New notebook setting `RETRY_FAILED`: series that failed in the attached run are taken again (whole series), then new
  ones. `N_SERIES = 100` = the 40 failed series + 60 new; about 4.5 h expected.
- Expected after import: all stores on parser 2.1.0 and well over 300 maps.

---

## Entry 020 — Kaggle run 3: corpus target met

**Date:** 2026-12-26  **Type:** STAGE-END  **Phase:** P1d (corpus)

### 20.1 Run 3
- Resumed from run 2's manifest (private dataset), retried run 2's **40 failed series** and took **60 new** ones.
- **246 maps parsed, 0 failed, in 4 h 10 min**; 1.3 GB bundle. Imported 246 (22 replaced parser-2.0.0 copies).
- 139 stores come from builds without `cash_earned_total` and 5 without `ducking` (listed in `meta.missing_fields`);
  the fix from Entry 019 held on all of them.

### 20.2 Corpus now (correction to Entry 016: the P1 target is met)
**469 stores = 465 usable unique maps**, 9,789 rounds in run bundles, 58 events, 2.5 GB of stores:
Mirage 108, Dust2 76, Nuke 72, Inferno 64, Ancient 48, Anubis 40, Overpass 21, Vertigo 13, Cache 12, Train 11.
By year: 2024 89, 2025 133, 2026 145, unknown 98. Every store is parser 2.1.0 except 3 copies the platform made of
local demos during the P1c ingest tests (UUID-named, duplicates of Match03/04/14); they are left for the platform to manage.

### 20.3 Scoreboard check on 466 matches (4,660 player-matches)
| Stat | Exact | Difference |
|---|---|---|
| 3k / 4k / ace rounds | **4,660 / 4,660** | 0 |
| Kills | 4,658 / 4,660 | 2 (one round, below) |
| Headshot kills | 4,659 / 4,660 | 1 (same round) |
| Deaths | 4,620 / 4,660 | 40 |
| Assists | 4,651 / 4,660 | 9 |
| Damage | — | per match: median **0.15%**, 90% under 0.44%, 99% under 1.83%; 2 matches over 5% |

- **Voided stats in one round:** VP vs M80 (PGL Astana 2025, round 7): two kills in the events, then four "world" deaths at
  the same instant and an 8-minute pause; the round's result stands in the score, but the game's scoreboard credits
  nobody for it. A technical restore that reset player stats; documented, not modelled.
- Damage outliers (EWC 2025 NAVI vs 3DMAX, 14.6%; EPL 19 BIG vs BOSS Vertigo, 6.3%) are demos with missing hit events.
- Analytics on all 469 stores: 398 s, 0 failures. Tests: **546 passed** (the real-store tests now cover the whole corpus).

### 20.4 Next
P1's corpus criterion is met and P2 holds on the full corpus. Next is P3 (platform + team app MVP, M1 retrained on this
corpus). The Kaggle setup (notebook + `trace-corpus-manifest` dataset + `RETRY_FAILED`) can add more batches at any time.

---

## Entry 021 — P3 start: platform + team app MVP

**Date:** 2026-12-26  **Type:** STAGE-START + DECISION  **Phase:** P3  **Branch:** `phase3-platform`

### 21.1 Where we start
- Database schema already has organisations, users, memberships (owner / analyst / player / broadcaster),
  demo files, matches, rounds, players and jobs, but **no sign-in**: every v1 call runs as a default `dev` organisation.
- API v1: upload, jobs, matches, stats, heatmap, scouting. The old unversioned API (`services/api/main.py`) still
  serves the 2D replay over WebSocket with the threat and win-probability models, on the old 17-match data format.
- Web app: two single files (`App.tsx` 1,829 lines, `VideoHub.tsx` 2,686 lines) talking to the old API.
- Models: M1 win probability (LightGBM) and the threat/ambush model (CatBoost), trained on the old 17 Mirage matches.
- Corpus: 465 maps on parser 2.1.0 with exact analytics (Entry 020).

### 21.2 Sub-stages
| Stage | Scope | Exit check |
|---|---|---|
| **P3a** Accounts and org scoping | Users with passwords, sessions, org membership and roles; every v1 endpoint checks the caller's org; member management; CLI for accounts; scouting over the org's matches or the pro corpus | Tests: one org can never see another's matches, roles enforced, login/logout/expiry |
| **P3b** Team web app | New routed React app (router, data fetching, one design system): sign-in, match library, upload with live status, match page (score, round timeline, players, team stats, heatmaps), scouting page; 2D replay on the v2 match store | A user signs in, uploads a demo and browses the finished match in the browser |
| **P3c** Models on the new corpus | M1 retrained on the 465-map corpus (time-based split, calibration), threat model on v2 features; win-probability graph and threat moments on the match page; part of the ingest job | M1 beats the old model on held-out matches; graph and moments shown |
| **P3d** Match summary + MVP check | Rules produce structured findings; an LLM only phrases them (works without one: plain template); old API and old web files removed | **MVP:** upload to full match page in < 3 min |

### 21.3 Decisions
- **Accounts are built into TRACE first** (email + password, server-side sessions), instead of the plan's default of a
  self-hosted Keycloak. Reason: the MVP runs as one box and Keycloak is a heavy extra service to run and configure.
  Passwords are hashed with scrypt (Python standard library); sessions are random tokens stored only as hashes, sent as an
  httpOnly SameSite cookie or a Bearer header; logins are rate-limited. An OIDC login (Keycloak, Google, Steam) can be added
  beside it later without changing the org/role model.
- New accounts: the first account on a fresh install creates its organisation; after that, sign-up is closed unless
  `TRACE_OPEN_SIGNUP=1`, and owners add members.
- **LLM provider: decided at P3d.** The summary must also work with no LLM configured (findings in a plain template).
- The old API and web files stay until P3b's app covers the replay, then they are removed (P3d).

---

## Entry 022 — P3a complete: accounts and organisation scoping

**Date:** 2026-12-26  **Type:** STAGE-END + ISSUE  **Phase:** P3a  **Branch:** `phase3-platform`

### 22.1 Built
- `traceplatform.auth`: accounts (scrypt password hashes), organisations, members and roles, sessions stored as SHA-256
  of a random token, expiry (`TRACE_SESSION_DAYS`, 14), revocation (sign-out, password change, disabling an account).
- Migration `0002_accounts`: `users.password_hash`, `users.is_active`, `auth_sessions`. Checked on SQLite (tests) and on
  a throwaway Postgres 17 (upgrade, downgrade, upgrade).
- API (`services/api/accounts.py`, `deps.py`): sign-up (first account on a fresh install, or `TRACE_OPEN_SIGNUP=1`),
  sign-in/out, `me`, password change, new organisation, members (add existing or new account, change role, remove;
  the last owner cannot be removed or demoted). Cookie (`httpOnly`, `SameSite=Lax`, `Secure` with
  `TRACE_COOKIE_SECURE=1`) or Bearer token. Cookie requests that change data from an unknown `Origin` are refused.
  Sign-in failures are rate-limited (5 per email, 20 per address, 15 min). CORS sends credentials only to listed origins.
- API v1: every endpoint needs a session and works inside the chosen organisation (`X-Org`, default the first one).
  Another organisation's match, job or upload answers **404**. Uploads need owner or analyst; members management needs owner.
- Scouting: `source=org` (this organisation's matches, fetched from object storage when no local copy is kept) or `pro`
  (the 465-map corpus).
- CLI: `python -m traceplatform user add | password | disable | enable`, `org`, `ingest --org`.
- Tests: `tests/test_accounts.py` (isolation between organisations on every match/job endpoint, roles, sign-up rules,
  expiry, revocation, rate limit, foreign-origin refusal, organisation choice, scouting sources, CLI). **558 passed.**

### 22.2 ISSUE: dev Postgres could not start (port 55432 reserved by Windows)
After a reboot, Windows (Hyper-V / WinNAT) reserved 55381-55480, which includes the dev Postgres port 55432
("access forbidden" on bind). The default is now **15432** (`infra/docker-compose.services.yml`, `.env.example`,
README). A local `.env` written earlier still has 55432 in `POSTGRES_PORT` and `DATABASE_URL` and needs the same change.
The Postgres container had also been created by the full-stack compose file (no host port); it was recreated from the
services file with the same `trace_pgdata` volume, so no data is lost.

### 22.3 Not in P3a
- The old unversioned API (replay WebSocket, video, live feed) has no sign-in yet: it serves only the old local data and
  is replaced in P3b and removed in P3d.
- Sign-in with Steam / Google / Keycloak (OIDC), API keys for integrations and invitation emails: later.

---

## Entry 023 — P3b start: team web app

**Date:** 2026-12-26  **Type:** STAGE-START  **Phase:** P3b

### 23.1 Plan
- **API additions:** map info and radar images (`/api/v1/maps/...`), and a round replay endpoint that sends one round of
  the v2 match store (positions on the radar, health, weapon, flash, bomb carrier) plus its kills, smokes/molotovs,
  grenade detonations and bomb events in a compact column layout, gzip-compressed.
- **Web app (`apps/web`):** React 18 + TypeScript + Vite (kept), React Router for pages, TanStack Query for data
  (caching, polling while a match is processing). No component library: one small set of TRACE components and design
  tokens (dark theme, team colours T orange / CT blue).
- **Pages:** sign-in / first sign-up; match library with drag-and-drop upload, progress and live status; match page
  (overview with round timeline and team results, players table, rounds, 2D replay, heatmaps); scouting (own matches
  or pro corpus); settings (members, password, organisations). An organisation switcher in the header.
- **Routes avoid `/matches`**, which Caddy sends to the old API (`/match/:id` for the match page).
- The old single-file app moves to `src/legacy/` and stays reachable at `/legacy` until P3c/P3d cover the threat
  overlay; then it is removed.

### 23.2 Exit check
A user signs in, uploads a demo, sees it process, and browses the finished match (stats, rounds, replay, heatmap)
in the browser; one organisation never sees another's matches in the UI.


---

## Entry 024 — P3b complete: team web app

**Date:** 2026-12-26  **Type:** STAGE-END + ISSUE  **Phase:** P3b  **Branch:** `phase3-platform`

### 24.1 Built
- **Web app** (`apps/web/src`): React Router pages and TanStack Query data. `api.ts` (client, types, upload with
  progress), `auth.tsx` (session, organisation choice), `styles.css` (design tokens, dark theme, T orange / CT blue).
  - Sign-in / first sign-up; organisation switcher; sign-out.
  - Matches: drag-and-drop upload with progress, list refreshed every 2 s while something processes (30 s otherwise),
    processing step shown live.
  - Match page: overview (round strip, team cards), players (sortable), rounds, 2D replay, heatmaps.
  - 2D replay on a canvas over the radar: positions interpolated between frames, view direction, health ring, flash,
    bomb carrier and planted bomb, smokes and fires, flash/HE pops, death markers, kill feed (click to jump), round
    and bomb clocks, ½-4x speed, keyboard control, upper/lower level, next round prefetched.
  - Scouting (own matches or pro corpus, team picker with map counts), Settings (members, roles, password, new org).
  - Fits phone widths (checked at 375 px). The old dashboard moved to `src/legacy/`, served at `/legacy`.
- **API:** `GET /matches/{id}/rounds/{n}/replay` (`tracecore.analytics.replay`: about 40 KB gzipped per round, built in
  ~0.1 s; tables read once per match and kept for the last 4), `GET /maps/{map}` and radar images,
  `GET /scouting/teams`, pro scouting reports cached per corpus size, gzip responses, processing `progress`
  (`ingest_demo` records its step), times with UTC offset, web app pages opened directly (index.html fallback).
- **Dependencies:** react-router-dom 7.18.8 (6.x has open advisories: `npm audit` 0 production issues),
  @tanstack/react-query 5.

### 24.2 Checked in the browser (throwaway SQLite database, local storage)
Sign-up, sign-in state, upload (a fake file is refused; a real 202 MB demo went from upload to ready in **17.7 s**
including lines of sight and stats), live progress, overview, players, rounds, replay (Mirage; Nuke lower level from
a corpus store), heatmaps, pro scouting, settings, second organisation (empty library; the first one's match answers
"not in this organisation"), switching back. No console errors.
Tests: replay payload, team-name keys, replay/maps/teams endpoints, direct page links. **562 passed.**

### 24.3 ISSUES found and fixed
- After sign-up the app stayed on the sign-in page: `queryClient.clear()` detached the signed-in state from its query.
  Now only other data is dropped.
- "5 h ago" on a new upload: SQLite returns naive UTC times; the API now always sends the offset.
- Team names differ between events ("Team Vitality" / "Vitality", "NAVI" / "Natus Vincere", "Virtus.pro" /
  "VirtusPro"...): 104 spellings in the corpus. `scouting.team_key` merges them (case, punctuation, Team/The,
  Esports/Gaming/Clan/Team, a short alias table) into 78 teams. A part of a name ("vita") only matches when no
  team has exactly that key, so "G2" no longer pulls in the academy team G2 Ares.
- The replay endpoint first copied a whole store into `data/matches` when no local copy was kept; it now reads
  tables like the stats endpoint does.

### 24.4 ISSUE (open): Match07 starts after a restart
In `Match07_virtus-pro-vs-xmeta-m1-mirage` round 1 is not a pistol round (T equipment $17.9k) and the second-half
pistol is round 12, so the sides switch after 11 rounds and analytics call round 1 a pistol. The demo most likely
begins after a restart or backup restore. To check in parser work: how the match start is cut on demos like this.

### 24.5 Next: P3c
M1 retrained on the corpus, threat model on v2 features, win-probability graph on the match page.


---

## Entry 025 — Plan change: a dedicated design and UX phase

**Date:** 2026-12-26  **Type:** CHANGE  **Phase:** plan (before merging P3a-P3b)

**Why:** the owner wants the website and app to look distinctive and polished, and explicitly not like a
generic AI-generated site (purple gradients, glows, decorative animations). Doing that well needs research
and a stable product to design for.

**Change (`docs/TRACE_PLATFORM_PLAN.md` §10.1 and §11):**
- New **P8 — Design & UX overhaul**, after P3-P7 work end to end. "Hardening & scale" moves from P8 to **P9**
  (the phase table in entry 002 shows the old numbering).
- Until P8 the frontend stays functional: clear, consistent and usable, with no visual polish work. The P3b
  app is that functional version.
- P8 starts with research: Framer, Awwwards, Godly, Mobbin/Refero, product sites (Linear, Vercel, Stripe,
  Raycast...), data and editorial graphics, esports products and broadcast graphics. Each reference gets
  notes on what works and why. The output is a moodboard plus two or three written directions, and the
  owner picks one.
- Written rules for what TRACE will not use (AI-style gradients, gradient text, glow blobs, default
  glassmorphism, generic heroes and feature-card grids, emoji icons, unedited component-library looks,
  decorative or scroll-jacking animation). Written rules for what it will use: an identity taken from the
  game (radar, callouts, broadcast language), typography-led layouts, a restrained palette where team and
  threat colours are the strong colours, and short interruptible motion that explains state changes, with
  `prefers-reduced-motion` respected. Also Nielsen heuristics, designed empty, loading and error states,
  keyboard-first analysis and WCAG 2.2 AA.
- Deliverables: design system and Storybook, website and every workspace redesigned, visual regression tests.
- Exit check: the owner approves, 3-5 real users finish key tasks unaided, Lighthouse accessibility 95+.


---

## Entry 026 — P3c start: models on the corpus

**Date:** 2026-12-26  **Type:** STAGE-START + DECISION  **Phase:** P3c  **Branch:** `phase3c-models`

P3a-P3b were merged into master as PR #6. GitHub did not run CI on that PR: the jobs were not started because the
account is locked for billing. The local suite (562) was the check.

### 26.1 Where the models stand
- The win model (LightGBM, `models/win_lgb.txt`) and the threat model (CatBoost ambush model) were trained on the
  18 local Mirage demos. They used the old tick format and 2D wall segments (`tracecore.features`, `labels`,
  `dataset`, `ml/train_*.py`).
- The corpus now has 465 maps on 10 maps in the v2 store, with equipment, health, armour, kits, bomb events and
  3D lines of sight (`visibility.parquet`).

### 26.2 Plan
- **P3c-1 Win probability v2 (M1)**
  - Model `tracecore.models.winprob`: features per frame straight from the v2 store. Players alive, health,
    armour and helmets, equipment value, kits, time left (round or bomb timer), bomb planted and site,
    distance from the bomb to the nearest attacker and defender, and the map.
  - Label: did T win the round.
  - LightGBM with isotonic calibration on the validation split.
  - **Time-based split by game build:** the build only goes up with time and agrees with the event years.
    Train is builds below 14141 (about 70% of maps), validation is 14141-14164 (about 10%), and test is 14165
    and newer (about 20%).
  - Report log-loss, Brier, ECE and AUC against simple baselines, overall and per map.
  - A per-round probability series is written into the match store during processing and also computed on
    request for older matches. The API serves it, and the match page draws it: the replay gets a curve with a
    time cursor and kill markers, and the overview gets the biggest swings.
- **P3c-2 Threat model on v2 features:** labels from damage events, and features from the 3D visibility masks
  instead of 2D walls. Retrained on the corpus and evaluated the same way. Shown in the replay; then the old
  dashboard and its tick format can go in P3d.

### 26.3 Exit check
On the newest-build test maps the calibrated model beats the baselines in log-loss and Brier with ECE < 0.03.
The match page shows the graph for an uploaded demo.


---

## Entry 027 — P3c end: win probability and threat on the corpus

**Date:** 2026-12-27  **Type:** STAGE-END  **Phase:** P3c  **Branch:** `phase3c-models`

### 27.1 What was built
- **`tracecore.models`**, a new package with three parts:
  - `winprob`: round win probability (M1 v2).
  - `threat`: player death risk in the next 5 s (the M2 baseline that replaces the old ambush label).
  - `python -m tracecore.models <model> train | report`.
  - Both models read the v2 store directly (frames, rounds, bomb, kills, visibility). Each model folder holds
    `model.txt`, `calibrator.joblib` and `meta.json`; the meta records the split, settings, test metrics by
    map and round phase, and feature importance.
- **Split:** by game build, which only goes up with time.
  - Train: builds below 14141, 325 maps.
  - Validation: 14141-14164, 38 maps. Used for early stopping and for choosing settings and calibration.
  - Test: 14165 and newer, 102 maps, only reported.
  - The build agrees with the event years: 2024 is 13985-14055, 2025 is 14059-14126 and 2026 is 14129-14200.
- **Calibration rule:** isotonic is fitted on half of the validation matches and scored on the other half.
  It is used only if that lowers log-loss. Neither model gained from it (win 0.4510 raw vs 0.4600; threat
  0.1257 vs 0.1259), so both use the raw LightGBM output.
- **Platform:**
  - Processing saves the win series (`analytics/winprob.parquet`, tagged with the model id). A match
    processed earlier, or with another model id, is computed on request and cached.
  - New endpoints: `GET /matches/{id}/winprob` (series per round plus kill swings) and
    `GET /matches/{id}/threat` (every death with the risk one second before, and per-player summary).
  - The replay payload gains `frames.risk`.
- **Web app:**
  - Replay: a win-probability curve under the radar (click to jump; kills as dots in the killer's side
    colour), the live T/CT win chance, red danger rings (shown from 15% risk; they thicken with the risk;
    can be switched off) and risk in the player list.
  - Overview: the first team's chance round by round, "Biggest swings", "Caught off guard" and
    "Danger by player"; clicking an entry opens the replay just before it.

### 27.2 Results on the test set (102 maps, newest builds)
**Win probability** (426,582 frames, one in five frames, about 2 a second):

| Model | Log-loss | Brier | ECE | AUC |
|---|---|---|---|---|
| Constant | 0.695 | 0.251 | 0.032 | 0.50 |
| Alive-count table (T alive, CT alive, planted) | 0.519 | 0.180 | 0.020 | 0.784 |
| Logistic (alive, time, bomb) | 0.525 | 0.182 | 0.030 | 0.786 |
| **LightGBM v2** (284 trees, monotone) | **0.455** | **0.154** | **0.013** | **0.855** |

- By phase (log-loss): 0-30 s 0.579, 30-60 s 0.504, 60 s+ 0.413, after the plant 0.191. ECE is
  0.014-0.019 in every phase.
- Main inputs by gain: equipment share 55%, alive difference 18%, CT distance to the bomb 6%, armour.
- The settings were chosen on validation: monotone constraints (more players, health or equipment can never
  lower a side's chance) with 31 leaves, learning rate 0.03 and min 2,000 rows per leaf. That gave val
  log-loss 0.4510 against 0.4561 for the first settings. The first run with isotonic fitted on validation
  scored 0.464 on test.

**Threat** (1,698,489 living player-frames, one frame a second; 4.6% die within 5 s):

| Model | Log-loss | Brier | ECE | AUC | PR-AUC | Hit rate of top-5% alerts |
|---|---|---|---|---|---|---|
| Base rate | 0.181 | 0.042 | 0.002 | 0.50 | 0.044 | 4.4% |
| Logistic (health, enemies, sight, distance) | 0.147 | 0.039 | 0.006 | 0.837 | 0.197 | 23.6% |
| **LightGBM v2** (522 trees) | **0.124** | **0.034** | **0.001** | **0.898** | **0.370** | **37.5%** |

- PR-AUC per map is 0.32 (Nuke) to 0.39 (Anubis); per phase it is 0.30 early to 0.41 late.
- Main inputs: nearest enemy (3D distance) 42%, enemies with a clear line 13%, teammates alive, enemies
  within 1000 units.
- For comparison, the old ambush model (entry 002) had test PR-AUC 0.259 at base rate 0.05. That was a
  different label (hit from an unseen angle) on 18 Mirage demos with 11 test positives, so the two are not
  directly comparable.

### 27.3 Checked
- Full suite: **569 passed** (8 new). Web app type-checks and builds (index 90 KB gzip).
- Unit tests:
  - `tests/test_winprob.py`: features on a hand-made match, metrics, kill swings, and a small model
    trained and scored on Match14.
  - `tests/test_threat.py`: sight-line features on a hand-made match where it is known who sees whom,
    labels for the 5 s before a death, the death report, and the same train/score path.
- The end-to-end platform test covers both endpoints and the replay risk.
- Browser on the test servers, with Match07 (processed before the models, so the on-request path):
  - Overview chart, swings, off-guard list and danger table render.
  - An off-guard entry opens the replay 4 s before the death. Rings appear in a fight (spoky 42%).
  - The win curve cursor and kill dots line up with the kill feed. Every API call returns 200.

### 27.4 Issues and limits
- **ISSUE (win, per map):** calibration is weaker on some maps: ECE 0.044 on Ancient, 0.052 on Anubis and
  0.053 on Nuke, against 0.013 overall. Overpass has only 4,880 test rows, so its 0.17 means little.
  Train and Vertigo are missing from the test builds. A per-map calibration check goes into the P4
  evaluation harness.
- **Kill swings:** the series has a point every 0.5 s. Two kills inside the same half second both get the
  combined swing (seen in Match07 round 12). WPA in P4 (M8) will split it properly.
- **Threat label:** a kill only, any cause. Damage-based and ambush-typed events (M2/M3 full versions) and
  the lead-time metric come in P4.
- The models are committed (win 0.7 MB, threat 3.7 MB) like the old ones. A model registry is part of
  P4/P9.


---

## Entry 028 — P3d start: match summary, legacy removal, MVP check

**Date:** 2026-12-27  **Type:** STAGE-START + DECISION  **Phase:** P3d  **Branch:** `phase3d-summary`

P3c was merged into master as PR #7. GitHub CI did not run because the account is still locked for billing; the
local suite (569 passed) was the check.

### 28.1 Plan
- **Findings (`tracecore.insights`).** Rules turn the exact analytics, the win-probability swings and the threat
  report into structured findings. Each finding has:
  - a kind (match, team, player or moment), a team and/or player;
  - an importance score and a one-line title;
  - the facts (every number it states);
  - its evidence: the rounds and, where there is one, the moment to open in the replay.
- **Rules:**
  - Result, side split, opening duels and their conversion, pistols and conversions, buy types and upsets.
  - Post-plant and retakes, trades, clutches, multi-kills and the longest round streak.
  - Utility, win probability added per player (from the kill swings), the biggest swings, and deaths not seen
    coming.
- **Summary:**
  - A plain template writes a short report from the most important findings, so the summary always works
    with no LLM.
  - An optional LLM step may only rephrase the findings it is given. Any number in its text that is not in
    the findings sends the summary back to the template.
  - The provider is the owner's choice and is asked at the end of this stage. Nothing is sent anywhere unless
    one is configured.
- **API and web:**
  - `GET /api/v1/matches/{id}/summary` returns the summary text and the findings.
  - The overview opens with the summary; each finding links to its rounds and replay moment.
- **Removal:**
  - The old unversioned API in `services/api/main.py`: matches, demo processing, the replay WebSocket, CV,
    the GSI live feed and videos.
  - The legacy web app (`src/legacy`, `/legacy`).
  - The old pipeline (`tracecore.ingest`, `features`, `labels`, `dataset`, `explain`, `cv_radar`,
    `sample_video`, `ml/`, `models/win_*`, `models/ambush_*`) and their tests.
  - Caddy and compose routes for the old API.
  - Master is tagged `legacy-dashboard` first, so the prototypes for live overlays (P5) and video (P6) stay
    one checkout away.
- **MVP check:** a demo goes from upload to the full match page (stats, replay, win graph, threat, summary)
  in under 3 minutes, timed in the browser.

### 28.2 Exit check
- The summary is right for a real match: every number matches the stats tables.
- The app has no route or import left from the legacy code, and the tests pass.
- The MVP timing is under 3 minutes.

---

## Entry 029 — P3d end: match summary, legacy code removed, MVP timing

**Date:** 2026-12-27  **Type:** STAGE-END  **Phase:** P3d  **Branch:** `phase3d-summary`

### 29.1 Match summary
- **Findings (`tracecore.insights.findings`).** 13 rules give 20 kinds of finding:
  - Team: result, side split, opening duels, comebacks after losing the opening, pistols, wins without a full
    buy, anti-eco rounds lost, full-buy record, post-plant, retakes, trades, round streak, utility damage and
    enemies flashed.
  - Player: player of the match (ADR, KAST, kills and the win probability their kills added), clutches 1v2 and
    up, 4k and 5k rounds.
  - Moment: the biggest win-probability swing, rounds lost from a winning position, and deaths not seen coming.
  - Each finding carries its facts (every number it states), its rounds and, where there is one, the replay
    moment.
- **Summary (`tracecore.insights.summary`):**
  - A headline and up to six points, most important first, with at most 3 team, 2 player and 2 moment points.
  - A point that retells one already picked is skipped. That covers a streak inside a side split, and
    findings that open the same round: a 1v3 clutch, the swing it made and the round the other team lost there
    are one story.
- **LLM hook (`tracecore.insights.llm`):**
  - `TRACE_LLM_PROVIDER` / `TRACE_LLM_MODEL`; no provider is registered yet, so the summary is the template.
  - Text from a provider is used only if every number in it appears in the findings. Otherwise the template is
    used and `narration_error` says why. The same applies when the provider fails.
- **API and web:**
  - `GET /api/v1/matches/{id}/summary` returns the summary and all findings; it is cached per match and per
    model version.
  - The overview opens with a summary card: the points with round chips and "replay" links that open the 2D
    replay at the moment, plus the remaining findings folded underneath.

### 29.2 Decisions made while checking real matches
- **Deaths not seen coming:**
  - The threshold of 15% risk one second before matched 35% of all deaths, which is not a finding.
  - It is now under 5%. That matches 11% of deaths in a typical pro match (12 test maps, 1,705 deaths, median
    risk 0.23).
  - A team is named only when its share is at least 1.3 times that, with 3 or more such deaths.
- **Rounds lost from a winning position:**
  - These need a peak of at least 80% and a gain of at least 15 points within the round.
  - Without the gain rule, a full buy losing to an eco is counted twice (once as an upset in the economy rule).
- **Utility:** "136 utility damage to 150" read badly, so utility damage and enemies flashed are separate
  findings, each needing a 1.5x ratio.
- **Plants:** when every plant was converted, the text says "won every one of those rounds".

### 29.3 Checks against the stats
- **Match14 (Lastbullet 13-4 FengDa):**
  - Result, side split (FengDa 0/12 on T, 4/5 on CT), openings and player of the match all equal the
    analytics tables (`tests/test_insights.py`).
  - Every finding passes the number check on its own text.
- **Match07 (Virtus.pro 13-3 XMETA), in the browser.** These all equal `/stats`:
  - b1st: 20 kills, 118 ADR, 88% KAST.
  - Virtus.pro opening kills: 13 to 3, with 12 converted.
  - XMETA full buys won: 1 of 8.
- **Aurora vs Vitality (Nuke):**
  - All 9 Aurora plants were on B.
  - ZywOo's 1v2s in rounds 5 and 9 are the rounds Aurora lost from 92% and 80%.
- **Match03 (Detonate 13-7 KODEX), uploaded fresh:**
  - The summary reads: x1 player of the match, JSP's 1v3 in round 1, KODEX 6/12 on T and 1/8 on CT, Detonate
    14 of 20 openings, and 6 of 6 plants won.

### 29.4 Legacy code removed
- **API:** the old unversioned endpoints in `services/api/main.py` are gone: matches, demo processing, the
  replay WebSocket, CV predict/stream, the GSI live feed and status, and video list, upload and sample. Only
  these remain:
  - `/health`, which now reports which models are loaded;
  - the accounts and v1 routers;
  - serving of the web app.
- **Web:** `apps/web/src/legacy` and the `/legacy` route.
- **Pipeline:**
  - `tracecore.ingest`, `features`, `labels`, `dataset`, `explain`, `cv_radar`, `sample_video` and
    `parse/legacy.py`, plus the parse `--legacy` option.
  - The 2D wall comparison in the visibility evaluation (its result stays in entry 009: F1 0.535 against 0.010).
  - `ml/`, `models/win_*` and `models/ambush_*`.
  - `data/maps/de_mirage.png`, `de_mirage_walls.json` and `data/splits.csv`.
  - The old tick, feature, label and video folders and the 28-feature list in `tracecore.config`.
- **Tests:** `test_api`, `test_features`, `test_ingest`, `test_labels`, `test_splits` and the legacy adapter test
  in `test_parse`. A new test checks that `/health` works and that no old route is left (read from the OpenAPI
  schema, since this FastAPI version keeps included routers as one route object).
- **Dependencies:** `catboost`, `shap`, `orjson` and the optional `opencv` extra. `scipy` stays (callout
  index).
- **Infra:** Caddy now proxies only `/api/*` and `/health`; `MAX_CLIENTS` and the `splits.csv` copy are gone
  from compose and the Dockerfile.
- **README:** status, layout, quick start, the summary section and the API row are updated, and the legacy
  section is removed.
- **Where the old code is:**
  - The last commit with the old code is `b72f530` (master before this branch). It is the starting point for
    the live (P5) and video (P6) prototypes.
  - The planned `legacy-dashboard` tag was not pushed in this session. The commit id is referenced instead.
- **Local data:** the old local folders `data/ticks` (56 MB), `data/features` (294 MB), `data/labels` and
  `data/videos` (142 MB) are git-ignored and no longer used. They were left on disk; they can be deleted by hand.

### 29.5 MVP timing
- **Setup:** Match03 (303 MB, 20 rounds) on the throwaway test API: SQLite, local storage, the job running in
  the API process. The upload was sent through the same `POST /api/v1/demos` the web app uses, because the
  browser tool cannot attach files over 10 MB. The page was then opened in the browser.
- **Results:**

| Step | Seconds |
|---|---|
| Upload (303 MB) | 1.8 |
| Job start (fetch the stored demo) | 2.0 |
| Parse | 19.9 |
| Validate | 1.0 |
| 3D visibility | 1.0 |
| Analytics, win-probability series, store and save | 4.1 |
| First load of stats, win probability, threat, summary, round 1 replay and heatmap | 3.1 |
| **Total, upload to full match page** | **32.9** |

- **Precision:** the job was polled once a second, so the last three stages are timed together.
- **Against the target:** the 3-minute target is met with a wide margin.
- **Production:** it adds the upload to object storage and the Redis worker hand-off; neither was measured
  here.

### 29.6 Results
- **Tests:** 537 passed: 6 new, and 38 removed with the legacy code (569 before). The web build is clean.
- **Exit checks (entry 028.2):**
  - The summary numbers match the stats tables on four matches.
  - No route or import of the legacy code is left.
  - The MVP time is 33 s.

### 29.7 Open
- **LLM provider for the summary:** the owner's choice (or none). The hook and the number guard are in place.
- **Next phase:** P4 models v2: per-map calibration (Ancient, Anubis and Nuke ECE about 0.05), double-kill swings
  and denser threat labels.

---

## Entry 030 — P3e start: AI match report (agent)

**Date:** 2026-12-27  **Type:** STAGE-START + DECISION  **Phase:** P3e  **Branch:** `phase3e-ai-report`

P3d was merged into master as PR #8.

### 30.1 Why
- **Owner request:** use a real LLM, with agent techniques such as retrieval, to write the match report.
- **Fit:** this extends the P3d summary. The template states findings one at a time; a report explains what
  decided the match and what to work on.

### 30.2 Decisions
- **Grounding:** the findings engine and the exact analytics stay the source of truth. The LLM gets read-only
  tools over them (plan §5.4) and never computes a number itself.
- **Retrieval:**
  - It starts as structured queries over stored analytics (team, map, player, kind of finding), across the
    organisation's matches and the pro corpus.
  - A vector index over finding texts is added only if coaches ask questions that structured queries miss.
- **Guard:**
  - Every number in the report must come from a tool result in the same run, and every claim cites rounds.
  - A failing report is retried once, then the template is used.
- **Evaluation before shipping:** a fixed set of matches, scored on number-check pass rate, claim accuracy,
  latency, cost per report, and a blind comparison with the template.
- **Provider:** the owner's choice, asked at the start of this stage. Nothing is built against a provider
  until then.

---

## Entry 031 — P3e: free LLM provider, report agent built

**Date:** 2026-12-27  **Type:** DECISION + CHANGE  **Phase:** P3e  **Branch:** `phase3e-ai-report`

### 31.1 Provider decision
- **Constraint:** the owner's paid AI plan ends in January, and the report must not depend on a paid
  service. A subscription and an API are billed apart anyway, and no frontier API is free.
- **Approach:** one client in `tracecore.insights.llm` speaks the OpenAI-compatible chat API with tool calling, using
  only the standard library. Groq, Gemini, OpenRouter, a local Ollama and any compatible URL work by setting.
- **Default: Groq with `openai/gpt-oss-120b`.** It is an open-weights model, and Groq's docs list tool calling for it.
  Third-party reports put the free tier, cut on 14 December 2026, at about 100 requests a day and 200K tokens a day
  per model. Groq's console is the authority on current limits.
- **Not the default:**
  - Gemini's free tier may use prompts and answers to improve Google's products, which is wrong for a team's private
    matches.
  - OpenRouter's `:free` models allow about 50 requests a day without a top-up.
  - A local model on this laptop (no GPU) would be slow; Ollama stays an option for a machine with a GPU.

### 31.2 Built
- **Agent (`tracecore.insights.report`):**
  - The first message has the result, the rosters and every finding.
  - Tools: `team_stats`, `player_stats`, `round_detail`, `biggest_swings`, `threat_report`, plus `team_history`
    (this organisation's matches or the pro corpus).
  - At most 4 requests may call tools, with 6 tool calls in all, then it must answer. Tool results give rounded,
    readable numbers (percentages as whole numbers), so the model can quote them instead of computing.
- **Guard:**
  - Every number must appear in the context or a tool result of the run, and cited rounds must exist (at least one
    citation, at least 80 words).
  - A failing report is sent back once with the problems listed. If it fails again, the template is used and nothing
    is saved.
- **Quota:**
  - The template summary no longer calls an LLM. Before, a configured provider would have spent a request every
    time a new match was viewed.
  - The report is written only on request: owners and analysts can write it (players get 403), it is saved with the
    match store, and one runs at a time per match.
- **API:** `GET` and `POST /api/v1/matches/{id}/report`. A used-up quota answers 429 with the provider's wait time;
  other provider failures answer 502.
- **Web:** an AI report card under the summary. It renders headings, lists and bold text; `[R5]` citations open the
  replay at that round; a footnote gives the model, time and request count.
- **Evaluation CLI:** `python -m tracecore.insights report`. It records pass rate, requests, seconds and tokens, and
  writes each report beside the template, in random order, for a blind read.

### 31.3 Checks
- **Tests:**
  - `tests/test_report.py`: tools against the Match14 tables, the guard, the agent loop with a scripted model
    (tool call then answer, retry then template, tool budget), provider settings, and the HTTP client against a
    local server (request format, 429 with retry-after, 401, unreachable).
  - The end-to-end test covers the report endpoints: off without a provider, 403 for players, written, saved, read
    back and rewritten.
- **Browser:** a local stand-in provider spoke the same API, so the real client, the agent, the guard, the saving
  and the card ran together. The report for Match03 rendered with working citations, in 2 requests and 1.1 s.
- **Not yet measured:** no real model has run, because that needs the owner's free key in `.env`. The exit checks of
  P3e are still open: pass rate, blind comparison, latency and requests on real matches.


---

## Entry 032 — P3e: Gemini test, free providers surveyed

**Date:** 2026-12-27  **Type:** ISSUE + CHANGE  **Phase:** P3e  **Branch:** `phase3e-ai-report`

### 32.1 Gemini test (the owner's key)
- **Key:** it is valid and lists 75 models.
- **Gemini 4 Neon** (the Pro-plan model): every request hit quota errors named "FreeTier". The key's project has no
  billing, so paid models have no quota. The Pro plan's monthly API credits need billing on the project, with a $5
  prepaid balance, which is not free.
- **Free models:** Gemini 3.8 Flash answered 503 ("high demand"). Hydrogen and Flash-latest timed out after 75-150 s.
- **Changes:** the client now retries 500/502/503/504 twice, report requests allow 8192 tokens (thinking models
  count their reasoning in it), and a cut-off answer fails the check.
- **Decision:** the owner will supply a free Groq key. The project needs a normal free tier, not high limits.

### 32.2 Free providers, December 2026 (from provider docs and third-party trackers; limits change)
| Provider | Free terms | Tool calling | Verdict |
|---|---|---|---|
| Groq | about 100 requests a day on gpt-oss-120b / 20b and Qwen | in Groq's docs | default |
| NVIDIA build.nvidia.com | free for prototyping, about 40 requests a minute, many open models | reported, check per model | preset `nvidia` |
| OpenRouter `:free` | about 50 requests a day (1,000 after a $10 top-up), small set of free models | the `openrouter/free` router picks one that can | preset, default model `openrouter/free` |
| Gemini free tier | Flash-class models; prompts may improve Google's products | yes | overloaded when tested |
| Mistral | free API keys unclear since the Experiment plan changed | — | not added |
| GitHub Models | reported retired in July 2026 | — | not added |
| Cerebras | trial credit with a card | — | not added |
| Local (Ollama) | free | depends on model | slow without a GPU |


---

## Entry 033 — P3e: Groq evaluation and report accuracy

**Date:** 2026-12-28  **Type:** ISSUE + CHANGE  **Phase:** P3e  **Branch:** `phase3e-ai-report`

### 33.1 First runs on Groq (`openai/gpt-oss-120b`)
- **Client fixes:**
  - The first run failed: Groq answered 400 `tool_use_failed`, because gpt-oss calls a tool even when
    `tool_choice` is `none`. The final answer is now asked with no tools on offer, and a rejected tool call is
    turned into that answer.
  - Groq's free plan allows 8,000 tokens a minute and counts the requested output cap in it. The groq preset asks for
    at most 3,000 tokens (`TRACE_LLM_MAX_TOKENS` overrides it). A 429 that says to come back within 60 s is waited
    out, up to 3 times.
  - In the evaluation CLI, a provider error on one match no longer stops the run.
- **Baseline (6 matches, one per map):** 6 of 6 passed the number check, 5.1 s and 4.0 requests a report.
- **Reading the reports against the data found 1 to 3 errors in each:**
  - a number given to the wrong team (G2 got Eternal Fire's "2 of 8 retakes"; theirs was 0 of 6);
  - comparisons nobody computed ("834 more than doubled 444");
  - a round's winner misread ("Vitality took round 1");
  - causes the data does not show ("over-extension", "positioning lapses");
  - stray tags (`[findings]`) and runs of 8-12 citations.

### 33.2 Changes
- **First message:**
  - It now has who won each round, plus one labelled line per team and per player with every stat, including
    deaths not seen coming.
  - The opening duels read as pairs ("won the opening duel in 9 rounds and won 7 of those rounds").
  - The biggest-swing finding says who won the round ("... HEROIC still won it.").
- **Prompt:**
  - each number stays with its team, player and stat;
  - digits, not number words;
  - no comparisons of its own;
  - check the round winners;
  - at most 3 citations a sentence;
  - no guessed causes;
  - call a tool only with the arguments it lists.
- **Check, per sentence:**
  - **Numbers:** every number must be in the data, and number words count as numbers ("twelve" is 12).
  - **Owner:** a number must belong to the sentence's team or player. A sentence is about the players it names,
    else the teams it names and the team of the heading it sits under. A team is checked against the team's own
    lines, not its players'. "vs" and "the opponent" also allow the other team's number.
  - **Comparison words:** "doubled", "twice as" and the like must be words the data itself uses.
  - **Rounds:** cited rounds must exist.
- **Repair:**
  - When at most 3 sentences fail and the rest still passes, those sentences are left out. Otherwise the report is
    sent back once, and the template is the last resort.
  - The left-out sentences are saved with the report, and the web card's footnote counts them.
- **Tidying:**
  - `[ R14 ]`, `[R3-8]` and `[R1, R13]` become `[R14]`, `[R3]–[R8]` and `[R1] [R13]`;
  - other bracket tags go;
  - runs of 4 or more citations shrink.
- **Tool calls:** arguments a tool does not have are ignored, because gpt-oss sent `{"": {}}` and then called again.
  A repeated call gets a pointer to the earlier result.
- **Fact check by the model:**
  - It is opt-in (`TRACE_LLM_VERIFY=1`).
  - A problem counts only when its quote is in the report and its evidence is in the data, word for word. The
    sentence is then left out; the report is not rewritten.
- **CLI:** `--transcripts` writes every request and reply to `<out>/<match>.jsonl`.

### 33.3 Evaluation runs (same 6 matches; errors counted by reading every claim against the data)
| Run | Pipeline | From the model | Retried | Mean s | Requests | Tokens a report | Errors in the reports |
|---|---|---|---|---|---|---|---|
| 1 | numbers and citations only | 6/6 | 0 | 5.1 | 4.0 | 7,700 | 1-3 in each |
| 2 | + labelled facts, ownership check, fact check with a full rewrite | 3/6 | 5 | 91.7 | 4.5 | 18,500 | 6 in the 3 that passed |
| 3 | + false-alarm fixes, sentence drop, fact check off, threat counts in the first message | 6/6 | 0 | 14.0 | 2.2 | 7,800 | 5 in 6 (0.8 a report) |

- **Run 2's fallbacks were mostly false alarms of the new check:**
  - A spaced citation (`[ R14 ]`) was stripped as a tag, so the report "cited no round".
  - "Increase trade kills (16 of 85)" under the Eternal Fire heading was read as a claim about G2, because the
    sentence named G2.
  - The slowdown came from the 8,000 tokens a minute: the fact check and the rewrite doubled the tokens a report.
- **Run 2's fact check:**
  - It ran 5 times. 2 answers could not be read (it hit the 3,000-token cap; one came back empty).
  - Of the 6 problems I checked, 1 was right ("the single eco round was won"; it was 0 of 1). The others said data
    was missing that the findings had.
  - In one report its rewrite brought in an error: an eco record read as an anti-eco record.
- **Run 3's errors:**
  - HEROIC-paiN: "snow's kill ... secured the round" (HEROIC won round 1); "2 deaths not seen coming" (HEROIC had 4);
    "sealed the final four rounds" (paiN won 4 of the last 5).
  - MOUZ-HEROIC: "5 rounds lost after winning the opening duel" (2; 5 is rounds won after losing it); an invented
    "lost 5 rounds after a successful flash".
  - Minor: "from 80%" for a round that was at least 80%; one report repeated its last section.
  - Match14, G2-Eternal Fire, Spirit-MongolZ and Vitality-Astralis had no errors.
  - 3 sentences were left out by the check, each for an opponent's number in a comparison ("461 vs 342"). Their
    numbers were right, so the final check keeps them. Two still carry a claim no check sees: MOUZ's "flash
    advantage" with fewer flashes, and Spirit "forced more trades". The third is only misleading ("only 150 utility
    damage compared with 136").
- **After run 3:**
  - Three of its errors led to the swing wording, the opening-duel pairs and team lines.
  - Saved drafts and reports from all runs (21) were replayed through the final check. It raised no false alarm and
    left out 5 sentences, all wrong:
    - G2's "2 of 8 retakes";
    - Eternal Fire's "utility damage (212)", which is MAJ3R's;
    - MAJ3R's "166" win probability, which is Wicadia's;
    - two "doubled" comparisons.

### 33.4 Quota
- The final live run stopped at Groq's daily limit for `gpt-oss-120b`: 200,000 tokens a day, a rolling window.
  The day's evaluations had used it all.
- At about 7,800 tokens a report, that is about 25 reports a day on the free plan. The API answers 429 with the
  provider's wait time when it is used up.
- **Still to do:** run the 6-match evaluation again once the quota is back, to measure the changes made after run 3.

### 33.5 Checks
- **Tests:** 553 passed, and pyflakes is clean. The web app type-checks.
- **New tests:**
  - tidying;
  - comparison words;
  - numbers given to the wrong team, to a teammate, or under the other team's heading;
  - number words;
  - "vs" sentences and round lists;
  - a failing sentence left out with no extra request;
  - the fact check: drops only what is backed by evidence, unreadable answers, provider errors, on and off;
  - stray tool arguments;
  - the swing wording.

### 33.6 Still open
- **Errors no check sees:**
  - a stat confused within one team (rounds won vs lost after the opening duel);
  - a stat the data does not have;
  - a sequence misread ("the final four rounds").
- **The other P3e exit checks:** a blind read of report versus template by the owner (the files are in
  `data/report_eval_v3/`), and the report card in the browser.


---

## Entry 034 — P4 start: models v2

**Date:** 2026-12-28  **Type:** STAGE-START + DECISION  **Phase:** P4  **Branch:** `phase4-models`

P3e was merged into master as PR #9 (local merge as Bazuka13; GitHub CI is still locked for billing, so the
local suite was the check). Two P3e items stay open: the last live evaluation once Groq's daily quota is back,
and the owner's blind read of report against template.

### 34.1 Where the models stand (entry 027)
- **M1 win probability:** LightGBM v2, test log-loss 0.455 against 0.519 for the alive-count table. ECE is 0.013
  overall, but 0.044-0.053 on Ancient, Anubis and Nuke.
- **M2 threat:** LightGBM v2 on "dies within 5 s", sampled once a second; test PR-AUC 0.370 against 0.197.
- **Open from P3c:**
  - per-map calibration;
  - damage and ambush labels;
  - the lead-time metric;
  - kill swings that merge two kills in the same half second;
  - no model registry.
- **Machine:** 18 CPU cores, 15.6 GB RAM, no NVIDIA GPU. The store has frames at about 10.7 a second.

### 34.2 Plan: five sub-stages
- **P4a: evaluation harness and dense threat labels**
  - **Harness, `tracecore.models.evaluate`:** one place for the split, probability metrics (log-loss, Brier, ECE,
    reliability bins, by map and phase), event metrics, the promotion gate and a registry (`models/registry.json`).
    The event metrics are PR-AUC, precision at a fixed alert rate, lead time before the event and false alerts per
    round, scored on every frame of the test matches.
  - **Threat v3 labels:** dies within 2 s and 5 s, loses 25+ health within 2 s (from frame health, since the store
    has no damage table), and an ambush sub-type for deaths to an attacker the victim had no line to in the last
    second (M3).
  - **Training:** rows at 1 a second, labels from exact event times, evaluated on every frame.
  - **Win model:** a per-map calibration check, with any fix chosen on validation only.
- **P4b: WPA (M8), highlights (M9), mistakes (M10)**
  - **WPA:** credit from the win model per kill, trade, plant and defuse, with kills in the same half second split.
  - **Impact rating:** built on WPA.
  - **Highlights:** moments ranked by swing, clutch state, multi-kills and rarity.
  - **Mistakes:** rules for untraded deaths, isolated deaths, dying with utility unused, and late rotations.
  - These feed the match page, the findings and the AI report.
- **P4c: roles (M7)**
  - Clustering of per-player spatial and event profiles over the corpus (AWPer, entry, lurker, anchor,
    rotator, support).
  - Checked against roles known from public team pages for a sample of players.
- **P4d: TRACE-ST (M5) with heads for threat (M2), site (M4) and trajectory (M6)**
  - A transformer over 10 player tokens and the last 2-3 s of frames, trained on Kaggle's free GPU (the owner's
    account, as for the corpus runs).
  - Baselines: LightGBM for threat and site, constant velocity for trajectories.
  - It ships only where it beats them on the test builds.
- **P4e: ONNX export**
  - Export of the shipped models.
  - An inference path that needs neither LightGBM nor PyTorch on the server.

### 34.3 Decisions
- **Harness location:** it lives in `tracecore.models` (plan §6 said `ml/eval/`). The models and their training
  code are there since P0.
- **Targets:** ECE under 0.03 overall and under 0.05 on every map with 20,000+ test rows.
- **Promotion gate:** a candidate replaces the production model only if it beats it on the test builds in its main
  metric and does not raise ECE by more than 0.005. The registry records both.
- **Split:** unchanged (game build: train below 14141, validation to 14164, test from 14165).

### 34.4 Exit check (plan §11)
Each shipped model beats its baseline on the time-based test, with ECE within target.


---

## Entry 035 — P4a end: evaluation harness, threat v3

**Date:** 2026-12-29  **Type:** STAGE-END + CHANGE  **Phase:** P4a  **Branch:** `phase4-models`

### 35.1 What was built
- **`tracecore.models.evaluate`, the evaluation harness:**
  - Probability metrics: log-loss, Brier, ECE, AUC and reliability bins.
  - Event metrics: PR-AUC, base rate and precision at a fixed alert rate.
  - Slices by map and by round phase.
  - Alerts on every frame. An alert starts when the risk reaches a threshold and ends below 80% of it. Reported:
    the share of deaths an alert came before (within 5 s), the lead time, alerts per round and false alerts per
    round.
  - A per-map calibration check against a simulated noise floor (35.4).
  - The promotion gate and `models/registry.json`, which records each decision and names the production folder.
    The API loads the model that the registry names.
- **Threat v3 (`tracecore.models.threat`):**
  - **Labels** come from exact event times on every frame, before the rows are thinned:
    - `y`: dies within 5 s, the main head.
    - `y2`: dies within 2 s.
    - `dmg2`: loses 25+ health within 2 s, or dies. It is read from frame health, since the store has no
      damage table.
    - `amb`: dies within 5 s to an attacker the player did not have in view at any point in the last second (M3).
  - **New features:**
    - Aim angles: how far each enemy with a line has their crosshair off the player's chest, how many are within
      10 degrees, and the player's own aim at them.
    - The last seconds: enemy sight in the last second, seconds since an enemy last had a line, closing speed of
      the nearest enemy, team and enemy deaths in the last 5 s, and health lost in 5 s.
    - Enemies with a line holding a sniper rifle.
  - **Compatibility:** the v2 features are reproduced exactly (checked against the cached v2 rows). Prediction
    reads the columns the loaded model was trained on, so a v2 model still works.
- **CLI:**
  - `python -m tracecore.models threat train` trains the four heads with their baselines, then applies the gate
    and records the result.
  - `python -m tracecore.models threat dense` runs the every-frame alert evaluation of v2 against v3 and writes
    `models/threat_v3/dense_eval.json`.

### 35.2 Threat results (102 test maps, newest builds; rows at one frame a second)
| Head | Base rate | Logistic | v2 risk re-fitted to the label | **v3** |
|---|---|---|---|---|
| dies within 5 s (PR-AUC) | 0.044 | 0.197 | 0.370 (v2 itself) | **0.385** |
| dies within 2 s | 0.018 | 0.279 | 0.321 | **0.360** |
| 25+ damage within 2 s | 0.027 | 0.305 | 0.341 | **0.395** |
| ambush death within 5 s | 0.013 | 0.083 | 0.127 | **0.217** |

- **Main head:**
  - Log-loss 0.1219 against 0.1242, AUC 0.903 against 0.898, ECE 0.0009 against 0.0009.
  - Precision of the top 5% of alerts 38.6% against 37.5%.
  - No head gained from isotonic calibration on validation.
- **Gate:** passed (PR-AUC better, ECE not worse). v3 is production, and v2 stays in the repo as the previous model.
- **What the new features carry:** 26% of the main head's gain, and 46-49% of the gain of the 2 s heads. The
  most useful are enemy sight in the last second, time since an enemy last had a line, and the enemy's aim
  angle. The ambush head leans on distance, being flashed and time since sight.
- **Every frame** (16.9 million player-frames, 14,126 deaths), at the risk that 5% of validation player-frames
  reach:

  | Model | Warned before | Median lead | Alerts per round | False alerts per round |
  |---|---|---|---|---|
  | v2 | 80.6% | 2.0 s | 27.9 | 19.8 |
  | v3 | 80.8% | 1.9 s | 24.3 | 17.0 |

  At the 15% ring threshold the replay uses, v3 is a little more cautious: it warns before 71.5% of deaths
  (v2 72.5%), with 24.5 false alerts per round (v2 27.5).
- **"Not seen coming":** 10.9% of test deaths had risk under 5% one second before (v2 11.3%), so the 11% in the
  findings and the report stays.
- **Cost:** a whole match scores in 1.4 s and a replay round in 0.14 s. The four heads take 18 MB on disk
  (v2 3.7 MB); ONNX export in P4e.

### 35.3 Win model: per-map calibration
- The P3c issue (ECE 0.044-0.053 on Ancient, Anubis and Nuke) is sampling noise:
  - Those maps have 191-238 test rounds, and every frame of a round shares one outcome.
  - A perfectly calibrated model, simulated with outcomes drawn from its own last-frame chance, gets a median
    ECE of 0.045-0.055 on them.
  - Every map is at or below its median.
- A per-map intercept fitted on half of the validation matches and scored on the other half makes
  validation log-loss worse (0.4556 against 0.4510). The per-map biases do not even agree in sign between
  validation and test (Ancient is -0.034 on validation and +0.042 on test).
- **Decision:** no per-map correction. The check is saved in `models/winprob_v2/meta.json`
  (`calibration_check`), and future win-model training records it.

### 35.4 CHANGE to 34.3
- The per-map target "ECE under 0.05 on every map with 20,000+ rows" is replaced. Each such map is now judged
  against its noise floor: its ECE must be no higher than the 90th percentile of the simulated calibrated ECE.
  A fixed 0.05 would fail a perfect model on maps with about 200 rounds.
- The overall target (ECE under 0.03) is unchanged.

### 35.5 Checked
- Full suite: **561 passed** (8 new).
  - `tests/test_evaluate.py` covers ECE and reliability, slices, alert hysteresis, deaths caught with lead time
    and false alerts, the noise floor telling noise from a real bias, and the gate and registry.
  - `tests/test_threat.py` covers the v3 labels on a hand-made round, aim and history features, saving and
    reading a second head, and a v2-column model predicting on v3 rows.
- Browser (test servers, Vitality-NaVi Nuke):
  - The API reports the v3 model and its test PR-AUC.
  - "Caught off guard" lists 16 of 158 deaths.
  - The replay gets risk for every living player in every frame.

### 35.6 Next
- **P4b:** WPA with kills in the same half second split, highlights and mistakes, all feeding the match page,
  findings and the AI report. The ambush and damage heads can then show in the death report.
- **Still open from P3e:** the live report evaluation once Groq's daily quota is back, and the owner's blind read.


---

## Entry 036 — P4b start: WPA, highlights, mistakes

**Date:** 2026-12-29  **Type:** STAGE-START + DECISION + ISSUE  **Phase:** P4b  **Branch:** `phase4b-wpa`

P4a was merged into master as PR #10: a local merge as Bazuka13, then a push. GitHub CI did not run (the account
is still locked for billing). The workflow's own steps were run on a clean clone of the branch instead and all
passed: tests (70 passed, 20 skipped without demo data), the API import, and the web build on Node 22.

### 36.1 ISSUE: correction to entry 035
Entry 035 says the store has no damage table. That is wrong: every store has `damage.parquet` (attacker,
victim, weapon, hit group, health and armour damage, `health_after`), and the exact analytics already use it.
The `dmg2` threat label read from frame health is still correct, because frame health includes every kind of
damage (falls and the bomb too). This stage uses the damage table for WPA.

### 36.2 Plan
- **M8 WPA and impact, in `tracecore.models.wpa`:**
  - Every kill, damage hit, plant, defuse and explosion gets the change it made to the round win chance. The
    win model scores the state just before the event and the same state with the event applied: the victim
    removed, or the health lowered.
  - Events within the same frame gap (about 0.1 s) are applied one after another, so two kills in the same half
    second each get their own change. This fixes the P3c limit.
  - When a side has nobody left, or after a defuse or explosion, the chance is the round's result.
  - **Credit:**
    - A kill: the change in the killer's team's chance goes 75% to the killer and 25% to the assister when there
      is one (100% to the killer otherwise). The victim takes the change in their own team's chance.
    - Damage goes to the attacker, a plant to the planter and a defuse to the defuser.
    - What no event explains (time passing, movement, the round end) stays with the team as "other".
  - **Impact:** a player's WPA per round, in percentage points of round win chance.
- **M9 highlights, in `tracecore.insights.moments`:** moments scored by WPA, clutches won, quick multi-kills and
  rare kills (no-scope, wallbang, through smoke, while blind, in the air, collateral, knife or zeus, ace), plus
  close defuses.
- **M10 mistakes, in the same module:** rules whose cost is the WPA lost:
  - isolated deaths (no living teammate within 1,000 units, not traded), with the threat model's risk for the
    same spot with a teammate close as a counterfactual;
  - untraded deaths;
  - deaths with 2+ grenades unused;
  - rounds lost from 85%+ ("thrown").
- **Platform:**
  - The swings in the API, the match page and the findings come from WPA.
  - New endpoints serve impact, highlights and mistakes.
  - The match page shows an impact column, highlights and mistakes.
  - The findings and the AI report get impact lines and a moments tool.

### 36.3 Evaluation (plan §5.2)
- **WPA:**
  - Every kill's change agrees with the old swing when the kill is alone in its half second.
  - Kills in the same half second add up to the combined swing.
  - Correlation with round outcomes at the team-match level, compared with kills minus deaths.
  - Split-half stability of impact for corpus players with 6+ maps, compared with kills per round and ADR.
- **Highlights and mistakes:** the plan's measure is human rating. For that, rating sheets go to the owner. On
  the corpus: how often each rule fires, its average cost, and whether isolated deaths cost more than other
  deaths.

### 36.4 Exit check
- Impact is more stable than kills per round and tracks round outcomes better than kills minus deaths.
- Every per-event change is exact (tested on hand-made rounds).
- The match page shows impact, highlights and mistakes for an uploaded demo.


## Entry 037 — P4b complete: WPA, highlights, mistakes

**Date:** 2026-12-30 · **Phase:** P4b · **Type:** STAGE-END + CHANGE + ISSUE

### 37.1 What was built
- **`tracecore.models.wpa`:** credit for every event as planned in 36.2:
  - The win model's frame features were split into `frame_state` and `team_block`. They reproduce the cached
    winprob_v2 rows exactly.
  - Events in the same frame gap are applied in order.
  - Fall and world damage have no attacker. It is scored, but no player gets the credit.
- **`tracecore.insights.moments`:**
  - Highlights: multi-kills and big single kills, rare tags, clutches won, close defuses. At most 2 per round,
    top 10.
  - Mistakes: costed by the win chance lost; one-line texts for each.
- **API:**
  - `GET /matches/{id}/impact` and `GET /matches/{id}/moments`.
  - The swings in `/winprob`, the findings and the report now come from WPA.
  - The replay tables include damage.
- **Match page:**
  - Highlights and Costliest mistakes cards; a click opens the replay just before the moment.
  - Top performers by impact.
  - An Impact column in Players, the default sort.
- **Findings:**
  - The player of the match gives impact.
  - New `costly_mistakes` rule (per team, single mistakes costing 15+ points).
  - New `mistake_pattern` rule (a player doing the same one 3+ times).
- **AI report:**
  - Impact in each player's facts line and in `player_stats`.
  - A `moments` tool.
  - The prompt says that mistakes are moments to review, and that impact describes this match only.
- **CLI:** `python -m tracecore.models wpa evaluate` and `wpa moments`.

### 37.2 CHANGE to 36.2
- **"Untraded deaths" was replaced by "trade not taken":**
  - A teammate had a clear line (line-of-sight bitmask) to the killer within 3 s and did not trade.
  - The old rule flagged 41-45 deaths a match; about half of all pro deaths are untraded.
- **Grenades unused:**
  - Counts only in rounds the team lost.
  - Decoys are not counted.
- **Lost from a lead:**
  - Also needs the team to have gained 20+ points within the round.
  - Without this, a full buy that loses to an eco counted as a throw (Match07 round 1, which started at 98%).
- **Clutches:**
  - A clutch winner's kills from the clutch start count only for the clutch.
  - Found in the browser: on Vitality vs NaVi round 20, one kill had been in both a 2K and the 1v1.

### 37.3 Results (465 maps, `data/model_data/wpa_eval.json`, `moments_eval.json`)
- **Exact per-event changes:**
  - A kill alone in its half second matches the old 0.5 s series swing: correlation 0.941, median difference
    0.0025.
  - Of 1,071 kill pairs under half a second apart, the old series gave both the same swing 50% of the time; WPA
    7.6%.
  - The hand-made rounds in `tests/test_wpa.py` check every change.
- **Stability:**
  - Measured over 200 random split halves of 166 players with 6+ maps (Spearman).
  - Impact 0.29 (90% of splits 0.20-0.38). KPR 0.43, ADR 0.43, K-D per round 0.40, KAST 0.16.
  - KPR beat impact in every one of the 200 splits.
  - By part: kills 0.45, damage 0.55, plants and defuses 0.36, deaths 0.17.
- **Outcomes:**
  - Team-map Pearson with round-win share: impact 0.927, K-D 0.937, ADR 0.846.
  - Paired bootstrap over maps, impact minus K-D: -0.010 (95% CI -0.024 to 0.003).
- **Moments per map:**
  - Highlights (top 10): 7.1 multi-kills, 1.7 clutches, 1.2 single kills, 0.02 close defuses.
  - Mistakes: 19.4 isolated deaths, 18.8 trades not taken, 18.1 deaths with grenades unused, 1.9 rounds lost from
    a lead.
  - Mean cost about 18-19 points for each per-death kind.
- **Isolated deaths:**
  - Isolated deaths that cost 3+ points cost 18.6 on average; other deaths above the same bar cost 18.5 (9,005
    against 39,602).
- **Speed:** WPA for a map takes about 1 s; moments 0.6 s, or 2 s with the threat counterfactual.

### 37.4 ISSUE: exit check
- **Passed:**
  - Exact per-event changes.
  - The match page shows impact, highlights and mistakes for an uploaded demo (checked in the browser on Vitality
    vs NaVi).
- **Failed:**
  - "Impact more stable than KPR".
  - "Tracks outcomes better than K-D".
- **Decision:**
  - Impact stays as a description of one match: who added the round win chance, exact for that match. It is not
    presented or used as a cross-match player rating, and scouting keeps the box-score stats.
  - I did not search for an impact variant that passes (that would be tuning on the test). The parts show where
    the noise is: the death share and the rare large events.
  - A context-neutral rating (in the spirit of EPA vs WPA) is a candidate for P4c or later, with its own
    pre-set check.
- **Second failure:** isolated deaths are not costlier than other deaths. Being alone, as the rule defines it,
  does not show up in win chance, and the mistake rules fire often (about 56 a map). So the mistakes are
  described as moments to review, not proven errors.
- **Human rating:** sheets for 4 test maps are in `data/model_data/rating_*.csv` (rate 1-5 with a comment). The
  plan's real measure for M9 and M10 is the owner's rating; rule thresholds are tuned only after it.

### 37.5 Checked
- 575 tests pass, including new ones:
  - `test_wpa`: hand-made rounds; fall damage; real match.
  - `test_moments`: multi-kills and rare kills; clutch with an earlier kill; the mistake rules; lead lost.
  - Findings and report tests with WPA on Match14.
  - The platform test now covers `/impact` and `/moments`.
- Web type check and build pass.

### 37.6 Next
- Owner: rate the sheets.
- P4c roles (M7).

