"""Robustness / corner-case suite: scenario orderings, idempotency, hostile ingest, sparse data,
adversarial reports, time travel, role outages, concurrency. Every queue is checked against the
same safety invariants."""
import itertools
import json
import math
import shutil
import threading
import unicodedata

import pytest

from conftest import item
from nrw_engine import Engine
from nrw_engine.utils import contains_banned

DMAS = ["DMA-GUL-014", "DMA-DHN-003", "DMA-MDP-007", "DMA-UTT-011", "DMA-JTR-002", "DMA-BRD-005",
        "DMA-MOT-012", "DMA-MDP-019"]


# --------------------------------------------------------------------------- invariants
def check_invariants(q, n_dmas=None):
    s = json.dumps(q, ensure_ascii=False, allow_nan=False)          # no NaN / inf anywhere
    assert s
    items = q["queue"]
    if n_dmas is not None:
        assert len(items) == n_dmas
    assert [i["rank"] for i in items] == list(range(1, len(items) + 1))
    pr = [i["priority"] for i in items]
    assert pr == sorted(pr, reverse=True)
    used = {}
    for it in items:
        for k in ("priority", "confidence_value"):
            assert 0.0 <= it[k] <= 1.0, (it["dma_id"], k, it[k])
        if q["ranker"] == "fusion":
            assert 0.0 <= it["p_loss"] <= 1.0
        assert it["auto_dispatch_allowed"] is False
        if it["confidence"] == "low":
            assert it["review_required"], it["dma_id"]
        if it.get("degraded"):
            assert it["confidence"] != "high", it["dma_id"]
        for key in ("explanation_en", "explanation_bn", "explanation_banglish"):
            txt = it.get(key) or ""
            assert not contains_banned(txt), (it["dma_id"], key)
            for bad in ("nan", "None", "NaT", "inf%"):
                assert f" {bad}" not in txt and f"{bad} " not in txt, (it["dma_id"], key, bad, txt)
        c = it.get("suggested_crew")
        if c:
            used[c["crew_id"]] = used.get(c["crew_id"], 0) + 1
    if q["ranker"] == "fusion":
        roster = {c["crew_id"]: c for c in q["crews"]["roster"]}
        for cid, n in used.items():
            assert roster[cid]["status"] == "available"
            assert n <= roster[cid]["capacity"], (cid, n)


def expectations(q, applied):
    """Scenario expectations that must hold whatever else was replayed."""
    if "A" in applied:
        assert item(q, "DMA-JTR-002")["decision"] == "data_artifact"
    if "B" in applied:
        dhn = item(q, "DMA-DHN-003")
        assert dhn["decision"] == "report_driven_suspicion" and dhn["confidence"] != "high"
        assert dhn["review_required"] and dhn["p_loss"] < 0.5
    if "C" in applied:
        for d in ("DMA-GUL-014", "DMA-MDP-007"):
            it = item(q, d)
            assert it["degraded"] and it["confidence"] == "low" and it["review_required"], d
        assert not item(q, "DMA-DHN-003")["degraded"]
    if "D" in applied and "C" not in applied:
        assert item(q, "DMA-MDP-007")["decision"] == "suspected_loss_with_demand_surge"
    if "E" in applied:
        gul = item(q, "DMA-GUL-014")
        assert gul["decision"] == "recently_resolved", gul["decision"]
        assert gul["rank"] > 2 and gul["priority"] < 0.2        # repair closure is never frozen away
        assert gul["rank_frozen_since"] is None


@pytest.fixture(scope="module")
def base_engine():
    e = Engine()
    e.load_baseline()
    return e


def fresh():
    e = Engine()
    e.load_baseline()
    return e


# --------------------------------------------------------------------------- 1. scenario orderings
ORDERS = [tuple(p) for p in itertools.permutations("ABCDE", 2)] + [tuple("ABCDE"), tuple("EDCBA"),
                                                                   tuple("CEBAD"), tuple("ECDB")]


@pytest.mark.parametrize("order", ORDERS, ids=["".join(o) for o in ORDERS])
def test_scenario_orderings(order):
    e = fresh()
    for s in order:
        e.replay(s)
        check_invariants(e.rank(), 8)
    expectations(e.rank(), set(order))


