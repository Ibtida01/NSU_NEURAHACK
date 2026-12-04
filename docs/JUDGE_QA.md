# Likely judge questions — developer side

**How is the system structured?**
Ingest → intelligence roles → fusion → API → operator app → monitoring. Ingest validates every row against the organizer's
JSON schemas and stores it in SQLite. The pipeline loads each role module by name, runs it with a timeout, checks the output
shape, passes the signals to the fusion module, and stores the ranked queue as a snapshot. The UI reads that snapshot.

**Why FastAPI + Next.js + SQLite?**
FastAPI gives typed validation (Pydantic), async endpoints and free OpenAPI docs. Next.js + Tailwind + shadcn gives a real
product UI quickly, with Bangla fonts via `next/font`. SQLite is in the Python stdlib: zero setup, one file, enough for one
control room. The code isolates it in `db.py`, so moving to Postgres touches one file.

**How are the models served?**
In-process. Roles are plain Python modules in `model/roles/`; the list comes from the `ROLES` env var, so adding a role is a
new file plus a name. Each run happens after ingest or a case change, not per request. `/queue` serves the stored snapshot,
which is why it stays fast and keeps working if the DB fails.

**What happens when something fails?**
One role fails or times out → fused without it, `ROLE GAP` shown, items need review. Fusion fails → the ML team's fallback
ranker or the last good snapshot, red `FALLBACK` banner, everything review-required. DB fails → read-only mode from the
in-memory snapshot, writes return 503. Invalid rows → rejected with reasons, logged, visible on System Health. Each of these
has a toggle in Ops controls for the live demo.

**How do you stop overconfidence on stale data?**
A per-DMA safety rail in the pipeline: if a DMA's pressure feed is stale/offline, or its latest overlay is flagged
stale/estimated, the item becomes `review_required` and confidence is capped below High, with a caveat naming the data age.
It never re-ranks; it only limits what the UI may claim. Scenario C demonstrates it.

**Can the system dispatch a crew by itself?**
No. There is no automatic action anywhere. Assign is a human click; for review-required items the button stays disabled
until the coordinator ticks "I reviewed the evidence", and the backend enforces the same rule. No billing, valve or service
actions exist.

**How does the case workflow work?**
Work orders are cases. Statuses follow the schema enum (open → assigned → in_progress → closed/escalated). Every change
writes an audit row (who, when, from → to, details). Scenario E merges the update by `wo_id`, keeps the owner, records the
closure and re-ranks. Audit exports as CSV.

**Latency and load?**
`GET /queue`, 50 concurrent users for 30 s, single uvicorn worker on a laptop CPU: see `docs/loadtest/results.md`
(zero errors). The endpoint is async and serves an in-memory snapshot.

**How would it scale?**
Postgres instead of SQLite, the snapshot in Redis, multiple API workers behind a load balancer, roles in a worker queue
triggered by ingest events, SSE instead of 5-second polling. The module boundaries already match those pieces.

**How do you handle the messy data?**
CSV strings are coerced to schema types; `a|b` flags split into arrays; the literal `null` becomes missing; timestamps and DMA ids
are checked against the master list. Negative apparent loss is kept as is (it is the billing artifact signature). Scenario C
flag-only rows keep the last reading with its original timestamp and apply the flags on top. `ground_truth_tag` is removed
before ML code sees the data.

**Privacy and secrets?**
No secrets in code; `.env` is gitignored, `.env.example` is committed. Event logs redact phone numbers and emails. All
identities are synthetic.

**Limitations?**
Single node, no auth (role selector is a UI mode), polling not push, map polygons for 2 of 8 DMAs, starter data is a few days.
