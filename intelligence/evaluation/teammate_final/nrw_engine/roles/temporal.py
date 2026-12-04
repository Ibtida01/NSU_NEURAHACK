"""R1 - Temporal / NRW anomaly role.

Signals (all relative to the DMA's own robust 28-day baseline):
  * night-flow uplift (robust z + % change) and slow drift (CUSUM)
  * apparent-loss widening (inflow - metered)
  * signature rules that separate physical loss from look-alikes:
        billing artifact : metered up, inflow flat, apparent loss collapses / negative
        demand surge     : metered and inflow up together, night flow flat
  * IsolationForest second opinion on the 4-D standardised vector
Output: probability-like score of a *physical* loss needing field investigation.
"""
from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd

from ..config import MODEL_VERSION, NIGHT_DAY_FACTOR_H, R1
from ..features import TemporalFeatures
from ..utils import clip, fmt_duration, hours_between, iso, sigmoid
from .base import Evidence, RoleOutput

ROLE = "temporal"


def _ref(f: TemporalFeatures, col: str) -> str:
    return f"dma_metrics[{f.dma_id}@{iso(f.obs_ts)}].{col}"


_IF_CACHE: dict = {}


def _iforest(f: TemporalFeatures) -> tuple[float | None, bool]:
    """Second opinion: is today more isolated than every baseline day? (model cached per baseline)."""
    if f.baseline_matrix is None or len(f.baseline_matrix) < 10:
        return None, False
    from sklearn.ensemble import IsolationForest
    X = np.round(np.nan_to_num(f.baseline_matrix), 6)
    x = np.nan_to_num(f.current_vector).reshape(1, -1)
    key = (f.dma_id, X.shape, hash(X.tobytes()))
    if key not in _IF_CACHE:
        if len(_IF_CACHE) > 512:
            _IF_CACHE.clear()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = IsolationForest(n_estimators=R1["iforest_trees"], random_state=0, contamination="auto")
            model.fit(X)
            _IF_CACHE[key] = (model, float(model.score_samples(X).min()))
    model, base_min = _IF_CACHE[key]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cur = float(model.score_samples(x)[0])
    return cur, bool(cur < base_min - 0.02)


