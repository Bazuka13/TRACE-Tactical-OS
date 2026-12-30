# TRACE — Platform Plan (v2)

> **Changes:** 2026-12-26: accounts are built in first (Keycloak later, logbook 021); a dedicated
> design and UX phase P8 added after the functional phases, hardening becomes P9 (logbook 025).

> TRACE turns CS2 match data (demo files, VODs and live observer feeds) into
> second-by-second tactical analysis, per-player insight, predictions and
> broadcast-ready visuals, for three kinds of users: **teams and organisations**,
> **broadcasters and streamers**, and **individual players**.

This plan builds on the current codebase. It doesn't start over. It keeps what is
solid (demo ingestion, the spatial feature engine, the replay streaming server, the
canvas radar), removes the academic scaffolding, and grows the project into a
multi-service, multi-tenant platform with a much stronger data and model stack.

---

## 1. Product: who uses TRACE and for what

| Persona | Input | What they get | Live? |
|---|---|---|---|
| **Team / Org (coach, analyst)** | Uploaded `.dem` files (official, scrims, FACEIT), match VODs | Full match breakdown: 2D replay with timeline, per-round story, per-player stats and impact, win-probability graph, threat/ambush moments, mistakes, opponent scouting across many matches, exportable reports, VOD jump-to-moment | Post-match (and live scrim review) |
| **Broadcaster / Streamer** | Live observer/GOTV feed (CS2 Game State Integration), optional delay | Live overlays (win-prob bar, threat alerts, player cards, 2D radar, momentum, "moment" callouts) as OBS/vMix browser sources, a control room to trigger graphics, a public second-screen watch page, chat prediction hooks | **Yes** |
| **Individual player** | Own demos (upload or FACEIT import) | Personal dashboard: impact rating, trend over time, recurring mistakes (dying untraded, isolated pushes, bad utility), positional heatmaps, clip list of key moments | Post-match only |

**A rule to respect:** TRACE never gives live assistance to a player *inside* a
competitive match they are playing. That breaks Valve, FACEIT and tournament rules,
and the game client doesn't expose other players' data anyway. Live features exist
only for observer and broadcast feeds and for scrim review.

### MVP (first shippable product)
"**A team uploads a demo and gets a full match analysis.**" Upload → processing status
→ match page with 2D replay, round timeline, win-probability graph, per-player stats
and impact, threat moments with explanations, and a written match summary.
Live broadcast is the second release.

---

## 2. What happens to the current code

### Keep and evolve
| Current | Becomes |
|---|---|
| `backend/ingest.py` | `tracecore/parse/` — richer per-tick state and events, any map |
| `backend/features.py` | `tracecore/features/` — same ideas (LOS, territory, support graph, kinematics), with LOS switched to real 3D visibility |
| `backend/labels.py` | `tracecore/labels/` — new dense targets (see §5) |
| `backend/train_ambush.py`, `train_win.py`, `explain.py` | `ml/` — GBDT models stay as **baselines** and fast fallbacks; SHAP explanations kept |
| `backend/server.py` replay WebSocket | `services/api` replay endpoint (same protocol, versioned) |
| `backend/cv_radar_engine.py`, `VideoHub.tsx` | starting point for the video pipeline (§7), with color thresholding replaced by a trained detector |
| `backend/universal_tick.py` | the basis of the game-agnostic tick schema |
| `backend/generate_sample_video.py` | repurposed as the **synthetic minimap renderer** that generates CV training data |
| `frontend/src/App.tsx` `drawCanvas` radar | extracted into a reusable `<Radar>` component (WebGL later) |
| `tests/` | kept and expanded |
| `Dockerfile`, compose, Caddy | moved to `infra/`, fixed (see §9) |

