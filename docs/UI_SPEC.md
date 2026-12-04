# UI Spec — Water Loss & Leak Prioritization Command Platform

Every component the operator app must show, per user role, down to the field level.
Field names in `code` come from the Data_Pack schemas or the role/fusion contract (`docs/INTERFACE.md`).
Rubric references: problem statement sections 4, 6, 7, 8, 10, 11, 13, 14, 15, 16.

**Scope boundary.** The UI and backend *display and route* what the ML modules return. They never compute
scores, confidence, patterns, dedup or explanations. Every intelligence field below comes from the ML contract.

**Priority tags.** `[P0]` mandatory (s6, s14, s16) · `[P1]` recommended (s6, s13) · `[P2]` optional / nice to have.

---

## Visual design (from `UI-inspo/`)

- Dark theme, IBM Plex Sans/Mono, Noto Sans Bengali for Bangla. Brand: **NRW Command**.
- Top bar: brand, nav (Command Center, System Health), degraded-feed pill, fallback badge, simulated clock (BST), Methodology link, role selector.
- **Card colour rule:** any card that states a level is coloured — red = needs human review / role down / offline / rejected,
  yellow = degraded data (stale feed, role gap) or medium/low confidence, green = safe / free / resolved, neutral otherwise.
  The colour is derived only from fields the ML layer and backend return (`review_required`, `confidence`, `feed_status`, role status).
- Factor bar colours by role: night flow blue, pressure & work orders teal, citizen reports orange, impact violet.
- Floating **Ops controls** panel (bottom right) for data batches A–E + invalid feed, reset, and failure toggles.

---

## Page map (one page per job, no duplicates)

Roles share pages. A role changes the **default page** and the **actions** visible, not the page layout.
Each component lives in exactly one place and is reused, never re-built.

| Page | Route | Main components | Coordinator | Crew lead | Analyst |
|------|-------|-----------------|:-:|:-:|:-:|
| Queue `[P0]` | `/` | KPIs (3.6), queue table (3.1), feed strip (1.2) | default | read | read |
| Case `[P0]` | `/case/[id]` | Priority case card (3.2), assign (3.3), status actions (4.3), audit (2.10) | assign, escalate | ack, note, escalate, close | mark false positive |
| My jobs `[P0]` | `/jobs` | Queue table filtered to my crew, as cards (4.1) | — | default | — |
| Map `[P1]` | `/map` | Map (3.4) | yes | yes | yes |
| Workbench `[P1]` | `/dma/[id]` | Time series (5.1), role outputs (5.2), reports (5.4) | read | — | default |
| Data `[P0]` | `/data` | Ingest summary + reject log (5.7), false positives (5.5), validation (5.6) | read | — | yes |
| Ops `[P0]` | `/ops` | Data batches (A–E, one at a time), reset, resilience toggles, health, event log, load test (6) | yes | — | yes |
| About `[P0]` | `/about` | Architecture, roles, data note, responsible design, limitations (6A) | yes | yes | yes |

Shared building blocks (one component each): `ConfidenceChip`, `FlagChip` (`REVIEW REQUIRED`, `DEGRADED`, `ROLE GAP`, `FALLBACK`),
`FactorBar`, `EvidenceTable`, `StatusPill`, `AuditList`, `FeedStatusRow`, `AlertTabs` (BN/EN), `TimeStamp` (BDT + UTC hover).

---

## 0. Ground rules for every screen

| Rule | What it means in the UI |
|------|-------------------------|
| Safe wording (s15) | Use "suspected loss", "needs verification", "unusual pattern". Never "theft", "illegal", "confirmed leak" (unless a crew closed it with `resolution_code`). `illegal_connection_review` is shown as "connection review (category only)". |
| No auto-dispatch (s3, s10) | Every crew assignment is a human click. The system only *recommends*. |
| No false certainty (s3) | Any item whose DMA has stale/offline/estimated input shows a `DEGRADED` chip next to the confidence fusion returned, plus the data age. If fusion output is missing, the backend marks the item `review_required`. |
| No punitive automation (s15) | No button changes billing, service or valves. Only investigation actions exist. |
| Synthetic identities (s15) | All people, crews and users are synthetic IDs. No real names, phone numbers or addresses. |
| LLM text (s15) | If any text is model-generated, it shows the evidence fields it cites, or a "General guidance" label. |
| Evidence-bound text (s15) | Every sentence in an explanation or alert links to an evidence field. Generic guidance is labelled "General guidance". |
| Time | All times shown in Asia/Dhaka (UTC+6), with UTC on hover. The system clock is the simulated `as_of` (default `2025-12-01T18:00Z` = 00:00 BDT 2 Dec). |
| Language | UI in English. Alerts available in Bangla + English. Reports shown in their original text. |

