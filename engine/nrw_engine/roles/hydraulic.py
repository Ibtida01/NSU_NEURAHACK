"""R2 - Hydraulic / stress role.

Hybrid rules + weights over:
  * pressure events (severity, kPa below nominal, ongoing vs recently ended)
  * sensor feed freshness (live / stale / offline) -> confidence, never "zero risk"
  * open work orders (type, priority, age, SLA urgency) and recent repairs
Output: probability-like score that the DMA is under hydraulic stress consistent with loss.
"""
from __future__ import annotations

import math

import pandas as pd

from ..config import MODEL_VERSION, R2
from ..state import EngineState
from ..utils import clip, fmt_duration, hours_between, iso, nz, sigmoid
from .base import Evidence, RoleOutput

ROLE = "hydraulic"
OPEN_STATUSES = {"open", "assigned", "in_progress", "escalated"}


def sensor_confidence(sensor: dict, as_of: pd.Timestamp) -> tuple[float, float | None]:
    """(confidence, staleness_minutes) for one sensor feed."""
    status = sensor.get("feed_status", "live")
    last = sensor.get("last_live_at")
    stale_min = None if last is None else max(0.0, (as_of - last).total_seconds() / 60.0)
    if status == "offline":
        return R2["conf_offline"], stale_min
    if status == "stale":
        m = stale_min if stale_min is not None else 60.0
        return max(R2["stale_floor"], R2["conf_live"] * math.exp(-m / R2["stale_decay_min"])), stale_min
    if last is None:
        return 0.75, None                     # live per last event snapshot, no heartbeat seen
    if stale_min is not None and stale_min > 30:
        return max(R2["stale_floor"], R2["conf_live"] * math.exp(-(stale_min - 30) / R2["stale_decay_min"])), stale_min
    return R2["conf_live"], stale_min


