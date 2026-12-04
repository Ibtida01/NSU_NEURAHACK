# NRW Command

**Water Loss & Leak Prioritization Command Platform | NeuraHack 2026**

NRW Command helps water utility operators decide which District Metering Areas (DMAs) to investigate first. It combines meter readings, pressure events, citizen reports and operational constraints to identify suspected water loss, distinguish alternative explanations and recommend a safe next step.

The system runs on CPU and keeps field decisions under human control. A high-priority investigation is not necessarily a confirmed leak.

## System architecture

```mermaid
flowchart TD
    A[Meter data, pressure events, reports, work orders] --> B[Schema validation and historical baseline]
    B --> T[Temporal anomaly detection]
    B --> H[Hydraulic stress and freshness]
    B --> R[Multilingual report analysis]
    B --> I[Operational impact]
    T --> F[Conflict-aware fusion]
    H --> F
    R --> F
    I --> F
    B --> K[SLA-based fallback ranker]
    F --> S[Rank, confidence, evidence and safe action]
    K -->|Primary intelligence unavailable| S
    S --> U[Operator dashboard and human-owned cases]
    U --> D[(SQLite records and audit journal)]
    D -->|Committed updates| B
    S --> M[Health, metrics and operational events]
    U --> M
```

The production intelligence engine is `neura_ai` v4.1.0. FastAPI exposes its results to the Next.js operator application. SQLite persists committed operations, accepted records and case history. The ranking cache and evidence pagination keep routine dashboard requests small. Earlier teammate models are retained for evaluation, not used as competing production rankers.

## Decision intelligence

| Role | Method | Fusion weight |
| --- | --- | ---: |
| Temporal | Per-DMA median/MAD, robust deviations, CUSUM-like persistence and baseline drift detection | 44% |
| Hydraulic | Pressure-event severity, time decay and feed freshness | 21% |
| Citizen | Bangla, English and Banglish intent extraction, negation handling, bounded duplicate clustering and landmark/coordinate resolution | 19% |
| Impact | SLA, work-order urgency, critical sites, population and excess apparent loss | 16% |

The base investigation score is `100 × clip(0.44T + 0.21H + 0.19R + 0.16I + B, 0, 1)`, where `B` represents applicable policy adjustments. The weights are domain-informed engineering choices, not learned coefficients. The policy accounts for corroboration, billing artifacts and report-only conflicts.

Priority measures investigation urgency on a 0–100 scale. Confidence is a separate, uncalibrated evidence-reliability index on a 0–1 scale. Missing, stale or contradictory signals can lower confidence and require verification. Isolation Forest is retained as an optional advisory diagnostic; it does not override the production ranking.

The operator can inspect role contributions, source observations, alternative hypotheses, recent repairs and explanations in English, Bangla or Banglish. Crew recommendations consider skill, availability and shift constraints. Assignment, acknowledgement, escalation and closure require human action and are recorded in the audit history.

## Getting started

### Requirements

- Python 3.12 and Node.js 22 with npm for local development
- Docker with Docker Compose for containerized launch
- No GPU or external LLM API key required

The organizer's schemas, samples and scenario files are included in `intelligence/Data_Pack/`. The backend loads the baseline from this directory; no separate dataset download is needed for local setup.

### Local launch

From the repository root:

```bash
cp .env.example .env
python3 intelligence/verify_engine.py intelligence
bash run-backend.sh
```

In a second terminal:

```bash
bash run-frontend.sh
```

Alternatively, with Docker running:

```bash
docker compose up --build
```

| Service | Address |
| --- | --- |
| Operator dashboard | http://localhost:3000 |
| API documentation | http://localhost:8000/docs |
| Health | http://localhost:8000/health |
| Investigation queue | http://localhost:8000/queue |
| Prometheus metrics | http://localhost:8000/metrics |