---

## 1. Global shell (all roles)

### 1.1 Top bar
- **Product name + tagline** — e.g. "JolRokkha — find water loss first, with evidence".
- **Role switcher** — `Coordinator | Crew lead | NRW analyst`. Changes the default page and the visible actions. (No auth; role is a UI mode. Document as a simplification.)
- **Current user chip** — synthetic name per role (e.g. "Coordinator: OPS-01"). Used as `actor` in audit events.
- **System clock** — `as_of` time (BDT), with a "simulated clock" tooltip.
- **Global ingest status badge** — from `pressure_feed_status.global_ingest_status`.
  - `ok` (green) / `degraded` (amber) / `down` (red).
  - Click → opens Feed Status panel (1.2).
- **Model/policy version** — `model_version`, `policy_version` (small text). Recommended in s13.
- **Ranker mode badge** — `Fusion` normal, or `FALLBACK RANKER` (red) when a role or the fusion layer failed.

### 1.2 Feed status strip / panel
One row per sensor/feed.
- `sensor_id`
- `dma_id` + DMA name
- `feed_status`: `live` / `stale` / `offline` (colour + icon, not colour alone)
- `last_live_at` (BDT) + **age** ("3 h 28 m ago")
- **Effect on ranking**: "Confidence capped at Medium", "Rank frozen at 14:32", or "None"
- Data-quality flags currently active for that DMA: `ok`, `estimated`, `stale`, `interpolated`, `billing_batch`

### 1.3 Role-health strip (small, under top bar)
One pill per intelligence role: `Temporal` · `Hydraulic` · `Reports` · `Impact ranker` · `Fusion`.
- Status: `up` / `down` / `degraded`
- Last run time + duration (ms)
- If down: "Fused without this role — gap shown on affected items"

### 1.4 Notifications (toasts)
- New high-priority item entered top 3
- Case transition by another role
- Feed went stale/offline
- Ingest rejected N rows
- Backend unreachable (persistent banner, see section 7)

---

## 2. Shared data objects (what each card/table is built from)

### 2.1 DMA
- `dma_id`, `name`, `zone_code`
- `centroid_lat`, `centroid_lon`, polygon (if in `dma_boundaries.geojson`, else "no boundary — centroid only")
- `population_est`, `pipe_km_est`
- Latest metrics (2.2), feed status (1.2), critical sites (2.8), open work orders (2.6), report clusters (2.5)

### 2.2 Metric observation (`dma_metrics`)
- `ts` (observation time) — kept separate from **flag-applied time** (Scenario C overlay `ts`)
- `metered_consumption_kl`, `inflow_kl`, `night_flow_kl_h`
- Derived:
  - **Apparent loss** = `inflow_kl - metered_consumption_kl` (kL/day)
  - **Apparent loss %** = apparent loss / `inflow_kl`
  - **Night-flow ratio** = `night_flow_kl_h` / (`inflow_kl` / 24)
  - **Δ vs baseline** for each (%, and z-score)
- `data_quality_flags` (array)
- `is_generated` (true for synthetic history rows — always labelled "generated")
- `ground_truth_tag` — **analyst validation view only**, never in coordinator/crew views

### 2.3 Signal (one per role per DMA)
- `role`: `temporal` | `hydraulic` | `reports` | `impact`
- `pattern`: e.g. `night_flow_uplift`, `apparent_loss_widening`, `billing_artifact`, `demand_surge`, `pressure_drop`, `aged_work_order`, `report_cluster`
- `score` 0–1, `confidence` 0–1
- `evidence[]`: each item has `field`, `value`, `baseline`, `delta`, `ts`, `source` (file/table + row id)
- `caveats[]`
- `status`: `ok` / `role_down` / `insufficient_data`

