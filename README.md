# NRW Command — Water Loss & Leak Prioritization Command Platform

NSUCEC NeuraHack 2026 Final. Decision support for a city water utility control room (think Dhaka WASA):
it fuses DMA meter data, pressure feeds, work orders and citizen reports (Bangla, English, Banglish) into
one ranked investigation queue, explains every recommendation with evidence, keeps a human in charge of
every case, and stays honest when feeds go stale or a model fails.

> All data is synthetic. The system recommends; humans decide. It never controls valves, changes billing, or issues theft verdicts.

---

## Quick start

**Prerequisites:** Docker 24+ with Compose v2. The organizer `Data_Pack/` must be at `problem-set/data/Data_Pack/`.

```bash
cp .env.example .env            # optional; defaults work
docker compose up --build       # UI http://localhost:3000 · API http://localhost:8000/docs
```

Confirm health: `curl http://localhost:8000/health` → `"status": "ok"`. The starter data loads automatically on first start.

**Without Docker** (two terminals, Python 3.12 + Node 22):
```bash
./run-backend.sh     # creates venv, installs pinned deps, runs uvicorn on :8000
./run-frontend.sh    # npm install, runs Next.js on :3000
```

**Tests:** `cd code/backend && .venv/bin/pytest -q`
**Load test:** `code/backend/.venv/bin/python scripts/loadtest.py --users 50 --seconds 30` → `docs/loadtest/`

---

## Deployment (Render)

Live: https://nrw-frontend.onrender.com (API: https://nrw-backend-d357.onrender.com). Free instances sleep when idle, so the first load can take about a minute.

Every push to `main` runs `.github/workflows/deploy.yml`. The workflow runs the backend tests and the frontend build. If both pass, it triggers the Render deploy hooks.

One-time setup:
1. On Render, choose New > Blueprint and select this repo. `render.yaml` creates `nrw-backend` and `nrw-frontend` (Docker, free plan, auto-deploy off).
2. When prompted, set `CORS_ORIGINS` on the backend to the frontend URL. Set `NEXT_PUBLIC_API_URL` on the frontend to the backend URL, for example `https://nrw-backend-d357.onrender.com`.
3. Copy each service's Deploy Hook URL (Settings > Deploy Hook) into the GitHub repo secrets `RENDER_DEPLOY_HOOK_BACKEND` and `RENDER_DEPLOY_HOOK_FRONTEND`.

The Data_Pack is baked into the backend image. The free plan has no persistent disk, so SQLite state (cases, ingested batches) resets on each deploy or restart. The engine rebuilds from the Data_Pack baseline. Free services sleep after 15 minutes idle, and the first request takes about a minute to wake them.

Keep-alive with UptimeRobot (free plan, 5-minute checks):
1. Add an HTTP(s) monitor for `https://nrw-backend-d357.onrender.com/health`. The route answers both GET and HEAD.
2. Add a second HTTP(s) monitor for `https://nrw-frontend.onrender.com/`.

Render's free plan includes 750 instance hours a month per workspace. Two services kept awake use about 48 hours a day, so the allowance lasts about 15 days. Pause the monitors after judging.

## Architecture

```mermaid
flowchart LR
  subgraph Ingest
    F[CSV / JSON feeds<br/>samples + scenario batches] --> V[Schema validation<br/>jsonschema + DMA/timestamp checks]
    V -- invalid --> R[(rejects table<br/>+ event log)]
    V -- valid --> DB[(SQLite<br/>records · cases · audit · snapshots)]
  end
  subgraph Intelligence["Intelligence roles (model/roles/*)"]
    T[Temporal / NRW anomaly]
    H[Hydraulic / stress]
    C[Citizen reports NLP]
    I[Impact]
  end
  DB -->|state, ground_truth_tag removed| T & H & C & I
  T & H & C & I -->|signals, timeout per role| FU[Fusion + ranking policy<br/>model/fusion.py]
  FU -->|queue snapshot| API[FastAPI]
  FU -. fails .-> FB[Fallback ranker or last good snapshot<br/>all items review_required]
  FB --> API
  API --> UI[Next.js operator app<br/>queue · case · health]
  UI -->|assign / ack / escalate / close| API --> DB
  API --> M[/health · /metrics Prometheus · JSON event log/]
```

