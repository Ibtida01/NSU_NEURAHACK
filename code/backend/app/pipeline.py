"""Orchestrates the ML modules: roles -> fusion -> queue snapshot. Survives their failures.

No intelligence here: this module only calls, times, validates shape, and degrades safely.
"""
import importlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pandas as pd

from . import alerts, cases, config, db, engine_adapter
from .obs import FUSION_RUNS, ROLE_RUNS, ROLE_SECONDS, event

sys.path.insert(0, str(config.ROOT))  # makes the repo-root `model` package importable

STATE_ENTITIES = ["dma_master", "dma_metrics", "dma_flag_overlays", "feed_status", "citizen_reports",
                  "pressure_events", "critical_sites", "crews", "landmark_gazetteer"]
SIGNAL_KEYS = {"dma_id", "role", "pattern", "score", "confidence", "evidence"}
ITEM_KEYS = {"dma_id", "priority_score", "confidence", "review_required", "factors"}

disabled_roles: set[str] = set()  # toggled from the Ops page (one-role-down demo)
force_fusion_failure = False     # toggled from the Ops page (fallback-ranker demo)
as_of: datetime = config.AS_OF_DEFAULT  # clock for the plug-in path
clock_override: datetime | None = None  # set via /ops/clock; engine otherwise uses its own data clock
latest: dict | None = None       # last snapshot served by /queue (also the DB-down cache)
last_signals: dict[str, list | None] = {}
_pool = ThreadPoolExecutor(max_workers=8)


def _load(name: str):
    try:
        return importlib.import_module(f"{config.MODEL_PACKAGE}.{name}")
    except Exception as exc:  # missing file, syntax error, bad import inside ML code
        event("module_load_failed", module=name, error=repr(exc))
        return None


def build_state() -> dict[str, pd.DataFrame]:
    state = {e: pd.DataFrame(db.get_records(e)) for e in STATE_ENTITIES}
    state["work_orders"] = pd.DataFrame(cases.list_cases()).rename(columns={"case_id": "wo_id"})
    # s12: ground_truth_tag is for offline validation only
    return {k: df.drop(columns=["ground_truth_tag"], errors="ignore") for k, df in state.items()}


def _run_role(name: str, state: dict) -> tuple[list | None, dict]:
    if name in disabled_roles:
        return None, {"status": "down", "reason": "disabled by operator"}
    module = _load(f"roles.{name}")
    if module is None:
        return None, {"status": "down", "reason": "module failed to load"}
    start = time.perf_counter()
    try:
        signals = _pool.submit(module.run, state, as_of).result(timeout=config.ROLE_TIMEOUT_S)
        bad = [s for s in signals if not SIGNAL_KEYS <= set(s)]
        if bad:
            raise ValueError(f"{len(bad)} signals missing keys {SIGNAL_KEYS}")
        result = "ok"
        info = {"status": "up", "signals": len(signals)}
    except TimeoutError:
        signals, result, info = None, "timeout", {"status": "down", "reason": f"timed out after {config.ROLE_TIMEOUT_S}s"}
    except Exception as exc:
        signals, result, info = None, "error", {"status": "down", "reason": repr(exc)[:200]}
    ms = round((time.perf_counter() - start) * 1000, 1)
    ROLE_RUNS.labels(name, result).inc()
    ROLE_SECONDS.labels(name).observe(ms / 1000)
    event("role_run", role=name, result=result, ms=ms)
    return signals, {**info, "ms": ms, "version": getattr(module, "VERSION", "unknown")}


def _feeds_by_dma(state) -> dict:
    feeds = state["feed_status"]
    return {} if feeds.empty else {r["dma_id"]: r for r in feeds.to_dict("records")}