@pytest.mark.parametrize("s", list("ABCDE"))
def test_replay_twice_is_idempotent(s):
    e = fresh()
    e.replay(s)
    q1 = e.rank()
    e.replay(s)
    q2 = e.rank()
    check_invariants(q2, 8)
    for d in DMAS:
        a, b = item(q1, d), item(q2, d)
        assert (a["decision"], a["confidence"]) == (b["decision"], b["confidence"]), d
        assert abs(a["priority"] - b["priority"]) < 1e-9, d


def test_reset_restores_baseline():
    e = fresh()
    base = {i["dma_id"]: i["priority"] for i in e.rank()["queue"]}
    for s in "ABCDE":
        e.replay(s)
    e.failing_roles = set()
    e.load_baseline()
    again = {i["dma_id"]: i["priority"] for i in e.rank()["queue"]}
    assert base == again
    assert e.health()["status"] == "ok"


@pytest.mark.parametrize("seed", [1, 7, 42, 2024, 99991])
def test_results_do_not_depend_on_history_seed(seed):
    e = Engine(seed=seed)
    e.load_baseline()
    q = e.rank()
    assert {i["dma_id"] for i in q["queue"][:2]} == {"DMA-GUL-014", "DMA-MDP-007"}
    e.replay("B")
    e.replay("C")
    expectations(e.rank(), {"B", "C"})


@pytest.mark.parametrize("days", [0, 3, 10])
def test_short_or_missing_history_never_high_confidence_on_r1(days):
    e = Engine(history_days=days)
    e.load_baseline()
    q = e.rank()
    check_invariants(q, 8)
    for it in q["queue"]:
        if it["decision"] in ("suspected_physical_loss", "suspected_loss_with_demand_surge"):
            assert it["factors"]["temporal"]["confidence"] < 0.9


# --------------------------------------------------------------------------- 2. hostile metric ingest
def metric(dma="DMA-UTT-011", ts="2025-12-02T00:00:00Z", m="398", nf="11.2", inflow="405", flags="ok"):
    return {"dma_id": dma, "ts": ts, "metered_consumption_kl": m, "night_flow_kl_h": nf, "inflow_kl": inflow,
            "data_quality_flags": flags, "ground_truth_tag": ""}


@pytest.mark.parametrize("bad", [
    {"m": "nan"}, {"m": "inf"}, {"nf": "-inf"}, {"inflow": "1e309"}, {"m": ""}, {"ts": "2025-12-02"},
    {"ts": "2025-12-02T00:00:00"}, {"ts": "02/12/2025"}, {"dma": "dma-utt-011"}, {"flags": ""},
    {"flags": "ok|bogus"}, {"m": "1,000"}, {"ts": "2030-01-01T00:00:00Z"},
])
def test_bad_metric_values_rejected(base_engine, bad):
    e = base_engine
    before = len(e.state.rejects)
    rep = e.ingest_records("dma_metrics", [metric(**bad)])
    assert rep["accepted"] == 0 and rep["rejected_count"] == 1, (bad, rep)
    assert len(e.state.rejects) == before + 1
    check_invariants(e.rank(), 8)


@pytest.mark.parametrize("blank", ["", "null", "NaN", None])
def test_blank_optional_inflow_accepted_as_not_reported(blank):
    """inflow_kl is optional: a blank value means "not reported", not a bad row (night flow is still usable)."""
    e = fresh()
    rec = metric(ts="2025-12-02T00:00:00Z", nf="14.5", inflow=blank)
    rep = e.ingest_records("dma_metrics", [rec])
    assert rep["accepted"] == 1 and rep["rejected_count"] == 0, rep
    assert any("inflow_kl" in w["warning"] for w in rep["warnings"])
    q = e.rank()
    check_invariants(q, 8)
    r1 = e.evaluate_dma("DMA-UTT-011", e.state.clock)["temporal"]
    assert r1.details["obs_ts"] == "2025-12-02T00:00:00Z"
    assert "no_inflow" in r1.details["degraded_reasons"]
    assert "night_flow_uplift" in r1.patterns          # +30% night flow still seen without inflow