| Layer | Where | Notes |
|-------|-------|-------|
| Ingest | `code/backend/app/ingest.py` | Coerces CSV strings to schema types, splits `a\|b` flags, treats literal `null` as missing, validates with the Data_Pack JSON schemas, checks DMA ids and timestamps, rejects + logs bad rows |
| Storage | `code/backend/app/db.py` | SQLite (stdlib). Generated history never overwrites original rows |
| Orchestration | `code/backend/app/pipeline.py` | Loads roles by name (`ROLES` env), runs each with a timeout and a shape check, then fusion; degrades safely |
| Cases | `code/backend/app/cases.py` | Work orders are cases. Status machine from the schema enum, audit row per change, crew capacity check, review gate |
| Scenarios | `code/backend/app/batches.py` | Scenario files A–E and the invalid feed as separate incoming batches, each with a before/after diff |
| Observability | `code/backend/app/obs.py` | JSON logs with PII redaction, in-memory event tail, Prometheus counters/histograms |
| Intelligence | `engine/nrw_engine/` | Owned by the ML team: 4 roles (temporal, hydraulic, reports, impact), policy fusion, fallback ranker, generated history. Docs in `engine/docs/` |
| Engine adapter | `code/backend/app/engine_adapter.py` | Feeds the engine the same data the backend stores (starter, batches, uploads, case status changes) and maps its queue to the UI contract. No scoring. Replays persisted state after a restart |
| Mock / plug-ins | `model/mock/` | `USE_MOCK=1` uses static fixtures; `ENGINE=` (empty) loads plug-in role modules per `docs/INTERFACE.md` |
| UI | `code/frontend/` | Next.js 15, Tailwind 4, shadcn/ui, IBM Plex + Noto Sans Bengali |

### Resilience behaviour

| Condition | Behaviour | How to demo |
|-----------|-----------|-------------|
| One role down | Remaining roles fused; `ROLE GAP` shown; gap listed per item | Ops controls → *Reports role down* |
| Model (fusion) unavailable | Fallback ranker if provided, else last good snapshot; every item `review_required`; red banner | Ops controls → *Model unavailable* |
| DB issue | Queue served from in-memory snapshot; UI read-only banner; writes return 503 | Ops controls → *Database down* |
| Invalid ingest | Row rejected with reasons, logged, visible on System Health | Ops controls → *Invalid feed* |
| Low confidence / review required | Assign disabled until coordinator ticks "I reviewed the evidence"; no auto-dispatch exists | Select a red queue item |
| Stale / offline feed (Scenario C) | Per-DMA `DEGRADED` state, last-live time shown, last readings kept with original timestamps | Ops controls → batch *C* |

---

## Operator app

| Page | For | What it shows |
|------|-----|---------------|
| Command Center `/` | Coordinator (default), crew lead ("My jobs") | Crew availability, colour-coded ranked queue with per-role factor bars, selected item: signals agree/disagree, fusion rule, next step, assign verifier; monitoring after repair |
| Case `/dma/{id}` | All | Confidence banner with caveats, workflow (detected → assigned → acknowledged → resolved/escalated), evidence card per role, fusion table with weights, alternatives considered, Bangla/English alert, audit history + CSV export |
| System Health `/health` | Analyst / ops | Service and role status, pressure feed by DMA, ingest accepted/rejected/generated + reject reasons, load-test results, validation, live event log |
| Map `/map` | All | DMA polygons / centroids coloured by queue state, critical sites, located reports |
| Methodology `/about` | Judges | Architecture, roles, responsible-design note, data note, known false positives |

Card colours: **red** = needs human review / down / rejected, **yellow** = degraded data or medium-low confidence, **green** = safe / free / resolved.

---

## API

