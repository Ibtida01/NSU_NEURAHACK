"""Each intelligence role on the real data-pack rows (with labelled generated baseline)."""
import pandas as pd

from nrw_engine import nlp
from nrw_engine.features import compute_temporal_features
from nrw_engine.roles import temporal


def r1(eng, dma, day):
    as_of = pd.Timestamp(day, tz="UTC")
    return temporal.run(compute_temporal_features(eng.state, dma, as_of), as_of)


def test_r1_detects_leak_drift_gul(eng):
    out = r1(eng, "DMA-GUL-014", "2025-12-01T00:00:00")
    assert "physical_loss_suspected" in out.patterns and "night_flow_drift" in out.patterns
    assert abs(out.details["pct"]["night_flow_kl_h"] - 0.18) < 0.01        # "+18% vs 28d baseline"
    assert out.details["n_baseline"] == 28


def test_r1_billing_artifact_not_leak(eng):
    out = r1(eng, "DMA-DHN-003", "2025-11-30T00:00:00")
    assert "billing_artifact" in out.patterns and "physical_loss_suspected" not in out.patterns
    assert out.score < 0.12


def test_r1_demand_surge_not_leak(eng):
    out = r1(eng, "DMA-MDP-007", "2025-11-29T00:00:00")
    assert "demand_surge" in out.patterns and "physical_loss_suspected" not in out.patterns


def test_r1_leak_onset_mdp(eng):
    out = r1(eng, "DMA-MDP-007", "2025-11-30T00:00:00")
    assert "physical_loss_suspected" in out.patterns and out.score > 0.9


def test_r1_normal_days_are_normal(eng):
    for dma, day in [("DMA-GUL-014", "2025-11-28"), ("DMA-DHN-003", "2025-11-29"), ("DMA-DHN-003", "2025-12-01"),
                     ("DMA-MDP-007", "2025-11-28"), ("DMA-JTR-002", "2025-12-01"), ("DMA-UTT-011", "2025-12-01")]:
        out = r1(eng, dma, day + "T00:00:00")
        assert out.patterns == ["normal"], (dma, day, out.patterns)


def test_nlp_language_intent_negation():
    assert nlp.detect_language("Mirpur 10 e shower e pani kom") == "banglish"
    assert nlp.detect_language("Low pressure near Beribadh WASA line") == "en"
    assert nlp.detect_language("বেড়িবাধে পানি আসে না পুরো রাত") == "bn"
    intents, neg = nlp.classify_intents(nlp.normalize_text("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই"))
    assert intents == ["no_water"] and neg == ["waterlogging"]
    assert nlp.normalize_text("বেড়িবাঁধ") == nlp.normalize_text("বেড়িবাধ")


def test_nlp_mapping_and_dedup_scenario_b(eng):
    eng.replay("B")
    df = nlp.process_reports(eng.state)
    b = df[df.report_id.str.startswith("RPT-B")]
    assert (b.dma_id == "DMA-DHN-003").all()                       # incl. rows without dma_id_hint
    assert b.group_id.nunique() == 3                                  # 10 raw -> 3 independent sources
    assert set(b[b.channel != "social"].group_id) == {"G-RPT-B-0004", "G-RPT-B-0007"}


def test_nlp_ambiguous_place_needs_review(eng):
    eng.ingest_records("citizen_reports", [{"report_id": "T-AMB", "ts": "2025-12-01T17:00:00Z", "channel": "app",
                                            "text": "Mirpur e pani nai", "language": "en"}])
    df = nlp.process_reports(eng.state)
    row = df[df.report_id == "T-AMB"].iloc[0]
    assert pd.isna(row.dma_id) and row.map_reason == "ambiguous_place_name"
    assert set(row.map_candidates) == {"DMA-MDP-007", "DMA-MDP-019"}
    assert any(u["report_id"] == "T-AMB" for u in eng.rank()["unmapped_reports"])


def test_language_label_mismatch_detected(eng):
    df = nlp.process_reports(eng.state)
    r = df.set_index("report_id")
    assert r.loc["RPT-1010", "language_detected"] == "banglish" and r.loc["RPT-1010", "language_mismatch"]