### 2.4 Queue item (fusion output)
- `rank`, `previous_rank` (↑↓ movement), `dma_id`
- `priority_score` 0–100
- `factors{}` — contribution of each factor to the score (see 3.1.3)
- `patterns[]` — at least one; two pattern types must exist across the queue (s6)
- `confidence`: numeric + band (`High` ≥0.75, `Medium` 0.45–0.75, `Low` <0.45)
- `review_required` (bool) + `review_reasons[]`: `stale_feed`, `signals_conflict`, `report_only`, `role_down`, `low_confidence`, `unmatched_location`
- `agreement`: which roles agree, which conflict
- `next_step` + `next_step_crew_type`
- `alternatives[]` — other explanations considered (e.g. "billing artifact", "demand surge") with why rejected/kept
- `caveats[]`
- `rank_frozen_at` (if inputs stale)
- `case_id` (if a case exists)
- `alert_bn`, `alert_en`

### 2.5 Report cluster (citizen reports)
- `cluster_id`, `dma_id` (+ how resolved: `dma_id_hint` / gazetteer alias / coordinates / **unresolved**)
- `raw_count`, `unique_count` (after dedup), `duplicate_count`
- Time window: first `ts`, last `ts`, span
- Channel mix: `app` / `call_center` / `social` / `ward_booth` counts
- Language mix: `bn` / `en` / `mixed` / detected Banglish (with "label corrected" marker when detected ≠ given)
- Top terms / representative text
- **Social-share** % — high social share + flat metrics = "possible viral repetition"
- Member reports (2.5.1)

#### 2.5.1 Report row
- `report_id`, `ts`, `channel`, original `text`, `language` (given) + detected language
- `landmark`, `dma_id_hint`, `lat`/`lon` (or "no location")
- Dedup: `duplicate_of` (given) or inferred duplicate (similarity score + matched report)
- Location match method + confidence

### 2.6 Work order
- `wo_id`, `dma_id`, `type`, `status`, `priority_hint`
- `opened_at` + **age** (days)
- `sla_hours_remaining` + SLA state (`ok` / `<24h` / `breached`)
- `assignee_role` (literal `"null"` in CSV shown as "Unassigned")
- `closed_at`, `resolution_code`, `notes` (after closure)

### 2.7 Crew
- `crew_id`, `crew_name`, `crew_type`, `assignee_role`
- `shift`, `shift_start`, `shift_end` (BDT), time left in shift
- `status`: `available` / `busy` / `off_shift`
- `base_zone_code`
- `max_jobs_per_shift`, jobs assigned this shift, **remaining capacity**

### 2.8 Critical site
- `site_id`, `name`, `site_type` (`school` / `clinic` / `hospital` / `other`, with icon)
- `dma_id`, distance to DMA centroid / report cluster (m)

### 2.9 Case
- `case_id`, linked `dma_id`, linked `wo_id` (existing or new), linked queue snapshot (rank + score at creation)
- `status`: `open` → `assigned` → `in_progress` → `closed` | `escalated` (schema enum). "Acknowledged" is an audit event that moves `assigned` → `in_progress`.
- `owner` (person/role accountable), `assigned_to` (crew), `sent_by`
- `next_step`, `due_by` (from SLA)
- `resolution_code`, `closure_notes`, `closed_at`
- Audit trail (2.10)

### 2.10 Audit event
- `ts`, `actor` (role + user chip), `action` (`created`, `assigned`, `acknowledged`, `status_changed`, `escalated`, `closed`, `note_added`, `rank_refreshed`, `ingest_update`)
- `from_status` → `to_status`
- `details` (resolution code, notes, reason for escalation)
- Snapshot of confidence/rank at that moment

---

## 3. Role A — Control room coordinator

**Need (s4):** ranked priorities, confidence, assign cases. Decide which crew goes where tonight.
**Default page:** Command Queue.

