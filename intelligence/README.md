# NeuraHack 2026 — decision intelligence engine v4.1.0

CPU-only Python package implementing the intelligence portion of the Water Loss & Leak Prioritization Command Platform. The original organizer Data_Pack is included unchanged (excluding archive metadata). This is not the final combined application: infrastructure, persistent storage, frontend and deployed HTTP verification remain with the integration team.

## Quick start

Python 3.10+; no GPU, external APIs, model weights or secrets required.

```sh
python -m pip install -r requirements.txt
python validate.py
python stress_test.py
python compare_versions.py
python adversarial.py --seeds 160 --flood 10000
python -m neura_ai.cli --out evidence/baseline.json --history evidence/generated_history.csv
python -m neura_ai.cli --scenario B --out evidence/demo_B.json
python -m neura_ai.cli --scenario C --out evidence/demo_C.json
python -m neura_ai.cli --scenario BC --out evidence/demo_BC.json
python -m neura_ai.cli --scenario E --out evidence/demo_E.json
python -m neura_ai.cli --disable temporal --invalid --out evidence/demo_failure.json
```

Each CLI call starts from a clean baseline. All times in replay are simulated UTC (initial 2025-12-01 18:00Z = December 2 00:00 Bangladesh time), not the current clock. Each scenario advances only as necessary. B and C can run together. A, D and E should normally be independent replays. Replaying an already applied scenario is idempotent.

## Architecture

```mermaid
flowchart TD
    A[CSV/JSON and future DB adapter] --> B[Schema validation + quality + rejection audit]
    B --> T[Temporal robust baseline]
    B --> H[Hydraulic stress and freshness]
    B --> N[Multilingual NLP and report clusters]
    B --> I[Impact and SLA]
    T --> F[Conflict-aware fusion]
    H --> F
    N --> F
    I --> F
    F --> R[Priority, confidence, evidence, crew recommendation]
    R --> U[Teammate operator API and UI]
    U --> C[Human case transitions and persistent audit]
    C --> B
    B --> O[Logs and metrics]
    F --> O
    C --> O
```

## Implementation and policy

- Temporal: protected 14+ day reference, 49-day lookback with recent seven days excluded; per-DMA median and scaled median absolute deviation, floors against zero variance. Daily duplicate snapshots collapse to the latest record. Separate night-flow uplift and excess apparent loss; persistence supplements but cannot override current normalization. Billing flags and negative loss signatures are artifacts. Demand is detected through joint consumption and inflow movement and near-constant night flow/loss; can coexist with physical loss.
- Hydraulic: severity with exponential decay after event end (18-hour constant); stale/offline signals discounted, missing or old readings marked. Explicit sensor status and last-live time are preserved independently of event readings.
- Citizen: Unicode normalization including Bangla digits, phrase-based intent, explicit duplicate links and fuzzy normalized text or short time/same social channel/intent grouping. Gazetteer aliases handle missing hints; contradictory/ambiguous mappings are withheld. Six-hour window. Social-only clusters discounted, vague text contributes zero, score saturates. Clusters are estimates, not independent people.
- Impact: urgency from case age/SLA, critical-site types, population, excess apparent loss. No real asset or customer identity. SLA interpreted as remaining at the original replay time; elapsed replay hours subtracted (assumption).
- Fusion: 44% temporal, 21% hydraulic, 19% citizen, 16% impact; corroboration bonus, verification bonus for unsupported complaints, meter audit priority for billing artifacts. Scores bounded [0,100]. Confidence is an uncalibrated evidence index, not a leak probability. Report-only conflict cap 0.42; billing cap 0.55; missing source cap 0.50; stale cap 0.35; failed role cap 0.30. All roles down triggers conservative SLA fallback. Human review is always required.
- Crews: highest-ranked compatible case first; only available/on-shift crews, at most one immediate recommendation per crew; ties favor same zone. No excavation recommendation, automatic dispatch, valve operation, billing or punitive action. This is an immediate decision heuristic, not a travel-time route or multi-job shift optimizer.
- Explanations: deterministic fields, English and Bangla; no external LLM. The API exposes component scores, source report/event/work-order IDs, timestamps, baseline statistics, conflicts, alternatives and action. `source` and `policy_version` are documented extensions.

## Evidence

