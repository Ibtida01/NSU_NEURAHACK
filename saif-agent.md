# saif-agent.md — Developer context log (Saif)

Shared context file for the team and our coding agents. Each teammate keeps their own
`<name>-agent.md`. Read all of them before starting work. This file is committed (not gitignored).

## Who / role
- **Saif — Developer.** Owns backend, frontend, integration, repo, docs, deployment.
- Two teammates own the AI/ML model (data, training, evaluation). They hand artifacts to `model/`.
- Saif's agent: Claude Code. Works on branch `saif`.

## Event
- NSUCEC NeuraHack 2026 Final, on-site. Hacking 09:30–16:30 Asia/Dhaka, team submits by 16:00.
- Judging: functionality, AI implementation, innovation, impact, technical understanding.
- Top 10 teams present at 17:30.
- Rules: API keys only in `.env` (gitignored, `.env.example` committed). LLM calls live in our code and are declared.
  No hardcoded predictions. Every external model/dataset/API/library is declared in the README with source and license.

## Timeline
| Time | Goal |
|------|------|
| 09:30–10:00 | Understand problem, define interface + mock, scaffold repo |
| 10:00–12:00 | Working app end to end on the mock |
| 12:00–14:00 | Integrate real model, polish UI, demo features |
| 14:00–14:30 | One-command run, test on clean clone |
| **14:30** | **Feature freeze** |
| 14:30–15:45 | README, architecture diagram, slides, backup demo video |
| 16:00 | Submit |

## Planned stack
- Backend: FastAPI, model loaded once at startup, CORS on.
- Frontend: Next.js (App Router, TS) + Tailwind + shadcn/ui, Bangla font via `next/font`.
- Repo: `code/backend/`, `code/frontend/`, `model/`, `docs/`. One command runs everything (docker compose).
- Laptop: Linux Mint, CPU only. ML trains on Kaggle/Colab.
- Input may be English, Bangla Unicode, Banglish, or mixed.
- Under consideration (decide after problem statement):
  - LiteLLM — only if an LLM is in the loop (provider fallback).
  - LangGraph — only if the problem needs a multi-step/branching flow; otherwise a plain Python pipeline.

## Integration contract (proposed, not final until problem statement)
```python
# model/inference.py
def load(artifact_dir: str = "model/artifacts") -> None: ...
def predict(text: str) -> dict:
    # {"label": str, "confidence": float, "scores": {label: float},
    #  "explanation": str, "highlights": [{"token": str, "weight": float}],
    #  "language": "en|bn|banglish|mixed", "model_version": str}
def predict_batch(texts: list[str]) -> list[dict]: ...
```
- Mock in `model/mock_inference.py`, same signature, deterministic fake output, `model_version: "mock"`.
- `USE_MOCK=1` selects the mock. If the real model fails to load, the backend logs it and falls back to the mock.
- API: `GET /health`, `POST /predict`, `POST /predict/batch` (CSV).
- Full spec for ML teammates will go in `docs/INTERFACE.md`.

## Open questions
- ML: label set, artifact format and size, CPU latency, preprocessing, attributions, pinned versions, first-artifact ETA.
- Organizers: internet and LLM APIs allowed?, submission format, pretrained models/external data allowed?, size limits.

## Status log
- **10:01** — Branch `saif` created. Repo contains only an empty `README.md`.
  No problem statement received yet. Plan, interface, and questions drafted. Waiting for the problem statement
  before writing code.

- **10:07** — Problem statement read (`problem-set/`). It is NOT a text classifier. It is a
  **Water Loss & Leak Prioritization Command Platform** for a water utility control room: ingest DMA metrics,
  pressure, work orders, citizen reports (BN/EN/Banglish); at least 3 intelligence roles + a fusion policy produce a
  ranked investigation queue with evidence and confidence; human-owned case workflow with audit; degraded mode on
  stale data; docker compose deploy, health/metrics, load test. The earlier `predict(text)` interface is obsolete;
  the new role/fusion contract is being proposed. Scenarios B (report flood) and C (stale pressure) must replay live.

- **10:20** — Venv at `backend/.venv` (Python 3.12) with pinned `backend/requirements.txt`. Next.js 15 + Tailwind 4 + shadcn + react-leaflet scaffolded in `frontend/`, versions pinned exact (`.npmrc save-exact`). Root `.gitignore` and `.env.example` added.

- **10:24** — Moved app into `code/`: `code/backend/` (venv rebuilt at `code/backend/.venv`) and `code/frontend/`.
  The `predict(text)` contract section above is obsolete; the role/fusion contract goes in `docs/INTERFACE.md`.