### 3.1 Command Queue (main table)
#### 3.1.1 Header row
- Count of items, count `review_required`, count degraded
- Filters: zone, pattern type, review-required only, has critical site
- "Last ranked at" time + **Refresh rank** button
- Crew capacity summary: "Available tonight: CREW-N1 (2 slots)"

#### 3.1.2 Row columns
- Rank (+ movement arrow vs previous refresh)
- DMA id + name
- Pattern chips (e.g. `Night-flow uplift`, `Report cluster`, `Billing artifact — likely data issue`)
- Priority score + **stacked factor bar** (3.1.3)
- Confidence band chip (`High/Medium/Low`) + numeric on hover
- Flags: `REVIEW REQUIRED`, `DEGRADED`, `FALLBACK`, `ROLE GAP`
- Impact: NRW band (kL/day), critical sites count with icons
- SLA: soonest `sla_hours_remaining` among linked work orders
- Case status pill (or "No case — Create")
- Recommended next step (short)

#### 3.1.3 Ranking factors (visible for every row — mandatory s6, s16)
The rubric says ≥3 roles must **all affect rank**, so the factor bar is grouped by role and each segment is
labelled with the role name. A role that is down shows as an empty hatched segment labelled "no input".
Values and points come from `QueueItem.factors`; the UI only draws them.
Each factor shows its value and its points in the score:
- **Temporal anomaly** — night-flow Δ%, apparent-loss Δ, CUSUM state
- **Hydraulic stress** — active pressure event severity, `pressure_kpa`, duration
- **Citizen reports** — unique reports in last 6 h, cluster strength (after dedup)
- **Work-order age / SLA** — oldest open WO age, `sla_hours_remaining`
- **Impact** — population, critical sites, estimated NRW kL/day
- **Data-quality penalty** — negative contribution for stale/estimated/billing_batch
- **Crew feasibility** — matching crew available? (affects recommendation, shown separately from score)

### 3.2 Priority Case Card (opens from a row; the s8 example made real)
- Header: `PRIORITY CASE: DMA-GUL-014 | Rank #2`
- **Pattern**: combined pattern sentence
- **Evidence** table: each line = metric, value, baseline, Δ, timestamp, source link
  - e.g. "+18% night flow vs 28-day baseline", "7 reports in 6 h (4 unique)", "WO-8831 open 13 d"
- **Impact**: NRW band (low–high kL/day), critical sites within X m (name, type, distance), population
- **Next step**: recommended action + crew type + "verify before excavation"
- **Caveat**: e.g. "Pressure feed delayed 3 h 28 m (rank frozen 14:32)"
- **Signal agreement panel**: one row per role — score, confidence, agrees/conflicts, "role down" if missing
- **Alternatives considered**: e.g. billing artifact (rejected: inflow rose too), demand surge (rejected: night flow up while consumption flat)
- **Human decision box**: "What you still decide: dispatch now vs verify by phone; which crew; escalate?"
- **Bangla / English alert** tabs with copy button

### 3.3 Assign panel (inside case card)
- Crew dropdown: only crews with matching `crew_type`, shows status + remaining capacity; unavailable crews disabled with reason
- Owner (defaults to coordinator user)
- Next step (prefilled from recommendation, editable)
- Note field
- **Assign** button — disabled when `review_required` until coordinator ticks "I reviewed the evidence" (human-review boundary)
- Result: case → `assigned`, audit event written, crew capacity decremented

### 3.4 Map (coordinator view)
- DMA polygons (2 real) + centroid markers for the rest, coloured by priority band (with legend and text label)
- Hatched/grey overlay on DMAs with stale/offline feed
- Report markers (clustered), unresolved-location reports listed off-map
- Critical sites (icons by type)
- Click DMA → mini card (rank, score, confidence, next step, open case)

### 3.5 Crew board
- Card per crew (2.7) with tonight's assigned jobs, capacity bar
- Warning when recommended actions exceed available crew capacity ("3 items need acoustic crew; 2 slots available")

### 3.6 Coordinator KPIs (top of queue page)
- Items in queue / needing review
- Estimated NRW at risk (sum of top-N bands, kL/day)
- Open cases by status
- Crews available / slots left
- DMAs with degraded data

