"""R4 - Impact ranker: how much it matters *if* the suspicion is real.

Multi-criteria score (weights in config.R4):
  critical sites near the suspected location (hospital > clinic > school), population served,
  estimated NRW volume (from R1's band), SLA urgency (from R2's work orders).
Missing inputs are dropped and the remaining weights renormalised (and confidence lowered).
"""
from __future__ import annotations

import pandas as pd

from ..config import MODEL_VERSION, R4
from ..state import EngineState
from ..utils import clip, haversine_m, nz
from .base import Evidence, RoleOutput

ROLE = "impact"


def run(state: EngineState, dma_id: str, temporal: RoleOutput | None, hydraulic: RoleOutput | None,
        reports: RoleOutput | None) -> RoleOutput:
    out = RoleOutput(role=ROLE, dma_id=dma_id, score=0.0, confidence=0.0, version=MODEL_VERSION)
    dma = state.dma_row(dma_id)
    if not dma:
        out.status = "missing"
        return out
    loc, loc_src = (dma["centroid_lat"], dma["centroid_lon"]), "DMA centroid"
    if reports is not None and reports.usable and reports.details.get("report_centroid"):
        loc, loc_src = tuple(reports.details["report_centroid"]), "report cluster centroid"

    parts: dict[str, float] = {}
    ev: list[Evidence] = []
    sites = state.table("critical_sites")
    best_site, crit = None, 0.0
    near_sites = []
    if not sites.empty:
        for _, s in sites.iterrows():
            d = haversine_m(loc[0], loc[1], float(s["lat"]), float(s["lon"]))
            if s["dma_id"] != dma_id and d > R4["mid_m"]:
                continue
            prox = 1.0 if d <= R4["near_m"] else (0.6 if d <= R4["mid_m"] else 0.3)
            val = R4["site_weight"].get(s["site_type"], 0.3) * prox
            near_sites.append({"site_id": s["site_id"], "name": s["name"], "site_type": s["site_type"],
                               "distance_m": round(d), "score": round(val, 3)})
            if val > crit:
                crit, best_site = val, near_sites[-1]
    parts["critical"] = crit
    if best_site:
        ev.append(Evidence("critical_site",
                           f"{best_site['site_type']} '{best_site['name']}' ~{best_site['distance_m']} m from {loc_src}",
                           value=best_site["distance_m"], fields=[f"critical_sites[{best_site['site_id']}]"]))
    pops = state.table("dma_master")["population_est"].dropna()
    pop = nz(dma.get("population_est"))
    if pop is not None and len(pops):
        parts["population"] = float(pop) / float(pops.max())
        ev.append(Evidence("population", f"~{int(pop):,} people served", value=int(pop),
                           fields=[f"dma_master[{dma_id}].population_est"], direction="0"))
    band = temporal.details.get("nrw_band_kl_day") if (temporal is not None and temporal.usable) else None
    if band:
        mid = (band[0] + band[1]) / 2
        parts["nrw"] = clip(mid / R4["nrw_full_kl_day"])
        ev.append(Evidence("nrw_band", f"Estimated loss band {band[0]:.0f}-{band[1]:.0f} kL/day", value=band,
                           direction="0"))
    elif temporal is not None and temporal.usable:
        parts["nrw"] = 0.0
    sla = hydraulic.details.get("sla_min_remaining_h") if hydraulic is not None and hydraulic.status != "error" else None
    if sla is not None:
        parts["sla"] = 1.0 if sla <= 0 else clip(1 - sla / 96.0)
    elif hydraulic is not None and hydraulic.status != "error":
        parts["sla"] = 0.0
    weights = {"critical": R4["w_critical"], "population": R4["w_population"], "nrw": R4["w_nrw"], "sla": R4["w_sla"]}
    used = {k: weights[k] for k in parts}
    tot = sum(used.values()) or 1.0
    score = sum(parts[k] * used[k] for k in parts) / tot
    out.score = float(round(score, 4))
    out.confidence = float(round(0.85 * tot / sum(weights.values()) * (0.9 if loc_src == "DMA centroid" else 1.0), 4))
    out.patterns = ["critical_site_nearby"] if crit >= 0.5 else []
    out.evidence = ev
    out.details = {"components": {k: round(v, 4) for k, v in parts.items()}, "weights_used": used,
                   "location": list(loc), "location_source": loc_src, "critical_sites": near_sites,
                   "nrw_band_kl_day": band, "population": pop, "sla_min_remaining_h": sla}
    return out