def _from_modules(state) -> dict:
    """Plug-in path: model/<pkg>/roles/* + fusion (mock fixtures or a module-style ML package)."""
    results = {name: _run_role(name, state) for name in config.ROLES}
    signals = {name: sig for name, (sig, _) in results.items()}
    roles = {name: info for name, (_, info) in results.items()}
    gaps = [n for n, sig in signals.items() if sig is None]
    last_signals.clear()
    last_signals.update(signals)
    fusion = _load("fusion")
    mode, items = "fusion", None
    try:
        if force_fusion_failure or fusion is None:
            raise RuntimeError("fusion disabled by operator" if force_fusion_failure else "fusion module failed to load")
        items = fusion.fuse(signals, state, as_of)
        bad = [i for i in items if not ITEM_KEYS <= set(i)]
        if bad:
            raise ValueError(f"{len(bad)} queue items missing keys {ITEM_KEYS}")
    except Exception as exc:
        event("fusion_failed", error=repr(exc)[:200])
        items, mode = _fallback(state)
    for item in items:
        item["evidence"] = [normalize_evidence(e) for e in item.get("evidence", [])]
    return {"mode": mode, "items": items, "roles": roles, "gaps": gaps, "as_of": as_of.isoformat(),
            "policy_version": getattr(fusion, "VERSION", "unknown"), "model_version": config.MODEL_PACKAGE,
            "global_ingest_status": _global_status(state), "system_caveats": [], "unmapped_reports": []}


def _from_engine(state) -> dict:
    """nrw_engine path. The engine has its own fallback ranker; if the engine itself throws, serve the last snapshot."""
    engine_adapter.set_switches(disabled_roles, force_fusion_failure)
    t0 = time.perf_counter()
    try:
        r = engine_adapter.rank(clock_override.isoformat() if clock_override else None)
        ROLE_SECONDS.labels("engine").observe(time.perf_counter() - t0)
        for name, info in r["roles"].items():
            ROLE_RUNS.labels(name, "ok" if info["status"] != "down" else "error").inc()
        return r
    except Exception as exc:
        event("engine_rank_failed", error=type(exc).__name__)
        raise


def run(reason: str) -> dict:
    """Run the intelligence (engine or plug-in modules), add case/feed context and safety rails, store the snapshot."""
    global latest
    state = build_state() if engine_adapter.engine is None else None
    r = _from_engine(state) if engine_adapter.engine is not None else _from_modules(state)
    items, mode, gaps = r["items"], r["mode"], r["gaps"]
    FUSION_RUNS.labels(mode).inc()

    previous = {i["dma_id"]: i["rank"] for i in (latest or {}).get("items", [])}
    open_cases = {}
    for c in cases.list_cases():
        if c["status"] != "closed":
            open_cases.setdefault(c["dma_id"], c["case_id"])
    feeds = _feeds_by_dma(state) if state is not None else {x["dma_id"]:x for x in db.get_records("feed_status")}
    degraded = _degraded_dmas(state) if state is not None else {}
    dma_names = {} if state is None or state["dma_master"].empty else dict(zip(state["dma_master"]["dma_id"], state["dma_master"]["name"]))
    for rank, item in enumerate(items, start=1):
        item["rank"] = rank
        item["previous_rank"] = previous.get(item["dma_id"])
        item["case_id"] = open_cases.get(item["dma_id"])
        item["feed"] = feeds.get(item["dma_id"])
        item["role_gaps"] = gaps
        if mode != "fusion":
            _flag(item, "fallback_ranker")
        if gaps:
            _flag(item, "role_down")
        if item["dma_id"] in degraded:
            _safety_rail(item, degraded[item["dma_id"]])
        if not item.get("alert_bn") or not item.get("alert_en"):
            item.update({k: v for k, v in alerts.render(item, dma_names.get(item["dma_id"], item["dma_id"])).items()
                         if not item.get(k)})

    snapshot = {
        "ranked_at": db.now(), "as_of": r["as_of"], "reason": reason, "ranker_mode": mode,
        "model_package": "neura_ai" if engine_adapter.engine is not None else config.MODEL_PACKAGE,
        "model_version": r.get("model_version"), "policy_version": r["policy_version"], "roles": r["roles"],
        "role_gaps": gaps, "global_ingest_status": r["global_ingest_status"], "system_caveats": r["system_caveats"],
        "unmapped_reports": r["unmapped_reports"], "items": items, "revision": db.revision() if engine_adapter.engine is not None else None, "read_only":r.get("read_only",False), "unmapped_report_count":r.get("unmapped_report_count",0),
    }
    db.q("INSERT INTO snapshots (ts, data) VALUES (?,?)", (snapshot["ranked_at"], json.dumps(snapshot, default=str)))
    latest = snapshot
    if engine_adapter.engine is not None:
        as_of_update(snapshot["as_of"])
    event("fusion_run", mode=mode, items=len(items), gaps=gaps, reason=reason)
    return snapshot