def test_blank_optional_fields_in_other_tables():
    e = fresh()
    pe = e.ingest_records("pressure_events", [{
        "event_id": "PE-9001", "dma_id": "DMA-UTT-011", "ts_start": "2025-12-01T15:00:00Z", "ts_end": "",
        "severity": "low", "pressure_kpa": "170", "sensor_id": "", "feed_status": ""}])
    wo = e.ingest_records("work_orders", [{
        "wo_id": "WO-9001", "dma_id": "DMA-UTT-011", "opened_at": "2025-12-01T10:00:00Z", "type": "pressure_survey",
        "status": "open", "priority_hint": "", "sla_hours_remaining": "", "assignee_role": ""}])
    assert pe["accepted"] == 1 and wo["accepted"] == 1, (pe, wo)
    assert all(isinstance(k, str) for k in e.state.sensors)   # no NaN sensor id created
    check_invariants(e.rank(), 8)


def test_blank_required_field_still_rejected(base_engine):
    rep = base_engine.ingest_records("dma_metrics", [metric(nf="")])
    assert rep["accepted"] == 0 and rep["rejected_count"] == 1


def test_bangla_digits_parsed_as_numbers():
    e = fresh()
    rep = e.ingest_records("dma_metrics", [metric(nf="১১.২")])
    assert rep["accepted"] == 1
    m = e.state.current_metrics()
    assert float(m[m["dma_id"] == "DMA-UTT-011"].sort_values("ts").iloc[-1]["night_flow_kl_h"]) == 11.2


def test_feed_status_bad_timestamp_rejected_not_crash():
    e = fresh()
    rep = e.apply_feed_status({"global_ingest_status": "degraded", "sensors": [
        {"sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": "stale", "last_live_at": "soon"}],
        "dma_metric_overlay": []})
    assert rep["rejected_count"] == 1


def test_offset_timestamp_converted_to_utc():
    e = fresh()
    rep = e.ingest_records("dma_metrics", [metric(ts="2025-12-02T06:00:00+06:00")])
    assert rep["accepted"] == 1
    m = e.state.current_metrics()
    row = m[(m["dma_id"] == "DMA-UTT-011")].sort_values("ts").iloc[-1]
    assert row["ts"].isoformat().startswith("2025-12-02T00:00:00")


def test_far_future_row_does_not_poison_the_clock():
    e = fresh()
    clock = e.state.clock
    e.ingest_records("dma_metrics", [metric(ts="2030-01-01T00:00:00Z")])
    q = e.rank()
    check_invariants(q, 8)
    # one bad clock must not make every other DMA look years stale
    assert (e.state.clock - clock).days < 7
    assert item(q, "DMA-GUL-014")["confidence"] == "high"


def test_ancient_row_does_not_change_current_assessment():
    e = fresh()
    before = item(e.rank(), "DMA-GUL-014")
    e.ingest_records("dma_metrics", [metric(dma="DMA-GUL-014", ts="2024-01-01T00:00:00Z", nf="99", inflow="2500")])
    after = item(e.rank(), "DMA-GUL-014")
    assert after["decision"] == before["decision"]
    assert abs(after["priority"] - before["priority"]) < 0.02


def test_zero_and_extreme_values_stay_finite():
    e = fresh()
    e.ingest_records("dma_metrics", [
        metric(dma="DMA-UTT-011", m="0", nf="0", inflow="0"),
        metric(dma="DMA-MOT-012", m="238", nf="700", inflow="99999"),     # absurd leak
        metric(dma="DMA-BRD-005", m="5000", nf="8.5", inflow="400"),      # metered >> inflow, unflagged
    ])
    q = e.rank()
    check_invariants(q, 8)
    assert item(q, "DMA-MOT-012")["priority"] <= 1.0
    brd = item(q, "DMA-BRD-005")
    assert brd["decision"] in ("data_artifact", "unusual_pattern") and brd["p_loss"] < 0.5


def test_metric_revision_latest_wins_and_is_audited():
    e = fresh()
    e.ingest_records("dma_metrics", [metric(nf="11.2")])
    rep = e.ingest_records("dma_metrics", [metric(nf="18.0", inflow="520")])
    assert rep["revised"] == 1
    m = e.state.current_metrics()
    assert float(m[(m["dma_id"] == "DMA-UTT-011")].sort_values("ts").iloc[-1]["night_flow_kl_h"]) == 18.0


