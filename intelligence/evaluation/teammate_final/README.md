# nrw_engine: the decision core

This package holds the ML and algorithm part of the Water Loss & Leak Prioritization Command Platform.
It turns the data pack into a ranked investigation queue. Each queue item carries a confidence value, a
`review_required` flag, evidence, explanations (EN/BN/Banglish), alternative hypotheses and a crew suggestion.
The backend wraps it in an API and UI; nothing in here serves HTTP.

```
Data/ ──▶ ① ingest + validate ──▶ ② extended history ──▶ ③ features
                │ rejects + logs                         │
                ▼                ┌──────────────┬─────────┴────┬──────────────┐
            audit log            ▼              ▼              ▼              ▼
                           R1 temporal    R2 hydraulic   R3 reports NLP  R4 impact
                           (NRW anomaly)  (stress)       (BN/EN/Banglish) (ranker)
                                 └──────────────┴──────┬───────┴──────────────┘
                                                       ▼
                                   ④ fusion policy (log-odds + ordered rules)
                                                       ▼
                                   ranked queue · confidence · review_required ·
                                   next step · crew plan · EN/BN explanations
```

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -r engine/requirements.txt
cd engine
../.venv/bin/python -m nrw_engine                      # baseline queue
../.venv/bin/python -m nrw_engine --scenario B --card DMA-DHN-003
../.venv/bin/python -m nrw_engine --scenario C -v      # degraded mode with caveats
../.venv/bin/python -m nrw_engine --invalid            # reject + log demo
../.venv/bin/python -m nrw_engine --disable hydraulic  # one role down
../.venv/bin/python -m nrw_engine --fail-pipeline      # fallback ranker
../.venv/bin/python -m pytest -q                       # 28 tests: ingest, roles, scenarios A-E, resilience
../.venv/bin/python scripts/validate.py                # synthetic validation -> docs/VALIDATION.md
```

The data directory comes from `$NRW_DATA_DIR`. If that is unset, the engine uses `../Data_Pack`, then `../Data`.

## Backend integration (the whole contract)

```python
from nrw_engine import Engine

eng = Engine()                       # or Engine(data_dir="/data/Data_Pack")
eng.load_baseline()                  # samples + labelled generated history; also eng.reset()

# ingest (each returns {"accepted", "rejected_count", "rejected": [{row, reasons}], ...})
eng.ingest_file("dma_metrics", path)                 # any entity kind, CSV
eng.ingest_records("citizen_reports", [dict, ...])   # API payloads, same validation
eng.apply_feed_status(json_payload)                  # scenario C semantics
eng.apply_work_order_update(json_payload)            # scenario E semantics (audit, owner kept)
eng.replay("B")                                      # scenario bundles A-E
eng.ingest_invalid_sample()                          # demo: 6/6 rows rejected + logged

# read models
eng.rank()                    # {queue: [...], unmapped_reports, role_health, crews, system_caveats, ...}
eng.dma_detail("DMA-GUL-014") # item + every role output + daily time series (generated rows flagged) + polygon
eng.reports_view()            # every report with language, intents, DMA mapping, dedup group
eng.audit_log(); eng.rejects(); eng.health()

