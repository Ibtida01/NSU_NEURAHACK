# Review checklist — Saif's rubric ownership

Saved instruction (Saif, 11:25): after the first pass (load test → docker compose → README) is done,
run a review pass through every rubric section below that falls under Saif's part, and list what is
still not implemented, needs review, or needs changes. Then fix.

Roughly 60–65 of the 100 rubric points fall mostly on the developer side.

## Entirely Saif's

| Section | What Saif owns |
|---------|----------------|
| §4 Users | UI for coordinator, crew lead, NRW analyst. Show ownership on a high-priority case: who it was sent to, who owns it, next step, status. |
| §10 Resilience | Model down → fallback ranker + manual review flag. Invalid ingest → reject + log. Low confidence → no auto-dispatch. DB issue → cached snapshot or read-only UI. One role down → surface the gap. |
| §11 Deployment & testing | One-command launch (docker compose), health checks, logs and metrics, load test, no hard-coded secrets, input validation, PII redaction in logs. |
| §13 deliverables 1, 2, 3, 5, 7, 8, 9, 10 | Working app, setup instructions, architecture diagram, operator UI, observability evidence, resilience demo, load test results, live demo. |

## Mostly Saif's (ML side supplies something)

| Section | Saif | ML team |
|---------|------|---------|
| §6 Functional | Ingest ≥2 source types. Ranked queue with visible factors. Case workflow. Operator app. Deploy, observability, resilience, load test. Map. | "Meaningful AI", computing the lowered confidence. Saif displays it and runs the per-DMA degraded mode. |
| §8 Decision support | Rendering the priority card, showing where signals disagree, alternatives considered, what humans decide. The Bangla alert template. | The content: evidence, confidence, alternatives. |
| §9 Scenarios | Replay mechanism (CLI, API or file watcher). All of Scenario C (apply each sensor's status and `last_live_at`, keep last readings with original timestamps). All of Scenario E (merge work order update by `wo_id`, record in audit, ingest normalized metrics, re-rank). | What the system concludes in A, B, D: billing artifact vs leak, dedup, multiple causes. |
| §12 Data pack | Load all sample files, schema validation, `invalid_ingest.csv` rejection + logging, quirks: `data_quality_flags` string vs array, literal `"null"`, scenario C rows with flags but no values. | Generated history; duplicates without `duplicate_of`; wrong language labels; landmark → DMA; billing batch signature (ingest must not "clean" negative apparent loss away); holdout validation. |
| §15 Guardrails | Safe wording in the UI ("suspected loss", "needs verification"); no buttons that act automatically. | LLM text must cite evidence fields. |

## Shared

- §1–3, §5: context. §3 "Must not" applies to the UI: no valve control, no automatic billing changes, never show high confidence on stale data.
- §13 deliverable 6: ML writes the data note. Responsible-design note written together (human review limits live in the UI).
- §16 Documentation (10 pts): Saif writes README, setup, architecture; ML writes methods and assumptions.

---

## Review pass results (11:40)

| Section | Status | Notes |
|---------|--------|-------|
| §4 Users | Done | Coordinator: queue + assign. Crew lead: "My jobs" + acknowledge/escalate/close. Analyst: false-positive log on case page, list on System Health. Ownership card (sent to, owner, next step, status, SLA) on case page. |
| §6 Functional | Done (dev side) | ≥2 source types, ranked queue with role factor bars, case workflow, operator app, map (`/map`), per-DMA degraded mode (safety rail). Needs real ML modules for meaningful AI. |
| §8 Decision support | Done | Priority card, signals agree/disagree, alternatives, "humans decide" text, Bangla/EN alert (ML text, else backend template from evidence). |
| §9 Scenarios | Done | API (`/batches/{id}/ingest`) + CLI (`scripts/replay.py`). C: sensor status + last_live_at stored, last reading kept with original ts, flags applied (`latest_reading`). E: merge by wo_id, owner kept, audit, normalized metrics, re-rank (tested). |
| §10 Resilience | Done, one gap | All five cases demoable from Ops controls. Gap: no fallback *ranker* until ML supplies `model/fallback.py`; until then last good snapshot is served. If fusion fails at first startup the queue is empty. |
| §11 Deploy & testing | Done | `docker compose up --build` verified, `/health`, JSON logs, `/metrics`, load test report, no secrets, schema + Pydantic validation, PII redaction in event logs. App starts even without Data_Pack. |
| §12 Data pack | Done (dev side) | All samples loaded; invalid_ingest 6/6 rejected with reasons; flag string→array; literal "null"; flag-only overlays; negative apparent loss untouched. |
| §13 Deliverables | Mostly done | 1, 2, 3, 5, 8, 9 done. 7: metrics/logs/event log live; README screenshots still missing. 10: `docs/DEMO_SCRIPT.md`; rehearse + record backup video. |
| §15 Guardrails | Done | Safe wording reviewed; no automatic actions; review gate enforced in UI and backend. |
| §3 Must-not | Done | No valve/billing actions; stale data cannot show High confidence. |
| §16 Docs | Mostly done | README, architecture, setup, API, sources/licenses, limitations. Waiting on ML: methods, data note, role cards for About page, model licenses, `docs/validation.json`. |

### Still open
1. Visual check of every page in a browser (Saif) — headless screenshots failed on this machine.
2. README screenshots (after visual check).
3. ML deliverables: real `model/roles/*`, `model/fusion.py`, optional `model/fallback.py`, generated history, data note, validation numbers.
4. Rehearse demo, record backup video (14:30–15:45 slot).
5. Re-run load test on final build and update README table.
