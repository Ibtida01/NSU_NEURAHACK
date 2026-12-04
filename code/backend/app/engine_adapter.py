"""Adapter for the ML team's `nrw_engine` (engine/ in the repo). No scoring happens here.

The engine owns the intelligence state (its own validated tables + generated history). The backend keeps feeding it the
same data it stores (starter load, scenario batches, uploads, work-order status changes) and maps its read models to
the API contract the UI uses (docs/INTERFACE.md).
"""
import sys
import tempfile
from pathlib import Path

from . import config
from .obs import event

sys.path.insert(0, str(config.ROOT / "engine"))

ROLE_NAMES = {"temporal": "Night flow", "hydraulic": "Pressure & work orders", "reports": "Citizen reports",
              "impact": "Impact"}
CONFLICT_ROLES = {"reports_vs_meters": ("reports", "temporal"), "flow_vs_pressure": ("temporal", "hydraulic")}
DOWN = {"missing", "error", "disabled"}

engine = None  # nrw_engine.Engine instance, or None when the engine is unavailable
FUSION: dict = {}  # engine's published fusion constants (prior, impact_floor), for display only
TEMPORAL: dict = {}  # engine's temporal thresholds (night-flow z / pct), for the chart threshold line


def start() -> bool:
    """Create the engine and load the baseline. Returns False (and logs) if it cannot start."""
    global engine  # noqa: PLW0603
    try:
        from nrw_engine import Engine
        from nrw_engine.config import FUSION as fusion_constants
        FUSION.update(fusion_constants)
        from nrw_engine import config as engine_config
        TEMPORAL.update(next((v for v in vars(engine_config).values() if isinstance(v, dict) and "nf_up_z" in v), {}))
        engine = Engine(data_dir=config.DATA_DIR)
        engine.load_baseline()
        event("engine_started", version=getattr(sys.modules.get("nrw_engine.config"), "MODEL_VERSION", "?"))
        return True
    except Exception as exc:  # missing package, bad data dir, engine bug
        engine = None
        event("engine_start_failed", error=repr(exc)[:300])
        return False


def _safe(action: str, fn, *args):
    """Feed the engine without ever breaking the request: failures are logged and surfaced via /health."""
    if engine is None:
        return None
    try:
        return fn(*args)
    except Exception as exc:
        event("engine_call_failed", action=action, error=repr(exc)[:300])
        return None


def catch_up():
    """Engine state is in memory. Replay already-ingested batches and human case changes from our DB in order.
    ponytail: UI uploads (/ingest/{entity}) are not replayed after a restart; store raw uploads if that matters."""
    from . import cases, db
    for row in db.q("SELECT batch_id FROM batches ORDER BY ingested_at"):
        replay(row["batch_id"])
    for case in cases.list_cases():
        if any(a["actor"] != "system" and not a["actor"].startswith("ingest") and a["from_status"] != a["to_status"]
               for a in cases.history(case["case_id"])):
            work_order_status(case)


def reset():
    return _safe("reset", lambda: engine.reset())


def replay(batch_id: str):
    if batch_id == "INVALID":
        return _safe("invalid", lambda: engine.ingest_invalid_sample())
    return _safe("replay", lambda: engine.replay(batch_id))


def ingest_bytes(entity: str, content: bytes, name: str):
    def run():
        suffix = ".json" if entity in ("pressure_feed_status", "work_order_update") else ".csv"
        with tempfile.NamedTemporaryFile(suffix=suffix) as f:
            f.write(content)
            f.flush()
            return engine.ingest_file(entity, Path(f.name), source=name)
    return _safe("ingest", run)