def run(f: TemporalFeatures, as_of: pd.Timestamp, use_iforest: bool = True) -> RoleOutput:
    out = RoleOutput(role=ROLE, dma_id=f.dma_id, score=0.12, confidence=0.0, version=MODEL_VERSION)
    if not f.has_data:
        out.status = "missing"
        out.evidence.append(Evidence("no_metrics", "No DMA metrics ingested for this DMA", direction="0"))
        return out
    if f.n_baseline < 3 or not f.baseline:
        out.status = "degraded"
        out.confidence = 0.15
        out.evidence.append(Evidence("insufficient_baseline",
                                     f"Only {f.n_baseline} clean baseline day(s); temporal role cannot judge change",
                                     direction="0"))
        return out

    z, pct, v, b = f.z, f.pct, f.values, f.baseline
    flags = set(f.flags)
    nan = lambda x: x is None or (isinstance(x, float) and math.isnan(x))  # noqa: E731
    nf_z, nf_pct = z.get("night_flow_kl_h", float("nan")), pct.get("night_flow_kl_h", float("nan"))
    met_z, met_pct = z.get("metered_consumption_kl", float("nan")), pct.get("metered_consumption_kl", float("nan"))
    inf_z, inf_pct = z.get("inflow_kl", float("nan")), pct.get("inflow_kl", float("nan"))
    al_z = z.get("apparent_loss_kl", float("nan"))
    al, al_ratio = v.get("apparent_loss_kl", float("nan")), f.al_excess_ratio
    has_inflow = not nan(v.get("inflow_kl"))

    nf_up = (not nan(nf_z)) and nf_z >= R1["nf_up_z"] and nf_pct >= R1["nf_up_pct"]
    nf_drift = f.cusum_alarm and (not nan(nf_pct)) and nf_pct >= R1["nf_drift_pct"]
    al_up = has_inflow and (not nan(al_z)) and al_z >= R1["al_up_z"] and al_ratio >= R1["al_up_ratio"]
    al_drop = has_inflow and ((al < 0) or ((not nan(al_z)) and al_z <= R1["al_drop_z"] and al_ratio <= R1["al_drop_ratio"]))
    met_up = (not nan(met_z)) and met_z >= R1["met_up_z"] and met_pct >= R1["met_up_pct"]
    inf_up = has_inflow and (not nan(inf_z)) and inf_z >= R1["inf_up_z"] and inf_pct >= R1["inf_up_pct"]
    inf_flat = has_inflow and (not nan(inf_pct)) and abs(inf_pct) < R1["inf_flat_pct"]

    sig_artifact = met_up and inf_flat and al_drop
    flag_artifact = "billing_batch" in flags
    billing_artifact = sig_artifact or flag_artifact
    demand_surge = met_up and inf_up and not billing_artifact

    patterns: list[str] = []
    ev: list[Evidence] = []

    # ---------------------------------------------------------------- strengths
    nf_strength = 0.0
    if not nan(nf_z) and nf_z >= 2.0:
        nf_strength = clip((nf_pct - 0.03) / (R1["nf_full_pct"] - 0.03), 0.0, R1["strength_cap"])
    al_strength = 0.0
    if al_up or (has_inflow and not nan(al_z) and al_z >= 2.0 and not billing_artifact):
        al_strength = clip((al_ratio - 0.01) / (R1["al_full_ratio"] - 0.01), 0.0, R1["strength_cap"])
    if billing_artifact:
        al_strength = 0.0
    drift_strength = 1.0 if nf_drift else 0.0
    strength = R1["w_nf"] * nf_strength + R1["w_al"] * al_strength + R1["w_drift"] * drift_strength

    if nf_up or nf_drift:
        patterns.append("night_flow_uplift")
        ev.append(Evidence(
            "night_flow_uplift",
            f"Night flow {v['night_flow_kl_h']:.1f} kL/h is {nf_pct * 100:+.0f}% vs {f.n_baseline}d baseline "
            f"{b['night_flow_kl_h']['median']:.1f} kL/h (robust z={nf_z:.1f})",
            value=round(nf_pct, 4), fields=[_ref(f, "night_flow_kl_h")]))
    if nf_drift:
        patterns.append("night_flow_drift")
        since = f" since {iso(f.drift_onset)[:10]}" if f.drift_onset is not None else ""
        ev.append(Evidence("night_flow_drift",
                           f"Sustained night-flow drift (CUSUM={f.cusum:.1f} > {4.0:.0f}){since}; "
                           f"rising {f.days_rising} day(s) in a row",
                           value=round(f.cusum, 2), fields=[_ref(f, "night_flow_kl_h")]))
    if al_up and not billing_artifact:
        patterns.append("apparent_loss_rise")
        ev.append(Evidence(
            "apparent_loss_rise",
            f"Apparent loss (inflow - metered) {al:.0f} kL/day vs baseline "
            f"{b['apparent_loss_kl']['median']:.0f} (+{f.al_excess_kl:.0f} kL/day, {al_ratio * 100:.1f}% of inflow)",
            value=round(f.al_excess_kl, 1), fields=[_ref(f, "inflow_kl"), _ref(f, "metered_consumption_kl")]))

    # apparent loss that moves with night flow, even below its own alarm threshold, corroborates it
    al_support = has_inflow and not billing_artifact and (not nan(al_z)) and al_z >= 2.0 and al_ratio >= 0.015
    physical = ("night_flow_uplift" in patterns and ("apparent_loss_rise" in patterns or al_support)) or \
               (nf_up and nf_pct >= 0.15) or (al_up and al_ratio >= 0.10 and not billing_artifact)
    if physical:
        patterns.append("physical_loss_suspected")
    elif ("night_flow_uplift" in patterns) or ("apparent_loss_rise" in patterns):
        patterns.append("unusual_pattern")
        only = "night flow up without apparent-loss change" if "night_flow_uplift" in patterns else \
               "apparent loss up without night-flow change (possible metering / billing lag)"
        ev.append(Evidence("single_signal", f"Unusual pattern: {only}; needs verification",
                           direction="0"))

    if billing_artifact:
        patterns.append("billing_artifact")
        art_conf = 0.95 if (sig_artifact and flag_artifact) else (0.8 if sig_artifact else 0.6)
        txt = (f"Metered consumption {met_pct * 100:+.0f}% but inflow {inf_pct * 100:+.1f}% (flat): apparent loss "
               f"{al:.0f} kL/day") if (has_inflow and not nan(met_pct) and not nan(inf_pct)) else "Billing batch flagged"
        txt += " - billing-batch signature (data artifact, not a physical loss)"
        if flag_artifact:
            txt += "; row flagged billing_batch"
        ev.append(Evidence("billing_artifact", txt, value=art_conf, direction="-",
                           fields=[_ref(f, "metered_consumption_kl"), _ref(f, "inflow_kl"), _ref(f, "data_quality_flags")]))
        out.details["artifact_confidence"] = art_conf
    if demand_surge:
        patterns.append("demand_surge")
        stable = (not nan(al_ratio)) and abs(al_ratio) < R1["al_up_ratio"]
        ev.append(Evidence(
            "demand_surge",
            f"Metered {met_pct * 100:+.0f}% and inflow {inf_pct * 100:+.0f}% rose together "
            f"({'apparent loss stable' if stable else 'apparent loss also up'}) - demand surge "
            f"(e.g. heat), not a loss by itself",
            value=round(met_pct, 4), direction="0",
            fields=[_ref(f, "metered_consumption_kl"), _ref(f, "inflow_kl")]))
    if demand_surge and physical:
        patterns.append("multi_cause")

    # ---------------------------------------------------------------- IsolationForest second opinion
    if use_iforest:
        f.iforest_score, f.iforest_outlier = _iforest(f)
        out.details["iforest_score"] = f.iforest_score
        out.details["iforest_outlier"] = f.iforest_outlier
        if f.iforest_outlier and not patterns:
            patterns.append("unusual_pattern")
            strength = max(strength, 0.25)
            ev.append(Evidence("multivariate_outlier",
                               "Multivariate outlier vs baseline (IsolationForest) that matches no known signature; "
                               "needs verification", direction="0"))

    if not patterns:
        patterns.append("normal")
        ev.append(Evidence("flat_metrics",
                           f"Night flow {nf_pct * 100:+.1f}% and apparent loss "
                           f"{(al_ratio * 100 if not nan(al_ratio) else 0):+.1f}% of inflow vs baseline: within normal range",
                           direction="-", fields=[_ref(f, "night_flow_kl_h")]))

    score = min(R1["score_cap"], sigmoid(R1["map_a"] + R1["map_b"] * strength))

    # ---------------------------------------------------------------- confidence
    c = 0.9
    nb = f.n_baseline
    c *= 1.0 if nb >= 21 else (0.8 if nb >= 7 else 0.55)
    if f.baseline_generated_frac > 0.9:
        c *= 0.8      # baseline almost entirely synthetic: be modest
    elif f.baseline_generated_frac > 0.5:
        c *= 0.9
    degraded_reasons = []
    if "stale" in flags:
        c *= 0.45
        degraded_reasons.append("stale")
    if "estimated" in flags:
        c *= 0.7
        degraded_reasons.append("estimated")
    if "interpolated" in flags:
        c *= 0.8
        degraded_reasons.append("interpolated")
    if billing_artifact:
        c *= 0.75   # consumption field unreliable for leak judgement on this day
    if not has_inflow:
        c *= 0.8
        degraded_reasons.append("no_inflow")
    age_h = max(0.0, hours_between(f.obs_ts, as_of)) if as_of is not None else 0.0
    if age_h > 96:
        c *= 0.5
        degraded_reasons.append("old_observation")
    elif age_h > 48:
        c *= 0.85
    if use_iforest and f.iforest_score is not None and "physical_loss_suspected" in patterns and not f.iforest_outlier:
        c *= 0.9
    out.status = "degraded" if degraded_reasons else "ok"

    if degraded_reasons:
        ov = f.overlay
        when = f" (flags applied {iso(ov['applied_at'])})" if ov else ""
        ev.append(Evidence("data_quality",
                           f"Latest reading {iso(f.obs_ts)} is {'/'.join(degraded_reasons)}{when}; "
                           f"observation age {fmt_duration(age_h * 60)}",
                           direction="0", fields=[_ref(f, "data_quality_flags")]))
    ev.append(Evidence("baseline",
                       f"Baseline: {nb} clean days ({f.baseline_generated_frac * 100:.0f}% generated, labelled)",
                       direction="0"))

    # ---------------------------------------------------------------- NRW band estimate
    band = None
    if "physical_loss_suspected" in patterns or "apparent_loss_rise" in patterns or "night_flow_uplift" in patterns:
        ests = []
        if has_inflow and not nan(f.al_excess_kl) and f.al_excess_kl > 0 and not billing_artifact:
            ests.append(f.al_excess_kl)
        nf_excess = v["night_flow_kl_h"] - b["night_flow_kl_h"]["median"]
        if nf_excess > 0:
            ests.append(nf_excess * NIGHT_DAY_FACTOR_H)
        if ests:
            sig = b["apparent_loss_kl"]["sigma"]
            band = [max(0.0, round(min(ests) - sig)), round(max(ests) + sig)]
            out.details["nrw_methods"] = {"apparent_loss_kl_day": round(ests[0], 1) if has_inflow else None,
                                          "night_flow_x_ndf_kl_day": round(nf_excess * NIGHT_DAY_FACTOR_H, 1)}

    out.score = float(score)
    out.confidence = float(round(c, 4))
    out.patterns = patterns
    out.evidence = ev
    out.details.update({
        "strength": round(strength, 4), "nf_strength": round(nf_strength, 4), "al_strength": round(al_strength, 4),
        "drift_strength": drift_strength, "obs_ts": iso(f.obs_ts), "obs_age_h": round(age_h, 2),
        "flags": sorted(flags), "n_baseline": nb, "baseline_generated_frac": round(f.baseline_generated_frac, 3),
        "z": {k: (None if nan(x) else round(x, 3)) for k, x in z.items()},
        "pct": {k: (None if nan(x) else round(x, 4)) for k, x in pct.items()},
        "values": v, "baseline": b, "al_excess_kl": f.al_excess_kl, "al_excess_ratio": al_ratio,
        "cusum": round(f.cusum, 3), "cusum_alarm": f.cusum_alarm, "drift_onset": iso(f.drift_onset),
        "nrw_band_kl_day": band, "recent": f.recent, "degraded_reasons": degraded_reasons,
        "billing_artifact": billing_artifact, "demand_surge": demand_surge,
    })
    return out
