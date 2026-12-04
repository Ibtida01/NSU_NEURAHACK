"""Ingest: schema validation, reject + log, data-pack quirks, provenance of generated history."""
import pandas as pd

from nrw_engine.utils import iso


def test_baseline_loads_without_rejects(eng):
    h = eng.health()
    assert h["rejected_rows"] == 0
    assert h["rows"]["dma_master"] == 8 and h["rows"]["citizen_reports"] == 5 and h["rows"]["work_orders"] == 4


def test_invalid_ingest_rejects_every_bad_row(eng):
    rep = eng.ingest_invalid_sample()
    assert rep["accepted"] == 0 and rep["rejected_count"] == 6
    reasons = " | ".join("; ".join(r["reasons"]) for r in rep["rejected"])
    for expected in ["minimum of 0", "invalid timestamp", "not in dma_master", "unknown_flag",
                     "expected number", "dma_id: required value missing"]:
        assert expected in reasons, expected
    assert len(eng.rejects()) == 6


def test_quirks_handled(eng):
    wo = eng.state.table("work_orders")
    assert wo.loc[wo.wo_id == "WO-9100", "assignee_role"].isna().all()      # literal "null"
    m = eng.state.table("dma_metrics")
    assert all(isinstance(f, tuple) for f in m["data_quality_flags"])        # pipe string -> list
    assert "ground_truth_tag" not in m.columns and "_gt_tag" in m.columns    # validation-only column isolated


def test_reingest_is_idempotent(eng):
    rep = eng.ingest_file("citizen_reports", eng.data_dir / "samples" / "citizen_reports.csv")
    assert rep["accepted"] == 0 and rep["duplicates_ignored"] == 5


def test_generated_history_labelled_and_real_rows_untouched(eng):
    m = eng.state.table("dma_metrics")
    gen = m[m["is_generated"]]
    assert len(gen) == 8 * 35 and gen["_source"].str.startswith("generated:").all()
    real = m[~m["is_generated"]].sort_values(["dma_id", "ts"])
    csv = pd.read_csv(eng.data_dir / "samples" / "dma_metrics.csv").sort_values(["dma_id", "ts"])
    assert len(real) == len(csv)
    for (_, a), (_, b) in zip(real.iterrows(), csv.iterrows()):
        assert iso(a["ts"]) == b["ts"]
        assert a["night_flow_kl_h"] == b["night_flow_kl_h"] and a["inflow_kl"] == b["inflow_kl"]
    # generated rows end the day before each DMA's first real row (no overlap, no artificial step)
    for dma, g in gen.groupby("dma_id"):
        first_real = real[real["dma_id"] == dma]["ts"].min()
        assert g["ts"].max() < first_real
        assert (g["night_flow_kl_h"] < g["inflow_kl"] / 24).all()


def test_api_records_validated(eng):
    rep = eng.ingest_records("citizen_reports", [
        {"report_id": "X1", "ts": "2025-12-01T17:00:00Z", "channel": "fax", "text": "x", "language": "en"},
        {"report_id": "X2", "ts": "2025-12-01T17:00:00Z", "channel": "app", "text": "low pressure Motijheel",
         "language": "en"},
    ])
    assert rep["accepted"] == 1 and rep["rejected_count"] == 1
    assert "channel" in rep["rejected"][0]["reasons"][0]


def test_bad_scenario_json_rejected(eng):
    rep = eng.apply_work_order_update({"wo_id": "WO-0000", "status": "closed"})
    assert rep["accepted"] == 0 and "not found" in rep["rejected"][0]["reasons"][0]
    rep = eng.apply_feed_status({"global_ingest_status": "weird", "sensors": [], "dma_metric_overlay": []})
    assert rep["accepted"] == 0 and rep["rejected_count"] == 1


def test_ground_truth_never_influences_ranking(eng):
    before = [(i["dma_id"], i["priority"], i["decision"]) for i in eng.rank()["queue"]]
    m = eng.state.tables["dma_metrics"]
    m["_gt_tag"] = "physical_leak_onset"          # poison the validation-only column
    eng.state.bump()
    after = [(i["dma_id"], i["priority"], i["decision"]) for i in eng.rank()["queue"]]
    assert before == after
