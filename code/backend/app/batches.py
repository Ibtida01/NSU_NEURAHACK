"""Incoming data batches (scenario files A–E + the invalid-feed test). Each is ingested on its own."""
import json
import csv
import io

from . import config, db, engine_adapter, ingest, pipeline
from .obs import event

S = "scenarios/"
BATCHES = {
    "A": {"name": "Billing-cycle consumption spike", "expect": "Artifact vs physical loss; confidence adjusted",
          "files": [("dma_metrics", S + "scenario_a_billing_spike/dma_metrics_overlay.csv")]},
    "B": {"name": "Duplicate report flood, stable metrics", "expect": "Report-driven suspicion; verification-first; dedup",
          "files": [("citizen_reports", S + "scenario_b_report_flood/citizen_reports_burst.csv"),
                    ("dma_metrics", S + "scenario_b_report_flood/dma_metrics_overlay.csv")]},
    "C": {"name": "Stale / delayed pressure ingest", "expect": "Degraded mode; timestamps; no false high certainty",
          "files": [("pressure_feed_status", S + "scenario_c_stale_pressure/pressure_feed_status.json")]},
    "D": {"name": "Heat demand + suspected leak in one DMA", "expect": "Multi-cause narrative",
          "files": [("dma_metrics", S + "scenario_d_combined_stress/dma_metrics_overlay.csv")]},
    "E": {"name": "Work order closed; metrics normalize", "expect": "Case closed in audit; rank refresh",
          "files": [("work_order_update", S + "scenario_e_case_closure/work_order_update.json"),
                    ("dma_metrics", S + "scenario_e_case_closure/dma_metrics_normalize.csv")]},
    "BC": {"name":"Report flood + stale pressure", "expect":"Combined conflicts and degraded feed", "files":[]},
    "FLOOD_C": {"name":"10,000 adversarial reports + pressure outage", "expect":"Verification only; compact queue and stale feed", "files":[]},
    "MASS_INVALID": {"name":"5,000 adversarial invalid records", "expect":"Reject all; preserve rank", "files":[]},
    "INVALID": {"name": "Invalid metrics feed", "expect": "All bad rows rejected and logged",
                "files": [("dma_metrics", "samples/invalid_ingest.csv")]},
}


def list_batches() -> list[dict]:
    state = {r["batch_id"]: r for r in db.q("SELECT * FROM batches")}
    out = []
    for bid, b in BATCHES.items():
        row = state.get(bid, {})
        out.append({"batch_id": bid, "name": b["name"], "expect": b["expect"],
                    "files": [f for _, f in b["files"]], "status": row.get("status", "pending"),
                    "ingested_at": row.get("ingested_at"), "accepted": row.get("accepted"),
                    "rejected": row.get("rejected"),
                    "changes": json.loads(row["changes"]) if row.get("changes") else None})
    return out


def _view(snapshot) -> dict:
    return {i["dma_id"]: {"rank": i["rank"], "confidence": i.get("confidence"),
                          "review_required": i.get("review_required")} for i in snapshot["items"]}


def run_batch(batch_id: str) -> dict:
    b = BATCHES[batch_id]
    before = _view(pipeline.latest or pipeline.run("baseline"))
    if engine_adapter.engine is not None:
        if batch_id in ("FLOOD_C","MASS_INVALID"):
            filename="report_flood.jsonl" if batch_id=="FLOOD_C" else "invalid_metrics.jsonl"
            entity="citizen_reports" if batch_id=="FLOOD_C" else "dma_metrics"
            rows=[json.loads(x) for x in (config.ROOT/"intelligence/evidence/adversarial"/filename).read_text().splitlines()]
            if batch_id=="FLOOD_C": engine_adapter.replay("BC")
            result=engine_adapter.command("ingest",{"entity":entity,"rows":rows,"source":filename})["result"]
            engine_adapter.project(entity)
            for error in result["rejected"]: ingest._reject(entity,filename,error["row"]+1,[error["reason"]],{})
            accepted=result["accepted"];rejected=len(result["rejected"])
        else:
            result=engine_adapter.replay(batch_id); accepted=result['accepted']; rejected=result['rejected']
    else:
        accepted = rejected = 0
        for entity, rel in b["files"]:
            r = ingest.ingest_file(entity, config.DATA_DIR / rel)
            accepted += r["accepted"]; rejected += r["rejected"]
    after = _view(pipeline.run(f"batch {batch_id}"))
    changes = [{"dma_id": d, "before": before.get(d), "after": after.get(d)}
               for d in sorted(set(before) | set(after)) if before.get(d) != after.get(d)]
    status = "rejected" if accepted == 0 and rejected else "ingested"
    db.q("INSERT OR REPLACE INTO batches VALUES (?,?,?,?,?,?)",
         (batch_id, status, db.now(), accepted, rejected, json.dumps(changes)))
    event("batch_ingested", batch=batch_id, accepted=accepted, rejected=rejected, changed=len(changes))
    return next(x for x in list_batches() if x["batch_id"] == batch_id)