---

## 4. Role B — Crew / leak detection lead

**Need (s4):** why this site, where, update status.
**Default page:** My Jobs.

### 4.1 My Jobs list
- Filter: my crew (e.g. `CREW-N1`)
- Card per assigned case:
  - Case id, DMA name, priority rank, confidence band
  - Next step (big text), e.g. "Acoustic survey — verify before excavation"
  - Status pill + due/SLA countdown
  - Critical sites nearby (icons)

### 4.2 Job detail
- **Why this site** — plain-language summary (3 bullets max) bound to evidence fields
- **Where**
  - Mini map: DMA polygon/centroid, report cluster location, critical sites
  - Landmark names (Bangla + English aliases from gazetteer)
  - Coordinates (copyable)
- **What to check** — checklist by `crew_type`:
  - acoustic_survey: listen points near report cluster, night-flow window
  - pressure_survey: pressure reading points
  - meter_audit: meter/billing check (for billing-artifact cases)
- **Safety / caveats** — stale data warnings, "no excavation without verification"
- **Alert** in Bangla (default for field) + English

### 4.3 Status actions (each writes an audit event)
- **Acknowledge** (`assigned` → `in_progress`)
- **Add field note** (free text)
- **Escalate** — reason select: `needs_repair_crew`, `access_blocked`, `larger_than_expected`, `other` + note
- **Close** — `resolution_code` select: `leak_repaired`, `no_leak_found`, `data_issue`, `meter_fault`, `referred` + notes
- After close: shows "Rank will refresh when metrics normalize" (Scenario E)

### 4.4 Crew KPIs
- Jobs assigned / done this shift, slots left
- Time left in shift

---

## 5. Role C — NRW analyst

**Need (s4):** validate signals, document false positives.
**Default page:** Signal Workbench.

### 5.1 DMA picker + time-series panel
- DMA selector (all 8)
- Charts (per DMA, with generated history visibly different, e.g. lighter line + "generated" legend):
  - Night flow vs baseline band (mean ± k·σ / CUSUM threshold)
  - Inflow vs metered consumption (two lines) + apparent loss bars (negative bars highlighted as artifact signature)
  - Pressure events as shaded spans on the time axis
  - Report counts per hour as bars
- Data-quality flags as markers on the timeline
- Observation `ts` vs flag-applied `ts` shown separately (Scenario C)

### 5.2 Role outputs side by side
- Table: role × (score, confidence, pattern, top evidence, caveats, status)
- Conflict highlight: e.g. reports high + temporal flat → "Report-driven suspicion, verification-first, hydraulic confidence lowered"
- Fusion decision trace: inputs → rule fired → output confidence / `review_required`

### 5.3 Pattern classifier view (artifact vs physical loss)
- For each flagged day: night flow Δ, inflow Δ, consumption Δ, apparent loss Δ
- Verdict chip: `Physical loss suspected` / `Billing artifact likely` / `Demand surge likely` / `Mixed (multi-cause)` (Scenario D)
- Reasoning lines (rule or model features)

### 5.4 Report intelligence
- Clusters (2.5) with member reports (2.5.1)
- Dedup view: given `duplicate_of` vs inferred duplicates (similarity score)
- **Location review queue**: reports with no DMA match or ambiguous match (e.g. "Mirpur" alone) — analyst picks DMA or marks "unknown"
- Language-label corrections (labelled `en`, detected Banglish)

### 5.5 False-positive log
- Entry: `dma_id`, date, pattern flagged, actual cause (`billing_batch`, `demand_surge`, `sensor_fault`, `viral_repetition`, `other`), notes, analyst, ts
- Mark from queue item / case ("Mark as false positive")
- Export CSV

### 5.6 Validation panel (analyst only)
- Role outputs vs `ground_truth_tag` per DMA-day: hit / miss / false alarm
- Holdout test (`holdout_injection.csv`) result: BRD-005 flagged? UTT-011 not flagged?
- Simple metrics: precision/recall on tagged rows (labelled "small synthetic set")