Interactive docs at `http://localhost:8000/docs`.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Component health, ranker mode, role status, versions |
| GET | `/metrics` | Prometheus metrics |
| GET | `/queue` | Ranked queue snapshot (works when DB is down) |
| POST | `/queue/refresh` | Re-run roles + fusion |
| GET | `/dmas`, `/feeds` | DMA master, sensor feed status |
| GET | `/dma/{id}` | Everything for one DMA: metrics, reports, feeds, cases, signals per role, queue item |
| GET/POST | `/cases` | List / create a case for a DMA |
| GET | `/cases/{id}` | Case + audit history |
| POST | `/cases/{id}/transition` | `assign` · `acknowledge` · `escalate` · `close` · `reopen` · `note` |
| GET | `/crews` | Crews with active job counts |
| GET | `/audit/export?fmt=csv\|json` | Full audit export |
| POST | `/ingest/{entity}` | Upload a CSV/JSON file for any schema entity |
| GET | `/ingest/summary`, `/ingest/rejects` | Accepted/rejected counts, reject reasons |
| GET | `/batches` · POST `/batches/{A..E\|INVALID}/ingest` | Scenario batches |
| POST | `/ops/roles/{name}`, `/ops/fusion`, `/ops/db` | Failure toggles for the resilience demo |
| POST | `/ops/reset` | Back to the starter baseline |
| GET | `/ops/events`, `/ops/loadtest`, `/ops/validation` | Event tail, load-test report, validation numbers |

**Scenario replay from the CLI:** `code/backend/.venv/bin/python scripts/replay.py B` (any of `A`–`E`, `INVALID`, `reset`, `list`, or `ingest <entity> <file>`), or `curl -X POST localhost:8000/batches/B/ingest`.

---

## Load test

`GET /queue`, 50 concurrent users, 30 s, demo mode (single uvicorn worker without `--reload`, production frontend build) on a laptop CPU. The `fusion_runs_total` counter stayed at 1 for the whole run: every request was served from the cached snapshot. Full report: `docs/loadtest/results.md`.

| p50 | p95 | p99 | Errors | Throughput |
|-----|-----|-----|--------|------------|
| 127.1 ms | 547.3 ms | 1037.5 ms | 0 (0.0%) | 262.7 req/s (7881 requests) |

Measured with the real engine on. Each `/queue` response is about 40 KB (per-role evidence, alerts in three languages), so the
snapshot is JSON-encoded once per ranking and the cached bytes are served to every poll. Ranking itself happens only when data
or switches change, never per request. With 50 closed-loop clients the single worker is CPU-saturated, so client latency is
mostly queueing. Run in Docker on the dev laptop,
client on the same machine. More workers would need a shared snapshot store (Redis); see Limitations.

---

## Sources & licenses

| Item | Source | License |
|------|--------|---------|
| Data_Pack (schemas, samples, scenarios) | NSUCEC NeuraHack 2026 organizers | Competition use; synthetic |
| FastAPI, Uvicorn, Pydantic | PyPI | MIT / BSD-3 |
| pandas, NumPy, SciPy, scikit-learn | PyPI | BSD-3 |
| jsonschema | PyPI | MIT |
| prometheus_client | PyPI | Apache-2.0 |
| httpx, pytest, python-multipart | PyPI | BSD-3 / MIT / Apache-2.0 |
| Next.js, React | npm | MIT |
| Tailwind CSS, shadcn/ui, Base UI, lucide-react, sonner | npm | MIT / ISC |
| Leaflet, react-leaflet | npm | BSD-2 / Hippocratic-2.1 |
| Map tiles | OpenStreetMap | ODbL (attribution shown on map) |
| IBM Plex Sans/Mono, Noto Sans Bengali | Google Fonts | SIL OFL 1.1 |
| rapidfuzz (engine landmark matching) | PyPI | MIT |
| nrw_engine (intelligence) | Written by the team in this repo (`engine/`) | Team's own |
| ML models / external APIs | None: the engine is rules + robust statistics on the Data_Pack and generated history | |

No LLM API is called by the platform at present. No API keys are required; any future keys go in `.env` only.

---

## Team

| Member | Role |
|--------|------|
| Saif uz Zaman | Developer — backend, frontend, integration, deployment, docs |
| [ML teammate 1] | Intelligence roles, generated history, data note |
| [ML teammate 2] | Intelligence roles, fusion policy, validation |

## Limitations

- Single-node SQLite and an in-memory snapshot: fine for a control-room demo, not for multi-instance deployment.
- No authentication; the role selector is a UI mode.
- Starter data covers a few days; baselines rely on generated history (see the data note).
- Map polygons exist for only 2 of 8 DMAs.

## Future work

Postgres + auth, SSE push instead of polling, Grafana dashboards on `/metrics`, rainfall context, crew scheduling.
