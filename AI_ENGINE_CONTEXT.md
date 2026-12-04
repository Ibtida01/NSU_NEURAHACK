**Repository integration note:** frozen engine root is `intelligence/`. Run `python intelligence/verify_engine.py intelligence` from the repository root. Do not edit any locked files.

## Release override — 4.1.0

This version supersedes the v4.0.0 handoff only after the team accepts it. Do not mix versions. If the backend already uses v4.0.0, upgrade by replacing the entire locked `neura_ai` package after verification, not by editing algorithms. Keep the old release for rollback. `recent_repairs` is additive; render it as a dated repair record, not an automatic case closure or proof against recurrence. Final peer source is under `evaluation/teammate_final/`, advisory/evaluation only. Original peer remains under `evaluation/teammate_original/` for reproducibility. `python verify_engine.py .` uses the v4.1 lock.

# NeuraHack 2026 — Frozen AI engine integration context

**Audience:** Saif (backend/frontend owner) and any coding agent editing his repository.
**Authority:** Team's agreed AI baseline is NeuraHack_AI_Engine_v4_1.zip, policy 4.1.0. This document supersedes the old `nrw_engine` integration assumptions in the Saif archive, not the organizer requirements. Read the v4 `TEAM_SYNC.md`, `INTEGRATION.md`, `DATA_NOTE.md` and `MERGE_REVIEW.md` before coding.

## 1. Hard boundary: do not change the AI engine

- Import the frozen `neura_ai.service.IntelligenceService` from the exact released v4 package. Copy it verbatim into an isolated `ai_engine/` directory. Do not replace it with `engine/nrw_engine`, `model/mock`, a second ranker or a new trained model. Peer Isolation Forest is advisory only.
- Do not edit any `neura_ai/*.py`, original `Data_Pack/` samples/schemas/scenarios, thresholds, weights, dedup rules, confidence caps, baseline seed/generator, crew selection, classification labels, tests, or verified evidence to make UI/API tests pass. Do not monkey-patch or write private service/engine state. No changing expected ranking values to match an incompatible adapter. Use `ENGINE_LOCK.json` and `verify_engine.py` before and after integration. If a required operation lacks a public interface, stop that operation and ask the AI owner for a reviewed release; do not work around it by silently changing model code.
- Allowed: backend adapters, HTTP DTOs, parser/transport, database migrations, durable command journal, authentication, transactional coordination, caching, UI components, tests of integration, Docker, docs, custom scenario input files outside the frozen pack. Presentation labels may change but numeric values/meaning may not. Preserve teammate credits and original code separately.
- Do not silently fall back to Daiyan's model or mock data. For a real outage serve a correctly marked stale/read-only last good snapshot (or 503 if none). For intentional role failure use v4's role-disable interface. All human case actions require explicit approval; no automatic crew dispatch, billing change, valve operation or illegal-use finding.

## 2. Repository setup

Saif's supplied archive (commit c88168de18c363167e102591ebf207ab2f89565f) contains FastAPI in `code/backend`, Next.js in `code/frontend`, SQLite, `engine/nrw_engine`, `model/mock`, scripts and Docker. It does not contain `problem-set/data/Data_Pack`, so the existing defaults are not self-contained. From repo root, extract the frozen archive into `ai_engine/` (the directory itself must contain `neura_ai/` and `Data_Pack/`). Keep the handoff directory alongside it. Example, using a fresh target directory:

```bash
unzip /path/to/NeuraHack_AI_Engine_v4_1.zip -d /tmp/neura-release
mv /tmp/neura-release/NeuraHack_AI_v4_1 ai_engine
python handoff/verify_engine.py ai_engine
```