### 5.7 Data quality
- Ingest summary per source: rows accepted / rejected / last ingest time
- Rejected rows table: file, row number, field, reason (e.g. "negative metered_consumption_kl", "invalid timestamp", "unknown DMA DMA-XXX-999", "unknown flag", "non-numeric")
- Generated-row share per DMA

### 5.8 Audit export
- Filter by case/DMA/date → download CSV/JSON (recommended s13)

---

## 6. Ops panel (system admin)

Built as a real product's admin screen, not a demo remote. Scenarios are just incoming data batches,
ingested the same way production feeds would be. Judges see each scenario step by step through normal screens.

- **Incoming data batches**: one row per scenario file (A–E), each ingested on its own with its own button.
  - Row shows: batch name, source type, files, status (`pending` / `ingested` / `rejected`), ingested at, rows accepted/rejected
  - After ingest: "What changed" summary — DMAs affected, rank before → after, confidence before → after, link to the affected case/DMA
  - No combined "run all" or "B + C together" button. Each step is triggered and explained one at a time.
- **Reset to baseline**: clears scenario data, cases and audit back to the starter load (between demo runs, or when judges ask to replay on a clean baseline)
- **Event log** `[P0]` (s11: fusion/case events logged): live tail of structured events — `ingest_accepted`, `ingest_rejected`, `role_run` (ms, ok/error), `fusion_run`, `fallback_used`, `case_transition`, `batch_ingested`. Filter by type. PII redacted (s11 hygiene).
- **Ingest upload**: choose type + file → accepted/rejected counts, link to reject log
- **Resilience toggles**: disable a role (one-role-down), force model failure (fallback ranker), simulate DB failure (cached snapshot read-only)
- **Health**: `/health` per component (API, DB, ingest, each role) with last run + latency
- **Metrics**: request count/latency, ingest rows, fusion runs, case events (link to `/metrics`)
- **Load-test results**: concurrency, requests, p50/p95/p99 latency, error rate, date run
- **Versions**: `model_version`, `policy_version`, git commit

---

## 6A. About / Methodology page `[P0]` (s13 deliverables 3, 4, 6; s15)

Judges read this during Q&A. Static content plus live values from `/health`.
- **Architecture diagram**: ingest → roles → fusion → app → monitoring (same mermaid as README)
- **Intelligence roles**: one card per role — name, technique, inputs, outputs, owner, status (live), version.
  Content supplied by the ML team.
- **Validation approach**: how each role was checked (ground_truth_tag, holdout_injection), with headline numbers. ML team supplies.
- **Data note**: what was generated, how, assumptions, limitations; generated-row counts per DMA (live).
- **Responsible-design note**: human review boundaries — what the system recommends vs what a human decides;
  no auto-dispatch; no billing/valve/service actions; no theft/fraud verdicts; behaviour on stale data.
- **Known false positives & limitations**: billing spike, demand surge, viral repetition, ambiguous landmarks, small synthetic data.
- **Versions**: `model_version`, `policy_version`, git commit.
- **Sources & licenses**: data, libraries, any external model/API.

---

## 7. States every view must handle

| State | Display |
|-------|---------|
| Loading | Skeleton rows/cards, not spinners on blank pages |
| Empty | "No items need attention" + last ranked time |
| Backend down | Red banner "Backend unreachable — showing last snapshot from HH:MM (read-only)"; actions disabled |
| Stale/offline feed | `DEGRADED` chip, confidence capped, caveat line with age, rank-frozen time |
| Role down | `ROLE GAP` chip, role pill red, "fused without X" caveat |
| Fallback ranker | Red `FALLBACK RANKER` badge in top bar, every item `review_required` |
| Low confidence | `REVIEW REQUIRED`, Assign needs explicit review tick |
| Conflict | Agreement panel shows conflicting roles; next step = verification-first |
| Ingest rejected | Toast + row in reject log |
| Unresolved location | Report listed under "Location needs review", not placed on map |

---

## 8. Scenario → what the UI must visibly show

