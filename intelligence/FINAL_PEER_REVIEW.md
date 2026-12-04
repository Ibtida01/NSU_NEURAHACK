# Final peer review and v4.1 patch

Source: Daiyan final ZIP, archive comment commit `139b71c4714ff8a11d39add897cf0deda0214779`, compared against his earlier ZIP and original v4.0.0. Final original peer source retained unchanged in `evaluation/teammate_final`. Primary engine remains `neura_ai`, not `nrw_engine`.

## Decision
Retain v4 fusion, CUSUM/robust statistics, bounded clustering, conservative crew eligibility, compact revisioned cache. Adopt explicit additional leak negators and recent human-recorded repair evidence. Final peer temporal diagnostics remain advisory only; their temporal code/features/thresholds are unchanged. Original peer retained for historical comparisons. No ranking weights, confidence formulas, primary data or existing tests modified. `engine.py` and `operator.py` changed in a separately versioned release; old v4 ZIP stays intact. New diagnostics script points to final peer source. The new 48-hour repair display window is a documented engineering choice, not an organizer mandate. It affects evidence/wording only.

## Reproduced evidence
- Final peer: 130 pytest tests passed, 41 pandas FutureWarnings, 67.44 s. Default Isolation Forest enabled. See `evidence/peer_final_pytest.txt`.
- V4.1: 47/47 original + 43/43 stress + 3021/3021 adversarial + 41/41 service assertions. Full run repeated with 160 seeds per condition and 10,000 reports. Existing temporal outputs have the same policy except for newly supported report negators; this is synthetic evidence only.
- New review: 128/128 assertions with `--v4-root` provided, over 20 ordered pairs and four longer sequences. All 24 preserve v4 ranks, priority, confidence, pattern, action, crew fields. Nine newly corrected negated phrases; positive and mixed-intent fixtures retained. Includes C/E repair evidence, 48h expiry, later anomaly not suppressed, conflict rejection and future staged input clock isolation. See `evidence/final_peer_review.json`.
- The first direct transplant of peer persistent-scenario assumptions passed only 96/116 assertions; raw result preserved at `evidence/peer_strict_expectations_review.json`. Do not hide this. B reports expire after six hours when A/D/E advance clock; C's other DMA heartbeat is reported live but becomes effectively stale after 60 minutes without a new heartbeat. A 36-hour metric freshness limit also applies. The final test checks both scenario-specific effect and actual event time, rather than demanding expired data remain current. Official B+C from baseline remains unchanged. Peer full tests separately passed under its own rules. The sequence comparison runs native histories and disables IF for speed, not an equal-input field accuracy benchmark.
- Reproduced remaining peer issues: returned cached priority can be mutated; off-shift night crew suggested in a daytime probe; a schema-valid conflicting starter metric was accepted as latest revision (intentional policy in peer). V4.1 rejects same key until an authorized correction mechanism exists. Dense cosine matrix is an estimated 800 MB for 10,000 reports with float64 similarities (100 million cells), not measured allocation. No large peer flood executed because of memory risk.
- `peer_final_diagnostic.json` was generated with actual final-peer Isolation Forest for B+C.

## Backend integration constraints
Keep event time explicit. Future rows in replay are intentionally staged without automatically advancing the clock; the far-future probe is accepted but excluded from rank. In live mode, reject/quarantine implausible future event timestamps at the authenticated API boundary, with an audit record. In demo mode, only authorized explicit replay-clock controls may advance time, and the UI must show the as-of timestamp. Do not automatically set clock to maximum uploaded timestamp. No live wall-clock guard implemented in the core: it would break legitimate historical replay and simulation. Do not use the wall clock to make 2025 organizer inputs stale. If judges want simultaneous events after D, create a fresh timestamped custom scenario rather than editing original files or reviving expired reports.

Recent repair evidence is informational only, and must not suppress later evidence or authorize dispatch. The backend must enforce role permissions, durable case audit, transactional revision state and multi-worker safety. V4.1 remains standalone; browser, HTTP, DB and deployed load testing await Saif's integrated repository.

## Reproduce
```sh
python -m pip install -r requirements-evaluation.txt
python validate.py
python stress_test.py
python adversarial.py --seeds 160 --flood 10000
python service_test.py
python final_peer_review.py --v4-root ../NeuraHack_AI_v4
python peer_second_opinion.py --scenario BC --dma DMA-GUL-014
NRW_DATA_DIR="$PWD/Data_Pack" python -m pytest evaluation/teammate_final/tests -q
python verify_engine.py .
```
Without `--v4-root`, 24 old-version equivalence assertions are omitted. Prior v4 and prior peer comparative results in evidence are historical and not independent field validation. No official score claimed.

## Research consulted
- BattLeDIM: Vrachimis et al., ASCE (2022), https://doi.org/10.1061/(ASCE)WR.1943-5452.0001601
- Distribution shift and realistic labels: https://www.mdpi.com/1999-5903/18/10/573
- Benchmarking review: https://www.mdpi.com/2073-4441/18/18/2267
- scikit-learn cosine and chunked pairwise operations: https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise.cosine_similarity.html ; https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise_distances_chunked.html
Research supports conservative uncertainty and performance-aware evaluation; it does not validate these specific thresholds or claim field accuracy.