def test_csv_with_bom_crlf_extra_column(tmp_path):
    e = fresh()
    p = tmp_path / "m.csv"
    p.write_bytes(("﻿dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags,extra\r\n"
                   "DMA-UTT-011,2025-12-02T00:00:00Z,398, 11.2 ,405,ok,zzz\r\n").encode("utf-8"))
    rep = e.ingest_file("dma_metrics", p)
    assert rep["accepted"] == 1 and rep["rejected_count"] == 0


def test_csv_missing_required_column_rejected(tmp_path):
    e = fresh()
    p = tmp_path / "m.csv"
    p.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h\nDMA-UTT-011,2025-12-02T00:00:00Z,398,11.2\n")
    rep = e.ingest_file("dma_metrics", p)
    assert rep["accepted"] == 0 and rep["rejected_count"] == 1


def test_empty_inputs(tmp_path):
    e = fresh()
    assert e.ingest_records("dma_metrics", [])["accepted"] == 0
    p = tmp_path / "empty.csv"
    p.write_text("dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n")
    assert e.ingest_file("dma_metrics", p)["accepted"] == 0
    check_invariants(e.rank(), 8)


# --------------------------------------------------------------------------- 3. reports
def rpt(rid, text, dma=None, ch="social", ts="2025-12-01T17:00:00Z", lang="en", lat="", lon="", dup="",
        landmark=""):
    return {"report_id": rid, "ts": ts, "channel": ch, "text": text, "language": lang, "landmark": landmark,
            "dma_id_hint": dma or "", "lat": lat, "lon": lon, "duplicate_of": dup}


@pytest.mark.parametrize("bad", [
    {"ch": "whatsapp"}, {"lang": "hi"}, {"ts": "yesterday"}, {"text": "x" * 2001},
])
def test_bad_reports_rejected(base_engine, bad):
    kw = {"rid": "RPT-BAD", "text": "low pressure", **bad}
    rep = base_engine.ingest_records("citizen_reports", [rpt(**kw)])
    assert rep["rejected_count"] == 1


@pytest.mark.parametrize("text", ["", "   ", "🙏🙏🙏", "<script>alert(1)</script>", "?????",
                                  "Call me 01712345678 pani nai", "a" * 2000])
def test_odd_report_text_is_handled(text):
    e = fresh()
    rep = e.ingest_records("citizen_reports", [rpt("RPT-ODD", text, dma="DMA-UTT-011")])
    q = e.rank()
    check_invariants(q, 8)
    if rep["accepted"]:
        utt = item(q, "DMA-UTT-011")
        assert utt["confidence"] != "high" or utt["decision"] == "no_action"
        assert "01712345678" not in json.dumps(e.rejects(), ensure_ascii=False)


def test_broken_duplicate_links():
    e = fresh()
    e.ingest_records("citizen_reports", [
        rpt("RPT-X1", "pani nai Uttara", dma="DMA-UTT-011", dup="RPT-DOES-NOT-EXIST"),
        rpt("RPT-X2", "no water uttara", dma="DMA-UTT-011", dup="RPT-X2"),            # self
        rpt("RPT-X3", "pressure low uttara", dma="DMA-UTT-011", dup="RPT-X4", ch="app"),  # cycle
        rpt("RPT-X4", "low pressure in uttara", dma="DMA-UTT-011", dup="RPT-X3", ch="app"),
    ])
    check_invariants(e.rank(), 8)


def test_far_away_or_contradicting_coordinates_flagged():
    e = fresh()
    e.ingest_records("citizen_reports", [
        rpt("RPT-LDN", "no water", lat="51.5", lon="-0.12"),                               # London
        rpt("RPT-CON", "Uttara te pani nai", dma="DMA-JTR-002", lat="23.8748", lon="90.3985"),
    ])
    q = e.rank()
    check_invariants(q, 8)
    flagged = {u["report_id"] for u in q["unmapped_reports"]}
    assert "RPT-LDN" in flagged and "RPT-CON" in flagged


