# Version 3 — executed adversarial evaluation

Scope: seeded synthetic challenge tests using organizer anchors, not blind real-world performance. The complete test code, inputs and results accompany this report. No ground-truth condition or result is passed to inference.

- 2,560 distinct temporal situations (160 variants per condition), 5,120 paired evaluations, 20,512 generated observations.
- 5,000 deliberately invalid metric inputs, 10,000 added citizen reports, 5,504 scale-test metric observations for 128 new DMAs.
- 3,021/3,021 adversarial safety assertions plus 47/47 original and 43/43 robustness regression tests. Safety assertions are not detection accuracy.
- Adversarial suite local runtime 25.31 seconds on the build environment; rerun on deployment hardware.

## Paired temporal results

Flag = temporal score >= 0.25, not leak diagnosis. Each row is 160 scenarios. Full fused evaluation ran on every v3 situation. Zero acoustic actions in this synthetic temporal test because the inputs are deliberately missing current corroborating pressure (not because the engine cannot suggest acoustic surveys on supplied baseline).

| Condition | v2 flag | v3 flag | v3 verification | v3 suspected-loss pattern | v3 demand indicator |
|---|---:|---:|---:|---:|---:|
| steady | 0 | 0 | 0 | 0 | 1 |
| noisy_steady | 16 | 16 | 16 | 6 | 2 |
| billing_flagged | 0 | 0 | 0 | 0 | 0 |
| billing_unflagged | 0 | 0 | 0 | 0 | 0 |
| day_demand | 0 | 0 | 0 | 0 | 160 |
| night_demand | 160 | 160 | 160 | 0 | 160 |
| single_spike | 138 | 138 | 138 | 0 | 0 |
| weak_leak | 150 | 150 | 150 | 119 | 1 |
| strong_leak | 160 | 160 | 160 | 160 | 0 |
| gradual_leak | 160 | 160 | 160 | 159 | 2 |
| combined_leak_demand | 160 | 160 | 160 | 160 | 143 |
| recovery | 0 | 0 | 0 | 0 | 0 |
| missing_inflow | 160 | 160 | 160 | 0 | 0 |
| stale_metrics | 160 | 160 | 160 | 160 | 0 |
| contaminated_history | 0 | 160 | 160 | 4 | 3 |
| sparse_history | 0 | 0 | 0 | 0 | 1 |

Long-running shifts: 0/160 to 160/160 temporal flags; all 160 verification-first. Concurrent demand indicator: 31/160 to 143/160. Weak leak: 10 misses. Noisy steady: 16 flags, six suspected-loss patterns, all flagged cases verification-only. Night demand: 160 flags, all verification-only, zero suspected-loss patterns. Large isolated spike: 138 flags, all verification-only and zero suspected-loss patterns. This is an honest distinction between detection and safe operational action.

## Large adversarial and scalability evidence

- 5000 invalid metric mutations rejected, state unchanged: {"rejected": 5000}
- conflicting observation ID rejected: [{"version": "evaluation.reference_v2", "accepted": 1, "unchanged": false}, {"version": "neura_ai.engine", "accepted": 0, "unchanged": true}]
- nested malformed role 0: {"v2_safe": false, "v3_safe": true}
- nested malformed role 1: {"v2_safe": false, "v3_safe": true}
- nested malformed role 2: {"v2_safe": false, "v3_safe": true}
- nested malformed role 3: {"v2_safe": false, "v3_safe": true}
- nested malformed role 4: {"v2_safe": false, "v3_safe": true}
- nested malformed role 5: {"v2_safe": false, "v3_safe": true}
- nested malformed role 6: {"v2_safe": false, "v3_safe": true}
- mass multilingual multi-channel flood remains verification first: {"accepted": 10000, "raw": 10010, "clusters": 54, "meaningful_clusters": 45, "confidence": 0.42, "priority": 40.08, "pattern": "report_only_conflict", "action": "verification", "ingest_seconds": 0.327, "rank_seconds": 1.746, "snapshot_bytes": 1147746}
- 128 new DMA scale and no dispatch: {"dma_count": 136, "added_metric_rows": 5504, "rank_seconds": 0.066, "flagged_new": 32}

## Reproduction

```sh
python -m pip install -r requirements.txt
python validate.py
python stress_test.py
python compare_versions.py
python adversarial.py --seeds 160 --flood 10000
python demo_adversarial.py --case flood-c
python demo_adversarial.py --case invalid
python demo_adversarial.py --case scale
python demo_adversarial.py --case roles
```

Artifacts: `evidence/adversarial/summary.json`, `temporal_inputs.jsonl`, `temporal_results.jsonl`, `report_flood.jsonl`, `invalid_metrics.jsonl`, `invalid_rejections.json`, `scale_inputs.json`, `flood_bc_snapshot.json`. The two frozen reference engines are for offline evaluation only.

## Limitations and next steps

The generated data is not representative field truth. Anchor warning depends on synthetic reference and can confuse legitimate sustained shifts; no claim of perfect detection, measured leak volume, calibrated probability or independent validation. Numeric guard is a prototype limit. Role-contract tests cover specified malformed responses, not all possible faults. Large flood snapshot is about 1.15 MB of compact JSON: use cached immutable revisions, compact queue and paginated evidence. Persistence, auth, concurrency, deployed HTTP and frontend acceptance remain open until teammate ZIP arrives. Do not claim official competition score.

## v4 note
This report describes historical v3 evaluation. v4 re-runs the same challenge suite; see MERGE_REVIEW.md and evidence/adversarial/summary.json for current results.
