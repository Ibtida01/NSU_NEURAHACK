# Intelligence design: 4 roles + fusion policy

```mermaid
flowchart LR
  subgraph Ingest
    F[CSV / JSON / API records] --> V[schema coercion + validation]
    V -->|bad rows| RJ[(rejects + JSON log)]
    V --> S[(engine state + audit)]
    G[labelled history generator] --> S
  end
  S --> R1[R1 Temporal / NRW anomaly<br/>median-MAD z, CUSUM, signatures,<br/>IsolationForest]
  S --> R2[R2 Hydraulic / stress<br/>pressure events, feed freshness,<br/>WO age + SLA, repairs]
  S --> R3[R3 Citizen reports NLP<br/>BN/EN/Banglish, intents, DMA mapping,<br/>TF-IDF dedup, viral damping]
  R1 & R2 & R3 --> R4[R4 Impact ranker<br/>critical sites, population,<br/>NRW band, SLA]
  R1 & R2 & R3 & R4 --> FU{Fusion policy<br/>log-odds + ordered rules}
  FU --> Q[ranked queue · confidence · review_required]
  Q --> D[crew-limited suggestion] --> X[EN card · Bangla / Banglish alert]
  FU -. fusion.decision events .-> L[(logs / metrics)]
  FU -. pipeline failure .-> FB[fallback ranker]
```

Every role returns the same contract (`roles/base.py`):

* `score`: the role's own probability-like estimate
* `confidence`: how far to trust the reading, given data quality, freshness and coverage
* `status`: `ok`, `degraded`, `missing`, `error` or `disabled`
* `patterns` and `evidence[]`: each evidence item cites the stored fields it used
* `details`

## R1: Temporal / NRW anomaly (`roles/temporal.py`)

**Baseline.** Each DMA is compared with its own median/MAD over 28 clean days. The 3 most recent days are excluded
so a slow drift cannot hide inside the baseline. Flagged rows are excluded too, and sigma has a floor.

**Signals:**

| signal | when it fires |
|---|---|
| night-flow uplift | robust z ≥ 3 and ≥ +6% |
| drift | CUSUM on night-flow z (k = 0.5, h = 4) and ≥ +5% |
| apparent-loss rise | z ≥ 3 and ≥ 2% of inflow |

**Signatures** separate physical loss from look-alikes:

| pattern | signature |
|---|---|
| `physical_loss_suspected` | night flow ↑ **and** apparent loss ↑ (or a very large single signal) |
| `billing_artifact` | metered ↑, inflow flat (< 3%), apparent loss collapses or goes negative; or the `billing_batch` flag |
| `demand_surge` | metered ↑ and inflow ↑ together; night flow flat |
| `multi_cause` | demand surge **and** physical loss on the same day |
| `unusual_pattern` | a single signal, or an IsolationForest outlier that matches no signature |

**Score.** `s = sigmoid(-3 + 6 · strength)`, where `strength = 0.55·nf + 0.35·al + 0.10·drift`. Strength can reach
1.5 for extreme anomalies, and s is capped at 0.99. Flat metrics give s ≈ 0.05, which is evidence *against* a loss.

**Confidence** starts at 0.9 and is multiplied down for each problem:

| condition | factor |
|---|---|
| fewer than 21 baseline days | 0.8 |
| more than 90% of the baseline generated | 0.8 |
| row flagged `stale` | 0.45 |
| row flagged `estimated` | 0.7 |
| billing day | 0.75 |
| no inflow reading | 0.8 |
| observation older than 48 h | 0.85 |
| observation older than 96 h | 0.5 |

**NRW band.** The band spans two estimates: apparent-loss excess, and night-flow excess × 20 h, widened by ± sigma.

## R2: Hydraulic / stress (`roles/hydraulic.py`)

* **Pressure events.** Strength = 0.7 × severity + 0.3 × (kPa below the 200 kPa nominal). An ongoing event counts
  in full. An event that has ended decays exponentially (12 h) and is dropped after 24 h.