Point `DATA_DIR` to `ai_engine/Data_Pack` and `HISTORY_FILE` to `ai_engine/evidence/generated_history.csv` if the DB needs the generated chart history. Do not independently generate a second history, double ingest it into the service, or mark generated rows as observed. Update Dockerfile/Compose to copy the untouched `ai_engine/neura_ai` and mount the actual Data_Pack. Put `ai_engine` on the Python import path. Backend's own requirements must still be installed; the primary engine requires only jsonschema. Peer diagnostics have separate optional dependencies. Use a new DB for migration/demo, not a stale DB seeded by the old model; back up existing case/audit data first.

## 3. Exact service contract

```python
from neura_ai.service import IntelligenceService, RevisionConflict
service = IntelligenceService(data_dir='ai_engine/Data_Pack', seed=2026)
snapshot = service.rank()                        # compact, detached, cached
revision = snapshot['revision']
service.replay('B', expected=revision)            # all writes use current expected revision
snapshot = service.rank()
detail = service.dma_detail('DMA-DHN-003', expected=snapshot['revision'])
page = service.report_evidence('DMA-DHN-003', offset=0, limit=100,
                               expected=snapshot['revision'])
```

Public calls: `rank(compact=True, expected=None)`, `dma_detail(dma_id, expected=None)`, `report_evidence(dma_id, offset=0, limit=100, expected=None)`, `unmapped_evidence(offset=0, limit=100, expected=None)`, `ingest(entity, records, source='api', expected=None)`, `replay(scenarios, expected=None)`, `update_work_order(update, actor, expected=None)`, `set_clock(timestamp, expected=None)`, `set_disabled_roles(roles, expected=None)`, `mark_unavailable(reason)`, `recover(expected=None)`, `reset(expected=None)`, `health()`, `audit()`. The service lock is single-process only. Use one Uvicorn worker unless a separate shared authoritative service and persistent coordination are implemented.

The service returns `revision`, `as_of`, `policy_version`, `stale_snapshot`, `read_only`, `error`, `queue`, `global_ingest_status`, `scenarios`, `available_crew_ids`, `unmapped_report_count`, `auto_dispatch`. `ingest` returns a result with `accepted`, rejection list and `unchanged` (idempotent repeats). Invalid rows can be rejected while valid rows in the same batch commit. Do not claim all-or-nothing for generic mixed uploads. Fixture replay is atomic. `replay('BC')` is one service transaction; each replay is idempotent semantically (the service revision can still increment).

## 4. Saif-specific integration changes

| File | Required adaptation |
|---|---|
| `app/config.py`, `main.py`, Dockerfile, Compose | Explicit v4 path/startup. No implicit old engine/mock fallback. Validate policy version and data path. |
| `app/engine_adapter.py` | Replace `nrw_engine.Engine` calls with the public v4 service; pure field translation only. Remove old `FUSION`, `TEMPORAL`, `p_loss`, `contribution_logodds` assumptions. |
| `app/pipeline.py` | Use authoritative cached v4 queue, do not recompute/adjust scores, confidence, or ordering. Add only DB context and UI metadata. No second fallback classifier. |
| `app/ingest.py`, `api/data.py`, `batches.py` | Parse transport; ensure DB accepted/rejected counts and state reflect v4; prevent conflicting identity replacement. Persist ordered raw/normalized command and outcome. B+C combined must be a single service replay. |
| `app/db.py`, `api/cases.py`, `app/cases.py` | Transactional case, audit, journal and assignment capacity checks. Validate transition against engine before publication, preserve owner and chronology. |
| `api/queue.py` | Queue compact and revisioned. Add separate per-DMA paginated report and unmapped-evidence endpoints; do not return every report on `/queue` or `/dma/{id}`. |
| `api/ops.py` | Map `reports` UI alias to `citizen`; fusion-disable demo to all four roles disabled (save/restore prior role mask). Actual DB failure must mark service unavailable and block mutations. |
| `frontend/lib/api.ts`, `app/dma/[id]/page.tsx`, `components/panel.tsx`, `components/assign-panel.tsx`, `app/about/page.tsx`, health page | Adapt fields/labels and safety gating. Remove obsolete log-odds/probability UI, not fabricate values. Show real v4 version and test data. |
| `tests/test_engine.py`, `docs/INTERFACE.md`, `DEMO_SCRIPT.md`, `JUDGE_QA.md` | Replace old peer-engine expectations with v4 acceptance checks and honest measurements. Keep original test files in history, add/port tests for actual integrated contract. |

