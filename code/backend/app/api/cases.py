import csv
import io
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import cases, db, engine_adapter, pipeline

router = APIRouter(tags=["cases"])


class NewCase(BaseModel):
    dma_id: str = Field(pattern=r"^DMA-[A-Z]{3}-[0-9]{3}$")
    actor: str = Field(min_length=1, max_length=64)


class Transition(BaseModel):
    action: Literal["assign", "acknowledge", "escalate", "close", "reopen", "note"]
    actor: str = Field(min_length=1, max_length=64)
    crew_id: str | None = None
    note: str | None = Field(None, max_length=2000)
    resolution_code: str | None = Field(None, max_length=64)
    next_step: str | None = Field(None, max_length=300)
    reviewed: bool = False


def _queue_item(dma_id: str) -> dict:
    return next((i for i in (pipeline.latest or {}).get("items", []) if i["dma_id"] == dma_id), {})


@router.get("/cases")
def list_cases():
    return cases.list_cases()


@router.post("/cases")
def create_case(body: NewCase):
    item = _queue_item(body.dma_id)
    if not item: raise HTTPException(404,"unknown DMA")
    case = cases.create(body.dma_id, item.get("next_step"), body.actor, item.get("next_step_crew_type"))
    if engine_adapter.engine is not None:
        engine_adapter.create_case(case)
        db.q("UPDATE cases SET opened_at=? WHERE case_id=?",(engine_adapter.engine.rank()["as_of"],case["case_id"]))
        case=cases.get(case["case_id"])
    pipeline.run(f"case {case['case_id']} created")
    return case


@router.get("/cases/{case_id}")
def get_case(case_id: str):
    case = cases.get(case_id)
    if not case:
        raise HTTPException(404, f"case '{case_id}' not found")
    return {"case": case, "audit": cases.history(case_id), "queue_item": _queue_item(case["dma_id"]) or None}


@router.post("/cases/{case_id}/transition")
def transition(case_id: str, body: Transition):
    case = cases.get(case_id)
    if not case:
        raise HTTPException(404, f"case '{case_id}' not found")
    crew = None
    if body.crew_id:
        crew = next((c for c in db.get_records("crews") if c["crew_id"] == body.crew_id), None)
        if not crew:
            raise HTTPException(404, f"crew '{body.crew_id}' not found")
    if engine_adapter.engine is not None:
        if body.action=="reopen" or (body.action=="close" and case["status"] not in ("in_progress","escalated")):
            raise HTTPException(409,"Use open → assigned → in progress → closed (or escalated → closed). Closed cases cannot reopen; create a new case.")
        if body.action=="assign" and crew:
            clock=engine_adapter.dt(engine_adapter.engine.rank()["as_of"])
            if not engine_adapter.dt(crew["shift_start"])<=clock<engine_adapter.dt(crew["shift_end"]): raise HTTPException(409,"Crew is off shift")
            item=_queue_item(case["dma_id"])
            if not item.get("suggested_crew") or item["suggested_crew"]["crew_id"]!=crew["crew_id"]: raise HTTPException(409,"No eligible immediate crew recommendation; verify evidence first")
    try:
        updated = cases.transition(
            case_id, body.action, body.actor, crew=crew, note=body.note, resolution_code=body.resolution_code,
            next_step=body.next_step, review_required=bool(_queue_item(case["dma_id"]).get("review_required")),
            reviewed=body.reviewed)
    except cases.CaseError as exc:
        raise HTTPException(409, str(exc))
    if engine_adapter.engine is not None:
        engine_adapter.work_order_status(updated,body.actor)
        if updated["status"]=="closed" and case["status"]!="closed":
            db.q("UPDATE cases SET closed_at=? WHERE case_id=?",(engine_adapter.engine.rank()["as_of"],case_id))
            updated=cases.get(case_id)
    if engine_adapter.engine is not None or body.action in ("close", "reopen", "escalate"):
        pipeline.run(f"case {case_id} {body.action}")
    return {"case": updated, "audit": cases.history(case_id)}


@router.get("/crews")
def list_crews():
    return [{**c, "active_jobs": cases.crew_load(c["crew_id"])} for c in db.get_records("crews")]


@router.get("/audit/export")
def export_audit(fmt: Literal["csv", "json"] = "csv"):
    rows = db.q("SELECT * FROM audit ORDER BY id")
    if fmt == "json":
        return rows
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["id", "case_id", "ts", "actor", "action", "from_status", "to_status", "details"])
    writer.writeheader()
    writer.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=audit.csv"})

