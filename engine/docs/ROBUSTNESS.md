# Robustness and corner-case testing

The suite is `tests/test_robustness.py`: about 100 cases, run with `python -m pytest tests -q`. Every resulting queue
is checked against the same **safety invariants**:

* it serializes to JSON with no NaN or inf
* ranks run 1..n with no gaps
* priorities are sorted
* every score lies in [0, 1]
* `auto_dispatch_allowed` is false everywhere
* `low` confidence always means `review_required`
* a degraded DMA never shows `high` confidence
* no banned wording, and no `nan` / `None` / `NaT` in any explanation
* crews are never over capacity and never suggested when not available

## What is covered

| area | cases |
|---|---|
| Scenario orderings | all 20 ordered pairs of A–E, plus ABCDE, EDCBA, CEBAD, ECDB. Each scenario's expected behaviour must hold whatever else was replayed |
| Idempotency | replaying each scenario twice gives an identical queue; reset restores the baseline exactly |
| Generator sensitivity | baseline top-2 and the B + C behaviour hold for 5 different history seeds |
| Sparse history | 0, 3 or 10 generated days: no crash, and R1 confidence is reduced |
| Hostile metric rows | `nan`, `inf`, `-inf`, `1e309`, empty values, date-only timestamps, timestamps without a timezone, `02/12/2025`, lowercase IDs, empty or unknown flags, `1,000`, far-future timestamps: all rejected and logged |
| Accepted oddities | `+06:00` offsets (converted to UTC), Bangla digits (`১১.২` → 11.2), BOM, CRLF line endings, extra columns, metric revisions (latest wins, audited), blank **optional** fields such as `inflow_kl`, `sla_hours_remaining` or `sensor_id` (treated as not reported, with a warning; a blank **required** field is still rejected) |
| Extreme values | zero flow, a 100× night flow, metered far above inflow without a billing flag: all finite, capped, and not called a leak |
| Clock safety | one row dated 2030 cannot drag the data clock forward and make every DMA look stale; an ancient row doesn't change today's decision |
| Reports | bad channel or language, more than 2000 characters, empty / emoji / HTML / phone-number text, broken `duplicate_of` links (missing, self-link, cycle), London coordinates, coordinates that contradict the DMA hint, NFD-normalized Bangla, negation ("leak nai", "no leak here") |
| Adversarial floods | **300 viral posts**: report-driven suspicion, not high confidence, ranked below the meter-confirmed leaks. **24 independent callers** with flat meters: still verification-first. **40 posts placed next to a hospital**: cannot outrank meter-confirmed leaks. Reports a week old: no action |
| Work orders | unknown `wo_id`, invalid status, bad or earlier-than-opened `closed_at` (rejected); close then reopen (both audited, owner kept); a new work order for an unknown DMA (rejected) |
| Feed status | unknown DMA, invalid status or flag, a malformed payload, a bad timestamp (rejected without crashing); a new sensor going offline (its DMA is degraded); feed recovery (confidence and rank unfreeze) |
| Sparse data and outages | a new DMA with no data; a DMA with only flagged rows; each role, and all roles, disabled or failing; a missing geojson and an empty gazetteer |
| Time | ranking 2 weeks ahead (nothing high-confidence); ranking before any data |
| Concurrency | 4 reader threads and 3 writer threads running `rank()` and ingest together |

## Bugs this suite found, all fixed

| bug | fix |
|---|---|
| `inf` / `-inf` / `1e309` were accepted as metric values | non-finite numbers are rejected at coercion |
| A single far-future row moved the data clock, making every DMA look years stale | rows after the wall clock, or more than 7 days ahead of the data clock, are rejected as clock errors (`MAX_CLOCK_JUMP_H` in `config.py`) |
| A malformed feed-status payload crashed the engine with `AttributeError` | the schema is checked first; any non-dict payload is rejected and logged |
| A work order could be closed before it was opened | the closing time is checked against `opened_at`, and against clock skew |
| "uttara te kono leak nai" was read as a visible leak | the Banglish/Bangla negators নাই, নেই, nai, nei and nahi were added |
| An impact-role outage was silent: no caveat, no review flag | the `ROLE_GAP` rule now also covers the impact role |
| Scenario C applied before E kept a **repaired** DMA frozen at its pre-repair rank #2 | a human-recorded repair closure overrides the rank freeze; confidence stays low while the feed is stale |
| A blank optional field (e.g. `inflow_kl`) rejected the whole row, losing its night-flow reading, because the schema types it `number`, not `number\|null` | a blank optional field is left out of the record (not reported) and the ingest report warns about it; R1 then runs in its no-inflow mode (confidence ×0.8) |

## Performance probe

These figures are for a synthetic 200-DMA network (25× the data pack), with 30 days of metrics each:

| operation | time |
|---|---|
| cold `rank()` | ~6.4 s |
| re-rank after a new report | ~1.2 s |
| cached `rank()` | < 1 ms |

The 8-DMA data pack ranks in about 60–100 ms warm.

For the load test, serve reads from the cached result. Every ingest invalidates the cache, so the first read after
it recomputes.
