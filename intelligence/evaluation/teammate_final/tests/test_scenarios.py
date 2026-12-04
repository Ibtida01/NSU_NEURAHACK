"""End-to-end behaviour for scenarios A-E, resilience and guardrails."""
import json

from conftest import item
from nrw_engine.utils import contains_banned


def test_baseline_queue(eng):
    q = eng.rank()
    top2 = [i["dma_id"] for i in q["queue"][:2]]
    assert set(top2) == {"DMA-MDP-007", "DMA-GUL-014"}
    for it in q["queue"][:2]:
        assert it["next_step"]["code"] == "acoustic_survey_verify"
        assert it["suggested_crew"]["crew_id"] == "CREW-N1"       # only night acoustic crew, capacity 2
    gul = item(q, "DMA-GUL-014")
    assert "+18% night flow vs 28d baseline" in gul["explanation_en"]
    assert "WO-8831 open 13d" in gul["explanation_en"]
    assert gul["nrw_band_kl_day"][0] < gul["nrw_band_kl_day"][1]


def test_scenario_a_billing_artifact(eng):
    eng.replay("A")
    jtr = item(eng.rank(), "DMA-JTR-002")
    assert jtr["decision"] == "data_artifact" and jtr["next_step"]["code"] == "billing_data_review"
    assert jtr["p_loss"] < 0.2 and jtr["review_required"] and jtr["nrw_band_kl_day"] is None
    assert jtr["hypotheses"][0]["hypothesis"] == "billing_or_meter_artifact"


def test_scenario_b_report_flood_verification_first(eng):
    before = item(eng.rank(), "DMA-DHN-003")
    eng.replay("B")
    q = eng.rank()
    dhn = item(q, "DMA-DHN-003")
    assert dhn["decision"] == "report_driven_suspicion"
    assert dhn["next_step"]["code"] == "field_verification"
    assert dhn["confidence"] != "high" and dhn["review_required"]
    assert dhn["p_loss"] < 0.2                                     # no over-certainty about a leak
    assert any(c["type"] == "reports_vs_meters" for c in dhn["conflicts"])
    assert dhn["factors"]["reports"]["contribution_logodds"] > 0 > dhn["factors"]["temporal"]["contribution_logodds"]
    assert "10 reports (3 independent)" in dhn["explanation_en"]
    assert dhn["rank"] < before["rank"]                            # raised for verification ...
    assert dhn["priority"] < item(q, "DMA-GUL-014")["priority"]    # ... but not above meter-confirmed losses
    assert "স্বতন্ত্র উৎস ৩টি" in dhn["explanation_bn"]


def test_scenario_c_stale_pressure_degraded(eng):
    base = eng.rank()
    eng.replay("C")
    q = eng.rank()
    assert q["global_ingest_status"] == "degraded" and q["system_caveats"]
    for dma in ("DMA-GUL-014", "DMA-MDP-007"):
        it = item(q, dma)
        assert it["degraded"] and it["confidence"] == "low" and it["review_required"]
        assert it["priority"] == item(base, dma)["priority"]        # rank frozen, not re-scored on stale data
        assert it["rank_frozen_since"] is not None
        assert it["data_freshness"]["metrics_obs_ts"] == "2025-12-01T00:00:00Z"   # original obs timestamp kept
    gul = item(q, "DMA-GUL-014")
    assert "2025-12-01T14:32:00Z" in " ".join(gul["caveats"])
    assert "২০৮ মিনিট দেরি" in gul["explanation_bn"]
    dhn = item(q, "DMA-DHN-003")
    assert not dhn["degraded"]                                       # live feed unaffected


def test_scenarios_b_and_c_together(eng):
    eng.replay("B")
    eng.replay("C")
    q = eng.rank()
    dhn = item(q, "DMA-DHN-003")
    assert dhn["decision"] == "report_driven_suspicion" and not dhn["degraded"]
    assert "pressure_normal" in dhn["patterns"]           # DHN feed confirmed live -> SCADA flat
    assert item(q, "DMA-GUL-014")["confidence"] == "low"


def test_scenario_d_multi_cause(eng):
    eng.replay("D")
    mdp = item(eng.rank(), "DMA-MDP-007")
    assert mdp["decision"] == "suspected_loss_with_demand_surge"
    assert {"demand_surge", "physical_loss_suspected", "multi_cause"} <= set(mdp["patterns"])
    assert "demand" in mdp["explanation_en"] and mdp["next_step"]["code"] == "acoustic_survey_verify"


def test_scenario_e_case_closure(eng):
    before = item(eng.rank(), "DMA-GUL-014")
    eng.replay("E")
    wo = eng.state.table("work_orders").set_index("wo_id").loc["WO-8831"]
    assert wo["status"] == "closed" and wo["resolution_code"] == "leak_repaired"
    assert wo["assignee_role"] == "crew_lead_night"                  # owner preserved
    audit = [a for a in eng.audit_log() if a["event"] == "work_order_updated"]
    assert audit and audit[0]["status_from"] == "open" and audit[0]["status_to"] == "closed"
    gul = item(eng.rank(), "DMA-GUL-014")
    assert gul["decision"] == "recently_resolved" and gul["next_step"]["code"] == "monitor_post_repair"
    assert gul["rank"] > before["rank"] and gul["priority"] < 0.2


def test_holdout_injection(eng):
    eng.apply_holdout()
    q = eng.rank()
    brd, utt = item(q, "DMA-BRD-005"), item(q, "DMA-UTT-011")
    assert "physical_loss_suspected" in brd["patterns"] and brd["review_required"]
    assert brd["rank"] <= 3
    assert "physical_loss_suspected" not in utt["patterns"] and utt["decision"] == "no_action"


def test_role_failure_fuses_remaining(eng):
    eng.failing_roles = {"hydraulic"}
    q = eng.rank()
    gul = item(q, "DMA-GUL-014")
    assert gul["role_status"]["hydraulic"] == "error" and gul["review_required"]
    assert any("hydraulic" in c for c in gul["caveats"]) and q["system_caveats"]
    assert gul["decision"] == "suspected_physical_loss"              # still ranked from remaining roles


def test_pipeline_failure_uses_fallback(eng):
    eng.force_pipeline_failure = True
    q = eng.rank()
    assert q["ranker"] == "fallback" and all(i["review_required"] for i in q["queue"])
    assert q["queue"][0]["dma_id"] == "DMA-GUL-014"


def test_guardrails_and_contract(eng):
    eng.replay("A")
    eng.replay("B")
    q = eng.rank()
    json.dumps(q, ensure_ascii=False)                                  # JSON-serialisable
    required = {"rank", "dma_id", "priority", "confidence", "confidence_value", "review_required", "factors",
                "evidence", "next_step", "suggested_crew", "hypotheses", "caveats", "explanation_en",
                "explanation_bn", "policy_version", "auto_dispatch_allowed", "policy_trace"}
    for it in q["queue"]:
        assert required <= set(it)
        assert it["auto_dispatch_allowed"] is False
        for txt in (it["explanation_en"], it["explanation_bn"], it["explanation_banglish"]):
            assert not contains_banned(txt)
        if it["confidence"] == "low":
            assert it["review_required"]