Confirm that `/health` reports `model_package: neura_ai`, `model_version: 4.1.0` and `engine: up` in normal operation. Keep `USE_MOCK=0` for the real engine. The default replay clock is `2025-12-01T18:00:00Z`, matching the historical data rather than the current wall clock.

Use one backend process and persistent SQLite storage. The v4.1 database is `app-v41.db`; do not reuse a legacy engine database. For a public demo, set `OPERATOR_WRITE_TOKEN` as a backend secret and enter it through Ops controls. It is a shared demo write gate, not full user authentication. Never commit `.env` or real tokens.

## Scenario replay and operator workflow

Use **Ops controls** in the dashboard to replay the supplied scenarios. Reset the baseline before an independent test. Reset clears current demo cases, uploads and audit history; export any evidence first.

| Scenario | Situation | Expected response |
| --- | --- | --- |
| A | Billing-cycle spike | Meter audit instead of a physical-leak finding |
| B | Duplicate complaints with stable measurements | Deduplicate; verification-first; confidence capped at 0.42 |
| C | Stale/offline pressure feeds | Per-DMA degraded mode; retain observation timestamps; confidence capped at 0.35 for affected DMAs |
| D | Demand surge and suspected leakage | Explain both causes |
| E | Work order closed, metrics normalize | Preserve closure audit and refresh priority |
| BC | B and C together | Report conflict and degraded-feed safeguards both remain active |
| FLOOD_C | 10,000 additional reports and pressure outage | Bounded evidence and verification-first behavior |
| MASS_INVALID | 5,000 malformed observations | Reject and log without changing the ranking |

For the live demo, start with Mohammadpur (`DMA-GUL-014`): inspect its evidence and priority, review the suggested on-shift crew, assign the case, acknowledge it and record a resolution. Rehearse both B and C; use BC for the combined replay. Scenario E demonstrates recorded repair evidence and refreshed rank.

For a custom scenario, reset, choose `dma_metrics` in the upload control, upload [new_leak.csv](docs/custom_scenarios/new_leak.csv), then advance the replay clock to `2025-12-02T01:00:00Z`. Inspect `DMA-BRD-005`. Repeat independently with [night_demand.csv](docs/custom_scenarios/night_demand.csv) to see why night-flow uplift alone is not proof of leakage. All uploaded observations must conform to the organizer's schemas.

## Data and validation

The starter pack contains eight synthetic DMAs and 17 metric observations. We generated 42 prior daily observations per DMA (336 rows) using reproducible, per-DMA historical anchors. Original records remain unchanged; generated baseline rows are marked `source=generated_baseline`. Ground-truth tags are excluded from production inference.

| Dataset | Records | File |
| --- | ---: | --- |
| Historical baseline | 336 | [generated_history.csv](intelligence/evidence/generated_history.csv) |
| Temporal adversarial observations | 20,512 | [temporal_inputs.jsonl](intelligence/evidence/adversarial/temporal_inputs.jsonl) |
| Citizen report flood | 10,000 | [report_flood.jsonl](intelligence/evidence/adversarial/report_flood.jsonl) |
| Invalid metric mutations | 5,000 | [invalid_metrics.jsonl](intelligence/evidence/adversarial/invalid_metrics.jsonl) |
| Scale test metrics (128 additional DMAs) | 5,504 | [scale_inputs.json](intelligence/evidence/adversarial/scale_inputs.json) |
| Coordinated multi-DMA reports | 3,000 | [multi_dma_report_flood.jsonl](intelligence/evidence/adversarial/multi_dma_report_flood.jsonl) |
| **Total metric/report records** | **44,352** | |

The adversarial data is for evaluation, not training. See the [data and responsible design note](intelligence/DATA_NOTE.md) for generation parameters, assumptions, schema conventions and limitations.

### Reproduce the tests

Run from the repository root:

```bash
cd intelligence
python -m pip install -r requirements.txt
python validate.py
python stress_test.py
python adversarial.py --seeds 160 --flood 10000
python service_test.py
```

