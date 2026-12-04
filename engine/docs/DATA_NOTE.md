# Data note

## What we load

| source | file(s) | rows | notes |
|---|---|---|---|
| DMA master | `samples/dma_master.csv` | 8 | IDs checked against `^DMA-[A-Z]{3}-[0-9]{3}$` |
| DMA metrics | `samples/dma_metrics.csv` | 16 real | 4 days for GUL-014 / DHN-003 / MDP-007; 1 day for the other 5 DMAs |
| Citizen reports | `samples/citizen_reports.csv` | 5 | Bangla, English and Banglish |
| Work orders | `samples/work_orders.csv` | 4 | |
| Pressure events | `samples/pressure_events.csv` | 3 | each one seeds a sensor-status record |
| Critical sites, crews, landmark gazetteer | `samples/*.csv` | 5 / 5 / 8 | |
| Boundaries | `samples/dma_boundaries.geojson` | 2 polygons | GUL-014 and MDP-007; the other DMAs use their centroid |
| Scenarios A–E | `scenarios/*` | — | replayed through the same validated ingest path |

Every file goes through the matching JSON schema in `schemas/`. CSV strings are coerced to the schema types first.
Rows that fail are rejected and logged with every reason that applies. They are never fixed silently.
`samples/invalid_ingest.csv` gives 6 of 6 rejected:

* a negative value
* a non-ISO timestamp
* a DMA missing from the master
* an unknown flag
* a non-numeric value
* a missing `dma_id`

## Data-pack quirks handled at ingest

* `data_quality_flags`: a pipe string in the CSV is split into a list. Unknown tokens are rejected.
* `assignee_role` uses the literal `null`, along with `NULL`, `None` and `""`. All of these become a real null.
* Some optional fields have a non-nullable schema type (`inflow_kl`, `sla_hours_remaining`, `priority_hint`,
  `sensor_id`, `feed_status`, `population_est`, `pipe_km_est`, `max_jobs_per_shift`). A blank value there is
  treated as "not reported": the field is left out and the ingest report carries a warning. The row is kept.
  A blank required field still rejects the row.
* Empty `lat/lon`, `dma_id_hint` and `duplicate_of` become null. A half-present or out-of-range coordinate is
  dropped with a warning.
* `duplicate_of` is set on only some duplicates. The rest are caught by TF-IDF character n-gram similarity, by the
  time window, and by the social-repost rule (see INTELLIGENCE.md).
* The `language` label is sometimes wrong. We re-detect the language from the script and a Banglish lexicon, keep
  both values, and flag mismatches. RPT-1010 and RPT-1020 are labelled `en` but are Banglish. RPT-1003 is labelled
  `mixed` but is pure Bangla.
* Reports with no `dma_id_hint` are mapped in this order:
  1. gazetteer alias, tolerating Bangla case suffixes (বেড়িবাধে → বেড়িবাধ) and chandrabindu variants
  2. fuzzy alias match, for typos
  3. polygon, then nearest centroid (≤ 1.2 km)

  A bare "Mirpur" matches two DMAs, so the report is flagged for review instead of being guessed.
* Scenario C overlays carry flags only. They are stored as overlays. The last known readings keep their original
  observation timestamps, and the overlay time records when the flags apply.
* A `billing_batch` row raises metered consumption without raising inflow. R1 treats this as the artifact
  signature even when the flag is missing.
* `ground_truth_tag` is renamed to `_gt_tag` at ingest and no role reads it. A test poisons it and checks that the
  ranking does not change.
* Re-ingesting identical rows is idempotent: they are counted as duplicates and ignored. A changed metric for the
  same `(dma_id, ts)` is kept as a revision, and the latest version wins. Any other primary-key clash with different
  content is rejected.

## How the history was extended (required)

The starter metrics are far too short for a baseline, so `nrw_engine/history.py` generates **35 days of normal
operation before each DMA's first real row**: 280 rows in total for the 8 DMAs. Generation is deterministic
(`HISTORY_SEED = 20251201`).