def test_nfd_bangla_maps_like_nfc():
    e = fresh()
    txt = "উত্তরা সেক্টর ৭ এ পানি নেই"
    e.ingest_records("citizen_reports", [rpt("RPT-NFD", unicodedata.normalize("NFD", txt), lang="bn")])
    v = {r["report_id"]: r for r in e.reports_view()}["RPT-NFD"]
    assert v["dma_id"] == "DMA-UTT-011" and "no_water" in v["intents"]


def test_negated_reports_do_not_count_as_leak():
    e = fresh()
    e.ingest_records("citizen_reports", [
        rpt("RPT-N1", "No leak here, water is fine in Uttara", dma="DMA-UTT-011", ch="call_center"),
        rpt("RPT-N2", "uttara te kono leak nai", dma="DMA-UTT-011", ch="app"),
    ])
    v = {r["report_id"]: r for r in e.reports_view()}
    for rid in ("RPT-N1", "RPT-N2"):
        assert "visible_leak" not in v[rid]["intents"], v[rid]


def test_viral_flood_300_posts_no_overcertainty():
    e = fresh()
    recs = [rpt(f"RPT-V{i:03d}", ["Uttara sector 7 e pani nai!!", "উত্তরা সেক্টর ৭ এ পানি নেই",
                                  "No water in Uttara sector 7", "pipe burst uttara 7 huge leak"][i % 4],
                dma="DMA-UTT-011", ts=f"2025-12-01T17:{i % 60:02d}:00Z") for i in range(300)]
    e.ingest_records("citizen_reports", recs)
    q = e.rank()
    check_invariants(q, 8)
    utt = item(q, "DMA-UTT-011")
    assert utt["decision"] == "report_driven_suspicion" and utt["review_required"]
    assert utt["confidence"] != "high" and utt["p_loss"] < 0.5
    assert utt["priority"] < min(item(q, d)["priority"] for d in ("DMA-GUL-014", "DMA-MDP-007"))


def test_many_independent_callers_still_verification_first():
    e = fresh()
    places = ["Uttara sector 7", "Uttara 7 er rasta", "sector 7 uttara mosjid", "uttara sector-7 school"]
    recs = [rpt(f"RPT-I{i:02d}", f"{places[i % 4]} e pani nai, caller {i}", dma="DMA-UTT-011",
                ch=["call_center", "app", "ward_booth"][i % 3], ts=f"2025-12-01T{12 + i // 4:02d}:{(i * 7) % 60:02d}:00Z")
            for i in range(24)]
    e.ingest_records("citizen_reports", recs)
    q = e.rank()
    check_invariants(q, 8)
    utt = item(q, "DMA-UTT-011")
    assert utt["decision"] in ("report_driven_suspicion",) and utt["review_required"]
    assert utt["next_step"]["code"] == "field_verification"


def test_reports_near_hospital_cannot_outrank_meter_confirmed_leaks():
    e = fresh()
    recs = [rpt(f"RPT-H{i:02d}", "hospital er pashe pipe fete gese, onek pani", dma="DMA-JTR-002",
                ch="social", lat="23.7110", lon="90.4420", ts=f"2025-12-01T17:{i:02d}:00Z") for i in range(40)]
    e.ingest_records("citizen_reports", recs)
    q = e.rank()
    jtr = item(q, "DMA-JTR-002")
    assert jtr["confidence"] != "high" and jtr["review_required"]
    assert jtr["priority"] < min(item(q, d)["priority"] for d in ("DMA-GUL-014", "DMA-MDP-007"))


def test_stale_reports_decay():
    e = fresh()
    e.ingest_records("citizen_reports", [rpt(f"RPT-O{i}", "uttara te pani nai", dma="DMA-UTT-011",
                                             ch="call_center", ts="2025-11-20T10:00:00Z") for i in range(5)])
    utt = item(e.rank(), "DMA-UTT-011")
    assert utt["decision"] == "no_action"


