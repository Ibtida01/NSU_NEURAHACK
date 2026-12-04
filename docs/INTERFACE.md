> **V4.1 migration:** The existing route names remain. Production uses `neura_ai` not `nrw_engine`. Priority factors are points, confidence is an evidence index; older log-odds examples below are historical. See FINAL_INTEGRATION.md.

# INTERFACE — how the ML modules plug into the platform

For the ML teammates. The backend (Saif) loads data, validates it, stores it, calls your modules,
survives their failures, and shows what they return. **All intelligence lives in your modules.**
The backend never computes scores, confidence, patterns, dedup, baselines or explanations.

## 1. Where your code goes

```
model/
  roles/
    temporal.py     # Temporal / NRW anomaly
    hydraulic.py    # Hydraulic / stress
    reports.py      # Citizen reports NLP
    impact.py       # Impact ranker (optional as a separate role)
  fusion.py         # REQUIRED: fusion + ranking policy
  fallback.py       # OPTIONAL: simple ranker used when fusion fails
  data/
    dma_metrics_history.csv   # generated history (see section 5)
  mock/             # Saif's fixtures with the same interface (no logic). Do not edit.
```

- Role list comes from env `ROLES=temporal,hydraulic,reports,impact`. New role = new file + add its name. No backend change.
- `USE_MOCK=1` → backend loads `model.mock.*`. `USE_MOCK=0` → backend loads `model.*` (your code).
- Allowed packages: anything already in `code/backend/requirements.txt` (pandas, numpy, scipy, scikit-learn).
  Need another? Tell Saif to pin it. CPU only; each role must finish in **< 5 s** (env `ROLE_TIMEOUT_S`).

## 2. Input you receive: `state`

`state: dict[str, pandas.DataFrame]`, one DataFrame per entity, columns as in `Data_Pack/schemas/`:

| Key | Notes |
|-----|-------|
| `dma_master` | |
| `dma_metrics` | `data_quality_flags` is a **list** (already split on `\|`). `ts` is a string (UTC ISO). Column `is_generated` (bool). |
| `dma_flag_overlays` | Scenario C flags-only rows: `dma_id`, `ts` (when flags apply), `data_quality_flags` (list). Last known metric values stay in `dma_metrics` with their original `ts`. |
| `feed_status` | Scenario C sensors: `sensor_id`, `dma_id`, `feed_status`, `last_live_at`, plus `global_ingest_status`. Empty until C is ingested. |
| `citizen_reports` | Raw, not deduplicated. `"null"`/empty → NaN. |
| `work_orders` | Live case table (includes status changes from the UI and Scenario E). |
| `pressure_events`, `critical_sites`, `crews`, `landmark_gazetteer` | As in samples. |

- Only schema-valid rows reach you. Invalid rows are rejected and logged by the backend.
- **`ground_truth_tag` is removed** before your code sees `state` (s12 rule). Use the raw CSVs offline for validation.
- `as_of: datetime` (UTC, tz-aware) = the simulated "now". Default `2025-12-01T18:00:00Z`.

## 3. Role contract

```python
# model/roles/<name>.py
VERSION = "temporal-0.1"

def run(state: dict, as_of: datetime) -> list[dict]:   # list of Signal
    ...
```

Signal (one per DMA the role has an opinion on):
```python
{
  "dma_id": "DMA-GUL-014",
  "role": "temporal",                    # your role name
  "pattern": "night_flow_uplift",        # snake_case; UI turns it into a label
  "score": 0.72,                         # 0..1, how strongly this role flags the DMA
  "confidence": 0.8,                     # 0..1
  "evidence": [                          # every number the UI shows must come from here
    {"field": "night_flow_kl_h", "value": 21.5, "baseline": 18.4, "delta": 0.17,
     "ts": "2025-12-01T00:00:00Z", "source": "dma_metrics"}
  ],
  "caveats": ["Baseline uses generated history (21 of 28 days)"]
}
```

## 4. Fusion contract

```python
# model/fusion.py
VERSION = "fusion-0.1"

def fuse(signals: dict[str, list[dict] | None], state: dict, as_of: datetime) -> list[dict]:
    # signals["reports"] is None when that role is down/disabled/timed out → fuse the rest, say so in caveats
    # return QueueItems sorted best-first; backend assigns rank = position
```

QueueItem:
```python
{
  "dma_id": "DMA-GUL-014",
  "priority_score": 81.0,                # 0..100
  "confidence": 0.55,                    # 0..1, after your stale/conflict handling
  "review_required": True,
  "review_reasons": ["stale_feed"],      # stale_feed | signals_conflict | report_only | role_down | low_confidence | unmatched_location
  "patterns": ["night_flow_uplift", "report_cluster"],
  "factors": [                           # drawn as the stacked factor bar, grouped by role
    {"role": "temporal", "name": "Night-flow uplift", "value": "+17% vs 28d", "points": 32.0},
    {"role": "reports", "name": "Report cluster", "value": "2 unique in 6h", "points": 14.0}
  ],
  "agreement": {"temporal": "agrees", "hydraulic": "agrees", "reports": "agrees", "impact": "neutral"},
                                          # agrees | conflicts | neutral | missing
  "next_step": "Acoustic survey — verify before excavation",
  "next_step_crew_type": "acoustic_survey",   # crews.crew_type enum
  "alternatives": [{"explanation": "Billing artifact", "status": "rejected", "reason": "Inflow rose with night flow"}],
  "caveats": ["Pressure feed stale since 14:32 UTC"],
  "evidence": [ /* Signal evidence items you want on the case card */ ],
  "impact": {"nrw_kl_day_low": 42, "nrw_kl_day_high": 55, "population": 42000, "critical_site_ids": ["SITE-001"]},
  "rank_frozen_at": "2025-12-01T14:32:00Z",   # or null
  "alert_bn": "…", "alert_en": "…",            # text bound to evidence fields only
  "summary": "Many reports, meters normal. Treat as unverified.",   # optional, 1 sentence for the queue panel
  "rule_fired": "reports high while meters flat → verify first"      # optional, shown in the fusion box
}
```

## 5. Generated history (required by s12)

Put it at `model/data/dma_metrics_history.csv`, same columns as `dma_metrics.csv` plus `is_generated=true`.
The backend loads it at startup **without overwriting original rows** (same `dma_id`+`ts` → original wins).
Document the method in `docs/DATA_NOTE.md`.

## 6. What the backend does when your code fails

| Failure | Backend behaviour |
|---------|-------------------|
| Role raises / times out / returns bad shape | Role marked `down`; `signals[name] = None`; fusion runs on the rest; UI shows `ROLE GAP` |
| Fusion raises / bad shape | `fallback.rank(state, as_of)` if it exists, else last good queue snapshot; every item `review_required`; UI shows `FALLBACK` |
| Import error at startup | Same as above, logged; app still starts |

## 7. Checklist for you

- [ ] Each role file exposes `VERSION` and `run(state, as_of)`
- [ ] `fusion.py` exposes `VERSION` and `fuse(signals, state, as_of)`, handles `None` roles
- [ ] Only evidence-bound numbers in text; safe wording ("suspected loss", "needs verification")
- [ ] Generated history CSV + `docs/DATA_NOTE.md`
- [ ] Role cards + validation numbers for the About page (send text to Saif)

Test locally: `cd code/backend && USE_MOCK=0 .venv/bin/uvicorn app.main:app --reload` then open `http://localhost:8000/queue`.
