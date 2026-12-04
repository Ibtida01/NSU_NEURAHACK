"""Central configuration: every threshold and weight the engine uses lives here.

Nothing in the roles or the fusion layer hard-codes a number that is not named
below, so the policy can be reviewed (and versioned) in one place.
"""
from __future__ import annotations

import os
from pathlib import Path

POLICY_VERSION = "fusion-policy-1.0.0"
MODEL_VERSION = "roles-1.0.0"
HISTORY_GENERATOR_VERSION = "baseline-gen-1.0.0"

ENGINE_ROOT = Path(__file__).resolve().parent.parent


def default_data_dir() -> Path:
    """Data pack location: $NRW_DATA_DIR, else ../Data_Pack, else ../Data."""
    env = os.environ.get("NRW_DATA_DIR")
    if env:
        return Path(env)
    for name in ("Data_Pack", "Data"):
        p = ENGINE_ROOT.parent / name
        if p.exists():
            return p
    return ENGINE_ROOT.parent / "Data"


# --------------------------------------------------------------------------- ingest
ALLOWED_QUALITY_FLAGS = {"ok", "estimated", "stale", "interpolated", "billing_batch"}
NULL_TOKENS = {"", "null", "NULL", "None", "none", "NaN", "nan"}

# --------------------------------------------------------------------------- history
# A timestamp this far ahead of the data clock (or any time after the wall clock) is treated as a
# clock error and rejected, so one bad row cannot make every other DMA look stale.
MAX_CLOCK_JUMP_H = 7 * 24
WALL_CLOCK_TOLERANCE_H = 1

HISTORY_DAYS = 35            # generated days before the first real row of each DMA
HISTORY_SEED = 20251201
# Bangladesh weekend is Fri/Sat; consumption is slightly higher then.
WEEKDAY_FACTOR = {0: -0.005, 1: -0.005, 2: -0.005, 3: 0.0, 4: 0.015, 5: 0.005, 6: -0.005}
GEN_NOISE = {"metered": 0.010, "apparent_loss": 0.06, "night_flow": 0.012}

# --------------------------------------------------------------------------- features
BASELINE_WINDOW_DAYS = 28     # look-back for the baseline ("28d baseline")
BASELINE_GUARD_DAYS = 3       # most recent days excluded so slow drifts are not absorbed
MIN_BASELINE_DAYS = 3
SIGMA_FLOOR_REL = {"night_flow_kl_h": 0.015, "metered_consumption_kl": 0.01, "inflow_kl": 0.01}
CUSUM_K = 0.5
CUSUM_H = 4.0
NIGHT_DAY_FACTOR_H = 20.0     # hours/day used to turn excess night flow into kL/day (FAVAD-style NDF)

# --------------------------------------------------------------------------- R1 temporal
R1 = {
    "nf_up_z": 3.0, "nf_up_pct": 0.06,
    "nf_drift_pct": 0.05,
    "al_up_z": 3.0, "al_up_ratio": 0.02,
    "al_drop_z": -3.0, "al_drop_ratio": -0.05,
    "met_up_z": 3.0, "met_up_pct": 0.05,
    "inf_up_z": 3.0, "inf_up_pct": 0.05,
    "inf_flat_pct": 0.03,
    # strength -> probability mapping: s = sigmoid(a + b * strength)
    "map_a": -3.0, "map_b": 6.0,
    "w_nf": 0.55, "w_al": 0.35, "w_drift": 0.10,
    "nf_full_pct": 0.20, "al_full_ratio": 0.07,
    "strength_cap": 1.5,      # very large anomalies may exceed the "full" level (up to 1.5x)
    "score_cap": 0.99,        # no single role may claim certainty
    "iforest_trees": 64,
}

# --------------------------------------------------------------------------- R2 hydraulic
R2 = {
    "severity": {"low": 0.35, "medium": 0.65, "high": 0.90},
    "nominal_kpa": 200.0, "kpa_span": 100.0,
    "event_recent_h": 24.0, "event_decay_h": 12.0,
    "wo_type_weight": {"suspected_leak": 1.0, "pressure_survey": 0.6,
                       "meter_audit": 0.25, "illegal_connection_review": 0.25},
    "wo_priority": {"low": 0.4, "medium": 0.7, "high": 1.0},
    "wo_age_full_days": 14.0,
    "sla_horizon_h": 96.0,
    "map_a": -2.2, "b_pressure": 3.0, "b_wo": 2.0,
    "conf_live": 0.9, "conf_wo": 0.8, "stale_decay_min": 90.0, "stale_floor": 0.15,
    "conf_offline": 0.05,
    "recent_repair_h": 72.0,
}

# --------------------------------------------------------------------------- R3 reports
R3 = {
    "channel_weight": {"call_center": 1.0, "ward_booth": 1.0, "app": 0.85, "social": 0.45},
    "vague_factor": 0.5,
    "window_h": 72.0, "decay_h": 12.0,
    "near_dup_cosine": 0.55, "near_dup_window_h": 3.0,
    "social_group_window_min": 60.0,
    "incident_window_h": 6.0,
    "eff_scale": 2.0,
    "burst_min_raw": 5, "burst_window_min": 60.0, "burst_dup_ratio": 0.5,
    "resolved_discount": 0.2,
    "geo_centroid_max_m": 1200.0,
}

# --------------------------------------------------------------------------- R4 impact
R4 = {
    "site_weight": {"hospital": 1.0, "clinic": 0.85, "school": 0.6, "other": 0.3},
    "near_m": 400.0, "mid_m": 1000.0,
    "w_critical": 0.35, "w_population": 0.25, "w_nrw": 0.25, "w_sla": 0.15,
    "nrw_full_kl_day": 150.0,
}

# --------------------------------------------------------------------------- fusion
FUSION = {
    "prior": 0.12,
    "role_weight": {"temporal": 0.6, "hydraulic": 0.4, "reports": 0.35},
    "impact_floor": 0.55,          # priority = p_loss * (impact_floor + (1-impact_floor) * impact)
    "conflict_min_evidence": 0.3,  # |log-odds| needed on both sides to call it a conflict
    "conf_high": 0.70, "conf_medium": 0.45,
    "cap_degraded": 0.44,          # stale / missing data => never above "low"
    "cap_conflict": 0.60,          # reports vs meters => at most "medium"
    "cap_report_only_priority": 0.55,
    "cap_artifact_priority": 0.25,
}

BANNED_WORDS = ["theft", "thief", "steal", "stolen", "illegal", "fraud", "criminal",
                "চুরি", "চোর", "অবৈধ", "জালিয়াতি"]
