# Data and responsible design note

The organizer supplies eight synthetic DMAs, 17 metric observations, five reports, three pressure events, four work orders, five critical sites, five crews and eight landmark records. Two supplied polygons cover only part of the synthetic geography. IDs and coordinates do not identify real utility assets. Do not infer real locations from zone codes.

## Augmentation

Generate 42 prior daily observations per DMA (336 total), before the earliest provided observation. Fixed default seed 2026. The earliest quality-ok row for each DMA anchors night flow, consumption and apparent loss; no ground-truth label is read. Consumption is perturbed by a small weekday sinusoid (2.5%) and Gaussian noise (2.2%); night flow Gaussian noise 2.5%; loss noise 10%. Inflow is consumption plus nonnegative loss, constrained above 24 times night flow. Values are rounded to three decimals. This does not simulate a real hydraulic network. The five DMAs with just one observed day have no independently verified normal reference. Generated data is labeled `source=generated_baseline`, separate from untouched starter CSVs. All generated history is earlier than starter data. This is retrospective synthetic anchoring, not prospective real-world validation. Baseline excludes recent seven days and non-ok flags. A later deployment should replace generated history with verified clean observations, test drift and calibrate confidence against field outcomes.

## Ingest and validation

Organizer JSON Schema validation, explicit timezone parsing, finite numeric checks, nonnegative metric values, known DMA IDs, coordinate bounds and night flow consistency. CSV flags converted to arrays, null literal normalized, timestamps normalized to UTC. Exact duplicates are idempotent. Production ranking drops `ground_truth_tag`; optional holdout test reads labels only in validation script. Scenario C stores flag overlay separately, preserving readings and observation timestamps. Scenario E merges update into existing order and audits owner, closure, resolution and notes. Rejection log includes entity, source, row number and reason (no raw complaint text).

The optional holdout supplies night flow only. Complete missing consumption and inflow with the last observed same-DMA values; test night-flow uplift against that assumption, not a measured leak magnitude. Both holdout records behave as expected. The 20-seed sensitivity test varies generated historical noise while retaining supplied scenarios; it is a robustness check, not independent generalization. The provided examples informed policy design; no claim of blind test accuracy is made.

## Limits and safe behavior

- Apparent loss is inflow minus billed consumption, not directly measured physical leakage. Billing anomalies and demand surges can mislead; no theft findings or quantified real loss claims. Reference range is a synthetic baseline quantile range, not a confidence interval for physical leakage.
- Sparse pressure events are not continuous sensor telemetry. A `live` status alone does not prove a new reading. Event time, sensor last-live time, and observation time remain separate. Missing or stale sources reduce confidence; cached readings are labeled. No guaranteed physical diagnosis.
- Multilingual phrase lexicon and similarity clustering are intentionally small, may miss slang/negation and may merge genuinely distinct reports. No resident identity inference. Ambiguous locations stay unresolved; no automatic nearest-DMA guess. A report cluster is not a unique resident count.
- Rank weights, cutoffs, time windows, confidence caps, shift logic and synthetic variability are engineering assumptions, not learned/calibrated probabilities. No field truth, real traffic/travel times, verified crew-job duration or actual hydraulic topology is supplied.
- Human operator decides assignments, escalation and closure. Existing cases retained in audit. No autonomous dispatch, excavation, shutoff, change in service, billing or enforcement. The engine has no operational actuator integration.
- The current core is in-memory and read-only ranking; persistent transactional state, authorization, safe logging/PII policy, retry/cached snapshot across outages and actual deployed API tests must be supplied by backend. Do not treat its sample audit as durable production audit.

## Version 2 extensions

The original data files remain unchanged. The persistent-change warning uses a protected synthetic baseline and a resettable positive daily CUSUM-like heuristic. Legitimate night demand can produce the same signal; uncorroborated rises are verification-first. The additional seeded stress sequences are generated only in evaluation scripts and are not training data. The paired v1/v2 results are post-development engineering checks, not measured deployment accuracy. Supplied coordinate polygons cover two DMAs only; no synthetic additional polygons were invented. Sensor freshness thresholds (60-minute explicit heartbeat, 6-hour open event without heartbeat, 36-hour daily metric) are assumed prototype parameters, not real utility operating standards. See RESEARCH_AND_VALIDATION.md.

## Version 3 adversarial data and limits

`adversarial.py` creates distinct seeded temporal situations across six existing DMA anchors, 10,000 multilingual reports, 5,000 invalid metric mutations and 5,504 metrics for 128 new synthetic DMA identities. These are evaluation-only inputs; no real-world network or independent field labels are supplied. The generated reference can be biased and drift warnings can also reflect legitimate demand or operational changes. The 42-day persistent-shift test intentionally exposes rolling reference contamination; the warning is verification-first. A fixed numeric magnitude limit of 1e12 is a prototype guard, not a utility standard. Refer to ADVERSARIAL_RESULTS.md for imperfect detection counts and explicit limitations.
