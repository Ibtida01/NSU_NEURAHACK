"""Fusion policy layer: combines R1-R4 into one decision per DMA, handling conflict and uncertainty.

1. Evidence fusion (log-odds / weighted naive-Bayes):
       logit(p_loss) = logit(prior) + sum_i  w_i * c_i * (logit(s_i) - logit(prior))
   A role with no data, an error, or a stale feed (c -> 0) shrinks toward the prior: it can never
   create certainty. Opposite-signed contributions cancel: that is how conflicts show up numerically.
   A second hypothesis, p_service (customers affected locally), is fused from reports + pressure only.
2. Policy rules (ordered, every firing recorded in policy_trace) decide the label, the safe next step,
   confidence caps, review_required, caveats, rank freezing, and the human decisions left open.
3. priority = attention * (impact_floor + (1 - impact_floor) * impact),  attention = max(p_loss, 0.8 * p_service)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .config import FUSION, MODEL_VERSION, POLICY_VERSION
from .roles.base import RoleOutput
from .utils import clip, fmt_duration, iso, logit, sigmoid

EVIDENCE_ROLES = ("temporal", "hydraulic", "reports")

NEXT_STEPS = {
    "acoustic_survey_verify": {"label": "Acoustic crew - verify before excavation", "crew_type": "acoustic_survey",
                               "field": True},
    "field_verification": {"label": "Verify first: call back reporters and spot-check pressure on site before any "
                                    "DMA-level leak investigation", "crew_type": "acoustic_survey|pressure_survey",
                           "field": True},
    "billing_data_review": {"label": "Desk review with billing team: confirm billing batch / meter reads "
                                     "(no field crew)", "crew_type": "meter_audit", "field": False},
    "pressure_survey": {"label": "Pressure survey: log pressure at critical points", "crew_type": "pressure_survey",
                        "field": True},
    "monitor_post_repair": {"label": "Monitor: confirm night flow stays at baseline for 3 nights (no crew)",
                            "crew_type": None, "field": False},
    "analyst_review": {"label": "NRW analyst review of the unusual pattern before any field action",
                       "crew_type": None, "field": False},
    "monitor": {"label": "No action: keep monitoring", "crew_type": None, "field": False},
}

PATTERN_LABEL = {
    "night_flow_uplift": "Night-flow uplift", "night_flow_drift": "night-flow drift",
    "apparent_loss_rise": "apparent-loss rise", "physical_loss_suspected": "suspected physical loss",
    "billing_artifact": "Billing-batch artifact", "demand_surge": "demand surge",
    "report_cluster": "report cluster", "viral_amplification": "duplicate report flood",
    "pressure_event_active": "low-pressure event", "pressure_event_recent": "recent low-pressure event",
    "long_open_work_order": "long-open work order", "sla_at_risk": "SLA at risk",
    "recently_resolved": "recently repaired", "unusual_pattern": "unusual pattern",
    "visible_leak_reported": "visible leak reported", "sensor_stale": "pressure feed stale",
    "sensor_offline": "pressure feed offline",
}

DECISION_LABEL = {
    "suspected_physical_loss": "Suspected physical loss - needs verification",
    "suspected_loss_with_demand_surge": "Suspected physical loss on top of a demand surge (multi-cause)",
    "report_driven_suspicion": "Report-driven suspicion - verify first",
    "data_artifact": "Likely data artifact (billing batch), not a physical loss",
    "hydraulic_stress": "Hydraulic stress - pressure survey",
    "recently_resolved": "Recently repaired - monitoring",
    "unusual_pattern": "Unusual pattern - analyst review",
    "open_work_order": "Open work order not corroborated by flow data - keep on SLA",
    "no_action": "No significant signal",
}


@dataclass
class FusionContext:
    as_of: pd.Timestamp
    last_good: dict = field(default_factory=dict)   # dma_id -> {"priority", "as_of", "attention"}


def _usable(r: RoleOutput | None) -> bool:
    return r is not None and r.status in ("ok", "degraded") and r.confidence > 0


def fuse_dma(dma: dict, roles: dict[str, RoleOutput], ctx: FusionContext) -> dict:
    prior = FUSION["prior"]
    lp = logit(prior)
    w = FUSION["role_weight"]
    R1, R2, R3, R4 = (roles.get(k) for k in ("temporal", "hydraulic", "reports", "impact"))

    # ------------------------------------------------------------------ 1. numeric evidence fusion
    contrib, gaps = {}, []
    for name in EVIDENCE_ROLES:
        r = roles.get(name)
        if not _usable(r):
            contrib[name] = 0.0
            gaps.append({"role": name, "status": r.status if r else "missing"})
            continue
        contrib[name] = w[name] * r.confidence * (logit(r.score) - lp)
    lo = lp + sum(contrib.values())
    p_loss = sigmoid(lo)
    s_contrib_r3 = 1.0 * R3.confidence * (logit(R3.score) - lp) if _usable(R3) else 0.0
    s_contrib_r2 = 0.6 * R2.confidence * (logit(R2.score) - lp) if _usable(R2) else 0.0
    p_service = sigmoid(lp + s_contrib_r3 + s_contrib_r2)
    coverage = sum(w[n] * (roles[n].confidence if _usable(roles.get(n)) else 0.0) for n in EVIDENCE_ROLES) / sum(w.values())
    decisiveness = abs(p_loss - 0.5) * 2
    conf = 0.15 + 0.85 * (0.55 * min(1.0, coverage / 0.6) + 0.45 * decisiveness)
    attention = max(p_loss, 0.8 * p_service)
    impact = R4.score if _usable(R4) else 0.3
    priority = attention * (FUSION["impact_floor"] + (1 - FUSION["impact_floor"]) * impact)

    # ------------------------------------------------------------------ 2. situation flags
    p1 = set(R1.patterns) if _usable(R1) else set()
    p2 = set(R2.patterns) if _usable(R2) else set()
    p3 = set(R3.patterns) if _usable(R3) else set()
    artifact = "billing_artifact" in p1
    physical = "physical_loss_suspected" in p1 or (p_loss >= 0.5 and contrib["temporal"] > 0.5)
    demand = "demand_surge" in p1
    reports_strong = _usable(R3) and contrib["reports"] >= FUSION["conflict_min_evidence"]
    meters_flat = _usable(R1) and R1.score <= prior and R1.confidence >= 0.4
    report_signal = reports_strong or bool(p3 & {"viral_amplification", "report_cluster", "visible_leak_reported"})
    report_driven = report_signal and not physical and p_loss < 0.35
    hydraulic_only = ("pressure_event_active" in p2) and not physical and contrib["hydraulic"] > 0.3
    resolved = "recently_resolved" in p2 and not physical
    open_leak_wo = next((x for x in (R2.details.get("work_orders", []) if _usable(R2) else [])
                         if x["type"] == "suspected_leak" and x["strength"] >= 0.3), None)
    sensor_bad = [s for s in (R2.details.get("sensors", []) if R2 else []) if s["feed_status"] in ("stale", "offline")]
    r1_reasons = set(R1.details.get("degraded_reasons", [])) if R1 is not None else set()
    r1_stale = bool(r1_reasons & {"stale", "old_observation"})
    r1_estimated = bool(r1_reasons & {"estimated", "interpolated"})
    r1_degraded = r1_stale or r1_estimated
    stale_inputs = bool(sensor_bad) or r1_stale      # no fresh information -> freeze the rank
    degraded = stale_inputs or r1_estimated          # any untrustworthy input -> cap confidence

    trace, caveats, decisions, conflicts = [], [], [], []
    conf_cap, prio_cap = 1.0, None
    decision, next_step = "no_action", "monitor"
    rank_frozen_since = None

    def fire(rule, reason):
        trace.append({"rule": rule, "reason": reason})

    # ------------------------------------------------------------------ 3. ordered policy rules
    if artifact and not physical:
        decision, next_step = "data_artifact", "billing_data_review"
        art_c = R1.details.get("artifact_confidence", 0.6)
        prio_cap = FUSION["cap_artifact_priority"]
        conf = art_c * (0.85 + 0.15 * min(1.0, coverage / 0.6))
        decisions.append("Confirm with the billing team that the batch explains the spike; if so, record it as a "
                         "false positive (no field action)")
        fire("ARTIFACT_BILLING", "metered up / inflow flat / apparent loss negative or billing_batch flag")
        wos = [x for x in R2.details.get("work_orders", []) if x["type"] == "suspected_leak"] if R2 else []
        if wos:
            caveats.append(f"Open {wos[0]['wo_id']} (suspected leak) is a separate item and keeps its own SLA; "
                           f"this artifact neither confirms nor clears it")
    elif physical and demand:
        decision, next_step = "suspected_loss_with_demand_surge", "acoustic_survey_verify"
        decisions.append("Decide whether leak verification or demand management goes first")
        fire("MULTI_CAUSE", "night-flow uplift / apparent-loss rise not explained by the concurrent demand surge")
    elif physical:
        decision, next_step = "suspected_physical_loss", "acoustic_survey_verify"
        decisions.append("Approve or change the suggested acoustic verification before any excavation")
        fire("PHYSICAL_LOSS", "R1 physical-loss signature")
    elif report_driven:
        decision, next_step = "report_driven_suspicion", "field_verification"
        prio_cap = FUSION["cap_report_only_priority"]
        if meters_flat:
            conflicts.append({"type": "reports_vs_meters",
                              "detail": "Citizen reports rose while DMA night flow / apparent loss stay at baseline",
                              "reports_logodds": round(contrib["reports"], 3),
                              "meters_logodds": round(contrib["temporal"], 3)})
            conf_cap = min(conf_cap, FUSION["cap_conflict"])
            caveats.append("DMA-level meters do not show a loss: hydraulic confidence lowered; complaints may reflect "
                           "a local / service-line issue or a rumour")
            fire("CONFLICT_REPORTS_VS_METERS", "reports strong, meters flat -> verification first, confidence capped")
        else:
            conf_cap = min(conf_cap, 0.5)
            fire("REPORTS_WITHOUT_METERS", "reports strong, no usable meter evidence -> verification first")
        decisions.append("Decide whether to send a field verifier before any DMA-level leak investigation")
    elif hydraulic_only:
        decision, next_step = "hydraulic_stress", "pressure_survey"
        fire("HYDRAULIC_ONLY", "pressure event without flow anomaly")
        decisions.append("Approve a pressure survey or wait for flow data to confirm")
    elif resolved:
        decision, next_step = "recently_resolved", "monitor_post_repair"
        attention *= 0.5
        priority *= 0.5
        fire("RECENTLY_RESOLVED", "work order closed with resolution and metrics not anomalous")
    elif open_leak_wo and not physical:
        decision, next_step = "open_work_order", "analyst_review"
        fire("OPEN_WO_UNCORROBORATED", f"{open_leak_wo['wo_id']} suspected leak open; flow metrics do not corroborate")
        decisions.append(f"Keep {open_leak_wo['wo_id']} on its SLA or close it after desk review of the flow data")
    elif "unusual_pattern" in p1:
        decision, next_step = "unusual_pattern", "analyst_review"
        fire("UNUSUAL_PATTERN", "R1 anomaly without a known signature")
        decisions.append("NRW analyst: classify the pattern (true loss, metering, or data issue)")
    else:
        fire("NO_SIGNAL", "no rule matched")

    if _usable(R1) and _usable(R2) and contrib["temporal"] > 0.8 and "pressure_normal" in p2:
        conflicts.append({"type": "flow_vs_pressure",
                          "detail": "Flow-based loss signal while the live pressure feed looks normal"})
        conf *= 0.85
        caveats.append("Flow says loss but live pressure looks normal: could be a small/background leak or meter drift")
        fire("CONFLICT_FLOW_VS_PRESSURE", "R1 up, R2 live-normal")

    if reports_strong and "viral_amplification" in p3:
        fire("DEDUP_VIRAL", f"{R3.details.get('n_raw')} raw reports counted as {R3.details.get('n_independent')} "
                            f"independent sources")

    if degraded:
        conf_cap = min(conf_cap, FUSION["cap_degraded"])
        frozen = [s["last_live_at"] for s in sensor_bad if s["last_live_at"]]
        rank_frozen_since = (min(frozen) if frozen else (R1.details.get("obs_ts") if R1 else None)) if stale_inputs else None
        for s in sensor_bad:
            age = f" ({fmt_duration(s['staleness_min'])} ago)" if s.get("staleness_min") is not None else ""
            caveats.append(f"Pressure feed {s['sensor_id']} {s['feed_status']}; last live {s['last_live_at']}{age}")
        if r1_degraded:
            caveats.append(f"Flow metrics for {dma['dma_id']} are {'/'.join(R1.details.get('degraded_reasons', []))}: "
                           f"last known reading from {R1.details.get('obs_ts')} retained")
        # A human-recorded repair closure is fresh information even while a sensor is stale: never hold
        # a repaired DMA at its pre-repair priority.
        human_override = decision == "recently_resolved"
        if stale_inputs and human_override:
            rank_frozen_since = None
            caveats.append("Rank not frozen: a repair closure was recorded by the crew after the feed went stale")
        lg = ctx.last_good.get(dma["dma_id"]) if stale_inputs and not human_override else None
        if lg is not None:
            priority = lg["priority"]
            attention = lg.get("attention", attention)
            rank_frozen_since = lg["as_of"]
            caveats.insert(0, f"Rank frozen at the last assessment made on live data ({lg['as_of']}); "
                              f"not re-scored on stale inputs")
        decisions.append("Decide whether to act on last-known data now or wait for the feed to recover")
        fire("DEGRADED_MODE", "stale/offline/estimated inputs -> confidence capped low"
             + ("; rank frozen at last live assessment" if lg is not None else ""))

    for g in gaps:
        if g["status"] in ("error", "disabled"):
            caveats.append(f"Intelligence role '{g['role']}' unavailable ({g['status']}); fused remaining roles")
            conf_cap = min(conf_cap, 0.6)
            fire("ROLE_GAP", f"{g['role']} {g['status']}")

    if R4 is not None and R4.status in ("error", "disabled"):
        gaps.append({"role": "impact", "status": R4.status})
        caveats.append(f"Intelligence role 'impact' unavailable ({R4.status}); priority uses a neutral impact value")
        fire("ROLE_GAP", f"impact {R4.status}")

    conf = min(conf, conf_cap)
    if prio_cap is not None:
        priority = min(priority, prio_cap)
    review_required = conf < FUSION["conf_medium"] or bool(conflicts) or degraded or \
        decision in ("data_artifact", "report_driven_suspicion", "unusual_pattern") or \
        any(g["status"] in ("error", "disabled") for g in gaps)
    if review_required:
        fire("HUMAN_REVIEW", "review_required set: no automatic dispatch")
    bucket = "high" if conf >= FUSION["conf_high"] else ("medium" if conf >= FUSION["conf_medium"] else "low")

    # ------------------------------------------------------------------ 4. alternatives considered
    hyp = {
        "physical_leak": p_loss,
        "billing_or_meter_artifact": R1.details.get("artifact_confidence", 0.0) if artifact else
        (0.15 if "unusual_pattern" in p1 else 0.02),
        "demand_surge": 0.6 if demand else 0.0,
        "local_supply_issue": p_service * (1 - p_loss),
        "sensor_or_data_fault": 0.35 if degraded else (0.15 if conflicts else 0.02),
        "recently_repaired": 0.6 if resolved else 0.0,
        "no_issue": (1 - p_loss) * (1 - p_service),
    }
    tot = sum(hyp.values()) or 1.0
    why = {
        "physical_leak": "fused flow / pressure / report evidence",
        "billing_or_meter_artifact": "consumption moved without inflow" if artifact else "apparent-loss-only change",
        "demand_surge": "metered and inflow rose together",
        "local_supply_issue": "complaints without a DMA-level flow change",
        "sensor_or_data_fault": "stale/offline feed or conflicting signals",
        "recently_repaired": "work order closed with a resolution",
        "no_issue": "signals within baseline",
    }
    hypotheses = sorted(({"hypothesis": k, "plausibility": round(v / tot, 3), "why": why[k]}
                         for k, v in hyp.items() if v / tot >= 0.02), key=lambda h: -h["plausibility"])

    # ------------------------------------------------------------------ 5. assemble
    pats: list[str] = []
    for r in (R1, R2, R3, R4):
        if r is not None:
            for p in r.patterns:
                if p not in pats and p not in ("normal", "no_reports", "no_hydraulic_stress", "isolated_report"):
                    pats.append(p)
    headline_codes = [p for p in ["night_flow_uplift", "billing_artifact", "demand_surge", "apparent_loss_rise",
                                  "report_cluster", "viral_amplification", "pressure_event_active",
                                  "long_open_work_order", "recently_resolved", "unusual_pattern", "sensor_stale",
                                  "sensor_offline"] if p in pats]
    headline = " + ".join(PATTERN_LABEL[p] for p in headline_codes[:3]) or "No significant pattern"
    headline = headline[0].upper() + headline[1:]

    evidence = []
    for r in (R1, R2, R3, R4):
        if r is None:
            continue
        for e in r.evidence:
            evidence.append({"role": r.role, "code": e.code, "text": e.text, "direction": e.direction,
                             "value": e.value, "fields": e.fields})

    factors = {}
    for name in ("temporal", "hydraulic", "reports", "impact"):
        r = roles.get(name)
        factors[name] = {
            "score": round(r.score, 4) if r else None,
            "confidence": round(r.confidence, 4) if r else 0.0,
            "status": r.status if r else "missing",
            "contribution_logodds": round(contrib.get(name, 0.0), 4) if name != "impact" else None,
            "weight": w.get(name) if name != "impact" else 1 - FUSION["impact_floor"],
        }

    step = NEXT_STEPS[next_step]
    return {
        "dma_id": dma["dma_id"], "dma_name": dma.get("name"), "zone_code": dma.get("zone_code"),
        "priority": round(float(priority), 4), "attention": round(float(attention), 4),
        "p_loss": round(float(p_loss), 4), "p_service": round(float(p_service), 4),
        "confidence": bucket, "confidence_value": round(float(conf), 4), "review_required": bool(review_required),
        "auto_dispatch_allowed": False,
        "decision": decision, "decision_label": DECISION_LABEL[decision], "headline": headline,
        "patterns": pats, "factors": factors, "conflicts": conflicts, "evidence": evidence,
        "nrw_band_kl_day": R1.details.get("nrw_band_kl_day") if _usable(R1) and decision != "data_artifact" else None,
        "critical_sites": (R4.details.get("critical_sites") if R4 else []) or [],
        "next_step": {"code": next_step, **step},
        "hypotheses": hypotheses, "human_decisions": decisions, "caveats": caveats,
        "degraded": degraded, "rank_frozen_since": rank_frozen_since,
        "data_freshness": {
            "metrics_obs_ts": R1.details.get("obs_ts") if R1 else None,
            "metrics_flags": R1.details.get("flags") if R1 else None,
            "sensors": R2.details.get("sensors", []) if R2 else [],
            "reports_last_ts": R3.details.get("last_ts") if R3 else None,
        },
        "role_status": {k: (roles[k].status if roles.get(k) else "missing") for k in ("temporal", "hydraulic", "reports", "impact")},
        "policy_trace": trace,
        "coverage": round(coverage, 4),
        "policy_version": POLICY_VERSION, "model_version": MODEL_VERSION, "computed_at": iso(ctx.as_of),
    }
