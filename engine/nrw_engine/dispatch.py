"""Crew-constrained suggestion (never an automatic dispatch).

Greedy assignment in rank order: each field item gets an available crew of a matching type with
remaining shift capacity (same zone preferred). With unit-size jobs and per-crew capacities this
greedy order maximises the total priority covered (exchange argument on a partition matroid), so it
is optimal for this problem shape and fully explainable.
"""
from __future__ import annotations

import pandas as pd

from .state import EngineState
from .utils import iso, nz


def plan_crews(queue: list[dict], state: EngineState, as_of: pd.Timestamp) -> dict:
    crews = state.table("crews")
    roster = []
    if not crews.empty:
        for _, c in crews.iterrows():
            roster.append({
                "crew_id": c["crew_id"], "crew_name": c["crew_name"], "crew_type": c["crew_type"],
                "assignee_role": nz(c.get("assignee_role")), "status": c["status"], "shift": c["shift"],
                "shift_start": c["shift_start"], "shift_end": c["shift_end"],
                "zone": nz(c.get("base_zone_code")), "capacity": int(nz(c.get("max_jobs_per_shift")) or 1),
            })
    remaining = {c["crew_id"]: c["capacity"] for c in roster if c["status"] == "available"}
    roster_note = None
    avail = [c for c in roster if c["status"] == "available"]
    if avail and not any(c["shift_start"] <= as_of <= c["shift_end"] for c in avail):
        roster_note = (f"Crew roster is a snapshot for shift {iso(avail[0]['shift_start'])} - {iso(avail[0]['shift_end'])}; "
                       f"confirm availability for {iso(as_of)}")

    for item in queue:
        step = item["next_step"]
        item["suggested_crew"] = None
        item["dispatch"] = {"requires_human_approval": True, "auto_dispatch_allowed": False}
        if not step.get("field"):
            item["crew_note"] = "No field crew needed for this step"
            continue
        types = (step.get("crew_type") or "").split("|")
        zone = item.get("zone_code")
        cands = [c for c in roster if c["crew_type"] in types and remaining.get(c["crew_id"], 0) > 0]
        cands.sort(key=lambda c: (c["zone"] != zone, types.index(c["crew_type"])))
        if cands:
            c = cands[0]
            remaining[c["crew_id"]] -= 1
            item["suggested_crew"] = {"crew_id": c["crew_id"], "crew_name": c["crew_name"], "crew_type": c["crew_type"],
                                      "assignee_role": c["assignee_role"],
                                      "capacity_left_after": remaining[c["crew_id"]]}
            note = "Suggested only - coordinator must approve"
            if c["zone"] and zone and c["zone"] != zone:
                note += f"; crew based in {c['zone']} (travel to {zone})"
            if item.get("review_required"):
                note += "; review required before dispatch"
            item["crew_note"] = note
        else:
            same_type = [c for c in roster if c["crew_type"] in types]
            why = ", ".join(f"{c['crew_id']} {c['status'] if c['status'] != 'available' else 'at capacity'}"
                            for c in same_type) or "no crew of this type on roster"
            item["crew_note"] = f"No {'/'.join(types)} crew free this shift ({why}): queue for next shift or reassign"
    return {
        "roster": [{**c, "shift_start": iso(c["shift_start"]), "shift_end": iso(c["shift_end"]),
                    "capacity_left": remaining.get(c["crew_id"], 0)} for c in roster],
        "note": roster_note,
    }
