"""Fallback ranker: used when the intelligence pipeline fails as a whole.

Deliberately simple and transparent: open work orders, raw recent report volume and critical
sites. Every item is low confidence and flagged for manual review.
"""
from __future__ import annotations

import pandas as pd

from .config import POLICY_VERSION
from .roles.hydraulic import OPEN_STATUSES
from .state import EngineState
from .utils import hours_between, iso

FALLBACK_VERSION = "fallback-rules-1.0.0"
_TYPE = {"suspected_leak": 1.0, "pressure_survey": 0.6, "meter_audit": 0.3, "illegal_connection_review": 0.3}
_PRIO = {"high": 1.0, "medium": 0.6, "low": 0.3}


def fallback_rank(state: EngineState, as_of: pd.Timestamp, reason: str) -> list[dict]:
    wo = state.table("work_orders")
    rep = state.table("citizen_reports")
    sites = state.table("critical_sites")
    items = []
    for dma_id in state.dma_ids:
        dma = state.dma_row(dma_id)
        wo_s, wo_txt = 0.0, None
        if not wo.empty:
            for _, w in wo[(wo["dma_id"] == dma_id) & (wo["status"].isin(OPEN_STATUSES))].iterrows():
                s = _TYPE.get(w["type"], 0.3) * _PRIO.get(w.get("priority_hint"), 0.6)
                if s > wo_s:
                    wo_s, wo_txt = s, f"{w['wo_id']} {w['type']} open"
        n_rep = 0
        if not rep.empty:
            r = rep[(rep["dma_id_hint"] == dma_id) & (rep["ts"] <= as_of)]
            n_rep = int(sum(1 for t in r["ts"] if hours_between(t, as_of) <= 24))
        crit = 1.0 if (not sites.empty and (sites["dma_id"] == dma_id).any()) else 0.0
        score = 0.5 * wo_s + 0.3 * min(n_rep / 5.0, 1.0) + 0.2 * crit
        ev = [t for t in [wo_txt, f"{n_rep} raw report(s) in 24h (not deduplicated)" if n_rep else None,
                          "critical site in DMA" if crit else None] if t]
        items.append({
            "dma_id": dma_id, "dma_name": dma.get("name"), "zone_code": dma.get("zone_code"),
            "priority": round(score, 4), "confidence": "low", "confidence_value": 0.2, "review_required": True,
            "auto_dispatch_allowed": False, "decision": "fallback", "decision_label": "Fallback ranking - manual review",
            "headline": "Fallback rules (intelligence unavailable)", "evidence": [{"role": "fallback", "text": t} for t in ev],
            "next_step": {"code": "manual_review", "label": "Manual review by coordinator", "crew_type": None, "field": False},
            "caveats": [f"Primary intelligence unavailable ({reason}); fallback ranker in use - manual review required"],
            "ranker": FALLBACK_VERSION, "policy_version": POLICY_VERSION, "computed_at": iso(as_of),
        })
    items.sort(key=lambda x: (-x["priority"], x["dma_id"]))
    for i, it in enumerate(items, 1):
        it["rank"] = i
    return items
