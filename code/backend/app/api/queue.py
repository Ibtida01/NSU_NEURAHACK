import json
from copy import deepcopy

from fastapi import APIRouter, HTTPException, Response

from .. import config, db, engine_adapter, pipeline
from ..obs import event

router = APIRouter(tags=["queue"])


@router.get("/queue")
async def get_queue():
    """Ranked queue. Served from the in-memory snapshot (async: no threadpool hop), so it keeps working when the DB is down."""
    if pipeline.latest is None:
        try:
            pipeline.run("first request")
        except db.DBUnavailable:
            raise HTTPException(503, "no snapshot yet and database unavailable")
    key = (id(pipeline.latest), db.simulate_failure, bool(engine_adapter.engine and engine_adapter.engine.health()["read_only"]))
    if _encoded[0] != key:  # encode once per snapshot (~40 KB with engine evidence), not once per poll
        snap=deepcopy(pipeline.latest)
        stale=db.simulate_failure or bool(snap.get("read_only")) or bool(engine_adapter.engine and engine_adapter.engine.health()["read_only"])
        if stale:
            for item in snap["items"]:
                item["suggested_crew"]=None; item["review_required"]=True; item["degraded"]=True
                item.setdefault("caveats",[]).append("Stale cached snapshot — read-only")
            snap["ranker_mode"]="last_snapshot"
        _encoded[:] = [key, json.dumps({**snap, "read_only": stale}, default=str).encode()]
    return Response(_encoded[1], media_type="application/json")


_encoded: list = [None, b""]


@router.post("/queue/refresh")
def refresh_queue():
    return pipeline.run("manual refresh")


@router.get("/dmas")
def list_dmas():
    return db.get_records("dma_master")


def latest_reading(metrics: list[dict], overlays: list[dict]) -> dict | None:
    """Scenario C: last known reading keeps its own observation ts; newer flag-only overlays are applied on top."""
    real = [m for m in metrics if not m.get("is_generated")] or metrics
    if not real:
        return None
    last = dict(real[-1])
    newer = sorted((o for o in overlays if o["ts"] >= last["ts"]), key=lambda o: o["ts"])
    flags = set(last.get("data_quality_flags", []))
    for o in newer:
        flags |= set(o["data_quality_flags"])
    flags.discard("ok") if len(flags) > 1 else None
    return {**last, "observed_at": last["ts"], "data_quality_flags": sorted(flags),
            "flags_applied_at": newer[-1]["ts"] if newer else None}


@router.post("/false-positives")
def mark_false_positive(body: dict):
    """NRW analyst documents a false positive (billing batch, demand surge, viral repetition, ...)."""
    required = {"dma_id", "cause", "actor"}
    if not required <= set(body) or not all(isinstance(body[k], str) and body[k] for k in required):
        raise HTTPException(422, f"needs {sorted(required)}")
    entry = {k: str(body.get(k, ""))[:500] for k in ("dma_id", "cause", "actor", "notes", "pattern")}
    entry["ts"] = db.now()
    db.put_record("false_positives", f"{entry['dma_id']}|{entry['ts']}", entry, "ui")
    event("false_positive_logged", dma_id=entry["dma_id"], cause=entry["cause"], actor=entry["actor"])
    return entry


@router.get("/false-positives")
def list_false_positives():
    return sorted(db.get_records("false_positives"), key=lambda r: r["ts"], reverse=True)


@router.get("/geo")
def geo():
    """Map layers: DMA polygons (only some DMAs have one), critical sites, located citizen reports."""
    path = config.DATA_DIR / "samples/dma_boundaries.geojson"
    boundaries = json.loads(path.read_text()) if path.exists() else {"type": "FeatureCollection", "features": []}
    reports = [r for r in db.get_records("citizen_reports") if r.get("lat") is not None and r.get("lon") is not None][:500]
    return {"boundaries": boundaries, "sites": db.get_records("critical_sites"),
            "reports": [{k: r.get(k) for k in ("report_id", "ts", "channel", "lat", "lon", "dma_id_hint")} for r in reports]}


@router.get("/feeds")
def list_feeds():
    return db.get_records("feed_status")


@router.get("/dma/{dma_id}")
def dma_detail(dma_id: str, offset: int=0, limit: int=100):
    if offset<0 or not 1<=limit<=500: raise HTTPException(422,"invalid pagination")
    master = next((d for d in db.get_records("dma_master") if d["dma_id"] == dma_id), None)
    if not master:
        raise HTTPException(404, f"unknown DMA '{dma_id}'")
    by_dma = lambda entity: [r for r in db.get_records(entity) if r.get("dma_id") == dma_id]  # noqa: E731
    eng = engine_adapter.detail(dma_id)  # None when engine is off: fall back to stored rows + plug-in signals
    metrics = eng["metrics"] if eng else sorted(by_dma("dma_metrics"), key=lambda r: r["ts"])
    report_page=engine_adapter.engine.report_evidence(dma_id,offset,limit) if eng else None
    if report_page: report_page["revision"]=db.revision()
    raw_reports={r["report_id"]:r for r in db.get_records("citizen_reports")}
    reports=[{**raw_reports.get(r["report_id"],{}),**r} for r in report_page["items"]] if report_page else sorted([r for r in raw_reports.values() if r.get("dma_id_hint")==dma_id],key=lambda r:r["ts"])[offset:offset+limit]
    reading=latest_reading(metrics, by_dma("dma_flag_overlays"))
    return {
        "dma": master,
        "metrics": metrics,
        "latest_reading": reading,
        "flag_overlays": by_dma("dma_flag_overlays"),
        "feeds": by_dma("feed_status"),
        "reports": reports, "report_page": {k:v for k,v in report_page.items() if k!="items"} if report_page else None,
        "pressure_events": by_dma("pressure_events"),
        "critical_sites": by_dma("critical_sites"),
        "cases": db.q("SELECT * FROM cases WHERE dma_id=? ORDER BY updated_at DESC", (dma_id,)),
        "queue_item": {**next((i for i in (pipeline.latest or {}).get("items", []) if i["dma_id"] == dma_id), {}),**eng["item"]} if eng else next((i for i in (pipeline.latest or {}).get("items", []) if i["dma_id"] == dma_id), None),
        "signals": eng["roles"] if eng else pipeline.signals_for(dma_id),
        "night_flow_baseline": eng.get("night_flow_baseline") if eng else None,
    }


@router.get("/dma/{dma_id}/report-evidence")
def report_evidence(dma_id: str, offset:int=0, limit:int=100, revision:int|None=None):
    if engine_adapter.engine is None: raise HTTPException(503,"Intelligence unavailable")
    if revision is not None and revision!=db.revision(): raise HTTPException(409,"Stale revision")
    try:return {**engine_adapter.engine.report_evidence(dma_id,offset,limit),"revision":db.revision()}
    except engine_adapter.RevisionConflict as e: raise HTTPException(409,str(e))
    except StopIteration: raise HTTPException(404,"unknown DMA")
    except ValueError as e: raise HTTPException(422,str(e))

@router.get("/unmapped-evidence")
def unmapped_evidence(offset:int=0,limit:int=100,revision:int|None=None):
    if engine_adapter.engine is None: raise HTTPException(503,"Intelligence unavailable")
    if revision is not None and revision!=db.revision(): raise HTTPException(409,"Stale revision")
    try:return {**engine_adapter.engine.unmapped_evidence(offset,limit),"revision":db.revision()}
    except engine_adapter.RevisionConflict as e: raise HTTPException(409,str(e))
    except ValueError as e: raise HTTPException(422,str(e))