### DTO mapping (retain frontend routes where convenient)

`queue` -> API `items`; `rank` unchanged; `priority_score` already 0–100 (never multiply by 100); `confidence` already 0–1 (uncalibrated index, not P(leak)); `pattern` -> `decision_label`/single-element `patterns`; `next_step` is an action code, e.g. `verification`, `acoustic_survey`, `meter_audit`, `monitor`, `case_review`. `factors` is a dictionary of signed/zero score-point terms (`temporal`, `hydraulic`, `citizen`, `impact`, `corroboration`, `verification`, `billing_review`, and possible other terms). Map to UI rows with names and points; do not force all contributions positive or manufacture per-role probabilities. Factors are evidence contributions, not necessarily percentages. `explanation` -> `alert_en`; `explanation_bn` -> `alert_bn`; `explanation_banglish` -> `alert_banglish`; `policy_trace` -> actual rule trace; `hypotheses` are qualitative (`hypothesis`, `assessment`, `basis`), not numerical plausibility. `crew_recommendation` -> `suggested_crew`, optionally enrich crew name via master lookup, preserve approval requirement. `citizen_summary` -> counts on queue. Full detail is `service.dma_detail(... )['item']['evidence']` keyed by temporal/hydraulic/citizen/impact; these have heterogeneous shapes and may be missing fields on failure. `report_evidence` returns individual report members with pagination/revision (limit 1–500). Fetch page using the same snapshot revision; HTTP 409 -> refresh queue and restart pagination. Never inject nonexistent `reasoning.p_loss`, `prior`, `coverage`, `p_service`, log-odds, calibrated probability or made-up loss bands. Apparent loss != measured physical leakage.

### Time, cases and state

Baseline clock is 2025-12-01T18:00:00Z. Custom ingest does not advance it. Use `set_clock` explicitly for future synthetic observations, never wall-clock 2026. Keep actual audit write time separate from event clock. Scenario C flags are not observations; display original `observation_ts`, `flags_applied_at`, sensor last-live timestamps. An unavailable source is not zero. A historical suspected-loss pattern can persist under degradation; confidence and current action are the safety controls.

Do not keep two independently writable truth stores. Recommended for this hackathon: a single backend mutation lock plus durable ordered command log in SQLite, with the service as the only intelligence writer. Journal command ID, payload/hash, source, expected revision, actual actor, data time, accepted/rejected/unchanged, status and resulting snapshot metadata. Commit normalized persisted data, case/audit and command outcome together; publish snapshot only when the durable commit succeeds. If persistence fails after service mutation, block writes/read-only, rebuild from last committed journal before recovery. Do not let readers see an uncommitted snapshot; keep backend publication gate/last committed view. On restart initialize fresh service, replay committed commands in order (including custom uploads, clock, scenarios and work-order transitions, reset boundary), check consistency, then expose readiness. Use a consistent canonical DB revision/generation externally; ephemeral service revisions restart at zero. Use optimistic revision preconditions on every state-changing HTTP call and return 409 for conflicts, 422 for invalid payload, 503 for unavailable dependency. Never pretend a failed engine mutation succeeded. Persist rejects separately and redact raw citizen text/PII from logs.