def run(state: EngineState, dma_id: str, as_of: pd.Timestamp) -> RoleOutput:
    out = RoleOutput(role=ROLE, dma_id=dma_id, score=0.12, confidence=0.0, version=MODEL_VERSION)
    ev: list[Evidence] = []
    patterns: list[str] = []

    # ---------------------------------------------------------------- sensors
    sensors = state.sensors_for(dma_id)
    sensor_info = []
    c_p = None
    worst = "live"
    for s in sensors:
        c, stale_min = sensor_confidence(s, as_of)
        sensor_info.append({"sensor_id": s["sensor_id"], "feed_status": s.get("feed_status"),
                            "last_live_at": iso(s.get("last_live_at")), "staleness_min": stale_min,
                            "confidence": round(c, 3)})
        c_p = c if c_p is None else min(c_p, c)
        st = s.get("feed_status", "live")
        if st == "offline" or (st == "stale" and worst == "live"):
            worst = st
        if st in ("stale", "offline"):
            patterns.append(f"sensor_{st}")
            since = iso(s.get("last_live_at"))
            age = f" ({fmt_duration(stale_min)})" if stale_min is not None else ""
            ev.append(Evidence(f"sensor_{st}",
                               f"Pressure feed {s['sensor_id']} {st} since {since}{age}: hydraulic evidence frozen at "
                               f"last live reading",
                               direction="0", fields=[f"pressure_feed_status[{s['sensor_id']}].last_live_at"]))

    # ---------------------------------------------------------------- pressure events
    pe = state.table("pressure_events")
    ps, best_ev = 0.0, None
    if not pe.empty:
        pe = pe[(pe["dma_id"] == dma_id) & (pe["ts_start"] <= as_of)]
        for _, e in pe.iterrows():
            end = nz(e.get("ts_end"))
            if end is None:
                weight, state_txt = 1.0, "ongoing (no end time)"
            else:
                since_end = hours_between(end, as_of)
                if since_end > R2["event_recent_h"]:
                    continue
                weight = math.exp(-max(0.0, since_end) / R2["event_decay_h"])
                state_txt = f"ended {iso(end)}"
            sev = R2["severity"].get(e["severity"], 0.5)
            kpa_f = clip((R2["nominal_kpa"] - float(e["pressure_kpa"])) / R2["kpa_span"])
            strength = (0.7 * sev + 0.3 * kpa_f) * weight
            if strength > ps:
                ps, best_ev = strength, (e, state_txt)
    if best_ev is not None:
        e, state_txt = best_ev
        patterns.append("pressure_event_active" if "ongoing" in state_txt else "pressure_event_recent")
        ev.append(Evidence("pressure_event",
                           f"Pressure event {e['event_id']} ({e['severity']}, {float(e['pressure_kpa']):.0f} kPa) "
                           f"from {iso(e['ts_start'])}, {state_txt}",
                           value=round(ps, 3),
                           fields=[f"pressure_events[{e['event_id']}].severity",
                                   f"pressure_events[{e['event_id']}].pressure_kpa"]))
    # "pressure normal" is only claimed when a live heartbeat was actually received (feed-status message),
    # never inferred from the mere absence of events.
    heartbeat = bool(sensors) and all(s.get("last_live_at") is not None for s in sensors)
    live_normal = heartbeat and worst == "live" and ps < 0.05 and (c_p or 0) >= 0.7
    if live_normal:
        patterns.append("pressure_normal")
        ev.append(Evidence("pressure_normal", "Pressure feed live with no recent low-pressure event",
                           direction="-", fields=[f"pressure_feed_status[{s['sensor_id']}].feed_status" for s in sensors]))

    # ---------------------------------------------------------------- work orders
    wo = state.table("work_orders")
    ws, best_wo, repair = 0.0, None, None
    wo_info = []
    if not wo.empty:
        for _, w in wo[wo["dma_id"] == dma_id].iterrows():
            status = w["status"]
            opened = w["opened_at"]
            if status in OPEN_STATUSES:
                age_d = max(0.0, hours_between(opened, as_of) / 24.0)
                sla_h = nz(w.get("sla_hours_remaining"))
                remaining = None
                if sla_h is not None and state.snapshot_ts is not None:
                    deadline = state.snapshot_ts + pd.Timedelta(hours=float(sla_h))
                    remaining = hours_between(as_of, deadline)
                urgency = 0.0 if remaining is None else (1.0 if remaining <= 0 else clip(1 - remaining / R2["sla_horizon_h"]))
                tw = R2["wo_type_weight"].get(w["type"], 0.3)
                pw = R2["wo_priority"].get(nz(w.get("priority_hint")) or "medium", 0.7)
                agew = clip(age_d / R2["wo_age_full_days"], 0.2, 1.0)
                strength = tw * (0.4 * pw + 0.35 * agew + 0.25 * urgency)
                wo_info.append({"wo_id": w["wo_id"], "type": w["type"], "status": status, "age_days": round(age_d, 1),
                                "sla_remaining_h": None if remaining is None else round(remaining, 1),
                                "urgency": round(urgency, 3), "strength": round(strength, 3)})
                if strength > ws:
                    ws, best_wo = strength, wo_info[-1]
            elif status == "closed":
                closed = nz(w.get("closed_at"))
                if closed is not None and 0 <= hours_between(closed, as_of) <= R2["recent_repair_h"] and nz(w.get("resolution_code")):
                    repair = {"wo_id": w["wo_id"], "closed_at": iso(closed), "resolution_code": w["resolution_code"]}
    if best_wo is not None:
        label = "review category only, not a finding" if best_wo["type"] == "illegal_connection_review" else best_wo["type"]
        rem = best_wo["sla_remaining_h"]
        if rem is None:
            sla_txt = ""
        elif rem <= 0:
            sla_txt = ", SLA breached"
        else:
            sla_txt = ", SLA %.0fh left" % rem
        ev.append(Evidence("open_work_order",
                           f"{best_wo['wo_id']} ({label}) {best_wo['status']} for {best_wo['age_days']:.0f}d{sla_txt}",
                           value=round(ws, 3), fields=[f"work_orders[{best_wo['wo_id']}].opened_at",
                                                       f"work_orders[{best_wo['wo_id']}].sla_hours_remaining"]))
        if best_wo["age_days"] >= 7:
            patterns.append("long_open_work_order")
        if best_wo["sla_remaining_h"] is not None and best_wo["sla_remaining_h"] <= 24:
            patterns.append("sla_at_risk")
    if repair is not None:
        patterns.append("recently_resolved")
        ev.append(Evidence("recent_repair",
                           f"{repair['wo_id']} closed {repair['closed_at']} ({repair['resolution_code']})",
                           direction="-", fields=[f"work_orders[{repair['wo_id']}].resolution_code"]))

    # ---------------------------------------------------------------- score + confidence
    x = R2["map_a"] + R2["b_pressure"] * ps + R2["b_wo"] * ws
    if live_normal:
        x -= 0.6
    if repair is not None and best_wo is None:
        x -= 1.2
    score = sigmoid(x)
    c_w = R2["conf_wo"] if (wo_info or repair) else 0.5
    if c_p is None:
        conf = c_w * 0.6
        ev.append(Evidence("no_sensor", "No pressure sensor on record for this DMA", direction="0"))
    else:
        wp = 3.0 * ps + 0.5
        ww = 2.0 * ws + 0.5
        conf = (c_p * wp + c_w * ww) / (wp + ww)
    out.score = float(score)
    out.confidence = float(round(conf, 4))
    out.status = "degraded" if worst in ("stale", "offline") else "ok"
    out.patterns = patterns or ["no_hydraulic_stress"]
    out.evidence = ev
    frozen = [s["last_live_at"] for s in sensor_info if s["feed_status"] in ("stale", "offline")]
    out.details = {"pressure_strength": round(ps, 4), "wo_strength": round(ws, 4), "pressure_confidence": c_p,
                   "sensors": sensor_info, "work_orders": wo_info, "recent_repair": repair,
                   "frozen_at": min(frozen) if frozen else None, "worst_feed": worst,
                   "sla_min_remaining_h": min([w["sla_remaining_h"] for w in wo_info if w["sla_remaining_h"] is not None],
                                              default=None)}
    return out