def work_order_status(case: dict):
    """Keep the engine's work-order table in step with human case transitions (WO ids only)."""
    if not case["case_id"].startswith("WO-"):
        return None
    payload = {"wo_id": case["case_id"], "status": case["status"]}
    for k in ("resolution_code", "notes"):
        if case.get(k):
            payload[k] = case[k]
    # UI timestamps are wall clock; the engine's clock is the data clock (2025 replay). Sending wall-clock closed_at
    # would jump that clock forward and mark every feed stale, so a UI closure is stamped at the data clock instead.
    if case.get("closed_at") and engine is not None and engine.state.clock is not None:
        payload["closed_at"] = engine.state.clock.isoformat().replace("+00:00", "Z")
    return _safe("work_order", lambda: engine.apply_work_order_update(payload, source="ui"))


def set_switches(disabled: set[str], fusion_down: bool) -> None:
    if engine is not None:
        engine.disabled_roles = set(disabled)
        engine.force_pipeline_failure = fusion_down


# ---------------------------------------------------------------- read models -> API contract
def _evidence(ev: dict, role: str | None = None) -> dict:
    return {"role": ev.get("role", role), "code": ev.get("code"), "text": ev.get("text"), "value": ev.get("value"),
            "direction": ev.get("direction"), "fields": ev.get("fields", [])}


def to_item(q: dict) -> dict:
    factors, agreement = [], {}
    conflicted = {r for c in q.get("conflicts", []) for r in CONFLICT_ROLES.get(c.get("type"), ())}
    for role, f in (q.get("factors") or {}).items():
        down = f.get("status") in DOWN
        contrib = f.get("contribution_logodds")  # engine's signed push toward "physical loss"; None for impact
        factors.append({"role": role, "name": ROLE_NAMES.get(role, role),
                        "value": f"score {f['score'] or 0:.2f} · conf {f['confidence']:.2f} · {f['status']}",
                        # queue bar = share of evidence pushing toward loss; impact scales priority instead
                        "points": 0.0 if down or contrib is None else round(max(contrib, 0) * 10, 1),
                        "status": f.get("status"), "score": f.get("score"), "confidence": f.get("confidence"),
                        "weight": f.get("weight"), "contribution": contrib})
        agreement[role] = "conflicts" if role in conflicted else f.get("status", "ok")
    band = q.get("nrw_band_kl_day") or [None, None]
    trace = q.get("policy_trace") or []
    return {
        "dma_id": q["dma_id"],
        "priority_score": round(q.get("priority", 0) * 100, 1),
        "confidence": q.get("confidence_value", 0.0),
        "confidence_label": (q.get("confidence") or "").capitalize() or None,
        "review_required": bool(q.get("review_required")),
        # every rule that fired, shown only when it led to review (decision rule alone is in decision_label)
        "review_reasons": [t["rule"].lower() for t in trace if t["rule"] != "HUMAN_REVIEW"] if q.get("review_required") else [],
        "patterns": q.get("patterns", []),
        "factors": factors,
        "agreement": agreement,
        "conflicts": q.get("conflicts", []),
        "next_step": (q.get("next_step") or {}).get("label"),
        "next_step_crew_type": (q.get("next_step") or {}).get("crew_type"),
        "alternatives": [{"explanation": h["hypothesis"].replace("_", " ").capitalize(),
                          "status": f"plausibility {h['plausibility']:.2f}", "reason": h.get("why", ""),
                          "plausibility": h["plausibility"]}
                         for h in q.get("hypotheses", [])],
        "caveats": q.get("caveats", []),
        "evidence": [_evidence(e) for e in q.get("evidence", [])],
        "impact": {"nrw_kl_day_low": band[0], "nrw_kl_day_high": band[1],
                   "critical_sites": q.get("critical_sites", [])},
        "rank_frozen_at": q.get("rank_frozen_since"),
        "degraded": bool(q.get("degraded")),
        "alert_en": q.get("explanation_en"), "alert_bn": q.get("explanation_bn"),
        "alert_banglish": q.get("explanation_banglish"),
        "summary": q.get("headline"),
        "decision": q.get("decision"), "decision_label": q.get("decision_label"),
        "rule_fired": "; ".join(f"{t['rule']}: {t['reason']}" for t in trace),
        "human_decisions": q.get("human_decisions", []),
        "suggested_crew": q.get("suggested_crew"),
        "crew_note": q.get("crew_note"),
        "data_freshness": q.get("data_freshness"),
        "policy_trace": trace,
        # engine's own numbers behind the rank, shown as-is on the DMA page (no recomputation here)
        "reasoning": {"prior": FUSION.get("prior"), "impact_floor": FUSION.get("impact_floor"),
                      "p_loss": q.get("p_loss"), "p_service": q.get("p_service"), "attention": q.get("attention"),
                      "impact": (q.get("factors") or {}).get("impact", {}).get("score"), "priority": q.get("priority"),
                      "coverage": q.get("coverage"), "confidence": q.get("confidence_value")},
    }