- **10:30** — Wrote `docs/UI_SPEC.md`: full UI breakdown per role (coordinator, crew lead, NRW analyst), shared data objects, ops/demo panel, states, scenario → UI mapping. Product name "JolRokkha" is a placeholder.

- **10:31** — Scope boundary confirmed: Saif builds NO intelligence (roles, fusion, ranking, fallback ranking logic, baselines, dedup, landmark matching, data generation). ML teammates own all of it. Saif owns backend plumbing (ingest + schema validation + reject log, storage, cases/audit, scenario replay, orchestration of ML modules with safe degradation, health/metrics, deploy, load test) and UI. Mocks are contract-shaped fixtures only.

- **10:38** — `docs/UI_SPEC.md` updated against s6/11/13/14/15/16: page map (8 pages, shared components, no duplicates), P0/P1/P2 tags, role-grouped factor bar, About/Methodology page, event log, B+C combined replay, rubric→UI and s6→UI tables. UI displays ML output only.

- **10:37** — Decision: no "run all" or "B + C together" button. Scenarios are separate incoming data batches on the Ops page, ingested one at a time, so judges see each step through the normal product screens.

- **10:42** — Backend v1 done on mock fixtures: `docs/INTERFACE.md` (ML plug-in contract), `code/backend/app/` (config, db, obs, ingest, cases, pipeline, batches, api/{queue,cases,data,ops}, main). `model/mock/` fixtures (no logic). Smoke test `code/backend/tests/test_api.py` passes: invalid feed 6/6 rejected, scenario C degraded, scenario E closes WO-8831 with audit, case workflow, role-down gap, fusion-down fallback, DB-down read-only, reset.

- **10:52** — Replaced `run.sh` with `run-backend.sh` and `run-frontend.sh` (each syncs its deps, optional `--pull`, loads `.env`). Run each in its own terminal. Both verified (200).

- **11:27** — Frontend v1 from `UI-inspo/`: Command Center (`/`: crew strip, colour-coded queue with role factor bars, selected panel with assign, monitoring after repair, crew "My jobs"), Case page (`/dma/[id]`: confidence banner, workflow stepper, evidence by role, fusion table, BN/EN alert, audit + CSV export), System Health (`/health`), Methodology (`/about`), floating Ops controls. Backend added `/feeds`, `/ops/loadtest`, `/ops/validation`; contract gained optional `summary`, `rule_fired`.

- **11:26** — Saved rubric ownership + review instruction in `docs/REVIEW_CHECKLIST.md`. Plan: load test → docker compose → README → review pass against the checklist → fixes.

- **11:45** — First pass done: `scripts/loadtest.py` (50 users/30 s on GET /queue: 0 errors, ~248 req/s, p95 ~570 ms client, ~4 ms server), `docker-compose.yml` + Dockerfiles (verified `docker compose up --build`, all pages 200), `README.md`, `docs/JUDGE_QA.md`. Review-pass fixes: per-DMA stale safety rail (confidence capped, review_required), Scenario C `latest_reading`, Bangla/EN alert template fallback (`alerts.py`), false-positive log (analyst), ownership card, map page (`/map`, `/geo`), CLI `scripts/replay.py`, `/metrics` as route.

- **11:42** — Review pass done against `docs/REVIEW_CHECKLIST.md` (results table appended). Fixed: batch D wording, app starts without Data_Pack. Added `docs/DEMO_SCRIPT.md`.

- **11:50** — Map: synthetic-data notice on the map, view fits data bounds (no hard-coded centre), layer control for sites/reports/DMAs, smaller site/report dots under DMA markers, permanent DMA id labels.

- **11:58** — Map: monochrome grey basemap + vivid distinct marker colours (red/amber/green/cyan, white outline; sites magenta, reports orange). System Health: services/roles/feeds green when up, yellow degraded, red down.

- **12:10** — Read `TEAM_SYNC.md` (AI handoff: `neura_ai` v3, not in repo). Found `engine/nrw_engine` on `origin/daiyan`. Appended §8 to TEAM_SYNC.md: our routes, adapter plan, open questions. Waiting on which engine to integrate.

