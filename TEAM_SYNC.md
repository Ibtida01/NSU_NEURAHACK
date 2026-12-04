# NeuraHack 2026 — team synchronization and integration handoff

Status: AI/ML v3 standalone; backend/frontend ZIP not received as of this handoff. All dates in the fixtures are simulated UTC in 2025. The hackathon is in 2026. Do not use wall-clock time for fixture freshness.

## 1. What the platform does

Water Loss & Leak Prioritization Command Platform is a human-owned decision support system. It helps a utility coordinator choose the next investigation when meter and pressure readings, citizen complaints and work orders are inconsistent or incomplete. It does not prove a leak, infer theft, alter billing, control valves, or dispatch crews automatically.

Flow: immutable raw CSV/JSON or API ingest -> normalize units/types/timestamps -> JSON Schema and semantic validation -> accepted canonical snapshot + rejection audit -> 4 intelligence roles -> conflict-aware fusion -> ranked queue + confidence + reasons + compatible crew suggestion -> operator case lifecycle -> persisted audit -> refreshed snapshot. Health, metrics and logs surround all stages.

### Intelligence responsibilities (AI teammate)

| Role | Inputs | Outputs | What UI must show |
|---|---|---|---|
| Temporal | DMA metrics, per-DMA history | Robust median/MAD night-flow and apparent-loss residuals, persistence, CUSUM-like signal, long-running anchor drift, billing and demand indicators | Observed and baseline values, percent uplift, baseline length/source, original observation timestamp, flags |
| Hydraulic | Pressure events, explicit sensor state | Severity, event decay, stale/offline/expired status, source availability | Event ID, observed time, last-live time, effective/reported status |
| Citizen | BN/EN/Banglish reports, hints, aliases, polygons | Normalized intent, duplicate groups, ambiguous locations, bounded evidence score | Raw count vs estimated clusters, meaningful clusters, report IDs, duplicate reason, mapping reason |
| Impact | SLA, case age, critical sites, population, excess apparent loss | Urgency and impact score | Open case ID, owner, status, site types, SLA and loss factor |

Weights: 44% temporal, 21% hydraulic, 19% citizen, 16% impact. Additional corroboration, verification and billing-review bonuses are explicit in factors. Confidence is independent of priority: an important problem may be uncertain. Caps: unsupported reports 0.42; night-flow-only 0.48; billing artifact 0.55; missing source 0.50; stale 0.35; role failure 0.30 (minimum applicable cap wins). All roles fail -> independent SLA review. No automatic dispatch. V3 explicitly labels uncorroborated flow rather than calling every temporal signal a physical leak. Apparent loss = measured inflow minus metered consumption, not confirmed leakage. Crew recommendation requires skill, available/on-shift status and exclusive immediate allocation; it is not a committed job.

## 2. Work completed and dependencies

| Workstream | AI status | Integration owner / acceptance |
|---|---|---|
| Data analysis and generation | 8 original DMAs, 17 metric rows, 336 generated historical rows; originals unchanged | Backend loads source labels and original timestamps; never regenerates on request |
| Engine | Implemented and regression-tested; v3 adds observation collision rejection, malformed role isolation, baseline drift warning, clearer multi-cause labels | Import `neura_ai.Engine`, do not duplicate score logic in JS/API |
| Scenarios A-E, BC | Standalone replay tested | Backend transactional reset/replay; frontend refreshes correct revision |
| Adversarial evaluation | Seeded temporal inputs, invalid rows, report flood, new DMAs, role-failure matrix; actual evidence in `evidence/adversarial/` | Expose a safe demo replay mechanism; run deployed HTTP tests separately |
| UI | Data contract and demo plan defined | Teammate implements ranked queue, evidence, map, case workflow, freshness and scenario controls |
| Persistence | In-memory case logic only | Teammate owns durable DB, role authorization, audit, concurrency and retries |
| Deployment | Core CPU-only, reproducible CLI | Teammate owns one-command launch, actual health/metrics, secrets, HTTP load and outage demo |
| Final demo | Planned, not yet integrated | Both rehearse and verify rubric against deployed app |

## 3. Integration contract (adapt to teammate's actual stack)

