# Presentation outline: NRW Command

Slide-by-slide content for the final pitch. Each slide has the on-slide key points (keep them short), a visual
suggestion, and speaker notes to elaborate live. Target: 10 to 12 slides, about 7 minutes plus a live demo.

Strategy: every team has the same problem, so spend one slide on it and move straight to what makes our
approach different: a role-based engine with explainable fusion, honest degradation, and a complete
human-in-the-loop operations platform.

---

## 1. Title

**On slide**
- NRW Command
- Explainable leak prioritization for a water control room
- Team name · NSUCEC NeuraHack 2026 Final
- Live: nrw-frontend.onrender.com

**Visual:** Command Center screenshot as background (queue + map).

**Speaker notes:** One sentence: "We turn scattered water-network signals into one ranked, explained,
human-approved investigation queue."

---

## 2. The problem (one slide only)

**On slide**
- Water lost before billing: leaks, meter errors, illegal use
- Four signal streams, no single view: DMA meters · pressure feeds · work orders · citizen reports (Bangla / English / Banglish)
- Control room question: **which DMA gets a crew first?**

**Visual:** four icons flowing into one question mark.

**Speaker notes:** Do not explain NRW at length; judges know it. Frame the real pain: noisy, conflicting,
sometimes stale signals and too few crews.

---

## 3. Our approach in one line

**On slide**
- **Recommend, explain, let humans decide**
- 4 independent intelligence roles → transparent fusion → ranked queue
- Honest when data is stale or a component fails
- Full operations workflow, not just a model

**Visual:** simple pipeline: Data → Roles → Fusion → Queue → Human.

**Speaker notes:** Name the three differentiators here, then prove each one on the following slides:
explainability, honesty under failure, end-to-end platform.

---

## 4. Architecture

**On slide**
- Ingest + schema validation (Data_Pack JSON schemas, bad rows rejected with reasons)
- Intelligence engine: 4 roles + fusion policy (no black box)
- FastAPI backend: cases, workflow, audit log, resilience
- Next.js operator UI · Docker · CI · deployed on Render

**Visual:** block diagram with two layers: Engine (intelligence) and Platform (backend + UI).

**Speaker notes:** Clean split: the engine computes every score; the platform feeds it, stores decisions,
and presents results. Swappable: the engine plugs in through one adapter.

---

## 5. The four intelligence roles

**On slide**
- **Night flow**: 3 a.m. flow vs 28-day robust baseline (median + MAD), inflow vs billed gap
- **Pressure & work orders**: pressure events, open/closed work orders, feed freshness
- **Citizen reports**: Bangla/English/Banglish NLP, dedup, counts independent sources
- **Impact**: hospitals, schools, population, SLA time left

**Visual:** four colour-coded cards (blue, green, yellow, purple, matching the UI).

**Speaker notes:** Each role returns a score (how strongly its data points to a problem) and a confidence
(how trustworthy that data is right now). Roles are independent, so one failing does not break the rest.

---

## 6. Fusion: how a rank is made

**On slide**
- Evidence combined in log-odds, weighted by role confidence
- Priority = attention × impact (impact floor 0.55: a real leak never drops to zero)
- Confidence kept **separate** from priority
- Ordered policy rules decide the action (verify, desk review, monitor)

**Visual:** formula strip: `p_loss = σ(prior + Σ w·c·Δlogit)` → `priority = attention × (0.55 + 0.45·impact)`.

**Speaker notes:** High priority with low confidence means "important but check first". The rule that
fired is shown to the operator, so every rank is auditable.

---

## 7. Every rank is explained

**On slide**
- "Why this rank": role findings → combination maths → rule fired → alternatives considered
- Evidence lines with real values and timestamps
- Bangla and Banglish alerts from templates (no LLM, banned-word filter: no theft accusations)
- Plain-language next step for the crew

**Visual:** case page screenshot (DMA-GUL-014, "Why this rank" section).

**Speaker notes:** Ask the judges to pick any row in the demo; we can show why it ranks where it does.

---

## 8. Smart about noisy signals

**On slide**
- Viral complaints: 10 reports → 3 independent sources (scenario B)
- Billing batch ≠ leak: billed +37 %, inflow flat → desk review, no crew (scenario A)
- Heatwave + leak separated: demand explains part, the rest is loss (scenario D)
- Repair closes the loop: rank drops, monitor 3 nights (scenario E)

**Visual:** 2×2 grid, one tile per scenario with before/after rank.

**Speaker notes:** These are the traps a naive "highest number first" system falls into.

---

## 9. Honest when things break

**On slide**
- Stale/offline feed → rank frozen at last live score, confidence capped Low, review required
- Role down → fused without it, gap shown
- Engine down → transparent fallback ranker, everything flagged for review
- Database down → read-only, queue still served
- Invalid file → 6/6 rows rejected with reasons, nothing reaches the engine

**Visual:** System Health screenshot with degraded cards, or a failure → behaviour table.

**Speaker notes:** The system never fakes certainty. This is the strongest live demo moment.

---

## 10. Human in the loop

**On slide**
- System recommends; operator assigns, crew acknowledges, closure needs a resolution
- Roles: coordinator, analyst, crew lead
- Every action in an audit log (CSV export)
- Never controls valves, changes billing, or issues theft verdicts

**Visual:** workflow strip: Detected → Assigned → In field → Resolved.

**Speaker notes:** Responsible design is built into the workflow, not added as a disclaimer.

---

## 11. Engineering quality

**On slide**
- Load test: 262.7 req/s, p95 547 ms, 0 errors (50 users), no recompute under load
- Tests: backend end-to-end + 28 engine tests, run in GitHub Actions on every push
- Docker one-command start · live on Render · monitored by UptimeRobot
- All sources and licences declared; synthetic history tagged and drawn dashed

**Visual:** latency chart from System Health plus the CI green check.

**Speaker notes:** Built to run in a control room, not only in a notebook.

---

## 12. Limits and next steps

**On slide**
- Now: synthetic data, single-node SQLite, no authentication
- Next: Postgres + auth, live push (SSE), rainfall context, crew scheduling
- Ask: pilot on real DMA data

**Visual:** two columns: "Today" and "Next".

**Speaker notes:** Being upfront about limits builds trust. Close with the one-line approach from slide 3.

---

## Live demo order (after the slides)

1. Reset baseline → queue and map
2. Click DMA-GUL-014 → "Why this rank"
3. Judge picks batch B or C
4. One failure toggle, then restore
5. System Health → load test and event log

Backup: Render link (Brave Shields off) and the recorded video.
