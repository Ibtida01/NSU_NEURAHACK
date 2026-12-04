import json
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import config, db, engine_adapter, ingest, pipeline
from ..obs import EVENTS, event

router = APIRouter(tags=["ops"])


class Toggle(BaseModel):
    enabled: bool


class Clock(BaseModel):
    as_of: datetime


@router.api_route("/health", methods=["GET", "HEAD"])  # HEAD for uptime monitors (UptimeRobot)
def health():
    try:
        db.q("SELECT 1")
        database = "up"
    except db.DBUnavailable:
        database = "down"
    snap = pipeline.latest or {}
    roles = {name: {"status": "down", "reason": "disabled by operator"} if name in pipeline.disabled_roles
             else snap.get("roles", {}).get(name, {"status": "unknown"}) for name in config.ROLES}
    ok = database == "up" and snap.get("ranker_mode") == "fusion" and not snap.get("role_gaps") and snap.get("global_ingest_status")=="ok"
    return {
        "status": "ok" if ok else "degraded",
        "database": database,
        "model_package": snap.get("model_package", config.MODEL_PACKAGE),
        "model_version": snap.get("model_version"),
        "engine": "up" if engine_adapter.engine is not None else "not running",
        "ranker_mode": snap.get("ranker_mode"),
        "policy_version": snap.get("policy_version"),
        "last_ranked_at": snap.get("ranked_at"),
        "as_of": pipeline.as_of.isoformat(),
        "roles": roles,
        "fusion_forced_failure": pipeline.force_fusion_failure,
    }


@router.get("/ops/events")
def events(kind: str | None = None, limit: int = 200):
    rows = [e for e in EVENTS if kind is None or e["event"] == kind]
    return rows[-limit:][::-1]


@router.post("/ops/roles/{name}")
def toggle_role(name: str, body: Toggle):
    if name not in config.ROLES:
        raise HTTPException(404, f"unknown role '{name}'")
    (pipeline.disabled_roles.discard if body.enabled else pipeline.disabled_roles.add)(name)
    event("role_toggled", role=name, enabled=body.enabled)
    return pipeline.run(f"role {name} {'enabled' if body.enabled else 'disabled'}")


@router.post("/ops/fusion")
def toggle_fusion(body: Toggle):
    pipeline.force_fusion_failure = not body.enabled
    event("fusion_toggled", enabled=body.enabled)
    return pipeline.run(f"fusion {'enabled' if body.enabled else 'disabled'}")


@router.post("/ops/db")
def toggle_db(body: Toggle):
    if engine_adapter.engine is not None:
        if body.enabled: engine_adapter.engine.recover()
        else: engine_adapter.engine.mark_unavailable("database outage")
    db.simulate_failure = not body.enabled
    if body.enabled and engine_adapter.engine is not None: db.bump_revision(); pipeline.run("database recovered")
    event("db_toggled", enabled=body.enabled)
    return {"database": "up" if body.enabled else "down (simulated)"}


@router.post("/ops/clock")
def set_clock(body: Clock):
    if engine_adapter.engine is not None:
        engine_adapter.command("clock", {"timestamp":body.as_of.isoformat()})
    pipeline.as_of = body.as_of
    pipeline.clock_override = body.as_of
    event("clock_set", as_of=body.as_of.isoformat())
    return pipeline.run("clock changed")


@router.get("/ops/loadtest")
def loadtest_results():
    """Latest load-test report written by scripts/loadtest.py (null until it has been run)."""
    path = config.ROOT / "docs/loadtest/results.json"
    return json.loads(path.read_text()) if path.exists() else None


@router.get("/ops/validation")
def validation_results():
    """Role validation numbers supplied by the ML team in docs/validation.json (null until provided)."""
    path = config.ROOT / "docs/validation.json"
    return json.loads(path.read_text()) if path.exists() else None


@router.post("/ops/reset")
def reset():
    """Back to the starter load: clears scenario data, cases, audit, rejects."""
    db.reset()
    pipeline.latest = None
    pipeline.disabled_roles.clear()
    pipeline.force_fusion_failure = False
    pipeline.as_of = config.AS_OF_DEFAULT
    pipeline.clock_override = None
    if engine_adapter.engine is not None:
        engine_adapter.reset(); engine_adapter.project()
    else: ingest.load_starter()
    event("reset")
    return pipeline.run("reset to baseline")
