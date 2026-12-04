"""Hand-written fixtures in the exact INTERFACE.md shape. NO logic: static data so the app can be built
before the real roles exist. Used only when USE_MOCK=1. Values are illustrative, not predictions."""

VERSION = "fixture-0.1"


def _ev(field, value, baseline, ts, source="dma_metrics"):
    delta = None if baseline in (None, 0) else round((value - baseline) / baseline, 3)
    return {"field": field, "value": value, "baseline": baseline, "delta": delta, "ts": ts, "source": source}


D1 = "2025-12-01T00:00:00Z"

SIGNALS = {
    "temporal": [
        {"dma_id": "DMA-MDP-007", "role": "temporal", "pattern": "night_flow_uplift", "score": 0.85, "confidence": 0.8,
         "evidence": [_ev("night_flow_kl_h", 23.4, 15.1, D1), _ev("apparent_loss_kl", 160.0, 10.0, D1)],
         "caveats": ["Baseline includes generated history"]},
        {"dma_id": "DMA-GUL-014", "role": "temporal", "pattern": "night_flow_uplift", "score": 0.6, "confidence": 0.7,
         "evidence": [_ev("night_flow_kl_h", 21.5, 18.7, D1), _ev("apparent_loss_kl", 72.0, 38.0, D1)],
         "caveats": []},
        {"dma_id": "DMA-DHN-003", "role": "temporal", "pattern": "billing_artifact", "score": 0.1, "confidence": 0.75,
         "evidence": [_ev("apparent_loss_kl", -129.3, 9.5, "2025-11-30T00:00:00Z")],
         "caveats": ["billing_batch flag on 2025-11-30"]},
    ],
    "hydraulic": [
        {"dma_id": "DMA-GUL-014", "role": "hydraulic", "pattern": "pressure_drop", "score": 0.55, "confidence": 0.6,
         "evidence": [_ev("pressure_kpa", 142, None, "2025-12-01T14:00:00Z", "pressure_events"),
                      _ev("wo_age_days", 13.4, None, "2025-11-18T08:00:00Z", "work_orders")],
         "caveats": []},
        {"dma_id": "DMA-MDP-007", "role": "hydraulic", "pattern": "pressure_drop", "score": 0.5, "confidence": 0.65,
         "evidence": [_ev("pressure_kpa", 128, None, "2025-11-30T18:00:00Z", "pressure_events")], "caveats": []},
        {"dma_id": "DMA-JTR-002", "role": "hydraulic", "pattern": "aged_work_order", "score": 0.3, "confidence": 0.6,
         "evidence": [_ev("sla_hours_remaining", 48, None, "2025-11-30T06:00:00Z", "work_orders")], "caveats": []},
    ],
    "reports": [
        {"dma_id": "DMA-GUL-014", "role": "reports", "pattern": "report_cluster", "score": 0.5, "confidence": 0.6,
         "evidence": [_ev("unique_reports_6h", 2, 0, "2025-12-01T16:14:00Z", "citizen_reports")],
         "caveats": ["1 of 3 reports is a duplicate"]},
        {"dma_id": "DMA-MDP-007", "role": "reports", "pattern": "report_cluster", "score": 0.2, "confidence": 0.5,
         "evidence": [_ev("unique_reports_24h", 1, 0, "2025-11-30T09:00:00Z", "citizen_reports")], "caveats": []},
    ],
    "impact": [
        {"dma_id": "DMA-GUL-014", "role": "impact", "pattern": "critical_sites", "score": 0.7, "confidence": 0.9,
         "evidence": [_ev("critical_sites", 2, None, D1, "critical_sites")], "caveats": []},
        {"dma_id": "DMA-MDP-007", "role": "impact", "pattern": "critical_sites", "score": 0.6, "confidence": 0.9,
         "evidence": [_ev("population_est", 55000, None, D1, "dma_master")], "caveats": []},
    ],
}


def _item(dma, score, conf, review, reasons, patterns, factors, agreement, step, crew, alts, caveats, impact,
          bn, en, summary="", rule=""):
    return {"summary": summary, "rule_fired": rule, "dma_id": dma, "priority_score": score, "confidence": conf, "review_required": review,
            "review_reasons": reasons, "patterns": patterns,
            "factors": [{"role": r, "name": n, "value": v, "points": p} for r, n, v, p in factors],
            "agreement": agreement, "next_step": step, "next_step_crew_type": crew,
            "alternatives": [{"explanation": e, "status": s, "reason": why} for e, s, why in alts],
            "caveats": caveats,
            "evidence": [e for sigs in SIGNALS.values() for s in sigs if s["dma_id"] == dma for e in s["evidence"]],
            "impact": impact, "rank_frozen_at": None, "alert_bn": bn, "alert_en": en}