Python 3.10+, `jsonschema>=4.18,<5`. Engine takes a `data_dir` with original schemas and samples. `Engine(data_dir=...)` loads starter, generates history once. DB-backed adapter should use `load_starter=False`, import persisted normalized snapshot and set `engine.clock` (aware UTC) explicitly. Master rows before children. Preserve generated source as `generated_baseline`. Keep raw records immutable, canonical observations unique per primary key, case changes separate. V3 rejects contradictory observations with an already existing key; legitimate corrections need an explicit authorized and audited version/rebuild mechanism (not implemented by core). Never silently overwrite observations.

```python
from neura_ai import Engine
engine = Engine(data_dir='Data_Pack')
snapshot = engine.rank()
engine.replay('B')
snapshot = engine.rank()
engine.replay('C')
snapshot = engine.rank()
fallback = engine.rank(disabled_roles=['temporal'])
```

Suggested endpoints (names illustrative; use actual teammate routes):

| Endpoint | Contract |
|---|---|
| GET /api/priorities | Cached immutable snapshot; optionally compact evidence summary |
| GET /api/priorities/{dma_id}/evidence | Full role evidence or paginated cluster/report references |
| POST /api/ingest/{entity} | Validate, accept exact-idempotent duplicates, reject conflicts and invalid rows, persist rejection counts, recompute snapshot |
| POST /api/scenarios/{id} | Allowlist A-E and combined BC; apply in isolated demo session, commit atomically, increment revision |
| POST /api/demo/reset | Explicit reset of demo data and replay clock, not destructive production reset |
| POST /api/cases/{wo_id}/transition | Actor from authenticated session, owner/status/notes validated, append durable event, refresh queue |
| GET /api/cases/{wo_id}/audit | Audit chronology, actor, owner, old/new status, closure and reason |
| GET /health | Process liveness, readiness, data age, latest successful revision, degraded roles |
| GET /metrics | Request count/latency/errors, accepted/rejected ingest, last successful rank, role failures, replay counts |

Response core: `policy_version`, `as_of`, `global_ingest_status`, `scenarios`, `queue`, `unmapped_reports`, `available_crew_ids`, `auto_dispatch`. Each queue item has `rank`, `dma_id`, `name`, `priority_score`, `confidence`, `pattern`, `next_step`, `review_required`, `degraded`, `missing_sources`, `failed_roles`, `mode`, `factors`, `evidence`, `quality`, `caveats`, `explanation`, `explanation_bn`, `alternatives`, `crew_recommendation`. All v2 keys retained; v3 adds temporal `anchor_drift_warning`, `anchor_night_uplift_pct`; pattern enums may expand. UI should map unknown patterns to readable labels, not crash. Do not show confidence as probability. `factors` are priority-score points, not probabilities. Some evidence fields absent under fallback. Use null/missing labels, not fabricated zeros. The queue is sorted descending priority and deterministic tie by DMA ID. The raw source payload should not be returned to public users.

## 4. Synchronization, cache and failure semantics

1. DB transaction or single write lock serializes ingest, case changes, replay, reset. Python Engine is not safe for concurrent mutation. Each demo session isolated. Never hold an inconsistent mix of data and replay state.
2. Build a consistent versioned input snapshot. Store `data_revision`, `as_of`, `policy_version`, and scenario state together. Recompute once per revision (not per browser request), publish atomically after successful rank. DB durable event commits and revision allocation are backend obligations. Failed rank must not corrupt the previous successful snapshot.
3. UI polls or subscribes to the latest revision. A case/replay response returns committed revision. Ignore older out-of-order responses. Display observation age from snapshot clock, not from fetch time. If cache served after failure, show `stale_snapshot=true` with timestamp, read-only mode and retry guidance; do not imply fresh data. If no safe snapshot exists return explicit unavailable response.
4. Scenario C flags apply per DMA. Preserve original reading/observation time. Show overlay applied time and sensor last-live time. Degrade only affected DMAs, except full global outage. Replay B+C is intended on same baseline; resetting between B and C loses the tie-break scenario.
5. A large report flood produces a large evidence response. Cache ranking and expose compact queue fields; paginate/full evidence on demand; do not repeatedly serialize all report IDs every UI poll. Retain raw references in DB/evidence audit. HTTP request body size, batch size, rate limit, and timeout must be configured at API boundary. Avoid exposing full complaint text or secrets in logs.
6. Backend owns auth, actor identity, role access, case audit persistence, idempotency keys, restart recovery, and actual HTTP status codes. A crew suggestion is never a DB assignment unless an operator explicitly acts. Use a separate human case operation and persist before publishing new queue.