# resilience switches (for the demo endpoint)
eng.disabled_roles = {"hydraulic"}     # operator disables a role -> fused from the rest, gap surfaced
eng.failing_roles = {"reports"}        # simulate a crashing role
eng.force_pipeline_failure = True      # whole pipeline down -> fallback ranker, all items review_required
```

* `rank()` is cached per state version, so repeated calls cost nothing. That makes it the right path to load test.
  A fresh compute takes about 60–100 ms for 8 DMAs. The first call after start-up takes about 1 s while imports
  load.
* `Engine` is thread-safe: one `RLock` guards every mutation and every compute.
* Logs are one JSON object per line on the `nrw_engine` logger. The events are `ingest.accepted`,
  `ingest.rejected`, `ingest.feed_status`, `scenario.replayed`, `fusion.decision`, `role.error`,
  `fallback.activated` and `case.work_order_updated`. Report text is redacted (phones, e-mails) before it is
  logged.
* Case workflow state belongs to the backend: assign, ack, escalate and close, plus who owns each case. The engine
  only records data-level events in its audit log (work-order merges, overlays, scenario replays).

### Queue item (one per DMA, sorted by `rank`)

| field | meaning |
|---|---|
| `rank`, `priority` | position and score; `priority = attention x (0.55 + 0.45 x impact)` |
| `p_loss`, `p_service` | fused probability of a physical loss, and of a customer-supply problem |
| `confidence`, `confidence_value` | `high/medium/low` and 0–1; capped low on stale data, medium on conflicts |
| `review_required`, `auto_dispatch_allowed` | human-review flag; dispatch is **never** automatic (always `false`) |
| `decision`, `decision_label`, `headline` | e.g. `report_driven_suspicion` / "Report-driven suspicion - verify first" |
| `factors` | per role: score, confidence, status, log-odds contribution, weight (the visible ranking factors) |
| `evidence[]` | `{role, code, text, direction(+/-/0), value, fields[]}`; `fields` cite the stored values used |
| `conflicts[]` | e.g. `reports_vs_meters`, `flow_vs_pressure` |
| `next_step` | `{code, label, crew_type, field}`; always verify before excavation |
| `suggested_crew`, `crew_note`, `dispatch` | crew-limited suggestion (greedy by rank, respects capacity) |
| `hypotheses[]` | alternatives considered, with plausibility |
| `human_decisions[]` | what the coordinator still has to decide |
| `caveats[]`, `degraded`, `rank_frozen_since`, `data_freshness` | honesty about stale/missing inputs |
| `nrw_band_kl_day`, `critical_sites[]` | impact context |
| `explanation_en`, `explanation_bn`, `explanation_banglish` | operator card and alerts (templated from stored values) |
| `policy_trace[]` | every fusion rule that fired, with its reason |
| `policy_version`, `model_version`, `computed_at` | versioning |

There are example outputs in `docs/samples/` (`rank_baseline.json`, `rank_B.json`, `rank_C.json`).

## Where things are

| file | what |
|---|---|
| `nrw_engine/ingest.py` | schema-driven coercion and validation, reject + log, data-pack quirks |
| `nrw_engine/history.py` | labelled baseline generator (35 days per DMA) |
| `nrw_engine/features.py` | per-DMA robust baseline (median/MAD), z-scores, CUSUM drift |
| `nrw_engine/roles/temporal.py` | **R1**: night-flow / apparent-loss anomaly, billing and demand signatures, IsolationForest |
| `nrw_engine/roles/hydraulic.py` | **R2**: pressure events, feed freshness, work-order age / SLA, recent repairs |
| `nrw_engine/nlp.py`, `roles/reports.py` | **R3**: BN/EN/Banglish normalisation, intents, DMA mapping, TF-IDF dedup, viral damping |
| `nrw_engine/roles/impact.py` | **R4**: critical sites, population, NRW volume, SLA |
| `nrw_engine/fusion.py` | **fusion policy**: log-odds evidence fusion and ordered conflict / degradation rules |
| `nrw_engine/dispatch.py` | crew-limited suggestion |
| `nrw_engine/explain.py` | EN card, Bangla alert, Banglish alert; safe-wording guard |
| `nrw_engine/fallback.py` | fallback ranker |
| `nrw_engine/config.py` | every threshold and weight, plus policy and model versions |
| `nrw_engine/synth.py`, `scripts/validate.py` | synthetic labelled bank and evaluation |

Design details: [docs/INTELLIGENCE.md](docs/INTELLIGENCE.md) · data: [docs/DATA_NOTE.md](docs/DATA_NOTE.md) ·
safety: [docs/RESPONSIBLE_DESIGN.md](docs/RESPONSIBLE_DESIGN.md) · results: [docs/VALIDATION.md](docs/VALIDATION.md)