QUEUE = [
    _item("DMA-MDP-007", 84.0, 0.72, False, [], ["night_flow_uplift", "pressure_drop"],
          [("temporal", "Night-flow uplift", "+55% vs baseline", 38.0), ("hydraulic", "Pressure event", "128 kPa, high", 18.0),
           ("reports", "Report cluster", "1 unique / 24h", 6.0), ("impact", "Population", "55,000", 22.0)],
          {"temporal": "agrees", "hydraulic": "agrees", "reports": "neutral", "impact": "agrees"},
          "Acoustic survey — verify before excavation", "acoustic_survey",
          [("Demand surge", "rejected", "Night flow rose while consumption stayed flat")],
          [], {"nrw_kl_day_low": 140, "nrw_kl_day_high": 170, "population": 55000, "critical_site_ids": ["SITE-004"]},
          "মিরপুর-১০ ব্লক এ এলাকায় রাতের পানির প্রবাহ স্বাভাবিকের চেয়ে বেশি। সম্ভাব্য লিক, যাচাই প্রয়োজন।",
          "Night flow in Mirpur-10 Block A is above its baseline. Suspected loss — needs verification.",
          "Night flow well above baseline with a pressure drop. Suspected physical loss.",
          "Temporal and hydraulic agree → acoustic survey first, no excavation before verification."),
    _item("DMA-GUL-014", 78.0, 0.64, False, [], ["night_flow_uplift", "report_cluster"],
          [("temporal", "Night-flow uplift", "+15% vs baseline", 24.0), ("hydraulic", "Pressure + WO age", "142 kPa; WO-8831 13d", 20.0),
           ("reports", "Report cluster", "2 unique / 6h", 14.0), ("impact", "Critical sites", "clinic, school", 20.0)],
          {"temporal": "agrees", "hydraulic": "agrees", "reports": "agrees", "impact": "agrees"},
          "Acoustic survey — verify before excavation", "acoustic_survey",
          [("Billing artifact", "rejected", "Inflow rose with night flow")],
          [], {"nrw_kl_day_low": 30, "nrw_kl_day_high": 45, "population": 42000, "critical_site_ids": ["SITE-001", "SITE-002"]},
          "মোহাম্মদপুর বেড়িবাঁধ এলাকায় গত ৬ ঘণ্টায় পানির চাপ কম থাকার ২টি অভিযোগ এসেছে। রাতের প্রবাহ ১৫% বেশি। যাচাই প্রয়োজন।",
          "2 unique low-pressure reports in 6 h near Beribadh; night flow +15%. Suspected loss — needs verification.",
          "Night flow rising and residents report low pressure near a clinic and a school.",
          "All four roles agree → acoustic survey, verify before excavation."),
    _item("DMA-JTR-002", 31.0, 0.5, True, ["low_confidence"], ["aged_work_order"],
          [("hydraulic", "Open work order", "WO-9155, 48h SLA", 15.0), ("impact", "Critical sites", "hospital", 16.0)],
          {"temporal": "missing", "hydraulic": "agrees", "reports": "neutral", "impact": "agrees"},
          "Review open work order WO-9155", "acoustic_survey", [],
          ["Only 1 day of metric history"], {"nrw_kl_day_low": 5, "nrw_kl_day_high": 15, "population": 47000,
                                             "critical_site_ids": ["SITE-005"]},
          "যাত্রাবাড়ী এলাকায় একটি খোলা কাজের আদেশ আছে। তথ্য সীমিত, পর্যালোচনা প্রয়োজন।",
          "Open work order in Jatrabari; limited data — needs review.",
          "Only one day of metrics. An open leak work order is the main signal.",
          "Temporal role has no baseline → confidence lowered, review_required."),
    _item("DMA-DHN-003", 12.0, 0.75, False, [], ["billing_artifact"],
          [("temporal", "Billing artifact", "apparent loss −129 kL", 2.0), ("impact", "Critical sites", "clinic", 10.0)],
          {"temporal": "neutral", "hydraulic": "neutral", "reports": "neutral", "impact": "agrees"},
          "Meter/billing review — likely data issue, not a leak", "meter_audit",
          [("Physical loss", "rejected", "Inflow did not move; only metered consumption rose")],
          [], {"nrw_kl_day_low": 0, "nrw_kl_day_high": 10, "population": 31000, "critical_site_ids": ["SITE-003"]},
          "ধানমন্ডি ২৭ এলাকায় বিলিং ব্যাচের কারণে তথ্যে অস্বাভাবিকতা। লিকের প্রমাণ নেই।",
          "Billing batch distorted Dhanmondi 27 readings. No evidence of physical loss.",
          "Consumption spiked but inflow did not. Billing batch artifact, not physical loss.",
          "Negative apparent loss with billing_batch flag → data issue, meter review only."),
]