### Remove
- **Academic material:** `models/FACULTY_EVALUATION_REPORT.md`, `models/faculty_metrics_summary.json`, `backend/model_training_proof.py`, `backend/build_word_report.py`, `backend/generate_report_visuals.py`, `backend/eda_analysis.py`, `backend/compare_models.py`, `backend/evaluate_test.py` (replaced by the evaluation harness in §6), the `/api/ml/metrics` and `/api/ml/plots` endpoints, and the "Faculty Proof & ML Metrics" button and modal in `App.tsx` (about 60 references).
- **Dev leftovers:** `fake_server.py`, `test_replay_run.py`, `check_frame.py`, `explore.py`, `generate_mock_data.py` (test fixtures replace it), `stream_new_demo.py` (the live service replaces it), `draw_walls.py` plus the hand-drawn `de_mirage_walls.json` (replaced by 3D visibility), `scratch/`, `mirage_walls_preview.png`, `catboost_info/`, `ingest_errors.log`, `deploy_data/`, `make_bundle.py` (replaced by object storage).
- **The old GNN stub:** `gnn_utils.py`, `train_stgnn.py`, `extract_embeddings.py` (replaced by the new deep model in §5).
- **Branding:** every "Esports Tactical OS" or "Tactical OS" string becomes **TRACE**; drop "4 PM matches" and similar wording.
- **Unbacked claims:** README feature claims with no implementation behind them, and the ablation table that contradicts the measured numbers.

Outside the repo, `TRACE_Final_Project_Report.docx` and the `Docs/` guide PDF stay on disk as your personal files. They are not part of the product.

---

## 3. Target architecture

```
                 ┌──────────── Web app (React) ────────────┐   ┌─ Overlay bundle ─┐
                 │ Team workspace · Player · Broadcast CR  │   │ OBS browser src  │
                 └───────────────┬─────────────────────────┘   └───────┬──────────┘
                                 │ REST + WebSocket                    │ WS
        ┌────────────────────────▼──────────────────────────┐  ┌───────▼──────────┐
        │ services/api  (FastAPI)                           │  │ services/live    │
        │ auth · orgs · uploads · matches · replay · stats  │  │ GSI receiver ·   │
        │ reports · scouting                                │  │ live inference · │
        └───────┬──────────────┬───────────────┬────────────┘  │ fan-out          │
                │ jobs         │ SQL           │ files         └──┬───────────────┘
        ┌───────▼──────┐ ┌─────▼─────┐ ┌───────▼──────────┐         │ pub/sub
        │ Redis (queue,│ │ Postgres  │ │ Object storage   │◄────────┘
        │ pub/sub)     │ │ metadata, │ │ (S3 / MinIO):    │
        └───────┬──────┘ │ stats     │ │ demos, VODs,     │
                │        └───────────┘ │ parquet, models  │
        ┌───────▼──────────────────────┴──────────────────┐
        │ services/worker  (pipeline jobs)                │
        │ parse → features → analytics → inference →      │
        │ insights/LLM summary · CV video jobs (GPU)      │
        └─────────────────────────────────────────────────┘
```

### Repository layout (monorepo)
```
TRACE/
  packages/tracecore/     # Python library: parse, features, analytics, inference (no web code)
  services/api/           # FastAPI app
  services/worker/        # job runners (arq/Celery on Redis)
  services/live/          # GSI ingest + live websocket fan-out
  ml/                     # training, evaluation harness, experiment configs
  apps/web/               # React app (team / player / broadcast workspaces)
  apps/overlay/           # tiny, transparent overlay pages for OBS
  infra/                  # docker, compose, caddy, CI
  tests/
  data/                   # gitignored; local dev only
```
The Python package is named `tracecore`, not `trace`, because `trace` is a Python
standard-library module and would cause import conflicts.

