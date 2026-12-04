"""R3 - Citizen-report role.

Counts *independent* evidence, not raw volume:
  * dedup groups (explicit duplicate_of, TF-IDF near-duplicates, social reposts) count once
  * each group is weighted by its most reliable channel (call centre > app > social)
  * vague posts count half; reports older than 72h are ignored, newer ones decay (12h)
  * reports made before a work order in the same DMA was closed with a resolution are discounted
No reports => neutral (absence of complaints is not evidence of no leak).
"""
from __future__ import annotations

import math

import pandas as pd

from ..config import FUSION, MODEL_VERSION, R3
from ..state import EngineState
from ..utils import fmt_duration, hours_between, iso, nz, redact
from .base import Evidence, RoleOutput

ROLE = "reports"
INTENT_LABEL = {"no_water": "no water", "low_pressure": "low pressure", "visible_leak": "visible leak",
                "dirty_water": "dirty water", "waterlogging": "waterlogging", "vague_help": "vague / help",
                "unclear": "unclear"}


def _resolution_time(state: EngineState, dma_id: str, as_of: pd.Timestamp):
    wo = state.table("work_orders")
    if wo.empty:
        return None, None
    closed = wo[(wo["dma_id"] == dma_id) & (wo["status"] == "closed")]
    best = None
    for _, w in closed.iterrows():
        t = nz(w.get("closed_at"))
        if t is not None and t <= as_of and nz(w.get("resolution_code")):
            if best is None or t > best[0]:
                best = (t, w["wo_id"])
    return best if best else (None, None)