* **Feed freshness sets the confidence, not the score.**

  | feed state | confidence |
  |---|---|
  | live, with a heartbeat | 0.9 |
  | stale | 0.9 · e^(−minutes/90), floor 0.15 |
  | offline | 0.05 |

  A stale or offline feed therefore shrinks R2 toward "unknown". It never reads as "no stress".
  "Pressure normal" (negative evidence) is claimed only when a live heartbeat was actually received.
* **Work orders.** Strength = type weight × (0.4 · priority + 0.35 · age + 0.25 · SLA urgency). Type weights:
  suspected leak 1.0, pressure survey 0.6, meter audit / illegal-connection review 0.25. The illegal-connection
  review is a category only and is never treated as a finding.
* **Recent repair.** A work order closed in the last 72 h with a resolution code counts as negative evidence
  (scenario E).
* **Score.** `s = sigmoid(-2.2 + 3·pressure + 2·wo − 0.6·[live & normal] − 1.2·[recent repair])`

## R3: Citizen reports (`nlp.py`, `roles/reports.py`)

1. **Normalize.** NFC, remove the chandrabindu, normalize the nukta, convert Bangla digits, strip punctuation,
   lowercase.
2. **Detect the language.** Bangla script vs Latin. Latin text with Banglish lexicon hits is `banglish`. The
   provided label is kept, and mismatches are flagged.
3. **Classify intent.** A BN/EN/Banglish lexicon with fuzzy matching (rapidfuzz ≥ 86) and negation handling
   ("জলাবদ্ধতা না" is *not* waterlogging). Intents: visible leak, no water, low pressure, dirty water,
   waterlogging, vague.
4. **Map to a DMA.** Votes come from four sources:

   | source | confidence |
   |---|---|
   | hint | 0.9 |
   | gazetteer alias | 0.85; Bangla case suffixes tolerated (বেড়িবাধে → বেড়িবাধ) |
   | fuzzy alias | 0.7 |
   | geo | polygon 0.85, nearest centroid ≤ 1.2 km 0.6 |

   Votes that agree combine as a noisy-OR. Votes that conflict are flagged for review. A partial name that
   matches two DMAs ("Mirpur") is left unmapped and flagged for review.
5. **Deduplicate.** Union-find over three kinds of link:
   * explicit `duplicate_of`
   * TF-IDF character n-gram (2–4) cosine ≥ 0.55 within 3 h, same place, copy-like channel
   * social posts in the same DMA with the same claim within 60 min (amplification)
6. **Score independent evidence, not volume.**
   * Each group gets the weight of its best channel: call centre / ward booth 1.0, app 0.85, social 0.45.
   * Vague groups count ×0.5 and visible-leak groups ×1.25.
   * Groups decay with time (12 h) and are ignored after 72 h. Reports made before a repair closed are
     discounted (×0.2).
   * `s = prior + (0.92 − prior)(1 − e^(−eff/2))`. No reports means the role stays neutral.
   * A social-only cluster has its confidence capped at 0.4.

## R4: Impact (`roles/impact.py`)

Impact = 0.35 · critical site + 0.25 · population + 0.25 · NRW volume + 0.15 · SLA urgency.

* **Critical site.** Hospital 1.0, clinic 0.85, school 0.6, scaled by distance from the report-cluster centroid
  (≤ 400 m ×1, ≤ 1 km ×0.6).
* **Population** is normalized across the DMAs.
* **NRW volume** is the midpoint of the band ÷ 150 kL/day.
* If an input is missing, the remaining weights are renormalized and confidence is lowered.

## Fusion policy (`fusion.py`)

**1. Evidence fusion** (weighted naive Bayes in log-odds):

```
logit(p_loss) = logit(0.12) + Σ_i w_i · c_i · (logit(s_i) − logit(0.12))      w = {temporal 0.6, hydraulic 0.4, reports 0.35}
p_service     = sigmoid(logit(0.12) + 1.0·c_R3·Δ_R3 + 0.6·c_R2·Δ_R2)           # customers affected locally
attention     = max(p_loss, 0.8 · p_service)
priority      = attention · (0.55 + 0.45 · impact)
confidence    = 0.15 + 0.85 · (0.55 · min(1, coverage/0.6) + 0.45 · |2·p_loss − 1|)   then capped by rules
```

