"""Smoke test of the backend plumbing on the mock modules. Run: cd code/backend && .venv/bin/pytest -q"""
import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["USE_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_end_to_end():
    with TestClient(app) as c:
        h = c.get("/health").json()
        assert h["database"] == "up" and h["ranker_mode"] == "fusion"
        assert c.head("/health").status_code == 200  # uptime monitors send HEAD

        q = c.get("/queue").json()
        assert q["items"][0]["rank"] == 1 and q["role_gaps"] == []
        from app import pipeline
        assert "ground_truth_tag" not in pipeline.build_state()["dma_metrics"].columns  # never reaches ML code

        # invalid feed: all 6 rows rejected with reasons
        b = c.post("/batches/INVALID/ingest").json()
        assert (b["accepted"], b["rejected"]) == (0, 6)
        reasons = " ".join(r for row in c.get("/ingest/rejects").json() for r in row["reasons"])
        for expected in ("invalid timestamp", "unknown DMA", "unknown_flag", "-50.0"):
            assert expected in reasons

        # scenario C: feed status stored, global status degraded
        c.post("/batches/C/ingest")
        q = c.get("/queue").json()
        assert q["global_ingest_status"] == "degraded"
        mdp = next(i for i in q["items"] if i["dma_id"] == "DMA-MDP-007")  # offline feed -> safety rail
        assert mdp["review_required"] and mdp["confidence"] < 0.75 and "stale_feed" in mdp["review_reasons"]
        latest = c.get("/dma/DMA-GUL-014").json()["latest_reading"]  # last reading keeps its own ts, flags applied
        assert latest["observed_at"] == "2025-12-01T00:00:00Z" and "stale" in latest["data_quality_flags"]
        assert latest["flags_applied_at"] == "2025-12-01T18:00:00Z"
        assert mdp["alert_bn"] and mdp["alert_en"]

        # scenario E: WO-8831 closed via ingest, owner preserved, audited
        c.post("/batches/E/ingest")
        case = c.get("/cases/WO-8831").json()
        assert case["case"]["status"] == "closed" and case["case"]["owner"] == "crew_lead_night"
        assert case["audit"][-1]["details"]["resolution_code"] == "leak_repaired"

        # case workflow: create -> assign (needs crew) -> acknowledge -> close
        new = c.post("/cases", json={"dma_id": "DMA-MDP-007", "actor": "OPS-01"}).json()
        cid = new["case_id"]
        assert c.post(f"/cases/{cid}/transition", json={"action": "assign", "actor": "OPS-01", "crew_id": "CREW-N2"}).status_code == 409  # busy crew
        assert c.post(f"/cases/{cid}/transition", json={"action": "assign", "actor": "OPS-01", "crew_id": "CREW-N1"}).status_code == 409  # review gate
        assert c.post(f"/cases/{cid}/transition", json={"action": "assign", "actor": "OPS-01", "crew_id": "CREW-N1", "reviewed": True}).status_code == 200
        assert c.post(f"/cases/{cid}/transition", json={"action": "acknowledge", "actor": "CREW-N1"}).json()["case"]["status"] == "in_progress"
        assert c.post(f"/cases/{cid}/transition", json={"action": "close", "actor": "CREW-N1"}).status_code == 409  # needs resolution_code
        done = c.post(f"/cases/{cid}/transition", json={"action": "close", "actor": "CREW-N1", "resolution_code": "no_leak_found"}).json()
        assert done["case"]["status"] == "closed" and len(done["audit"]) == 4

        # resilience: one role down -> gap; fusion down -> last snapshot, all review_required
        assert c.post("/ops/roles/reports", json={"enabled": False}).json()["role_gaps"] == ["reports"]
        snap = c.post("/ops/fusion", json={"enabled": False}).json()
        assert snap["ranker_mode"] == "last_snapshot" and all(i["review_required"] for i in snap["items"])

        # DB down: queue still served read-only, writes get 503
        c.post("/ops/db", json={"enabled": False})
        assert c.get("/queue").json()["read_only"] is True
        assert c.post("/cases", json={"dma_id": "DMA-MDP-007", "actor": "OPS-01"}).status_code == 503
        c.post("/ops/db", json={"enabled": True})

        # reset restores baseline
        r = c.post("/ops/reset").json()
        assert r["ranker_mode"] == "fusion" and r["role_gaps"] == []
        assert c.get("/cases/WO-8831").json()["case"]["status"] == "open"
        assert "http_requests_total" in c.get("/metrics").text