def run(state: EngineState, processed: pd.DataFrame, dma_id: str, as_of: pd.Timestamp) -> RoleOutput:
    prior = FUSION["prior"]
    out = RoleOutput(role=ROLE, dma_id=dma_id, score=prior, confidence=0.2, version=MODEL_VERSION)
    if processed is None or processed.empty:
        out.patterns = ["no_reports"]
        out.evidence = [Evidence("no_reports", "No citizen reports ingested", direction="0")]
        return out
    rep = processed[(processed["dma_id"] == dma_id) & (processed["ts"] <= as_of)]
    rep = rep[rep["ts"].map(lambda t: hours_between(t, as_of) <= R3["window_h"])]
    if rep.empty:
        out.patterns = ["no_reports"]
        out.evidence = [Evidence("no_reports", f"No citizen reports for this DMA in the last {R3['window_h']:.0f}h "
                                               f"(absence is not evidence of no leak)", direction="0")]
        return out

    res_t, res_wo = _resolution_time(state, dma_id, as_of)
    groups = []
    for gid, g in rep.groupby("group_id"):
        g = g.sort_values("ts")
        chans = sorted(set(g["channel"]))
        best_w = max(R3["channel_weight"].get(c, 0.5) for c in chans)
        vague = bool(g["is_vague"].all())
        w = best_w * (R3["vague_factor"] if vague else 1.0)
        intents = sorted({i for lst in g["intents"] for i in lst})
        if "visible_leak" in intents:
            w *= 1.25
        last = g["ts"].max()
        age_h = max(0.0, hours_between(last, as_of))
        decay = math.exp(-age_h / R3["decay_h"])
        resolved = res_t is not None and last <= res_t
        disc = R3["resolved_discount"] if resolved else 1.0
        groups.append({
            "group_id": gid, "report_ids": list(g["report_id"]), "size": len(g), "channels": chans,
            "intents": intents, "first_ts": iso(g["ts"].min()), "last_ts": iso(last), "vague": vague,
            "base_weight": round(w, 3), "decay": round(decay, 3), "resolved_by": res_wo if resolved else None,
            "weight": round(w * decay * disc, 4), "map_confidence": float(g["map_confidence"].mean()),
            "canonical_text": redact(str(g.iloc[0]["text"]))[:80], "canonical_id": g.iloc[0]["report_id"],
        })
    groups.sort(key=lambda x: x["first_ts"])
    eff = sum(g["weight"] for g in groups)
    n_raw = len(rep)
    n_groups = len(groups)
    channels = sorted({c for g in groups for c in g["channels"]})
    social_only = channels == ["social"]
    s = prior + (0.92 - prior) * (1 - math.exp(-eff / R3["eff_scale"]))

    map_conf = float(rep["map_confidence"].mean())
    active = [g for g in groups if g["weight"] > 0.05]
    if not active:
        conf = 0.2
    else:
        conf = (0.3 + 0.15 * min(len({c for g in active for c in g["channels"]}), 3)) * map_conf
        if social_only:
            conf = min(conf, 0.4)
    patterns, ev = [], []

    # burst / viral amplification
    times = sorted(rep["ts"])
    max_in_window, j = 0, 0
    for i in range(len(times)):
        while (times[i] - times[j]).total_seconds() / 60 > R3["burst_window_min"]:
            j += 1
        max_in_window = max(max_in_window, i - j + 1)
    dup_ratio = 1 - n_groups / n_raw if n_raw else 0.0
    open_groups = [g for g in groups if not g["resolved_by"]]      # reports not explained by a closed repair
    n_open_raw = sum(g["size"] for g in open_groups)
    if open_groups and max_in_window >= R3["burst_min_raw"] and dup_ratio >= R3["burst_dup_ratio"]:
        patterns.append("viral_amplification")
    if len(open_groups) >= 2 or n_open_raw >= 3:
        patterns.append("report_cluster")
    if groups and not open_groups:
        patterns.append("reports_resolved")
    intents_all = {}
    for lst in rep["intents"]:
        for i in lst:
            intents_all[i] = intents_all.get(i, 0) + 1
    if any("visible_leak" in g["intents"] for g in open_groups):
        patterns.append("visible_leak_reported")

    span_min = (rep["ts"].max() - rep["ts"].min()).total_seconds() / 60
    span_txt = fmt_duration(span_min) if span_min >= 1 else "same minute"
    reposts = n_raw - n_groups
    intent_txt = ", ".join(f"{INTENT_LABEL.get(k, k)} x{v}" for k, v in sorted(intents_all.items(), key=lambda kv: -kv[1]))
    ev.append(Evidence(
        "report_cluster",
        f"{n_raw} report(s) in {span_txt} -> {n_groups} independent source(s) across {', '.join(channels)}"
        + (f"; {reposts} treated as duplicates/reposts" if reposts else ""),
        value={"raw": n_raw, "independent": n_groups, "effective": round(eff, 2)},
        fields=[f"citizen_reports[{rid}]" for rid in list(rep["report_id"])[:10]]))
    if intent_txt:
        ev.append(Evidence("report_intents", f"Report content: {intent_txt}", direction="0"))
    if "viral_amplification" in patterns:
        ev.append(Evidence("viral_amplification",
                           f"{max_in_window} reports within {R3['burst_window_min']:.0f} min but {dup_ratio * 100:.0f}% "
                           f"are duplicates/reposts: counted once, not as {n_raw} independent complaints",
                           direction="0"))
    if social_only:
        ev.append(Evidence("social_only", "Only social-media sources: treated as unverified", direction="0"))
    resolved_groups = [g for g in groups if g["resolved_by"]]
    if resolved_groups:
        ev.append(Evidence("reports_resolved",
                           f"{sum(g['size'] for g in resolved_groups)} report(s) pre-date closure of {res_wo} "
                           f"and are discounted", direction="-", fields=[f"work_orders[{res_wo}].closed_at"]))
    review = rep[rep["map_needs_review"]]
    if not review.empty:
        ev.append(Evidence("mapping_review", f"{len(review)} report(s) mapped with low certainty; needs review",
                           direction="0"))
    mismatch = int(rep["language_mismatch"].sum())

    out.score = float(s)
    out.confidence = float(round(conf, 4))
    out.patterns = patterns or ["isolated_report"]
    out.evidence = ev
    out.details = {
        "n_raw": n_raw, "n_independent": n_groups, "effective_sources": round(eff, 3), "channels": channels,
        "social_only": social_only, "dup_ratio": round(dup_ratio, 3), "max_in_burst_window": max_in_window,
        "span_min": round(span_min, 1), "intents": intents_all, "groups": groups, "map_confidence": round(map_conf, 3),
        "language_mismatch_count": mismatch, "resolved_by": res_wo,
        "report_centroid": _centroid(rep), "first_ts": iso(rep["ts"].min()), "last_ts": iso(rep["ts"].max()),
    }
    return out


def _centroid(rep: pd.DataFrame):
    pts = rep.dropna(subset=["lat", "lon"]) if {"lat", "lon"} <= set(rep.columns) else rep.iloc[0:0]
    pts = pts[pts["lat"].map(lambda v: v is not None)]
    if pts.empty:
        return None
    return [float(pts["lat"].astype(float).mean()), float(pts["lon"].astype(float).mean())]