`evidence/validation_summary.json` contains the executed test assertions. `scenario_A.json` through `scenario_E.json` and `scenario_BC.json` contain complete snapshots and audits. `fallback_*.json`, `role_contributions.json`, `holdout.json`, `invalid_ingest.json`, `case_lifecycle.json`, `seed_sensitivity.json` and `local_benchmark.json` support judge review. `generated_history.csv` has generated rows only. Raw starter CSVs remain unchanged. Run validate.py on the final deployment environment to regenerate machine-specific results.

## Demo sequence

1. Load base; show top two suspected physical-loss areas. Open evidence and highlight four nonzero role contributions and one compatible crew suggestion. A human assigns/acknowledges the case.
2. Reset and replay B. Show Dhanmondi rises in queue without declaring a leak: 10 reports, four estimated clusters, three meaningful clusters; verify first. Open report IDs and duplicate reasons.
3. Reset and replay C. Show Mohammadpur and Mirpur degraded individually, original metric timestamps unchanged; Dhanmondi remains live. Show last-live times separately. No automatic dispatch.
4. Replay B+C on clean baseline as tie-break rehearsal.
5. Independent replay E: show preserved owner, closure reason and audit entry; rank refresh. Explain remaining historical pressure signal rather than deleting evidence.
6. Disable temporal role; show fallback and confidence reduction. Disable all roles to show independent manual SLA queue. Import invalid fixture and show six rejected rows.
7. Show deployed health, logs, API latency/errors and case audit in teammate's application. These must be tested after integration.

## v2 robustness additions

Read `RESEARCH_AND_VALIDATION.md` for the research rationale, all changes, paired v1/v2 comparison and limitations. The API remains additive-compatible with v1. Added fields include `quality`, temporal CUSUM evidence, pressure reported/effective status and citizen cluster intents. Missing inputs and uncorroborated night-flow changes trigger verification-first rather than dispatch recommendations. All confidence values are evidence indices, not probabilities. `stress_test.py` contains 43 additional assertions; `compare_versions.py` uses a frozen evaluation-only v1 baseline. The 47 original regression checks still pass. The `evaluation/` folder is never needed by the production engine.

See DATA_NOTE.md, INTEGRATION.md and RUBRIC.md for assumptions and remaining integration obligations.

## v3 adversarial upgrade

Use `TEAM_SYNC.md` as the integration handoff and `ADVERSARIAL_RESULTS.md` for executed results. V3 adds nested role-output validation, observation collision rejection, a long-running generated-anchor drift warning, independent demand-like evidence, and verification-first pattern labels for uncorroborated night flow. The original 90 checks pass. The 2,560-case paired evaluation plus flood, invalid ingest, 136-DMA scale, and fault combinations is reproducible via `adversarial.py`. `compare_versions.py` is retained as the original frozen v1/v2 comparison; the new comparison is v2/v3. All evaluation labels are outside inference. A full report-flood snapshot is large; cache immutable snapshots and paginate evidence at the HTTP layer.

## v4 team merge (recommended integration baseline)

Read `MERGE_REVIEW.md` and the v4 addendum in `TEAM_SYNC.md`. Production uses `neura_ai` with the existing lightweight dependency set. The original third teammate implementation is preserved under `evaluation/teammate_original`, for reproducibility and optional independent diagnostics, not as an additional dispatch authority.

```sh
python service_test.py
# Optional comparison / ML second-opinion dependencies:
python -m pip install -r requirements-evaluation.txt
python compare_teammate.py --seeds 160
python compare_teammate.py --seeds 8 --iforest
python cross_generator.py --cases 100
python peer_second_opinion.py --scenario BC --out evidence/peer_second_opinion_BC.json
```

The first three primary regression suites are `validate.py`, `stress_test.py`, `adversarial.py --seeds 160 --flood 10000`. v4 retains the numerical v3 fusion algorithm; its multilingual lexicon and operator metadata are extended. Use `neura_ai.service.IntelligenceService` for a single-process synchronized API facade. It is not a database, distributed lock, authentication layer, or deployed HTTP service.


## V4.1 compatibility update
Production policy version is 4.1.0. Existing ranking and service interfaces are unchanged. `recent_repairs` is an additive list of recent human-recorded leak repair closures (48-hour display window), with `wo_id`, `closed_at`, `resolution_code`, and `assignee_role`; never interpret it as proof that a new anomaly is impossible. See `FINAL_PEER_REVIEW.md` and `AI_ENGINE_CONTEXT.md` before integration. Freeze the new release using `python verify_engine.py .`. Keep v4.0.0 as rollback, and do not combine source files or run two independent authoritative rankers.