Existing Saif case API commits DB transitions before engine call, skips `CASE-*` IDs in engine adapter, and allows direct close from open/assigned plus reopen. V4 public transitions: open -> assigned/escalated; assigned -> in_progress/escalated; in_progress -> closed/escalated; escalated -> assigned/in_progress/closed; closed -> no transition. Owner required for assigned/in_progress/escalated/closed, closure needs resolution and data-clock timestamp. Scenario E is a special organizer replay, not authorization to bypass human transitions. New cases must be ingested as valid `work_orders` with `wo_id` matching backend ID; use data clock for opened_at; persist human audit timestamps separately. Never silently reopen a v4 closed case: create a new linked investigation or request reviewed API extension. Notes/actor and owner must remain consistent. No duplicate assignment; actual shift interval, skill, available status, current persisted active jobs, recommendation/review and same revision must be checked atomically on server, not just UI. Role dropdown is not authentication; if no real auth, restrict to local demo and disclose it. Do not expose reset/fault endpoints publicly.

### Public-interface limits

V4 generic ingest covers normal table entities only. Official pressure feed status overlay is supported by `replay('C')`; arbitrary external feed-status JSON has no public service method. Do not write `_engine.sensor_status` or `_engine.flag_overlays` to implement it. For final demo use C; reject unsupported custom overlay explicitly and escalate for an approved extension. For custom pressure events use normal `pressure_events` CSV. Actual fusion/process outage is not the same as the all-role fallback simulation; label accurately. The in-memory service is not a persistent database or multi-worker coordinator.

## 5. Acceptance gate: run before declaring integration complete

1. `python handoff/verify_engine.py ai_engine` before and after changes; frozen files must match. Run v4 `validate.py`, `stress_test.py`, `adversarial.py --seeds 160 --flood 10000`, `service_test.py` in the frozen release: 47/47, 43/43, 3021/3021, 41/41. Do not edit those suites. Keep results separate from new integration tests.
2. Health must report real `neura_ai` policy 4.1.0 and nonempty queue. Baseline top DMA-GUL-014 priority 73.37/confidence .804; DMA-MDP-007 60.45/.738; Dhanmondi 5.08/.407. No 100x scaling. Test against exact service snapshots instead of old peer UI fixtures.
3. Reset then A: billing artifact/meter audit. Reset then B: 10 raw reports/4 clusters on Dhanmondi, priority 29.79, confidence .42, verification. C: GUL/MDP confidence <=.35, unaffected DHN not globally downgraded, timestamps preserved. D: combined causes. E: owner preserved, audit and rank drop. B+C simultaneously. Repeat fixture and check no duplicate state.
4. Invalid sample six rejects; 5,000 invalid records cannot change ranking. 10,000-report flood: 10,010 raw/54 clusters, .42 confidence, verification; paginate evidence. Test 136-DMA scale and coordinated 3-DMA flood. Compact snapshot ~21 KB under original flood; actual HTTP DTO may differ, measure it, avoid >1 MB queue.
5. Every single-role toggle + all-role fallback, DB unavailable -> stale/read-only, no crew recommendation, mutation blocked; explicit recovery. Browser refresh must not clear state. Restart after custom upload and after case close must preserve committed data, case owner and audit. Fail before/after DB commit; no divergent visible state. Concurrent same-revision mutation -> only one accepted; same report identity with different contents rejected. Test stale page revision and no duplicate crew assignment.
6. Run backend pytest (new v4-specific tests plus relevant existing tests), frontend lint/build and browser smoke, Docker Compose clean start, then actual HTTP load test. Saif's existing `scripts/loadtest.py` measures the old engine unless rerun; improve it to validate 200 response schema/version/nonempty queue, not only status. Capture actual P50/P95/P99/errors/RPS/payload under normal and adversarial data, concurrent mutation and read-only. Do not label local service benchmark as deployed HTTP evidence. Keep old reports clearly labeled historical, replace displayed report with actual new test.
7. Documentation: present the actual architecture, synthetic baseline, imperfect weak/small-leak sensitivity, confidence not calibrated, no field proof. Never claim perfect accuracy from 3,152 assertions. Report actual blockers. For final delivery provide changed-file list, test outputs, startup instructions and known limitations. No modifications to frozen engine without AI owner approval.