def rank(as_of=None) -> dict:
    r = engine.rank(as_of)
    roles, gaps = {}, []
    for name, h in (r.get("role_health") or {}).items():
        total = sum(h.values()) or 1
        if h.get("disabled", 0) == total:
            info = {"status": "down", "reason": "disabled by operator"}
        elif h.get("error"):
            info = {"status": "down", "reason": f"error on {h['error']}/{total} DMAs"}
        elif h.get("degraded") or h.get("missing"):
            info = {"status": "degraded", "reason": f"degraded {h.get('degraded', 0)}, missing {h.get('missing', 0)} of {total}"}
        else:
            info = {"status": "up"}
        roles[name] = {**info, "ms": r.get("compute_ms"), "version": r.get("model_version")}
        if h.get("error") or h.get("disabled"):
            gaps.append(name)
    return {"mode": r["ranker"], "items": [to_item(q) for q in r["queue"]], "roles": roles, "gaps": gaps,
            "policy_version": r.get("policy_version"), "model_version": r.get("model_version"),
            "as_of": r.get("as_of"), "global_ingest_status": r.get("global_ingest_status", "ok"),
            "system_caveats": r.get("system_caveats", []), "unmapped_reports": r.get("unmapped_reports", []),
            "fallback_reason": r.get("fallback_reason")}


def generated_history() -> dict | None:
    """Rows of generated dma_metrics history inside the engine, and the date range they cover."""
    def run():
        m = engine.state.table("dma_metrics")
        g = m[m["is_generated"].astype(bool)] if "is_generated" in m else m.iloc[0:0]
        return {"rows": int(len(g)), "from": g["ts"].min().isoformat() if len(g) else None,
                "to": g["ts"].max().isoformat() if len(g) else None, "dmas": int(g["dma_id"].nunique()) if len(g) else 0}
    return _safe("generated_history", run)


def detail(dma_id: str) -> dict | None:
    d = _safe("detail", lambda: engine.dma_detail(dma_id))
    if not d:
        return None
    roles = {name: {"status": "up" if o["status"] in ("ok", "degraded") else "down", "role_status": o["status"],
                    "version": o.get("version"), "score": o["score"], "confidence": o["confidence"],
                    "patterns": o.get("patterns", []), "evidence": [_evidence(e, name) for e in o.get("evidence", [])],
                    "details": o.get("details", {})}
             for name, o in d.get("roles", {}).items()}
    metrics = [{"dma_id": dma_id, "ts": t["ts"], "metered_consumption_kl": t["metered_consumption_kl"],
                "night_flow_kl_h": t["night_flow_kl_h"], "inflow_kl": t["inflow_kl"],
                "apparent_loss_kl": t.get("apparent_loss_kl"), "data_quality_flags": t.get("flags", []),
                "is_generated": t["is_generated"]} for t in d.get("timeseries", [])]
    base = (d.get("roles", {}).get("temporal", {}).get("details") or {}).get("baseline", {}).get("night_flow_kl_h")
    t = TEMPORAL or {}
    if base:  # engine's robust baseline; the flag fires above both median + z*sigma and median*(1+pct)
        base = {**base, "threshold": round(max(base["median"] + t.get("nf_up_z", 3) * base["sigma"],
                                               base["median"] * (1 + t.get("nf_up_pct", 0.06))), 3)}
    return {"roles": roles, "metrics": metrics, "night_flow_baseline": base}