### Technology choices
| Concern | Choice | Why |
|---|---|---|
| API | FastAPI (kept) + Pydantic v2 | Already in use; async WebSockets |
| Jobs | Redis + arq (or Celery) | Demo and video processing take minutes and must leave the request path |
| Metadata DB | PostgreSQL (+ SQLAlchemy/Alembic) | Orgs, users, matches, stats, events |
| Analytical store | Parquet in object storage, queried with DuckDB | Already parquet-based; fast per-match scans and cross-match scouting |
| Files | S3-compatible (MinIO locally) | Demos, VODs, features, model artifacts |
| Auth | OIDC provider (Keycloak self-hosted, or Clerk/Auth0) + org roles | Multi-tenant: owner, analyst, player, broadcaster |
| DL training | PyTorch (+ Lightning) | Spatio-temporal models, CV |
| Inference | ONNX Runtime (CPU for live, GPU for batch CV) | Low latency, no PyTorch in the serving image |
| CV | Detector trained on minimap crops (YOLOX / RT-DETR, Apache-licensed; avoid AGPL Ultralytics for commercial use), PaddleOCR for HUD text | See §7 |
| Experiment tracking | MLflow (runs + model registry), DVC for dataset versions | Reproducible models, promotion gates |
| Frontend | React 18 + TS + Vite (kept), React Router, TanStack Query, Zustand, PixiJS for the radar, ECharts for graphs | Split the 2,300- and 2,700-line single files into routes and components |
| LLM narration | A hosted LLM (provider chosen later: a larger model for match reports, a small fast one for live captions), fed **only structured TRACE outputs** | Turns stats and explanations into readable insight; never invents numbers |
| Observability | Structured logs, Prometheus + Grafana, Sentry | Live latency and job failures |

---

## 4. Data foundation

The current dataset is the biggest weakness: 15 Mirage matches and about 37 labelled
ambushes in total. Better models are impossible without fixing this first.

1. **Richer parsing.** Per tick: position (with Z), view angles, velocity, HP,
   armor, helmet, defuse kit, money, equipment value, full inventory, active weapon,
   flashed duration, scoped/ducking/walking. Events: kills (weapon, headshot,
   wallbang, through smoke, flash-assisted, trade), damage, every grenade
   (throw, land, detonate, positions), bomb plant/defuse/explode, round
   start/end/reason, buy-phase purchases.
2. **Two time resolutions.** Stats come from **events** at full 64-tick precision.
   Spatial and model features come from frames at 8–16 Hz (configurable).
3. **Real visibility.** Replace the hand-drawn 2D walls with 3D map geometry
   (awpy's map triangles and visibility checker, built from the game's collision
   meshes). LOS then respects floors, boxes and windows on **every map**. Cache a
   precomputed visibility grid per map so the check stays fast.
4. **All active-duty maps.** Map metadata already exists for 7 maps; add radar
   images and geometry for each. Mirage stays the first-class test map.
5. **Scale up the corpus.** An automated downloader (only from sources whose terms
   allow it, e.g. HLTV-hosted pro demos, FACEIT API demo URLs for users who connect
   their account). Target: **~300 pro matches for v2 and 1,000+ for v3**, across maps,
   with a dataset manifest (match, event, date, map, teams, patch) versioned in DVC.
6. **Leak-free splits.** Split by match, and keep a **time-based test set** (the
   most recent events) so evaluation reflects meta drift, not just unseen matches.
7. **Data quality checks.** The Phase 0 asserts in `ingest.validate` become a
   reusable validation suite that runs on every upload: player count, tick
   continuity, in-bounds positions, round reconstruction sanity.

---

## 5. Analytics and models

The principle: **compute exactly what can be computed, predict only what has to be
predicted.** A large share of the value (stats, trades, utility usage, economy)
needs no model at all and must be exact.

### 5.1 Exact analytics engine (no ML)
- **Per player:** K/D/A, ADR, KAST, HS%, opening duels, trade kills and traded
  deaths, multi-kills, clutches (1vX with result), utility damage, flash assists,
  enemies flashed and duration, smokes and mollies thrown with effectiveness,
  time alive, distance moved, economy (spent, saved, value lost).
- **Per round:** buy type per side (from equipment value), executes and site hits,
  plant/defuse timing, round-end reason, the decisive moment.
- **Per team:** side win rates, pistol and conversion rates, retake success,
  default vs fast-execute tendencies.
- **Spatial:** heatmaps per player/side/phase, common positions per round phase,
  utility landing clusters.