| Scenario | Visible result |
|----------|----------------|
| A billing spike (JTR-002) | Pattern `Billing artifact — likely data issue`, low score, alternative "physical loss" rejected, next step "meter/billing review" |
| B report flood (DHN-003) | Cluster: 10 raw → few unique; social share high; temporal flat → `REVIEW REQUIRED`, `Report-driven suspicion`, next step "verify (call-back / pressure check)", confidence Medium/Low |
| C stale pressure | GUL-014 `stale`, MDP-007 `offline`, DHN-003 `live`; last known values kept with original `ts`; confidence capped; rank frozen time; global badge `degraded` |
| D heat + leak (MDP-007) | `Mixed (multi-cause)`: demand surge + night-flow uplift, both shown in narrative |
| E case closure (WO-8831) | Audit: `closed`, `closed_at`, `resolution_code=leak_repaired`, notes; owner preserved; new metrics ingested; GUL-014 drops in rank |

---

## 9. Pre-demo checklist mapping (s14)

| Checklist item | Where in UI |
|----------------|-------------|
| ≥2 ingest source types | 5.7, 6 |
| ≥3 roles named and shown | 1.3, 5.2, 3.2 agreement panel |
| Fusion on conflicting signals | 3.2, 5.2 (Scenario B) |
| Ranked queue with visible factors | 3.1 |
| ≥2 risk pattern types with evidence | 3.1.2 chips, 3.2, 5.3 |
| Case owner/status/transition | 3.3, 4.3, 2.10 |
| Stale data handled (C) | 1.2, 7, 8 |
| Report flood not over-certain (B) | 5.4, 8 |
| Resilience demo | 6 toggles, 7 |
| Load test + latency/errors | 6 |
| Architecture diagram | 6A |
| Safe language | 0 |

---

## 10. Rubric (s16) → what judges must be able to see in the UI

| Dimension (weight) | Must be visible | Where |
|--------------------|-----------------|-------|
| Intelligence & fusion (25) | ≥3 named roles; each role's share of the rank; conflict handling; `confidence` and `review_required` on every item | 1.3, 3.1.3, 3.2 agreement panel, 5.2 fusion trace, 6A |
| Operator app & case workflow (20) | Ranked queue with factors; evidence; explanation; assign → act → resolve/escalate; audit trail | 3.1, 3.2, 3.3, 4.3, 2.10, 5.8 |
| Data ingest & scenarios (15) | ≥2 source types loaded; schema validation; rejected rows with reasons; B and C ingested step by step; generated history labelled | 5.7, 6 data batches, 5.1 generated styling |
| Resilience & safe behaviour (15) | Per-DMA degraded mode; fallback ranker badge; human review required before assign; safe wording | 1.2, 1.1 ranker badge, 3.3 review tick, 7, 0 |
| Deploy, observability, load test (15) | Health per component; event log; metrics; p50/p95 latency and error rate | 6 health, event log, metrics, load test |
| Documentation (10) | Architecture, data flow, assumptions, limitations | 6A (mirrors README) |

## 11. s6 capability → UI (mandatory vs recommended)

| s6 capability | Tag | UI |
|---------------|-----|----|
| Ingest ≥2 source types | P0 | 5.7, 6 ingest upload |
| ≥2 risk pattern types with evidence | P0 | pattern chips 3.1.2, evidence 3.2 |
| Ranked queue with explicit factors | P0 | 3.1 |
| Lower confidence / safe fallback on missing, late, conflicting data | P0 | 1.2, 7, 3.2 caveats |
| Case workflow with visible status | P0 | 3.3, 4.3, StatusPill |
| Operator-facing app | P0 | whole app |
| Meaningful AI shown, not decorative | P0 | 3.1.3 role-grouped factors, 5.2 |
| Deploy, observability, resilience, load-test evidence | P0 | 6 |
| Map / ward context | P1 | 3.4 |
| Citizen report NLP (BN/EN) | P1 | 5.4 |
| Bengali/Banglish alert sample | P1 | AlertTabs in 3.2, 4.2 |
| Case audit export | P1 | 5.8 |
| Model/policy version shown | P1 | 1.1, 6A |
| Rainfall context | P2 | not planned |
| Crew scheduling sketch | P2 | 3.5 crew board (capacity only) |
| Asset graph | P2 | not planned |