def as_of_update(value):
    global as_of
    as_of=datetime.fromisoformat(value.replace("Z","+00:00"))

def _flag(item: dict, reason: str) -> None:
    item["review_required"] = True
    item.setdefault("review_reasons", [])
    if reason not in item["review_reasons"]:
        item["review_reasons"].append(reason)


HIGH_CONFIDENCE = 0.75


def _degraded_dmas(state) -> dict[str, str]:
    """Per-DMA degraded mode: DMAs whose sensor feed is not live or whose latest overlay carries stale/estimated flags."""
    out = {}
    feeds = state["feed_status"]
    if not feeds.empty:
        for f in feeds.to_dict("records"):
            if f["feed_status"] != "live":
                out[f["dma_id"]] = f"pressure feed {f['feed_status']} since {f['last_live_at']}"
    overlays = state["dma_flag_overlays"]
    if not overlays.empty:
        for o in overlays.sort_values("ts").to_dict("records"):
            bad = {"stale", "estimated"} & set(o["data_quality_flags"])
            if bad:
                out.setdefault(o["dma_id"], f"metrics flagged {'/'.join(sorted(bad))} at {o['ts']}")
    return out


def _safety_rail(item: dict, why: str) -> None:
    """s3 'never show high confidence on stale data': cap confidence below High and require review.
    This does not re-rank or re-score; it only bounds what the UI may claim."""
    _flag(item, "stale_feed")
    if item["confidence"] >= HIGH_CONFIDENCE:
        item["confidence_capped_from"] = item["confidence"]
        item["confidence"] = HIGH_CONFIDENCE - 0.01
    caveat = f"Degraded data: {why}. Confidence capped below High; human review required."
    if caveat not in item.get("caveats", []):
        item["caveats"] = [*item.get("caveats", []), caveat]


def _fallback(state) -> tuple[list, str]:
    module = _load("fallback")
    if module is not None:
        try:
            return module.rank(state, as_of), "fallback"
        except Exception as exc:
            event("fallback_failed", error=repr(exc)[:200])
    previous = (latest or {}).get("items")
    if previous is None:
        row = db.q("SELECT data FROM snapshots WHERE json_extract(data,'$.ranker_mode')='fusion' ORDER BY id DESC LIMIT 1",
                   one=True)
        previous = json.loads(row["data"])["items"] if row else []
    return [dict(i) for i in previous], "last_snapshot"


def _global_status(state) -> str:
    feeds = state["feed_status"]
    if feeds.empty or "global_ingest_status" not in feeds:
        return "ok"
    return str(feeds["global_ingest_status"].iloc[-1])


def signals_for(dma_id: str) -> dict:
    """Per-role outputs for one DMA: {role: {status, score, confidence, patterns, evidence[{text,...}]}}."""
    if engine_adapter.engine is not None:
        d = engine_adapter.detail(dma_id)
        return d["roles"] if d else {}
    return _module_signals(dma_id)


def _module_signals(dma_id: str) -> dict:
    out = {}
    for name, sig in last_signals.items():
        info = (latest or {}).get("roles", {}).get(name, {})
        mine = [s for s in (sig or []) if s["dma_id"] == dma_id]
        out[name] = {"status": info.get("status", "unknown"), "reason": info.get("reason"), "version": info.get("version"),
                     "score": mine[0]["score"] if mine else None, "confidence": mine[0]["confidence"] if mine else None,
                     "patterns": [s["pattern"] for s in mine], "caveats": [c for s in mine for c in s.get("caveats", [])],
                     "evidence": [normalize_evidence(e, name) for s in mine for e in s["evidence"]]}
    return out


def normalize_evidence(e: dict, role: str | None = None) -> dict:
    """Plug-in contract evidence {field,value,baseline,delta,ts,source} -> display shape {role,code,text,value,fields}."""
    if "text" in e:
        return e
    text = f"{e['field'].replace('_', ' ')}: {e['value']}"
    if e.get("baseline") is not None:
        text += f" vs baseline {e['baseline']}"
    if e.get("delta") is not None:
        text += f" ({e['delta'] * 100:+.0f}%)"
    return {"role": role, "code": e["field"], "text": text, "value": e["value"], "baseline": e.get("baseline"),
            "delta": e.get("delta"), "direction": None, "fields": [f"{e.get('source')}@{e.get('ts')}"]}