- **Scouting (across matches):** an opponent's site preferences, setups by economy,
  AWP positions, common utility lineups, player roles.

### 5.2 Predictive models

| # | Task | Target | Model (candidate → baseline) | Main metrics | Product use |
|---|---|---|---|---|---|
| M1 | **Round win probability** | P(T wins round), every frame | GBDT on rich state (alive, HP sums, equipment value, utility left, bomb state/time, kits, positions) → current LightGBM | Log-loss, Brier, ECE by round phase | Win-prob graph, broadcast bar |
| M2 | **Player threat / death risk** (replaces the "ambush" label) | P(player dies / takes ≥X dmg within 2s, 5s), **every frame** (dense, no subsampling) | Spatio-temporal transformer (M5 head) → GBDT on the 28 features | PR-AUC, Brier, lead-time to event | Threat alerts, danger heatmap |
| M3 | **Ambush / unseen-attacker event** | The existing rule label, kept as a sub-type of M2 events | Same head, event-typed | PR-AUC per type | "Ambush" callouts |
| M4 | **Site / execute prediction** | Where the bomb is planted (A/B/none), predicted from mid-round | M5 head → GBDT on centroids and utility | Accuracy vs time-before-plant | Broadcast "TRACE predicts B" |
| M5 | **TRACE-ST (core deep model)** | Multi-task: M2, M4, M6 + kill-in-horizon | Transformer over 10 player tokens × last 2–3 s of frames, plus map-context embedding (radar CNN features + visibility), heads per task | Per-head metrics vs GBDT baselines | Shared backbone for live and batch |
| M6 | **Trajectory forecast** | Each player's position 1/2/3 s ahead | M5 head (multi-modal, a few modes) → constant-velocity baseline | ADE/FDE in game units, miss rate | "Ghost paths" on radar, rotation detection |
| M7 | **Role detection** | AWPer / entry / lurker / anchor / rotator / support | Clustering on per-player spatial + event profiles (with optional label refinement) | Agreement with known roles | Player cards, scouting |
| M8 | **Impact rating (WPA)** | Win-probability added by each kill, death, trade, plant, utility | Derived from M1 (no extra model) | Correlation with round outcomes, stability | Per-match impact, MVP, highlight ranking (P4b: not yet a cross-match rating; less stable than KPR, see LOGBOOK 037) |
| M9 | **Moment / highlight scoring** | Ranks moments by WP swing, clutch state, multi-kills, rarity | Rule + model blend on M1/M8 outputs | Human rating of top-N | Broadcast callouts, auto clip list |
| M10 | **Mistake detection** | Isolated deaths, trades not taken, dying with utility unused, rounds lost from a lead (P4b); poor spacing, overpeeks later | Rules on analytics + M2 counterfactuals | Coach review precision | Player dashboard, coach report |

**Why deep learning here:** threat, trajectory and site prediction are inherently
about *interactions between 10 players over time*. A set/sequence model sees that
directly, while per-row GBDT only sees hand-made summaries. GBDTs stay as
baselines, as a fallback for low-power deployments, and wherever they still win in
evaluation. **A deep model ships only if it beats its baseline on the held-out test set.**

### 5.3 Explanations and insights
- GBDT models: SHAP (kept), mapped to plain-language reasons (the `HUMAN` table, extended).
- TRACE-ST: attention over players and time ("who drives this threat") plus
  counterfactuals ("if P3 had a teammate within 800u, risk drops 41% → 18%").