* A role that is missing, failed or stale has a confidence near 0, so it adds nothing. **Stale data cannot create
  certainty.**
* Opposite-signed contributions cancel. That is how disagreement between signals shows up in the numbers, and the
  UI displays each contribution as a ranking factor.
* The weights sum to more than the impact share on purpose: R1 is the most direct physical evidence, and reports
  are the most manipulable.

**2. Ordered rules.** The first decision rule that matches wins. Modifier rules stack. Every firing is recorded in
`policy_trace`.

| rule | condition | effect |
|---|---|---|
| `ARTIFACT_BILLING` | billing signature, no physical loss | `data_artifact` → desk billing review, no crew; priority ≤ 0.25; review |
| `MULTI_CAUSE` | physical loss + demand surge | multi-cause narrative; acoustic verification |
| `PHYSICAL_LOSS` | R1 physical signature | acoustic crew, verify before excavation |
| `CONFLICT_REPORTS_VS_METERS` | report signal, meters flat (scenario B) | `report_driven_suspicion` → field verification first; confidence ≤ 0.60; priority ≤ 0.55; review |
| `REPORTS_WITHOUT_METERS` | report signal, no usable meters | verification first; confidence ≤ 0.50 |
| `HYDRAULIC_ONLY` | pressure event, no flow anomaly | pressure survey |
| `OPEN_WO_UNCORROBORATED` | suspected-leak WO open, flow flat | analyst review; keep on SLA |
| `RECENTLY_RESOLVED` | repair closed, metrics not anomalous (E) | monitor for 3 nights; priority halved |
| `UNUSUAL_PATTERN` | R1 anomaly without a signature | analyst review |
| `CONFLICT_FLOW_VS_PRESSURE` | R1 strong but live pressure normal | confidence ×0.85; caveat |
| `DEDUP_VIRAL` | duplicate flood | raw count vs independent sources recorded |
| `DEGRADED_MODE` | stale/offline feed or stale/estimated metrics (C) | confidence ≤ 0.44 (low); timestamps in caveats; **rank frozen** at the last live-data assessment if the inputs are stale |
| `ROLE_GAP` | role error/disabled | fuse the remaining roles; confidence ≤ 0.60; caveat |
| `HUMAN_REVIEW` | low confidence, conflict, degraded, artifact, report-driven, role gap | `review_required`; no auto-dispatch, ever |

**3. Alternatives considered.** The engine scores and lists these hypotheses, so the operator sees what else was
weighed:

* physical leak
* billing / meter artifact
* demand surge
* local supply issue
* sensor / data fault
* recently repaired
* no issue

## Crew-limited suggestion (`dispatch.py`)

* Assignment is greedy in rank order. Each item gets a crew whose type matches the next step (acoustic for
  verification, pressure survey, meter audit for desk review), from the same zone first, within
  `max_jobs_per_shift`.
* Jobs are unit-sized and each crew has a capacity, so greedy by priority is optimal for this problem shape.
* In the baseline, the single free night crew (CREW-N1, capacity 2) goes to ranks #1 and #2. Under scenario B the
  report flood is told "no crew free, queue for next shift".
* A suggestion is never a dispatch. `requires_human_approval` is always set.

## Explanations (`explain.py`)

* The EN card follows the problem statement's format: case, rank, pattern, evidence, impact, next step,
  confidence, caveats, disagreements, alternatives.
* The Bangla and Banglish alerts are templates filled from stored values only.
* All text passes `safe_wording()`. No theft or illegal-use language is ever emitted, and a test checks this.

## Fallback ranker (`fallback.py`)

The fallback is used if the whole pipeline throws. It ranks on open work orders, raw report counts and critical
sites. Every item is low confidence with `review_required`, and the result says `ranker: "fallback"`.

## Validation

* Real data-pack behaviour: `tests/` (28 tests), with outputs in `docs/SCENARIOS.md`.
* Synthetic accuracy and the comparison against single-signal baselines: `docs/VALIDATION.md`.