# --------------------------------------------------------------------------- 4. work orders & feeds
def test_work_order_update_edge_cases():
    e = fresh()
    assert e.apply_work_order_update({"wo_id": "WO-NOPE", "status": "closed"})["rejected_count"] == 1
    assert e.apply_work_order_update({"wo_id": "WO-8831", "status": "exploded"})["rejected_count"] == 1
    assert e.apply_work_order_update({"wo_id": "WO-8831", "status": "closed",
                                      "closed_at": "tomorrow"})["rejected_count"] == 1
    # close then reopen: both audited, owner kept
    assert e.apply_work_order_update({"wo_id": "WO-8831", "status": "closed",
                                      "closed_at": "2025-12-01T20:15:00Z", "resolution_code": "leak_repaired"})["accepted"] == 1
    assert e.apply_work_order_update({"wo_id": "WO-8831", "status": "open"})["accepted"] == 1
    ev = [a for a in e.audit_log() if a["event"] == "work_order_updated"]
    assert [a["status_to"] for a in ev] == ["closed", "open"]
    assert all(a["owner"] == "crew_lead_night" for a in ev)
    check_invariants(e.rank(), 8)


def test_closed_before_opened_rejected():
    e = fresh()
    rep = e.apply_work_order_update({"wo_id": "WO-8831", "status": "closed", "closed_at": "2025-11-01T00:00:00Z"})
    assert rep["rejected_count"] == 1


def test_new_work_order_unknown_dma_rejected(base_engine):
    rep = base_engine.ingest_records("work_orders", [{
        "wo_id": "WO-1", "dma_id": "DMA-ZZZ-001", "opened_at": "2025-12-01T00:00:00Z", "type": "suspected_leak",
        "status": "open", "priority_hint": "high", "sla_hours_remaining": "10", "assignee_role": "null"}])
    assert rep["rejected_count"] == 1


@pytest.mark.parametrize("payload", [
    {"global_ingest_status": "degraded", "sensors": [{"sensor_id": "S", "dma_id": "DMA-ZZZ-001",
                                                     "feed_status": "stale", "last_live_at": "2025-12-01T14:00:00Z"}],
     "dma_metric_overlay": []},
    {"global_ingest_status": "degraded", "sensors": [{"sensor_id": "S", "dma_id": "DMA-GUL-014",
                                                     "feed_status": "sleepy", "last_live_at": "2025-12-01T14:00:00Z"}],
     "dma_metric_overlay": []},
    {"global_ingest_status": "degraded", "sensors": [], "dma_metric_overlay": [
        {"dma_id": "DMA-GUL-014", "ts": "2025-12-01T18:00:00Z", "data_quality_flags": ["wobbly"]}]},
    {"sensors": "nope"},
])
def test_bad_feed_status_rejected(payload):
    e = fresh()
    rep = e.apply_feed_status(payload)
    assert rep["rejected_count"] >= 1
    q = e.rank()
    check_invariants(q, 8)
    assert not item(q, "DMA-GUL-014")["degraded"]


def test_new_sensor_going_offline_degrades_its_dma():
    e = fresh()
    e.apply_feed_status({"global_ingest_status": "degraded", "sensors": [
        {"sensor_id": "SNS-UTT-NEW", "dma_id": "DMA-UTT-011", "feed_status": "offline",
         "last_live_at": "2025-12-01T09:00:00Z"}], "dma_metric_overlay": []})
    q = e.rank()
    check_invariants(q, 8)
    assert item(q, "DMA-UTT-011")["degraded"]


def test_feed_recovery_restores_confidence():
    e = fresh()
    e.replay("C")
    e.apply_feed_status({"global_ingest_status": "ok", "sensors": [
        {"sensor_id": "SNS-GUL-14A", "dma_id": "DMA-GUL-014", "feed_status": "live", "last_live_at": "2025-12-01T19:00:00Z"},
        {"sensor_id": "SNS-MDP-07B", "dma_id": "DMA-MDP-007", "feed_status": "live", "last_live_at": "2025-12-01T19:00:00Z"}],
        "dma_metric_overlay": []})
    e.ingest_records("dma_metrics", [metric(dma="DMA-GUL-014", ts="2025-12-02T00:00:00Z", m="707", nf="21.8", inflow="781"),
                                     metric(dma="DMA-MDP-007", ts="2025-12-02T00:00:00Z", m="556", nf="23.5", inflow="717")])
    q = e.rank()
    check_invariants(q, 8)
    for d in ("DMA-GUL-014", "DMA-MDP-007"):
        it = item(q, d)
        assert not it["degraded"] and it["confidence"] != "low" and it["rank_frozen_since"] is None, d


