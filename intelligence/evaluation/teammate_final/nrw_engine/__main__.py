"""CLI:  python -m nrw_engine [--data DIR] [--scenario B C ...] [--invalid] [--holdout]
                              [--disable ROLE] [--fail-pipeline] [--json OUT] [--card DMA] [--export-history CSV]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from .engine import Engine


def print_queue(result: dict, verbose: bool = False) -> None:
    print(f"\nas_of={result['as_of']}  ranker={result['ranker']}  ingest={result['global_ingest_status']}  "
          f"policy={result['policy_version']}  compute={result['compute_ms']}ms")
    for c in result.get("system_caveats", []):
        print(f"  ! {c}")
    print(f"{'#':>2} {'DMA':<12} {'prio':>5} {'p_loss':>6} {'conf':>11} {'rev':>3}  {'decision':<34} {'next step':<24} crew")
    for it in result["queue"]:
        crew = (it.get("suggested_crew") or {}).get("crew_id", "-")
        conf = f"{it['confidence']}({it['confidence_value']:.2f})"
        print(f"{it['rank']:>2} {it['dma_id']:<12} {it['priority']:>5.3f} {it.get('p_loss', 0):>6.2f} {conf:>11} "
              f"{'Y' if it['review_required'] else 'n':>3}  {it['decision']:<34} {it['next_step']['code']:<24} {crew}")
        if verbose:
            for cav in it.get("caveats", []):
                print(f"      caveat: {cav}")
    if result.get("unmapped_reports"):
        print(f"  unmapped / review reports: {[r['report_id'] for r in result['unmapped_reports']]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nrw_engine")
    ap.add_argument("--data", default=None)
    ap.add_argument("--scenario", nargs="*", default=[])
    ap.add_argument("--invalid", action="store_true", help="ingest samples/invalid_ingest.csv")
    ap.add_argument("--holdout", action="store_true", help="apply samples/holdout_injection.csv")
    ap.add_argument("--disable", nargs="*", default=[], help="disable roles (resilience demo)")
    ap.add_argument("--fail-pipeline", action="store_true", help="force the fallback ranker")
    ap.add_argument("--json", default=None, help="write the full rank result as JSON")
    ap.add_argument("--card", nargs="*", default=[], help="print EN/BN explanation for these DMAs")
    ap.add_argument("--export-history", default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s",
                        stream=sys.stderr)

    eng = Engine(args.data)
    eng.load_baseline()
    if args.invalid:
        rep = eng.ingest_invalid_sample()
        print(f"invalid_ingest.csv: accepted={rep['accepted']} rejected={rep['rejected_count']}")
        for r in rep["rejected"]:
            print(f"  row {r['row']}: {'; '.join(r['reasons'])}")
    for sc in args.scenario:
        eng.replay(sc)
        print(f"replayed scenario {sc}")
    if args.holdout:
        print("holdout:", eng.apply_holdout()["accepted"], "rows")
    eng.disabled_roles = set(args.disable)
    eng.force_pipeline_failure = args.fail_pipeline
    result = eng.rank()
    print_queue(result, args.verbose)
    for dma in args.card:
        it = next(i for i in result["queue"] if i["dma_id"] == dma)
        print("\n" + it.get("explanation_en", ""))
        print("\n" + it.get("explanation_bn", ""))
        print("\n" + it.get("explanation_banglish", ""))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(f"\nwrote {args.json}")
    if args.export_history:
        print("history exported to", eng.export_extended_history(args.export_history))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
