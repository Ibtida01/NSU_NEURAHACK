from fastapi import APIRouter, HTTPException

from .. import db, pipeline

router = APIRouter(tags=["queue"])


@router.get("/queue")
def get_queue():
    """Ranked queue. Served from the in-memory snapshot, so it keeps working when the DB is down."""
    if pipeline.latest is None:
        try:
            pipeline.run("first request")
        except db.DBUnavailable:
            raise HTTPException(503, "no snapshot yet and database unavailable")
    return {**pipeline.latest, "read_only": db.simulate_failure}


@router.post("/queue/refresh")
def refresh_queue():
    return pipeline.run("manual refresh")


@router.get("/dmas")
def list_dmas():
    return db.get_records("dma_master")


@router.get("/feeds")
def list_feeds():
    return db.get_records("feed_status")


@router.get("/dma/{dma_id}")
def dma_detail(dma_id: str):
    master = next((d for d in db.get_records("dma_master") if d["dma_id"] == dma_id), None)
    if not master:
        raise HTTPException(404, f"unknown DMA '{dma_id}'")
    by_dma = lambda entity: [r for r in db.get_records(entity) if r.get("dma_id") == dma_id]  # noqa: E731
    return {
        "dma": master,
        "metrics": sorted(by_dma("dma_metrics"), key=lambda r: r["ts"]),
        "flag_overlays": by_dma("dma_flag_overlays"),
        "feeds": by_dma("feed_status"),
        "reports": sorted([r for r in db.get_records("citizen_reports") if r.get("dma_id_hint") == dma_id],
                          key=lambda r: r["ts"]),
        "pressure_events": by_dma("pressure_events"),
        "critical_sites": by_dma("critical_sites"),
        "cases": db.q("SELECT * FROM cases WHERE dma_id=? ORDER BY updated_at DESC", (dma_id,)),
        "queue_item": next((i for i in (pipeline.latest or {}).get("items", []) if i["dma_id"] == dma_id), None),
        "signals": pipeline.signals_for(dma_id),
    }
