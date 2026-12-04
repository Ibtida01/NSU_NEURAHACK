"""Per-DMA temporal features: each DMA is measured against its OWN robust baseline."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import (BASELINE_GUARD_DAYS, BASELINE_WINDOW_DAYS, CUSUM_H, CUSUM_K, MIN_BASELINE_DAYS,
                     SIGMA_FLOOR_REL)
from .state import EngineState
from .utils import iso, robust_center_scale

METRIC_COLS = ["metered_consumption_kl", "night_flow_kl_h", "inflow_kl"]


@dataclass
class TemporalFeatures:
    dma_id: str
    has_data: bool = False
    obs_ts: pd.Timestamp | None = None
    obs_source: str | None = None
    obs_is_generated: bool = False
    flags: tuple = ("ok",)
    overlay: dict | None = None
    values: dict = field(default_factory=dict)       # current readings + apparent_loss
    baseline: dict = field(default_factory=dict)     # median / sigma per metric
    z: dict = field(default_factory=dict)
    pct: dict = field(default_factory=dict)
    n_baseline: int = 0
    baseline_generated_frac: float = 0.0
    cusum: float = 0.0
    cusum_alarm: bool = False
    drift_onset: pd.Timestamp | None = None
    days_rising: int = 0
    nf_slope_per_day: float = 0.0
    recent: list[dict] = field(default_factory=list)  # last days for evidence / charts
    al_excess_kl: float = float("nan")
    al_excess_ratio: float = float("nan")
    iforest_score: float | None = None
    iforest_outlier: bool = False
    baseline_matrix: np.ndarray | None = None
    current_vector: np.ndarray | None = None


def daily_series(metrics: pd.DataFrame, dma_id: str, as_of: pd.Timestamp | None) -> pd.DataFrame:
    """One row per calendar day (latest observation of that day), up to as_of."""
    m = metrics[metrics["dma_id"] == dma_id]
    if as_of is not None:
        m = m[m["ts"] <= as_of]
    if m.empty:
        return m
    m = m.sort_values(["ts", "_ingest_seq"]).copy()
    m["day"] = m["ts"].dt.normalize()
    m = m.drop_duplicates("day", keep="last").reset_index(drop=True)
    m["apparent_loss_kl"] = m["inflow_kl"] - m["metered_consumption_kl"]
    return m


def _is_clean(flags) -> bool:
    return tuple(flags) == ("ok",)


def compute_temporal_features(state: EngineState, dma_id: str, as_of: pd.Timestamp | None,
                              metrics: pd.DataFrame | None = None) -> TemporalFeatures:
    metrics = state.current_metrics() if metrics is None else metrics
    f = TemporalFeatures(dma_id=dma_id)
    if metrics.empty:
        return f
    s = daily_series(metrics, dma_id, as_of)
    if s.empty:
        return f
    f.has_data = True
    cur = s.iloc[-1]
    f.obs_ts = cur["ts"]
    f.obs_source = cur.get("_source")
    f.obs_is_generated = bool(cur.get("is_generated", False))
    f.flags = tuple(cur["data_quality_flags"])
    f.overlay = state.active_overlay(dma_id, cur["ts"])
    if f.overlay:
        f.flags = tuple(sorted(set(f.flags) - {"ok"} | set(f.overlay["flags"]))) or ("ok",)
    for c in METRIC_COLS + ["apparent_loss_kl"]:
        f.values[c] = float(cur[c]) if pd.notna(cur[c]) else float("nan")

    # ---------------------------------------------------------------- baseline window
    cur_day = cur["day"]
    hi = cur_day - pd.Timedelta(days=BASELINE_GUARD_DAYS - 1)     # exclusive: today + guard days left out
    lo = hi - pd.Timedelta(days=BASELINE_WINDOW_DAYS)
    clean = s[s["data_quality_flags"].map(_is_clean)]
    base = clean[(clean["day"] >= lo) & (clean["day"] < hi)]
    if len(base) < 7:   # short history: fall back to every clean day before today
        base = clean[clean["day"] < cur_day]
    f.n_baseline = int(len(base))
    if f.n_baseline > 0:
        f.baseline_generated_frac = float(base["is_generated"].astype(bool).mean())
    if f.n_baseline < MIN_BASELINE_DAYS:
        return f

    for c in METRIC_COLS:
        med, sig = robust_center_scale(base[c].to_numpy(), SIGMA_FLOOR_REL[c])
        f.baseline[c] = {"median": med, "sigma": sig}
    inflow_med = f.baseline["inflow_kl"]["median"]
    al_med, al_sig = robust_center_scale(base["apparent_loss_kl"].to_numpy(), 0.0, abs_floor=1.0)
    if not np.isnan(inflow_med):
        al_sig = max(al_sig, 0.01 * inflow_med)
    f.baseline["apparent_loss_kl"] = {"median": al_med, "sigma": al_sig}

    for c in METRIC_COLS + ["apparent_loss_kl"]:
        v, b = f.values[c], f.baseline[c]
        if np.isnan(v) or np.isnan(b["median"]):
            f.z[c], f.pct[c] = float("nan"), float("nan")
            continue
        f.z[c] = (v - b["median"]) / b["sigma"]
        f.pct[c] = (v - b["median"]) / b["median"] if abs(b["median"]) > 1e-9 else float("nan")
    if not np.isnan(f.values["apparent_loss_kl"]) and not np.isnan(inflow_med):
        f.al_excess_kl = f.values["apparent_loss_kl"] - al_med
        f.al_excess_ratio = f.al_excess_kl / inflow_med

    # ---------------------------------------------------------------- drift (CUSUM on night flow)
    nf_b = f.baseline["night_flow_kl_h"]
    recent = s[s["day"] >= hi - pd.Timedelta(days=1)]
    recent = recent[recent["data_quality_flags"].map(lambda fl: "stale" not in fl)]
    S, onset, alarm = 0.0, None, False
    for _, row in recent.iterrows():
        zt = (row["night_flow_kl_h"] - nf_b["median"]) / nf_b["sigma"]
        prev = S
        S = max(0.0, S + zt - CUSUM_K)
        if prev == 0.0 and S > 0:
            onset = row["ts"]
        if S == 0.0:
            onset = None
        if S >= CUSUM_H:
            alarm = True
    f.cusum, f.cusum_alarm, f.drift_onset = float(S), alarm and S > 0, onset

    last7 = s[s["day"] > cur_day - pd.Timedelta(days=7)]
    if len(last7) >= 3:
        x = (last7["day"] - last7["day"].min()).dt.days.to_numpy(dtype=float)
        f.nf_slope_per_day = float(np.polyfit(x, last7["night_flow_kl_h"].to_numpy(dtype=float), 1)[0])
    nfs = s["night_flow_kl_h"].to_numpy(dtype=float)
    k = 0
    for i in range(len(nfs) - 1, 0, -1):
        if nfs[i] > nfs[i - 1]:
            k += 1
        else:
            break
    f.days_rising = k

    tail = s.tail(7)
    f.recent = [{
        "ts": iso(r["ts"]), "night_flow_kl_h": r["night_flow_kl_h"],
        "metered_consumption_kl": r["metered_consumption_kl"], "inflow_kl": r["inflow_kl"],
        "apparent_loss_kl": r["apparent_loss_kl"], "flags": list(r["data_quality_flags"]),
        "is_generated": bool(r.get("is_generated", False)),
    } for _, r in tail.iterrows()]

    # matrix for the IsolationForest second opinion (standardised against the same baseline)
    def zrow(row):
        out = []
        for c in ["night_flow_kl_h", "metered_consumption_kl", "inflow_kl", "apparent_loss_kl"]:
            b = f.baseline[c]
            v = row[c]
            out.append(0.0 if pd.isna(v) else (v - b["median"]) / b["sigma"])
        return out
    f.baseline_matrix = np.array([zrow(r) for _, r in base.iterrows()], dtype=float)
    f.current_vector = np.array(zrow(cur), dtype=float)
    return f
