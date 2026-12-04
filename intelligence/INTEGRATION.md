# Backend / frontend integration contract

## Python interface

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

For database-backed integration, create `Engine(data_dir=..., load_starter=False)`, set `engine.clock` to an aware datetime for the requested snapshot, then ingest normalized rows via `engine.ingest(entity, rows, source=...)` in master-first order. Ingest generated historical records with source `generated_baseline` and observed records with their respective source. Do not regenerate history on every API request. Use the same schema files and keep actual raw source records immutable. Load persisted sensor status, flag overlays, work orders and scenario metadata under transaction or build a consistent snapshot. The included engine is not thread-safe for concurrent writes. Serialize writes/replays in a lock or DB transaction and atomically swap a computed snapshot; `rank()` itself is read-only. Do not share a mutable engine across independent demo sessions.

## Suggested API mapping (not implemented routes)

| Method / path | Contract |
|---|---|
| GET /api/priorities | Return `engine.rank()` or latest atomically cached snapshot |
| POST /api/scenarios/{id} | Validate identifier A–E; replay, audit, refresh, return snapshot |
| POST /api/demo/reset | Reload isolated baseline, reset demo clock and scenario state |
| POST /api/ingest/{entity} | Validate schema, store accepted rows, structured rejections, refresh |
| POST /api/cases/{wo_id}/transition | Authenticated operator, explicit owner/status/notes; persist event before rank refresh |
| GET /api/cases/{wo_id}/audit | Persistent actor, previous/current status, owner, timestamps, resolution |
| GET /health | Liveness + readiness and age of latest computed snapshot |
| GET /metrics | Request count/latency/errors, ingest rejections, replay/fusion counts and role failures |

## Snapshot fields

Root: `policy_version`, `as_of` (UTC), `global_ingest_status`, `scenarios`, `queue`, `unmapped_reports`, `available_crew_ids`, `auto_dispatch`.

Queue item: `dma_id`, `name`, `rank`, `priority_score` (0–100), `confidence` (0–1 index), `review_required`, `auto_dispatch`, `mode`, `degraded`, `missing_sources`, `failed_roles`, `pattern`, `next_step`, `factors` (score point contributions), `evidence`, `caveats`, `explanation`, `explanation_bn`, `alternatives`, `crew_recommendation`, optional `crew_constraint`.

Evidence subobjects: `temporal` latest readings, baseline stats, original `observation_ts`, `flags_applied_at`, quality flags; `hydraulic` source events, sensor status and last-live timestamps; `citizen` raw/cluster counts, meaningful counts, channels and individual report IDs/mapping/duplicate reasons; `impact` urgency, sites, population, case details and loss factor. Inspect full examples in `evidence/` rather than assuming all fields present (roles can be unavailable). UI should label no observations as missing, not zero.

## UI priorities

Display priority separately from confidence; use explicit degraded/fallback badges. For B show raw versus clustered report counts and verification-first recommendation. For C display original metric timestamp, flag application time and per-sensor last-live time; do not set global degraded mode on every DMA. Show factors and source IDs in an evidence drawer. Crew recommendation is not an assignment; require human action and record actor and owner. When no compatible crew is available say so. Case close is a human action and audit entry, not deletion. Display timestamps in local time with UTC available. Use supplied geometry only or clearly label synthetic additions.

## Operational checks

Implement durable audit, DB health and retries; return last-known snapshot with `stale_snapshot=true` and timestamp if computation/DB fails. Never serve old values as fresh. If Python process is alive but a role fails, rank returns safe fallback fields. If entire process is down, backend must serve a cached read-only result or explicit unavailable error, not fabricate data. No secrets in repo; suppress raw text in logs. Snapshot calculation can be cached by revision. Avoid repeated rank recomputation per browser render.

After teammate integration, run `python benchmark_api.py http://localhost:8000/api/priorities --requests 200 --concurrency 8` (adjust route). This checks a nonempty queue and reports successful response latency, errors and throughput. Document deployment hardware, endpoint, warmup and cache mode. Local function benchmark is NOT deployed API evidence. Run an end-to-end case flow, browser scenario replay and Docker Compose clean-machine smoke test. The full application is not yet available in this package.

## v2 additions (backwards-compatible fields)

- Queue item `quality`: availability flags, metric age, pressure feed status, `night_flow_only`, `report_conflict`, `missing_inflow`, global status and confidence semantics. A false `degraded` flag does not imply full source coverage: also display `missing_sources`.
- Temporal evidence: `positive_cusum`, `cusum_days`, `persistent_change_warning`. Show these only if present. The score is not a probability.
- Hydraulic evidence: `sensors[].reported_feed_status` vs effective `feed_status`. A reported live sensor may have expired. Never replace observation timestamps with replay time.
- Citizen evidence: `social_evidence_strength`, `clusters[].intents`. Cluster counts are estimated evidence groups.
- Public `update_work_order` always validates transitions and chronology; the fixture replay has a private internal transition mechanism. Authenticate the actor at the backend, never trust a client-supplied actor.
- Failed replays restore the previous engine state and log a `scenario_failed` event. Preserve failure/rejection details in backend logs. The in-process engine still requires a lock or atomic DB snapshot for concurrent writes.
- Run `validate.py`, `stress_test.py`, and `compare_versions.py` before integration; include actual API and browser-level tests afterward.

## v3 additions

See TEAM_SYNC.md for ownership, synchronization/revision semantics and integration gates. Existing snapshot fields remain; `temporal.anchor_drift_warning`, `temporal.anchor_night_uplift_pct` and expanded pattern labels are additive. Conflicting existing metric/report/event identities are rejected rather than silently overwritten; authorized correction/versioning must be implemented by the backend. The engine does not supply persistent locking or HTTP endpoints. Large report floods may generate ~1 MB snapshots; cache and serve compact queue plus paginated evidence. A stale snapshot must remain explicitly stale/read-only.

## v4 integration adapter

Use the `IntelligenceService` interface documented in the v4 addendum in TEAM_SYNC.md. Existing `Engine.rank()` full snapshot keys remain compatible; additive operator metadata and the compact service view are separate. The original peer code is kept for optional diagnostics/evaluation, not primary ranking. Single-process locking, optimistic revision conflicts, detached return objects, compact caching, per-report-member pagination, stale read-only suppression, and explicit recovery have automated tests in `service_test.py`. Do not conflate in-process throughput with HTTP throughput; the DB and actual frontend remain pending.


## V4.1 compatibility update
Production policy version is 4.1.0. Existing ranking and service interfaces are unchanged. `recent_repairs` is an additive list of recent human-recorded leak repair closures (48-hour display window), with `wo_id`, `closed_at`, `resolution_code`, and `assignee_role`; never interpret it as proof that a new anomaly is impossible. See `FINAL_PEER_REVIEW.md` and `AI_ENGINE_CONTEXT.md` before integration. Freeze the new release using `python verify_engine.py .`. Keep v4.0.0 as rollback, and do not combine source files or run two independent authoritative rankers.