## 5. Judge scenario matrix

| Scenario | What to demonstrate |
|---|---|
| Baseline | Four role contributions; inspect top DMA; one immediate acoustic suggestion with human review |
| A | Billing-consumption spike without matching inflow; meter audit, not leak verdict |
| B | 10 reports -> 4 clusters (3 meaningful); verification first; stable metrics |
| C | GUL stale, MDP offline, DHN unaffected; original timestamps retained; caps 0.35 |
| BC | Simultaneously show report conflict and affected DMA stale state |
| D | Demand-like consumption growth and possible physical loss coexist; not a forced single cause |
| E | Close existing work order, preserve owner, reason, notes; new normalized observation reduces priority; audit remains |
| Mass report flood + C | 10k added multilingual reports; dedup + confidence cap, degraded affected pressure feeds, no dispatch |
| Invalid ingest | 5k constructed corrupt observations rejected and logged; ranking state unchanged |
| Role failure | Toggle one, several or all; show remaining evidence and manual SLA fallback, no automatic dispatch |
| 128 new synthetic DMAs | Scale from 8 to 136; fresh IDs not hard-coded; compare ranking and local runtime |
| Baseline contamination | Persistent 42-day shift disappears from rolling reference in v2; v3 keeps conservative drift-review warning |

Live demo suggestion: base -> open top evidence -> human assign/act -> reset -> judge picks B or C -> combined mass flood + outage -> role failure -> E recovery (or second separate case flow) -> health and measured HTTP load. Show evaluation summary and reproducible commands, not thousands of rows on screen. If time is short, mandatory B and C, case audit, fallback and deployment evidence first.

## 6. Integration acceptance checklist

- Original 47 + 43 tests pass on integrated engine; adversarial summary generated on teammate machine.
- Reproducible launch with documented prerequisites and data import. Clean machine smoke test.
- UI opens real queue and source evidence, correct timestamp semantics; map only provided/clearly synthetic polygons; no fake coverage.
- All required scenario replays and reset work through deployed application. B+C together works. Case assign -> in progress -> close/escalate records durable owner, status, actor, notes and audit across reload/restart.
- Simulate role failure, stale sensor, and DB/process failure. Cached read-only or explicit unavailable is truthful. No automatic dispatch/valve/billing action.
- HTTP load: e.g. 200 requests at concurrency 8 to actual meaningful endpoint; report p50/p95/p99, errors, throughput, machine, cache mode and endpoint. In-process numbers are separate. Test concurrent reads during a replay; revision consistency and no partial state.
- Check request limits, auth, secret management, PII-redacted logging. UI renders complaint content as text, not HTML. Keep generated data and test labels out of live model inputs.
- Rubric: 25 intelligence, 20 operator workflow, 15 ingest/scenarios, 15 resilience, 15 deployment, 10 documentation. No claimed official score.

## 7. Immediate teammate sync

Share this document plus the ZIP. Agree on stack adapter, data revision and clock semantics, scenario/reset isolation, authoritative storage, case endpoints, evidence response size, fallback handling, actual deployed route for load test, and final demo ownership. Send complete frontend/backend ZIP before integration. Do not manually rewrite core algorithms or score fields in frontend. Core v3 is tested standalone; final integration not yet verified. Use `ADVERSARIAL_RESULTS.md` for observed outcomes and limitations.

---

## 8. Developer side (Saif) — status and integration plan

_Updated 12:10 (2026-12-04, Asia/Dhaka). Branch `saif` on origin. No ZIP needed: everything is in git._

### What exists (all on `origin/saif`)