- **12:26** — Integrated `engine/nrw_engine` (from `origin/daiyan`, unchanged) as the default intelligence (`USE_MOCK=0`, `ENGINE=nrw`).
  - `code/backend/app/engine_adapter.py` feeds the engine (starter, batches, uploads, case status changes) and maps `rank()`/`dma_detail()` to the UI contract. It replays persisted state after a restart.
  - Fixed: UI closures no longer push the engine clock to wall-clock time, which had marked every feed stale.
  - `/queue` is encoded once per snapshot (40 KB payload).
  - Frontend: role cards and fusion table use engine evidence text, degraded roles show yellow, decision label and human-decision list are shown, Banglish alert tab added, suggested crew preselected in assign.
  - Tests: backend pytest (mock + engine) passes, engine's 28 tests pass, tsc and eslint clean, `docker compose up --build` healthy, all pages and API routes 200, batches A–E and INVALID behave as expected.
  - Load test: 221.8 req/s, 0 errors.

- **12:45** — DMA page redesigned as "Why this rank" in four numbered steps:
  1. What each role found: status badge, strength and trust meters, full evidence list with up/down markers.
  2. How the findings were combined: the engine's real log-odds effect per role, then leak probability × impact multiplier = priority, plus a plain explanation of confidence. Frozen ranks in Scenario C are explained.
  3. Rules applied, in order (policy trace), with the result, the safe next step and whether review is needed.
  4. Other explanations, shown as plausibility bars.
  - The old "weight" column (weight × score) did not match the engine formula and is gone.
  - The adapter now passes the engine's `p_loss`, `attention`, `priority`, `coverage` and per-role contributions as is.
  - The queue factor bar now shows positive log-odds shares.

- **13:05** — Restyled the UI to the Grafana dark theme, following the user's reference screenshot and spec.
  - Chrome: breadcrumb, time range picker, refresh button with auto-refresh interval, Command Center / System Health tabs, and Ward / Status / Confidence template variables.
  - Command Center has three collapsible rows: Overview stat panels (background colour mode), Queue (table with tinted flagged rows, next to the geomap) and Selected case (night flow against the engine baseline band with its alert threshold, pressure events with the stale gap, reports per hour raw vs unique, case summary with Bangla alert, actions).
  - System Health: service stats, per-second load-test latency p50/p95/p99, accepted vs rejected rows per file, feed freshness table, rejected rows, a logs panel with level colours, and validation.
  - Charts are hand-rolled SVG, so no new dependency. The /map page is merged into the Command Center.
  - Screenshots at 1440×900 and 1366×768 come from the cached Playwright chromium headless shell. Fixed after comparison: wrapped table rows, oversized variable dropdowns, map height, unfilled service row, wrapped titles, missing latency unit, report hour bucketing.
  - Bangla ward names are not in the Data_Pack, so the Ward column shows English names only.

- **14:49** — Review fixes, demo-mode load test, and post-freeze check.
  - Review items: case banner with deduplicated caveats, workflow-accurate case fields, methodology text from `engine/docs`, "Open work order · no flow signal" pattern, pluralised counts, neutral responsible-design box.
  - Load test in demo mode (uvicorn without reload, `next start`): p50 127.1 ms, p95 547.3 ms, p99 1037.5 ms, 262.7 req/s, 0 errors. `fusion_runs_total` stayed at 1, so no recompute under load. `--workers 4` skipped because engine state lives in one process.
  - Production `.next` was overwritten by a dev server, which made `/about` and `/dma/*` return 404. Fixed by a clean rebuild. Do not run `next dev` and `next start` from the same folder.
  - "Degraded" Night flow and Pressure roles came from batch C (stale/offline feeds for GUL-014 and MDP-007) left over from testing. Reset baseline clears it. The data clock only moves on ingest or `/ops/clock`, never with wall time.
  - Post-freeze one-line change: DMA ids in the queue link to `/dma/<id>`.
  - Open the app at `localhost:3000`; `127.0.0.1:3000` fails CORS against the backend.

- **15:00** — Added Render deployment (post-freeze, user request).
  - `.github/workflows/deploy.yml`: on push to `main`, backend tests + frontend build, then POST to the two Render deploy hooks (GitHub secrets).
  - `render.yaml` Blueprint: two Docker web services, free plan, auto-deploy off so only tested commits deploy.
  - Data_Pack is now committed (user decision) and baked into the backend image at `/data`; compose still mounts it. The problem statement PDF stays ignored.
  - Both Dockerfiles honour `$PORT`. Backend image verified standalone on `PORT=10000`: health ok, 8 queue items.

- **15:08** — UptimeRobot keep-alive for Render. `/health` now answers HEAD as well as GET (uptime monitors send HEAD), with a test. README lists the two monitors and the 750 free-hours limit (two always-on services use about 15 days of it).

## In progress / next
- Feature freeze in effect. Demo rehearsal and backup video, then submit by 16:00.
