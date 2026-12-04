# Team engine comparison and v4 merge decision

## Decision

Keep v3's conservative numerical policy, extend it into v4 with the third teammate's stronger operator-facing and synchronization concepts, and retain their actual statistical/Isolation Forest model for an optional independent diagnostic. Do not switch the primary engine or average uncalibrated scores. The uploaded peer engine is frozen under `evaluation/teammate_original` except generated Python caches are excluded. Its 28 existing pytest tests passed with `NRW_DATA_DIR` pointing to the original organizer Data_Pack. Its documented synthetic validation metrics are author-reported, not a field accuracy claim or a reproduction of the complete validation script.

## Source-code audit and observed behavior

- `features.py` and `roles/temporal.py`: per-DMA robust features, CUSUM, Isolation Forest, explicit billing/demand patterns. Useful second opinion. Its temporal physical-loss predicate allows a 15% night-flow rise without a matching loss-gap rise; it is therefore sensitive to legitimate night demand. V3's long-term synthetic anchor also detects drift that a rolling baseline can absorb. Neither approach establishes a confirmed leak.
- `nlp.py:_group`: dense `cosine_similarity(X)` and nested all-pairs loop. At 10,000 reports a float64 dense similarity matrix alone is 800,000,000 bytes (~763 MiB); not an observed memory allocation or measured runtime. V4 retains v3's bounded search and explicit duplicate links rather than using this quadratic path. Peer lexicon includes useful Bangla/Banglish/English phrases, selected additions implemented with negation checks.
- `engine.py:rank`: lock and per-version caching are strong ideas. Test mutating the returned priority changed the next cached result; v4 returns detached snapshots. Peer cache retains revisions and the gazetteer cache may require explicit invalidation when master data changes. V4 uses one current snapshot plus compact cache.
- `ingest.py`: peer intentionally accepts metric revisions with audit and latest-wins. V4 rejects untrusted conflicting identities and expects explicit authorized correction in backend. These are distinct policy choices, not a claim that audited revisions are inherently wrong.
- `dispatch.py:plan_crews`: available crews are not filtered by shift interval; the audit test returned CREW-N1 on Dec 10 outside supplied shifts. In baseline, peer suggests CREW-N1 twice under max_jobs_per_shift=2. Capacity scheduling is valid for sequential jobs, but not immediate simultaneous assignments. V4 keeps one immediate compatible on-shift recommendation per crew. Peer C and BC still suggest acoustic crew for affected DMAs with confidence 0.44; v4 suppresses recommendations and caps at 0.35. PDF does not specify an exact numeric confidence cap, so our policy is intentionally more conservative.
- Peer reports probabilities with stated calibration limitations. V4 retains an uncalibrated evidence index and qualitative hypotheses; no statistical independence claim.

## Common-input comparisons

`compare_teammate.py --seeds 160`: 2,560 scenarios across 16 conditions, same history and observations for both. Frozen v3 rank pattern is compared to peer **temporal role pattern**, not peer final fusion. Peer Isolation Forest disabled for the main comparison to isolate statistical rule logic. `--seeds 8 --iforest`: 128 cases with actual Isolation Forest; qualitative look-alike findings persist. `cross_generator.py --cases 100` evaluates 700 scenarios from the peer generator using a new seed (581203), comparing common-history temporal evidence with no pressure corroboration. No threshold tuning on that second bank. All data are synthetic; common inputs control a confound but do not turn this into a blind field trial.

| Condition (ours, 160 each) | v3 temporal flag | v3 fused suspected physical pattern | peer temporal suspected physical pattern |
|---|---:|---:|---:|
| Weak leak | 150 | 119 | 76 |
| Strong leak | 160 | 160 | 160 |
| Gradual leak | 160 | 159 | 157 |
| Combined | 160 | 160 | 160 |
| Night demand | 160 | 0 | 126 |
| Single spike | 138 | 0 | 105 |
| Noisy steady | 16 | 6 | 3 |
| Contaminated baseline | 160 | 4 | 0 |
| Missing inflow | 160 | 0 | 160 |
| Stale metrics | 160 | 160 | 160 |