| Area | Where | State |
|---|---|---|
| Backend API | `code/backend/app/` (FastAPI, SQLite) | Working on mock fixtures. Ingest + schema validation + reject log, cases + audit (durable SQLite), scenario batches A–E + INVALID, reset, failure toggles, `/health`, `/metrics` (Prometheus), JSON event log with PII redaction |
| Frontend | `code/frontend/` (Next.js 15, Tailwind, shadcn) | Command Center (queue + factor bars + assign), Case page `/dma/{id}` (evidence by role, fusion table, alternatives, BN/EN alert, ownership, audit + CSV), Map `/map` (synthetic-data notice, only provided polygons), System Health, Methodology |
| Deploy | `docker-compose.yml` | `docker compose up --build` verified. Data_Pack mounted from `problem-set/data/Data_Pack` |
| Load test | `scripts/loadtest.py` → `docs/loadtest/` | `GET /queue`, 50 users × 30 s: ~248 req/s, 0 errors, p95 ~570 ms client / ~4 ms server |
| Docs | `README.md`, `docs/INTERFACE.md`, `docs/JUDGE_QA.md`, `docs/DEMO_SCRIPT.md`, `docs/REVIEW_CHECKLIST.md` | |

### Actual routes (use these, not the illustrative ones in §3)

| Your suggestion | Our route |
|---|---|
| GET /api/priorities | `GET /queue` (cached snapshot, served from memory, works when DB is down) |
| GET /api/priorities/{dma}/evidence | `GET /dma/{dma_id}` |
| POST /api/ingest/{entity} | `POST /ingest/{entity}` (multipart file) |
| POST /api/scenarios/{id} | `POST /batches/{A..E\|INVALID}/ingest` (BC = ingest B then C, no reset in between) |
| POST /api/demo/reset | `POST /ops/reset` |
| POST /api/cases/{wo_id}/transition | `POST /cases/{id}/transition` (`assign`, `acknowledge`, `escalate`, `close`, `reopen`, `note`) |
| GET /api/cases/{wo_id}/audit | `GET /cases/{id}` (case + audit), `GET /audit/export` |
| Role failure demo | `POST /ops/roles/{name}`, `POST /ops/fusion`, `POST /ops/db` |

### Integration status (12:26): `nrw_engine` integrated and default

Decision: `engine/nrw_engine` from `origin/daiyan` is integrated as is (no engine code changed). `neura_ai` v3 is not in the repo; if it replaces `nrw_engine`, only `code/backend/app/engine_adapter.py` needs to change.

- Default mode: `USE_MOCK=0`, `ENGINE=nrw`. `USE_MOCK=1` uses static fixtures; empty `ENGINE` loads plug-in role modules.
- `engine_adapter.py` feeds the engine:
  - starter data via `load_baseline()` at startup;
  - `replay(id)` on each scenario batch, and `ingest_invalid_sample()` for INVALID;
  - `ingest_file` on UI upload;
  - `apply_work_order_update` whenever a human changes a case status.
- It maps `rank()` and `dma_detail()` onto our API contract. No score logic is duplicated in the backend or the UI.
- Role toggles map to `engine.disabled_roles`. "Model unavailable" maps to `engine.force_pipeline_failure`, which switches to the engine's own fallback ranker.
- After a restart, our persisted DB state is replayed into the fresh engine: ingested batches in order, then human case changes. UI uploads are not replayed yet.
- **Engine note for the ML team:** `apply_work_order_update` advances the engine clock to `closed_at`. UI closures happen in wall-clock time (2026), which would mark every feed stale. The adapter therefore stamps UI closures at the engine's current data clock. If you change clock handling, tell Saif.
- Tests:
  - `code/backend/tests/test_engine.py` covers health, B, C, INVALID, DMA detail, role down, fallback, reset and the closure-clock regression.
  - `test_api.py` covers mock mode.
  - The engine's own 28 tests pass on the backend venv.
- Load test with the engine on: 221.8 req/s, 0 errors, p95 665 ms (`docs/loadtest/results.md`).

### Open questions for the AI teammates
1. ~~Which engine?~~ `nrw_engine` integrated. If v3 should replace it, push it to a branch.
2. ~~rapidfuzz~~ pinned `rapidfuzz==3.14.7` in `code/backend/requirements.txt`.
3. Can you supply `docs/validation.json` (`{"rows": [{"label", "value"}], "note"}`) for the System Health card, and the role paragraphs for the Methodology page?
4. Confirm: generated history is produced inside the engine (no separate CSV for the backend to load)?