For the integrated application, from the repository root:

```bash
cd code/backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
cd ../frontend
npm ci
npm run build
```

The saved v4.1 release evidence records 3,280 passing regression, safety and synchronization assertions, including 2,560 temporal scenarios. Two integrated backend pytest tests (including a multi-step integration test) passed. On the synthetic weak-leak bank, 150/160 cases triggered a temporal warning; 16/160 noisy steady cases also triggered warnings. These results are not field accuracy or evidence of perfect classification.

## Resilience and observability

| Failure | System behavior |
| --- | --- |
| One intelligence role down | Use remaining evidence and expose the missing role |
| Primary intelligence unavailable | Deterministic SLA-based fallback ranking and manual review |
| Stale/missing measurements | Lower confidence and use conservative recommendations |
| Invalid/conflicting ingest | Reject and log; preserve accepted observations |
| Database outage (simulated) | Labeled stale, read-only snapshot; suppress crew suggestions and reject writes |
| Restart | Rebuild state from the committed SQLite command journal |

The backend serializes writes and supports revision checks. `/dma/{dma_id}/report-evidence` provides paginated evidence; stale revisions are rejected. Use `/health`, `/metrics`, `/ops/events`, `/ingest/rejects` and `/audit/export` to inspect operational state, rejected records and the case audit. The dashboard's System Health page displays the saved validation and load-test results.

## Load test results

The recorded local HTTP benchmark used `GET /queue` after the report-flood replay, with 20 concurrent clients for six seconds. The queue payload was 42,575 bytes.

| Metric | Result |
| --- | ---: |
| Completed requests | 2,161 |
| Throughput | 360.2 requests/s |
| P50 latency | 32.0 ms |
| P95 latency | 177.5 ms |
| P99 latency | 282.2 ms |
| Errors | 0 |

With the backend running, execute from the repository root (using an environment with `httpx` installed):

```bash
python scripts/loadtest.py --url http://localhost:8000 --path /queue --users 20 --seconds 6
```

The script writes results to `docs/loadtest/`. See the [load-test report](docs/loadtest/results.md), [raw measurements](docs/loadtest/results.json) and [HTTP adversarial results](docs/integration_http_adversarial.json). The measured flood produced 54 estimated clusters from 10,010 active reports, with a confidence index of 0.42 and verification recommended. All 5,000 malformed records were rejected. These are local HTTP measurements, not cloud performance guarantees.

## Repository guide

| Path | Purpose |
| --- | --- |
| `code/backend/` | FastAPI, persistence, ingestion and API integration |
| `code/frontend/` | Next.js operator application |
| `intelligence/` | Locked v4.1 intelligence engine, Data Pack, tests and evidence |
| `docs/` | Integration guide, custom scenarios, validation and load-test results |
| `scripts/loadtest.py` | HTTP concurrency and latency benchmark |
| `docker-compose.yml` | Containerized local deployment |

See [integration guide](docs/FINAL_INTEGRATION.md), [intelligence documentation](intelligence/README.md), [validation evidence](docs/validation.json) and [AI engine context](AI_ENGINE_CONTEXT.md). Run the engine integrity checker before integration changes; adapt the application around the frozen engine.

## Responsible use and verification status

All demo assets and identities are synthetic. The difference between inflow and metered consumption is an apparent water-balance gap, not a confirmed physical leak. The system cannot establish theft, locate an exact pipe break or automatically change billing, service or valves. It never automatically dispatches crews. Missing or conflicting evidence must remain visible to the operator.

The synthetic baseline, heuristic weights, freshness limits and confidence scores require field validation and calibration before production use. Duplicate clustering can merge distinct complaints or miss paraphrases. The saved integration evidence verifies backend tests, controlled failure/recovery and local HTTP load; full browser, clean-machine Docker and cloud verification must be confirmed separately. A production utility would also need verified telemetry, secure identity-based access and multi-process persistence testing.