# --------------------------------------------------------------------------- 5. sparse data & outages
def test_new_dma_with_no_data():
    e = fresh()
    rep = e.ingest_records("dma_master", [{"dma_id": "DMA-NEW-001", "name": "New zone", "zone_code": "NEW",
                                           "centroid_lat": "23.79", "centroid_lon": "90.40", "population_est": "1000",
                                           "pipe_km_est": "3", "parent_dma_id": ""}])
    assert rep["accepted"] == 1
    q = e.rank()
    check_invariants(q, 9)
    new = item(q, "DMA-NEW-001")
    assert new["confidence"] != "high" or new["decision"] == "no_action"
    assert new["role_status"]["temporal"] in ("missing", "degraded")


def test_dma_with_only_flagged_rows():
    e = fresh()
    m = e.state.table("dma_metrics")
    e.state.tables["dma_metrics"] = m[m["dma_id"] != "DMA-MOT-012"]
    e.ingest_records("dma_metrics", [metric(dma="DMA-MOT-012", ts=f"2025-11-{d:02d}T00:00:00Z", m="238", nf="7.1",
                                            inflow="250", flags="stale|estimated") for d in range(20, 30)])
    q = e.rank()
    check_invariants(q, 8)
    assert item(q, "DMA-MOT-012")["confidence"] != "high"


@pytest.mark.parametrize("roles", [{"temporal"}, {"hydraulic"}, {"reports"}, {"impact"},
                                   {"temporal", "hydraulic", "reports", "impact"}])
def test_role_outages(roles):
    e = fresh()
    e.replay("B")
    for mode in ("disabled_roles", "failing_roles"):
        setattr(e, mode, set(roles))
        q = e.rank()
        check_invariants(q, 8)
        assert q["system_caveats"]
        for it in q["queue"]:
            assert it["review_required"], (mode, roles, it["dma_id"])
        setattr(e, mode, set())


def test_all_r1_down_reports_cannot_produce_high_confidence():
    e = fresh()
    e.replay("B")
    e.disabled_roles = {"temporal", "hydraulic"}
    q = e.rank()
    for it in q["queue"]:
        assert it["confidence"] != "high", it["dma_id"]


def test_missing_optional_files(tmp_path):
    from nrw_engine.config import default_data_dir
    src = default_data_dir()
    dst = tmp_path / "pack"
    shutil.copytree(src, dst)
    (dst / "samples" / "dma_boundaries.geojson").unlink()
    (dst / "samples" / "landmark_gazetteer.csv").write_text("landmark_id,landmark,aliases,dma_id,lat,lon\n")
    e = Engine(data_dir=dst)
    e.load_baseline()
    e.replay("B")
    check_invariants(e.rank(), 8)


def test_unknown_dma_detail_and_bad_scenario(base_engine):
    d = base_engine.dma_detail("DMA-ZZZ-999")
    assert d["item"] is None
    with pytest.raises(ValueError):
        base_engine.replay("Z")


# --------------------------------------------------------------------------- 6. time
def test_rank_far_in_future_degrades_everything():
    e = fresh()
    q = e.rank("2025-12-15T00:00:00Z")
    check_invariants(q, 8)
    for it in q["queue"]:
        assert it["confidence"] != "high", it["dma_id"]


def test_rank_before_any_data():
    e = fresh()
    check_invariants(e.rank("2025-10-01T00:00:00Z"), 8)


# --------------------------------------------------------------------------- 7. concurrency
def test_concurrent_rank_and_ingest():
    e = fresh()
    errors = []

    def reader():
        try:
            for _ in range(15):
                check_invariants(e.rank(), 8)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    def writer(k):
        try:
            for i in range(10):
                e.ingest_records("citizen_reports", [rpt(f"RPT-T{k}-{i}", "uttara te pani nai", dma="DMA-UTT-011",
                                                         ts=f"2025-12-01T17:{i:02d}:00Z")])
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    ts = [threading.Thread(target=reader) for _ in range(4)] + [threading.Thread(target=writer, args=(k,)) for k in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors, errors[:3]
