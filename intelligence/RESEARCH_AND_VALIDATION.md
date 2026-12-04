# Research and validation — v2.0.0

## Scope and sources

The organizer's nine-page problem statement is the authority for this prototype. Sections 7–9 require distinct roles, conflict-aware fusion and B/C replays; sections 12–16 require labelled extended history, safe data handling, documented evidence, and a complete deployed operator application. The intelligence engine does not claim to be a hydraulic simulator or final submission.

The following research informed our engineering choices. We consulted public article metadata, abstracts and accessible text; we did not reproduce the papers' experiments or claim their reported performance.

| Reference | Design implication |
|---|---|
| Vrachimis et al., *Battle of the Leakage Detection and Isolation Methods*, Journal of Water Resources Planning and Management (2022), https://doi.org/10.1061/(ASCE)WR.1943-5452.0001601 | Compare leak detection across different failure modes; flow/pressure benchmarks are useful, but BattLeDIM's virtual network is not equivalent to the organizer's daily synthetic DMA data. |
| *Review of model-based and data-driven approaches for leak detection and location in water distribution systems*, Water Supply (2021), https://doi.org/10.2166/WS.2021.101 | Robust baseline statistics and sequential change detection are appropriate for a CPU-only prototype. Model-based localization would require unavailable topology and calibration. |
| *Minimum Night Flow Estimation in District Metered Areas*, Water (2024), https://doi.org/10.3390/w16243642 | Minimum night flow includes legitimate consumption. Treat elevated night flow as an investigation signal, not a measured leak rate. |
| *Leakages in Water Distribution Networks: Estimation Methods, Influential Factors, and Mitigation Strategies—A Comprehensive Review*, Water (2024), https://doi.org/10.3390/w16111534 | A water balance has multiple sources of uncertainty. Apparent loss is not confirmed physical loss. |
| *Modelling the Leakage Rate and Reduction Using Minimum Night Flow Analysis in an Intermittent Supply System*, Water (2019), https://doi.org/10.3390/w11010048 | Supply interruptions and tank filling can complicate interpretation of nighttime flow. |
| *A Systematic Literature Review on Flow Data-Based Techniques for Automated Leak Management in Water Distribution Systems*, Smart Cities (2025), https://www.mdpi.com/2624-6511/8/3/78 | Complementary pressure and flow information and explicit evaluation of false alarms are preferable to a single anomaly detector. |
| Broder, *On the resemblance and containment of documents* (1997), https://doi.org/10.1109/SEQUEN.1997.666900 | Character shingles and set overlap provide a cheap duplicate candidate filter. We use exact trigram sets, not MinHash or a trained semantic model. |

## Implemented changes from v1

1. Add a one-sided daily CUSUM-like persistent-change statistic using the protected median/MAD reference. Reset on gaps, invalid quality or recovery. Positive z residuals accumulate after subtracting 0.5; individual residuals are capped at 5. A warning needs >=3 consecutive positive days, CUSUM >=5, current z >=1.5, and no strong negative apparent-loss residual. Warning score is at most 0.45 before combination with the original instantaneous score. This is an engineered heuristic, not a statistically calibrated control chart. Night-flow-only flags with weak pressure/apparent-loss support remain verification-first, confidence <=0.48. Distinct policy caps still apply.
2. Sensor heartbeat expiry: a reported live heartbeat older than 60 minutes is stale; an open event without a heartbeat older than six hours is degraded. Daily metric age >36 hours is stale. Thresholds are engineering defaults for this prototype, not a utility SLA. Historical pressure events are not fresh pressure samples. Global feed down safely degrades all DMAs, but partial feed degradation remains per DMA. A newer valid reading and current heartbeat allow individual recovery.
3. Citizen NLP: intent-specific simple negation handling, expanded BN/EN/Banglish phrases, normalized exact-copy detection, forward/cyclic explicit duplicate links, bounded 64-candidate comparison using character-trigram Jaccard and sequence similarity, capped social-only evidence strength (1.35), and deterministic ordering for equal timestamps. Clusters are estimated incidents, not unique people. Distinct complaints can be merged conservatively; unrecognized phrases remain unclear.
4. Geolocation: intersect positive hint, alias and polygon evidence; refuse conflicting mappings. Only the two supplied polygons are used; a missing polygon does not imply a negative geographic match. Coordinates are synthetic.
5. Safety: rollback failed scenario replays, reject contradictory quality flags, boolean numeric inputs, nonfinite values, negative pressures, and impossible closure chronology. Public case transitions cannot be bypassed merely by naming the actor scenario_E. Reject future closures and retain the previous state. Validate role result shape and finite score before fusion; malformed outputs cause fallback. Add per-DMA quality metadata; preserve the previous integration contract.
6. Missing inflow/pressure prevents direct acoustic/pressure recommendation. Apparent loss is reported as unavailable when missing. CUSUM warnings are explained in the operator narrative. Generated history no longer recursively extends itself if generation is repeated.

## Executed evidence

- `validate.py`: 47 original regression checks, all passing. Six scenario replays (A–E and BC), six invalid rows, optional holdout, all four role failures, all-role fallback, case lifecycle, 20 synthetic baseline seeds and 120 local concurrent ranking requests.
- `stress_test.py`: 43 additional assertions, all passing; 84 deterministic synthetic sequences (seven cases x 12 seeds). Includes heartbeat expiry, recovery, 500 reposts, future observations, malformed role outputs, ambiguous quality flags, coordinate-only reports, duplicate cycles and conflicting mapping, case-transition safety and replay order invariance.
- `compare_versions.py`: 84 matched sequences per version. The frozen v1 reference is evaluation-only (`evaluation/reference_v1.py`); do not import it into production. Both versions flag 12/12 obvious-loss fixtures and 0/12 of each steady, billing, demand-only, recovery and isolated mild-spike fixture. v1 flags 0/12 persistent weak night-uplift cases; v2 flags 12/12. Those uplift cases are intentionally ambiguous and verification-first. Flag means temporal score >=0.25, not confirmed leak.

All results are available as JSON under `evidence/`. The synthetic examples were designed after seeing the competition task; this is not independent validation, calibrated uncertainty, or a generalizable real-world accuracy estimate. The two holdout rows are provided by the organizer and are too small to support such a claim. The comparison uses a fixed seed and identical fixtures for each version. It is not an official score, and no hidden judge data were used.

## Run

```sh
python -m pip install -r requirements.txt
python validate.py
python stress_test.py
python compare_versions.py
```

## What remains

The final application, durable audit, actual HTTP load test, deployment and observability checks depend on the teammate's repository. The engine does not synchronize mutable writes internally. The API adapter must authenticate operator identity, bound payloads, serialize writes and atomic snapshot publication, and persist the audit. The engine is not a complete security boundary, full natural-language understanding system, hydraulic model or real-world calibrated detector. The benchmark included is an in-process benchmark only. Re-run all suites and perform an actual deployed API load test on final hardware.
