# Responsible-design note: human review boundaries

## What the engine never does

* **No automatic action.** Every item has `auto_dispatch_allowed: false` and `dispatch.requires_human_approval:
  true`. Crews are *suggested*, never dispatched. The engine does not touch billing, service or valves.
* **No verdicts.** The output uses the wording *suspected loss*, *needs verification* and *unusual pattern*.
  `illegal_connection_review` work orders are treated as a review category, never as a finding.
  `safe_wording()` strips theft / illegal / fraud terms in English and Bangla, and a test asserts that no
  explanation contains them.
* **No false certainty on bad data.**
  * Stale, offline or estimated inputs cap confidence at *low*.
  * Stale inputs freeze the rank at the last live-data assessment, and the caveats carry timestamps.
  * A failed or disabled role contributes nothing and the gap is shown.
  * If the whole pipeline fails, the fallback ranker marks every item for review.
* **No invented numbers.** Explanations are templates filled only from stored values. Each evidence item lists the
  fields it cites (`dma_metrics[DMA-GUL-014@2025-12-01T00:00:00Z].night_flow_kl_h`).
* **No ground-truth leakage.** `ground_truth_tag` is isolated as `_gt_tag`. A test poisons it and checks that the
  ranking does not change.
* **No PII in logs.** Logs are JSON lines, and report text is redacted (phones, e-mails) before logging. All IDs in
  the data are synthetic.

## When a human must decide (`review_required = true`)

| situation | why a human | what the engine suggests |
|---|---|---|
| Confidence *low* (< 0.45) | not enough trustworthy evidence | verify before acting |
| Signals conflict (reports vs meters, flow vs pressure) | the cause is ambiguous | verify first; both sides shown with their log-odds |
| Degraded inputs (stale/offline feed, estimated metrics) | data may be out of date | act on last-known data now, or wait for the feed |
| Likely data artifact (billing batch) | confirm it with the billing team | desk review; record it as a false positive |
| Report-driven suspicion | complaints may be a local issue or a rumour | call back reporters; spot-check pressure |
| Unusual pattern / open WO not corroborated | no known signature | NRW analyst classifies it |
| Role down or fallback ranker | partial intelligence | manual review of the queue |
| Unmapped or ambiguous reports | location uncertain | analyst maps the report to a DMA |

Even items with *high* confidence go to the coordinator for approval. `human_decisions[]` lists what is still open,
for example "Approve or change the suggested acoustic verification before any excavation".

## Known false-positive sources (documented, not hidden)

| look-alike | how it is handled |
|---|---|
| Billing batch | metered ↑ with inflow flat gives `data_artifact`, even without the flag (100% in validation) |
| Demand surge (heat) | metered and inflow rise together with night flow flat gives `demand_surge`, not a loss |
| Viral social posts | dedup, channel weighting and a social-only confidence cap give verification first, not a high-confidence leak |
| Background / small leaks (< 6%) | below single-day meter detectability; surfaced through drift or corroboration, with modest confidence |
| Synthetic baselines | R1 confidence lowered when more than half the baseline is generated |
