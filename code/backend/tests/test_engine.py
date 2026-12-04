"""End-to-end on the real nrw_engine (needs the Data_Pack). Run: cd code/backend && .venv/bin/pytest -q"""
import os
import subprocess
import sys

import pytest

from app import config

pytestmark = pytest.mark.skipif(not (config.DATA_DIR / "schemas").exists(), reason="Data_Pack not present")

SCRIPT = r'''
import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db"); os.environ["USE_MOCK"] = "0"
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    h = c.get("/health").json()
    assert h["engine"] == "up" and h["model_package"] == "nrw_engine" and h["ranker_mode"] == "fusion", h
    q = c.get("/queue").json()
    top = q["items"][0]
    assert top["factors"] and top["evidence"][0]["text"] and top["alert_bn"] and top["decision_label"]

    # UI closure must not move the engine's data clock to wall-clock time (would mark every feed stale)
    r = c.post("/cases/WO-8831/transition", json={"action": "close", "actor": "OPS-01", "resolution_code": "leak_repaired"})
    assert r.status_code == 200, r.text
    assert not any(i["review_required"] for i in c.get("/queue").json()["items"][:2])

    b = c.post("/batches/B/ingest").json()  # report flood: dedup + verification first, never top on reports alone
    dhn = next(i for i in c.get("/queue").json()["items"] if i["dma_id"] == "DMA-DHN-003")
    assert b["accepted"] > 0 and dhn["review_required"] and dhn["rank"] > 1

    c.post("/batches/C/ingest")  # stale feed: degraded, capped confidence, review
    q = c.get("/queue").json()
    mdp = next(i for i in q["items"] if i["dma_id"] == "DMA-MDP-007")
    assert q["global_ingest_status"] == "degraded" and mdp["review_required"] and mdp["confidence"] < 0.75

    assert c.post("/batches/INVALID/ingest").json()["rejected"] == 6
    d = c.get("/dma/DMA-MDP-007").json()
    assert set(d["signals"]) == {"temporal", "hydraulic", "reports", "impact"} and len(d["metrics"]) > 20

    c.post("/ops/roles/temporal", json={"enabled": False})
    q = c.get("/queue").json()
    assert "temporal" in q["role_gaps"] and q["ranker_mode"] == "fusion"
    c.post("/ops/fusion", json={"enabled": False})
    assert c.get("/queue").json()["ranker_mode"] == "fallback"
    c.post("/ops/reset")
    q = c.get("/queue").json()
    assert q["ranker_mode"] == "fusion" and not q["role_gaps"] and q["global_ingest_status"] == "ok"
print("ok")
'''


def test_engine_end_to_end():
    # separate process: app modules read USE_MOCK at import, and test_api imports them in mock mode
    r = subprocess.run([sys.executable, "-c", SCRIPT], cwd=os.path.dirname(os.path.dirname(__file__)),
                       capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": "."})
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr[-3000:]
