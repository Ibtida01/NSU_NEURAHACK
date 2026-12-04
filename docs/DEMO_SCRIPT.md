# Live demo script (about 6 minutes)

Before: `docker compose up --build`, open `http://localhost:3000`, Ops controls → **Reset baseline**. Role: Coordinator.

1. **Queue (30 s).** "Ranked by fused priority. Each bar is one intelligence role's share of the rank: night flow, pressure
   and work orders, citizen reports, impact. Colour = what needs a human: red review, yellow degraded, green safe."
2. **Priority case (60 s).** Click rank 2 (DMA-GUL-014) → Open case. Show confidence banner, ownership card (sent to, owner,
   next step, status), evidence per role, fusion table and rule fired, alternatives considered, Bangla alert.
3. **Assign (30 s).** Back to queue, select the item, pick *Night Acoustic Crew 1*, Assign. Busy/off-shift crews are disabled.
   Switch role to Crew lead → My jobs → Acknowledge.
4. **Judge's scenario (90 s).** Ops controls → batch **B** *or* **C** (judge picks).
   - **B:** report flood on DHN-003 with flat metrics → report-driven suspicion, verification first, not high confidence.
   - **C:** System Health → GUL-014 stale (yellow), MDP-007 offline (red), DHN-003 live. Queue items flagged review required,
     confidence capped below High, case page shows last reading with its original timestamp and the flags applied.
5. **Closure (45 s).** Batch **E** → WO-8831 closed in audit (owner kept, resolution `leak_repaired`), appears under
   *Monitoring after repair*, rank refreshes.
6. **Resilience (60 s).** Ops controls: *Reports role down* (ROLE GAP, fused without it) → *Model unavailable* (FALLBACK
   banner, everything review required) → *Database down* (read-only banner, queue still served) → restore each.
   Batch **Invalid feed** → System Health shows 6 rejected rows with reasons.
7. **Observability (30 s).** System Health: event log, load-test card (p50/p95/p99, 0 errors), `http://localhost:8000/metrics`.

Fallback if the network or Docker fails: `./run-backend.sh` + `./run-frontend.sh`, and the backup video.
