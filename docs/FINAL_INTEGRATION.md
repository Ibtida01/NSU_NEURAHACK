# Final integration guide

Source archive: NSU_NEURAHACK-main.zip, main commit 11d3e07b37ae3e304d654dc26c9060d0f309ace2. Production engine release: 4.1.0. No protected engine source or data files changed. `intelligence/ENGINE_LOCK.json` contains 34 SHA-256 checksums; `python intelligence/verify_engine.py intelligence` must pass before pushing.

## Ownership and synchronization

- Backend adapter maps v4.1 outputs to existing frontend contract; it does not recompute scores. Citizen role is called `reports` in the legacy UI/API. Priority factors are actual points, not log-odds. Recent repair evidence and hypotheses are additive.
- A single in-process service is authoritative. SQLite stores a replayable command journal, normalized accepted record projections, cases/audit and snapshot. Writes are serialized and DB writes share one transaction. Failure rolls back and reconstructs from the committed journal. No multi-worker deployment. Optional `If-Match: <queue revision>` rejects stale writes (409); `/dma/{id}/report-evidence?revision=...` rejects stale pagination. A separate persistent API revision is used so reset/restart do not reuse previous mutation revisions. UI uses the same engine-derived values.
- `raw_rows()` uses a locked, detached read of service internals because the public service has no raw table export. Custom pressure feed overlay uses the service's atomic `_commit` boundary with schema/DMA and monotonic timestamp checks because its public API exposes only the fixed official C fixture. These are adapter-only dependencies and should be regression-tested if the engine version changes. Never edit the frozen engine.
- Default new DB `app-v41.db` avoids interpreting legacy peer state as v4.1. This does not migrate an existing production peer database; keep old DB backed up. SQLite durability was tested on process-style TestClient restart, not cloud failover. A simulated DB outage serves a stale read-only queue and suppresses crew recommendations. Actual database/storage failures beyond the tested recovery are not guaranteed. Shared-token write gate is optional locally and required for public demos; it is not authenticated actor identity.

## Run and understand

Start backend and frontend per README. `/health` must say `neura_ai`, version `4.1.0`, engine `up`. Baseline queue starts DMA-GUL-014 at priority 73.37, then DMA-MDP-007 at 60.45. Priority points come from temporal/hydraulic/citizen/impact plus policy adjustments. Evidence confidence is not probability. Open the DMA page to inspect roles, alternative hypotheses, evidence and recent repairs. Raw reports are paginated. Dashboard's apparent-loss total is the sum of available latest observations, not confirmed leakage or a synchronized city-wide water balance.

### Custom scenario

In Ops controls, reset first if you want a fresh independent replay. Select `dma_metrics`, upload `docs/custom_scenarios/new_leak.csv`, and advance clock to `2025-12-02T01:00:00Z` (see recipe JSON for its exact steps). Try night_demand.csv instead to demonstrate a legitimate uplift look-alike. `billing.csv` demonstrates a billing artifact. The JSON recipes are documentation for the separate custom scenario runner, not API feed JSON. New CSV data must use the exact Data_Pack headers; rejected rows never replace original observations. Use `pressure_feed_status` and `work_order_update` for their organizer JSON schemas. Do not upload the recipe as a metric CSV. Clock cannot move backwards except via reset.

### Human workflow

At baseline open Mohammadpur (DMA-GUL-014), review the evidence, tick approval, choose the suggested on-shift CREW-N1 and assign WO-8831. Acknowledge, then close with a resolution. The engine rejects direct open-to-closed and reopen; use escalation or a new case. The official E fixture can apply a recorded repair closure. Crew eligibility and no-dispatch safeguards remain server-side. Reset before switching to unrelated scenarios.

### Judge demo

1. Baseline ranking and four roles; show priority versus confidence.
2. B or C; BC combined, deduplication and stale timestamps.
3. Reset, FLOOD_C: 10,000 additional reports + B+C; 10,010 raw, 54 clusters, verification only.
4. MASS_INVALID: 5,000 invalid records rejected; no rank change.
5. Reports role down, then fusion down (all four roles disabled, manual fallback), restore.
6. DB down: stale read-only queue; writes rejected; restore.
7. Reset, E: repair recorded, priority drops. Show health page and actual localhost load test.

## Integration evidence and limitations

`python -m pytest -q` in `code/backend`: 2 passed (the production test has many assertions, not just two operations). Local HTTP run: MASS_INVALID and FLOOD_C both returned 200; 5,000 rejected and 10,000 accepted respectively. Flood queue response 42,575 bytes. 20 clients, 6 seconds: 2,161 requests, 360.2 req/s, P95 177.5 ms, zero errors. These measurements are from local Uvicorn HTTP, not a deployed cloud endpoint. The frozen engine previously passed 3,280 synthetic checks; those are separate from this integration test. No field calibration. Full Next.js build/browser rendering, Docker build, cloud deployment, multi-process DB consistency and live production security remain unverified. Npm install was blocked by unavailable cache/network in the integration environment; all TS/TSX files passed syntax parsing only. No claim of full browser verification.

## Git workflow (existing clone)

The patch is based on the supplied main snapshot. Create a branch from the latest remote main, and use `git apply --check` before applying. If it fails, do not force apply; merge/reconcile with current main. No secrets, node_modules, virtual environments, or databases are included. See the chat instructions or `UPLOAD_FROM_MAC.md` in the patch package.