* **Anchor.** Each DMA is anchored on its first real row flagged `ok`. Generated levels therefore join the real
  data with no artificial step. For example, GUL-014 is anchored at 18.2 kL/h night flow, so the real 21.5 on
  Dec 1 reads as +18% against a 28-day baseline.
* **Metered consumption.** Level × weekday factor × (1 + N(0, 1%)). The weekday factor reflects the Bangladesh
  weekend: Friday +1.5%, Saturday +0.5%, other days −0.5% to 0.
* **Apparent loss.** Anchor loss × (1 + N(0, 6%)), so it stays small and steady. Inflow = metered + apparent loss.
* **Night flow.** Anchor × (1 + N(0, 1.2%)), forced to stay below inflow/24 as in the README.
* **Labelling.** Every generated row has `is_generated=true` and `_source="generated:baseline-gen-1.0.0"`. Real rows
  are never modified, and a test compares them field by field against the CSV. The rows are generated in memory
  on every load; to inspect them, export the full table with `python -m nrw_engine --export-history out.csv`.

**Baseline method.** Each DMA is measured against its own median/MAD over the 28 days that end 3 days before the
day being judged. The guard days keep slow drifts out of the baseline. Flagged rows (`billing_batch`, `stale`,
`estimated`, `interpolated`) are excluded. The sigma has a floor (≥ 1–1.5% of the median) so a flat synthetic
baseline cannot make tiny moves look significant.

## Holdout injection (optional self-test)

`holdout_injection.csv` gives only the night flow, so `Engine.apply_holdout()` completes each record:

* metered consumption is the last known value, carried forward
* inflow = last inflow + (Δ night flow × 20 h), the same night-day factor R1 uses for the NRW band
* the row is flagged `estimated`

Result:

* **BRD-005** (night flow 8.5 → 14.2) is flagged `physical_loss_suspected`, with low confidence because the row is
  estimated, and needs review.
* **UTT-011** stays `no_action`.

Both checks are in `tests/test_scenarios.py`.

## Synthetic validation bank

`nrw_engine/synth.py` produces labelled cases that are used **only** by `scripts/validate.py`:

* **Metric events.** A normal history followed by:
  * a leak (+6–50% night flow)
  * a slow leak (a 4-day ramp)
  * a small leak (+3–6%)
  * a billing batch (+10–40% metered; half the cases unflagged)
  * a demand surge (+6–20%)
  * leak + demand together
* **Report bursts.** Viral reposts (copies, edits, translations) and independent multi-channel reports. Text is built
  from Bangla, English and Banglish templates with landmark typos, missing hints and coordinates, and ambiguous
  "Mirpur" reports.
* **Worlds.** The 8 real DMAs, each given a random situation, including stale feeds and duplicate report floods.

Results are in `docs/VALIDATION.md`.

## Assumptions

* Nominal pressure is 200 kPa. A pressure event's strength combines its severity with how far kPa sits below
  nominal.
* Leak volume uses a night-day factor of 20 h/day (a FAVAD-style simplification). The NRW band spans two estimates:
  apparent-loss excess and night-flow excess × 20 h.
* `sla_hours_remaining` is read as of the baseline snapshot, which is the latest timestamp in the sample files
  (2025-12-01 16:14Z). The SLA deadline is that snapshot time plus the remaining hours.
* `crews.csv` is a roster snapshot. When the clock moves outside the shift window, the system says so instead of
  inventing availability.
* The "now" clock is data-driven: it is the latest observed timestamp, and scenario replays advance it.

## Limitations

* The baselines are mostly synthetic: 35 generated days against 1–4 real ones. R1 lowers its confidence when more
  than half of a baseline is generated (more than 90%: ×0.8).
* Leaks under about 6% night-flow uplift are below single-day meter detectability. They surface only through drift
  (CUSUM, after several days) or through corroborating reports and pressure.
* Map polygons exist for 2 of 8 DMAs, so geo mapping elsewhere uses centroids and is less certain.
* Thresholds and weights are expert-set in `config.py`. The synthetic bank checks that they behave as designed but is
  not a measure of accuracy in the field.
* The intent lexicon covers the common Bangla, English and Banglish complaint phrasings. Unusual wording falls back
  to `unclear` and is weighted as vague.
