"""Case workflow. A case is a work order (existing from work_orders.csv, or created from the queue).

Statuses follow the work_orders schema enum. Every change writes an audit row.
"""
import json

from . import db
from .obs import CASE_EVENTS, event

# action -> (allowed from-statuses, to-status)
TRANSITIONS = {
    "assign": ({"open", "escalated"}, "assigned"),
    "acknowledge": ({"assigned"}, "in_progress"),
    "escalate": ({"open", "assigned", "in_progress"}, "escalated"),
    "close": ({"open", "assigned", "in_progress", "escalated"}, "closed"),
    "reopen": ({"closed"}, "open"),
    "note": (None, None),  # any status, no change
}


class CaseError(Exception):
    pass


def audit(case_id, actor, action, from_status, to_status, details=None):
    db.q("INSERT INTO audit (case_id, ts, actor, action, from_status, to_status, details) VALUES (?,?,?,?,?,?,?)",
         (case_id, db.now(), actor, action, from_status, to_status, json.dumps(details or {}, ensure_ascii=False)))
    CASE_EVENTS.labels(action).inc()
    event("case_transition", case_id=case_id, actor=actor, action=action, from_status=from_status, to_status=to_status)


def get(case_id: str) -> dict | None:
    return db.q("SELECT * FROM cases WHERE case_id=?", (case_id,), one=True)


def list_cases() -> list[dict]:
    return db.q("SELECT * FROM cases ORDER BY updated_at DESC")


def history(case_id: str) -> list[dict]:
    rows = db.q("SELECT * FROM audit WHERE case_id=? ORDER BY id", (case_id,))
    return [{**r, "details": json.loads(r["details"])} for r in rows]


def upsert_work_order(wo: dict, source: str) -> None:
    existing = get(wo["wo_id"])
    db.q("""INSERT OR REPLACE INTO cases (case_id, dma_id, type, status, priority_hint, opened_at,
            sla_hours_remaining, assignee_role, owner, assigned_crew, next_step, closed_at, resolution_code, notes, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
         (wo["wo_id"], wo["dma_id"], wo["type"], wo["status"], wo.get("priority_hint"), wo["opened_at"],
          wo.get("sla_hours_remaining"), wo.get("assignee_role"), wo.get("assignee_role"),
          existing and existing["assigned_crew"], existing and existing["next_step"],
          wo.get("closed_at"), wo.get("resolution_code"), wo.get("notes"), db.now()))
    if not existing:
        audit(wo["wo_id"], f"ingest:{source}", "created", None, wo["status"], {"source": source})


def apply_work_order_update(update: dict, source: str) -> bool:
    """Scenario E: merge by wo_id, keep owner/assignee, record everything in audit."""
    case = get(update["wo_id"])
    if not case:
        return False
    fields = {k: update.get(k, case[k]) for k in ("status", "closed_at", "resolution_code", "notes")}
    db.q("UPDATE cases SET status=?, closed_at=?, resolution_code=?, notes=?, updated_at=? WHERE case_id=?",
         (*fields.values(), db.now(), case["case_id"]))
    audit(case["case_id"], f"ingest:{source}", "status_changed", case["status"], fields["status"], fields)
    return True


def create(dma_id: str, next_step: str | None, actor: str, crew_type: str | None = None) -> dict:
    n = db.q("SELECT COUNT(*) AS n FROM cases WHERE case_id LIKE 'CASE-%'", one=True)["n"] + 1
    case_id = f"CASE-{n:04d}"
    ts = db.now()
    db.q("""INSERT INTO cases (case_id, dma_id, type, status, priority_hint, opened_at, owner, next_step, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)""",
         (case_id, dma_id, "suspected_leak" if crew_type != "meter_audit" else "meter_audit",
          "open", None, ts, actor, next_step, ts))
    audit(case_id, actor, "created", None, "open", {"next_step": next_step})
    return get(case_id)


def crew_load(crew_id: str) -> int:
    return db.q("SELECT COUNT(*) AS n FROM cases WHERE assigned_crew=? AND status IN ('assigned','in_progress')",
                (crew_id,), one=True)["n"]


def transition(case_id: str, action: str, actor: str, *, crew: dict | None = None, note: str | None = None,
               resolution_code: str | None = None, next_step: str | None = None,
               review_required: bool = False, reviewed: bool = False) -> dict:
    case = get(case_id)
    if not case:
        raise CaseError(f"case '{case_id}' not found")
    if action not in TRANSITIONS:
        raise CaseError(f"unknown action '{action}'")
    allowed, to_status = TRANSITIONS[action]
    if allowed is not None and case["status"] not in allowed:
        raise CaseError(f"cannot {action} a case that is '{case['status']}'")

    updates = {"updated_at": db.now()}
    details = {"note": note} if note else {}
    if action == "assign":
        # Human-in-the-loop guard: no dispatch on a review-required item without explicit review.
        if review_required and not reviewed:
            raise CaseError("this item needs human review: confirm you reviewed the evidence before assigning")
        if not crew:
            raise CaseError("assign needs a crew_id")
        if crew["status"] != "available":
            raise CaseError(f"crew {crew['crew_id']} is {crew['status']}")
        if crew_load(crew["crew_id"]) >= int(crew.get("max_jobs_per_shift") or 1):
            raise CaseError(f"crew {crew['crew_id']} has no capacity left this shift")
        updates.update(assigned_crew=crew["crew_id"], assignee_role=crew.get("assignee_role"))
        details.update(crew_id=crew["crew_id"], reviewed=reviewed)
    if next_step:
        updates["next_step"] = next_step
        details["next_step"] = next_step
    if action == "close":
        if not resolution_code:
            raise CaseError("close needs a resolution_code")
        updates.update(closed_at=db.now(), resolution_code=resolution_code)
        details["resolution_code"] = resolution_code
    if note:
        updates["notes"] = note
    if to_status:
        updates["status"] = to_status

    sets = ", ".join(f"{k}=?" for k in updates)
    db.q(f"UPDATE cases SET {sets} WHERE case_id=?", (*updates.values(), case_id))
    audit(case_id, actor, action, case["status"], to_status or case["status"], details)
    return get(case_id)