- **Insight layer:** a rules engine produces structured findings (e.g. "lost 6/8
  rounds where the B anchor was isolated after 0:45"). The LLM only phrases and
  prioritises those findings in match reports, coach notes and live captions. Every
  sentence links back to the rounds and ticks behind it.

### 5.4 AI match report (agent, P3e)
- **What it adds:** the template summary (P3d) states findings one by one. The agent writes a coach-style
  report: what decided the match, why, and what to work on, with evidence for each claim.
- **Source of truth:** the findings engine, the exact analytics and the models. The LLM never reads raw demo
  data and never computes a number itself.
- **Tools the agent can call (read-only, limited to the user's organisation):**
  - this match's findings, team and player stats, one round in detail (buys, kills, plants, win-probability
    curve), the biggest swings and the threat report;
  - retrieval over past matches: the organisation's own matches and the pro corpus, by team, map, player or
    kind of finding ("how often do they lose retakes on B?"). It uses structured queries over the stored
    analytics first. A vector index over finding texts is added only if those queries miss what coaches ask.
- **Accuracy guard:**
  - Every number in the report must appear in a tool result from this run, with the team or player the data
    gives it to. Every claim cites its rounds, which become links in the web app.
  - A sentence that fails is left out when the rest still makes a report; otherwise the report is retried once,
    then falls back to the template.
  - An optional fact-check request by the model (off by default: on the free model it flagged mostly correct
    claims; logbook entry 033).
- **Measured before it ships, on a fixed set of matches:**
  - number-check pass rate and claim accuracy, checked automatically against the stats;
  - time to first word and to the full report, and cost per report;
  - a blind comparison with the template summary.
- **Privacy and cost:**
  - Nothing is sent to a provider unless the organisation turns the report on.
  - Reports are cached per match and model version.
  - A larger model writes reports; a small, fast one is kept for live captions (P5).

---

## 6. Evaluation (replaces the "proof" scripts)

A single harness, `tracecore.models.evaluate` (built in P4a; it sits next to the models rather than in
`ml/eval/`), run on every model change:
- **Splits:** match-disjoint train/val, plus a **time-based test** on the newest
  events; the test set is reported, never tuned on.
- **Probabilities (M1–M4):** log-loss, Brier, ECE, reliability plots, metrics by
  round phase and by map. Compare against a trivial baseline (alive-count lookup
  for M1, base rate for M2).
- **Events (M2/M3):** PR-AUC, precision at fixed alert rate, **lead time** (how many
  seconds before the event the alert fires), false alerts per round (what matters
  on a broadcast).
- **Trajectories (M6):** ADE/FDE in game units vs the constant-velocity baseline.
- **CV (§7):** detection mAP, mean position error in game units vs demo ground
  truth, ID-switch rate, HUD OCR accuracy.
- **System:** end-to-end live latency (GSI in → overlay update; target p95 < 250 ms),
  worker throughput (demo → analysis; target < 3 min per match), WebSocket fan-out load.
- **Insights:** a small human-rated set (analyst checks that top findings are correct and useful).
- **Promotion gate:** a model moves to "production" only if it beats the current production model on
  its main test metric and does not raise ECE by more than 0.005. Until MLflow arrives (P9) the registry
  is `models/registry.json`, which records every decision and which folder is in production.
- **Calibration targets:** ECE under 0.03 overall; on each map, no worse than the 90th percentile of what
  a perfectly calibrated model gets with the same rounds (a simulated noise floor, since every frame of a
  round shares one outcome).

---

## 7. Video and computer vision pipeline

Demos are always the preferred source because they are exact. Video exists for
(a) teams that only have VODs, (b) syncing VOD footage to the analysis, and (c) later,
games without demo files.

1. **Minimap detector.** Train a small detector (YOLOX / RT-DETR class) for player
   icons (team, alive/dead, bomb carrier, view cone) on the radar crop.
   - **Synthetic data:** render radar frames from demo ticks (exact positions are
     known), with HUD styles, scaling, compression and blur augmentation. This
     builds on `generate_sample_video.py`.
   - **Auto-labelled real data:** for pro matches with both VOD and demo, align them
     (round timer OCR + kill-feed matching) and project demo positions onto the
     video minimap. This yields thousands of real labelled frames with no manual work.
2. **Tracking.** ByteTrack-style association plus team constraints (5 per side) replaces the greedy matcher.
3. **Calibration.** Automatic minimap localisation and radar-to-map homography
   (feature matching against the radar image) replaces manual ROI dragging; manual
   remains as an override.
4. **HUD reading.** OCR for round timer, score, player HP/money/names; kill-feed
   parsing into kill events.
5. **Output.** The same tick and event schema as the demo pipeline, flagged with a
   **lower-fidelity** confidence level; features that cannot be observed (e.g. exact
   yaw) are marked missing, never filled with constants as `cv_radar_engine.py` does today.
6. **VOD ↔ analysis sync.** Every event in the analysis gets a VOD timestamp, so
   clicking a kill or threat moment jumps the video there (this extends the current
   "Pathway 3" sync).

---

## 8. Live and broadcast

1. **Live source:** CS2 Game State Integration from an **observer / GOTV client**,
   which exposes all players' positions, health, weapons, bomb and round state.
   `services/live` receives it, normalises it to the tick schema, runs ONNX models
   (M1, M2, M4, M6), and publishes to Redis channels per broadcast session.
   (Stretch goal: ingest GOTV+ broadcast fragments for fuller data.)
2. **Broadcast delay:** a per-session delay buffer so overlays match a delayed stream.
3. **Overlays:** transparent pages in `apps/overlay` (win-prob bar, player cards,
   threat alert, mini radar, momentum graph, "TRACE predicts" card), added to OBS or
   vMix as **browser sources** with a session token, then streamed to Twitch, YouTube,
   Kick or anywhere the broadcaster's software already sends. TRACE doesn't re-host video.
4. **Control room:** the broadcaster chooses which graphics are live, approves
   callouts before they show, and sets thresholds (e.g. only show threat alerts above 70%).
5. **Audience engagement:** a public second-screen watch page (live radar plus
   predictions), Twitch chat integration for prediction prompts, and later a Twitch
   Extension.
6. **Replay mode:** the existing round replay WebSocket stays for post-match and
   desk-analysis segments.

---

## 9. Platform backend, security and deployment

- **Multi-tenancy:** organisations → teams → members with roles (owner, analyst,
  player, broadcaster). Every match, upload and report belongs to an org; access is
  checked on every query. Players can be linked to their Steam/FACEIT identity.
- **Upload flow:** pre-signed upload to object storage → job queued → status via
  WebSocket → match ready. Size limits, type sniffing, antivirus scan for video.
- **Fixes to current issues:**
  - `/api/demos/process` accepts arbitrary filesystem paths → only object-storage
    keys owned by the caller.
  - Uploads have no size limit → enforced limits and streaming upload.
  - CORS defaults to `*` → explicit origins.
  - Caddy only proxies `/ws`, `/matches` and `/health` → route the full API.
  - The serving image lacks OpenCV → CV runs in its own GPU worker image.
  - The local `.git` holds 4.9 GB of loose objects → `git gc`, keep large data
    out of git (DVC + storage).
- **API:** versioned `/api/v1/...`, OpenAPI docs, API keys for org integrations.
- **Deployment:** Docker Compose for one-box deployments (API, worker, live,
  Postgres, Redis, MinIO, Caddy); a GPU worker optional. Kubernetes only when load
  needs it.
- **CI/CD:** GitHub Actions: lint, type-check, unit + parser golden tests, eval
  harness smoke run, container build.
- **Privacy:** player data (SteamIDs, names) is org-scoped; deletion on request;
  terms for data sources respected.

---

## 10. Frontend rebuild

Split the two single files into a routed app with shared components:
- **Shared:** `<Radar>` (from `drawCanvas`, moved to PixiJS/WebGL), `<Timeline>`,
  `<WinProbChart>`, `<PlayerCard>`, `<KillFeed>`, `<ThreatPanel>`, `<VideoSync>`.
- **Team workspace:** match library, upload and status, match page (overview →
  rounds → replay → players → insights), player profile, opponent scouting, reports (PDF/share link).
- **Player workspace:** dashboard, trends, mistakes with clips, heatmaps, account linking.
- **Broadcast workspace:** session setup (GSI config download already exists),
  control room, overlay builder, preview.
- **Design:** one TRACE design system (tokens, dark theme), responsive, accessible
  colour scales for threat and teams.

Until the product works end to end, the frontend stays **functional**: clear, consistent and usable,
but with no visual polish work. The real design work is its own phase (§10.1, P8) once the main logic
of every workspace is finished.

### 10.1 Design and UX overhaul (P8)

**When:** after P3–P7 work end to end (team, player and broadcast features, models, live). Designing
earlier would mean redesigning screens whose content still changes.

**Goal:** a website and app that look and feel like nothing else in esports analytics: distinctive,
interactive, fast, and easy to use for analysts, players and casters. Not a generic template and not
"AI slop".

**1. Research first (before any pixel).**
- Study how strong products and sites are designed: Framer sites and templates, Awwwards, Godly,
  Siteinspire, Land-book, Mobbin and Refero (real app flows), product sites such as Linear, Vercel,
  Stripe, Raycast, Arc, Figma, Notion; data and editorial work such as Observable, The Pudding,
  FT and Bloomberg graphics; esports products (HLTV, Leetify, Scope.gg, FACEIT) and broadcast
  graphics (BLAST, PGL, ESL) for what our users already know.
- For each reference, write down what works and why (layout, type, motion, interaction, density),
  not just screenshots.
- Output: a moodboard and two or three written design directions; the owner picks one before the
  design system is built.

**2. Rules: what TRACE will not look like.**
- No purple/blue "AI" gradients, gradient text, glowing blobs, glassmorphism by default, neon
  outlines or noise backgrounds used as decoration.
- No generic hero ("Unlock the power of..."), no grid of identical feature cards with icons, no stock
  3D shapes, no emoji as icons, no unedited component-library look (shadcn/Material defaults).
- No animation for its own sake: no floating or bouncing elements, no scroll-jacking, no
  auto-playing carousels, no parallax gimmicks, no long entrance animations that delay content.

**3. Rules: what TRACE will look and feel like.**
- **Identity from the game itself:** radar views, map callouts, tactical lines and broadcast language;
  a typography-led layout with a defined type scale; a restrained palette where team colours (T/CT)
  and threat are the only strong colours; real data instead of placeholder illustrations.
- **Motion with a purpose:** motion explains a change of state (scrubbing a replay, moving between
  rounds, opening a player, a stat updating live). Short (about 150–300 ms), eased, interruptible;
  `prefers-reduced-motion` always respected. The interactive pieces (replay, timeline, win-probability
  graph, heatmaps, map views) are where the "wow" comes from, not decoration.
- **UX rules:** Nielsen's heuristics; clear information hierarchy (overview, then detail); one primary
  action per screen; designed empty, loading (skeletons), error and first-run states; keyboard-first for
  analysts (shortcuts, command palette); fast perceived performance; consistent components and wording.
- **Accessibility:** WCAG 2.2 AA (contrast, focus states, keyboard, screen-reader labels),
  colour-blind-safe team and threat scales, readable at broadcast distance for overlays.
- **Responsive:** desktop-first for analysis, fully usable on tablets and phones (players checking
  their stats, casters on the move).

**4. Deliverables.**
- Design system: tokens (colour, type, spacing, radius, elevation, motion), components, documented
  in Storybook; no hard-coded colours or sizes in pages.
- Designs or code prototypes for every page; then the implementation: public website (landing,
  features, pricing if commercial, docs), team app, player app, broadcast control room and overlays.
- Visual regression tests (Playwright screenshots) so the design does not drift.

**5. Exit check.**
- The owner approves the chosen direction and the finished pages.
- 3–5 real users (an analyst, a player, a caster) finish set tasks (upload a demo, find why a round
  was lost, scout an opponent, set up an overlay) without help; issues found are fixed.
- Lighthouse accessibility 95+ on every page; no reduced-motion violations; every colour and size
  comes from tokens.

---

## 11. Phased roadmap

Each phase ends with something usable and a clear exit check.

| Phase | Scope | Exit criteria |
|---|---|---|
| **P0 — Clean & rebrand** (≈1 wk) | Commit or discard the uncommitted files; remove everything in §2 "Remove"; rename to TRACE everywhere; new README; restructure into the monorepo layout; fix Caddy routing and the path/size security issues; `git gc`; CI with existing tests | Repo is TRACE-only, CI green, app still runs the current replay end to end |
| **P1 — Data foundation** (≈2–3 wks) | Rich parser, 3D visibility, all maps, event model, validation suite, Postgres + storage schema, worker queue, corpus downloader; ingest ~300 matches | 300+ matches processed automatically, validation report clean, parser golden tests |
| **P2 — Exact analytics** (≈2 wks) | §5.1 stats, round reconstruction, economy, trades, utility, heatmaps, scouting queries | Stats match a trusted reference (e.g. scoreboard/HLTV) on sampled matches |
| **P3 — Platform + Team app MVP** (≈3–4 wks) | Auth, orgs, upload flow, API v1, frontend rebuild for the team workspace, M1 retrained on the new data, existing threat model on new features, LLM match summary | **MVP:** a team uploads a demo and gets the full match page in < 3 min |
| **P3e — AI match report** (≈1–2 wks) | Agent with read-only tools over the match data and retrieval over past matches (§5.4), number and citation guard, streaming report on the match page, evaluation on a fixed match set | Every number in the report is backed by a tool result; it beats the template in a blind read; latency and cost per report measured |
| **P4 — Models v2** (≈3–4 wks, overlaps P3) | Dense labels, evaluation harness, TRACE-ST multi-task (M2/M4/M6), WPA (M8), roles (M7), highlights (M9), mistakes (M10), ONNX export | Each shipped model beats its baseline on time-based test; calibration ECE within target |
| **P5 — Live & broadcast** (≈3 wks) | `services/live`, GSI from observer, delay buffer, overlays, control room, watch page | A live (or simulated live from demo) match drives overlays in OBS at p95 < 250 ms |
| **P6 — Video CV v2** (≈4 wks, GPU) | Synthetic renderer, auto-labelling via demo–VOD alignment, detector, tracker, auto-calibration, HUD OCR, VOD sync | Position error and ID-switch targets met on held-out VODs; VOD-only upload produces analysis |
| **P7 — Player product** (≈2–3 wks) | FACEIT import, personal dashboard, trends, mistake clips | A player links an account and sees analysis of their recent matches |
| **P8 — Design & UX overhaul** (≈4–6 wks) | Design research (Framer, Awwwards, product and data-viz references), design direction, design system and Storybook, redesign of the website and every workspace, motion and interaction, accessibility, usability tests (§10.1) | Owner approves the direction and the pages; test users finish the key tasks unaided; Lighthouse accessibility 95+ |
| **P9 — Hardening & scale** (ongoing) | Observability, load tests, backups, billing/plans if commercial, Twitch Extension, second game research | SLOs defined and monitored |

Suggested order of execution: **P0 → P1 → P2 → P3 (MVP)**, with P4 starting once P1
data exists, then **P5**, **P6**, **P7**, and **P8** (design) once the main logic of every
workspace works end to end. Until P8, the frontend is kept functional rather than polished.

---

## 12. Open decisions (defaults assumed until changed)

| Decision | Default in this plan |
|---|---|
| LLM provider (P3e report, P5 captions) | A free tier through one OpenAI-compatible client: Groq (`openai/gpt-oss-120b`) by default; Gemini, OpenRouter, a local Ollama or any compatible URL by setting. No paid provider |
| Games | CS2 only; keep the schema game-agnostic |
| Hosting | Single server with Docker Compose first; a GPU (local or rented) for CV and DL training |
| Auth | Self-hosted Keycloak (no per-user cost) |
| Commercial use | Plan as commercial-ready: Apache/MIT-licensed models and libraries only |
| Demo sources | Only sources whose terms allow automated download, plus user uploads |
| Repo | Rename GitHub repo `TRACE-Tactical-OS` → `TRACE` (GitHub keeps redirects) |
