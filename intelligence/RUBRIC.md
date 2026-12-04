# Rubric coverage and integration gates

| Official dimension | Weight | Current evidence | Must finish after merging |
|---|---:|---|---|
| Intelligence and fusion | 25 | Four rank-contributing roles, conflict policy, confidence, explanations, role removal comparisons | Expose evidence in UI and demonstrate roles |
| Operator app and case workflow | 20 | Snapshot contract, ranked queue, constrained recommendations, case transition test and closure audit | Real working queue, assign/act/close/escalate, persistent audit, source evidence drawer |
| Data ingest and scenarios | 15 | Eight CSV types, schema validation, 336 labelled history rows, 6 rejected invalid rows, A–E and BC replays | Persistent ingest, replay/reset UI or CLI against running app, demonstrate B/C |
| Resilience and safe behavior | 15 | Per-DMA stale flags, retained timestamps, caps, independent fallback, human review | Demonstrate process/DB failure and cache/read-only mode in deployed app |
| Deployment/observability/load | 15 | Reproducible core CLI, structured audit, local function benchmark, HTTP test script | Compose launch, deployed health/metrics, actual HTTP load test, results |
| Documentation/problem understanding | 10 | Architecture, data note, responsible design, integration contract and demo flow | Merge with real deployment instructions, updated system diagram and observed load report |

Do not claim a competition score or production readiness. The official rubric is judged, not scored by a labeled classification dataset. Prioritize finishing mandatory end-to-end behaviors before adding features. Recommended live demos: baseline -> assignment -> action -> E recovery, and B/C or combined BC -> safe verification. Provide judge-facing screenshots and real observed HTTP latency after integration.

V3 adds the adversarial evidence requested by judges: 2,560 temporal scenarios, paired evaluations, a 10,000-report flood, 5,000 invalid rows, 128 additional DMA identities, and 3,021 passing safety assertions. Do not equate safety tests with classification accuracy. See TEAM_SYNC.md and ADVERSARIAL_RESULTS.md.