Stale v3 physical patterns are historical suspicions, not an active field recommendation; action and confidence safety must be inspected separately. On the peer generator (100 per condition), v3 gap-corroborated versus peer temporal physical patterns: normal 0/0, billing 0/0, demand 0/0, leak 98/98, slow leak 99/100, combined 98/99, small 3–6% single-day leak 9/12. Peer broad temporal signal flags 22/100 small leaks versus v3 9/100; worth retaining as optional verification aid. Neither model should claim those cases are real leaks. No superiority on all measures is claimed.

The full original peer engine with IF enabled was also run on baseline, A–E and BC, using its own history; snapshots are in `evidence/peer_official_scenarios.json`. Both rank the same two main high-priority DMAs, in opposite order; the problem does not establish a single ground-truth rank. Evidence of B report conflicts and C confidence degradation exists in both; crew policy differs.

## Changes implemented in v4

- `neura_ai/operator.py`: structured qualitative hypotheses, policy traces, evidence source references and Banglish explanation. Reuses actual fused outputs; no parallel scoring logic.
- `neura_ai/engine.py`: selected exact multilingual phrases and negation improvements; conflict error message fix; additive metadata. Numerical weights and thresholds unchanged.
- `neura_ai/service.py`: serialized candidate mutation and atomic snapshot swap, optimistic revision checks, defensive copies, compact cached reads, paginated individual report members and unmapped reports, stale read-only mode, explicit recovery, health, replay clock, role failure switches. Single process/in-memory only. No DB persistence or authentication provided.
- `peer_second_opinion.py`: actual peer temporal/Isolation Forest code on primary history, optional dependencies. Advisory-only; no effect on crew, confidence, action, rank or case state.
- `service_test.py`: 41 assertions including revision race, mutation isolation, stale write protection, multilingual phrases, 10,000-report pagination and coordinated 3,000-report multi-DMA flood. Normal production requires only jsonschema.

## Executed results

47/47 original, 43/43 stress, 3,021/3,021 adversarial safety, 41/41 service assertions (3,152 total across these suites; distinct from 28 peer pytest checks). On the 10,000-report plus C scenario, full JSON UTF-8 size 1,157,551 bytes; compact 21,205 bytes (98.17% reduction). 200 cached compact reads at concurrency 8: zero observed exceptions, P95 1.975 ms in process, not HTTP. Timings vary with hardware and concurrent tasks. No autonomous dispatch. The peer's stronger small-leak sensitivity remains an advisory benefit rather than a reason to loosen physical classification; v3's 10 missed weak cases and six noisy physical classifications remain acknowledged.

## Research rationale

- BattLeDIM, *Battle of the Leakage Detection and Isolation Methods*, DOI 10.1061/(ASCE)WR.1943-5452.0001601: comparable benchmark and SCADA-based evaluation, not directly interchangeable with our sparse daily observations.
- *Disturbance Extraction for Burst Detection in Water Distribution Networks Using Pressure Measurements*, DOI 10.1029/2019WR025526: Isolation Forest with pressure disturbance extraction supports the idea of an auxiliary anomaly signal, not an unconditional diagnosis.
- *Leakages in Water Distribution Networks: Estimation Methods, Influential Factors, and Mitigation Strategies—A Comprehensive Review*, https://www.mdpi.com/2073-4441/16/11/1534: legitimate night use and uncertainty in minimum night flow.
- *Adaptive Leak Detection for Water-Distribution Networks Under Realistic Label Availability*, https://www.mdpi.com/1999-5903/18/10/573: realistic distribution shifts and false-alarm performance matter.

The evidence remains synthetic and small in terms of real observations; no calibration or field validation. The backend/UI ZIP has not yet been provided. The actual multi-worker DB synchronization, persistence, auth, HTTP load test, operator workflow and process outage recovery are still unverified. Use the original teammate code only for offline evaluation/diagnostic endpoints; production service remains CPU-only.
