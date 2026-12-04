"""Synthetic baseline history (required by the problem statement, section 12).

For each DMA we generate HISTORY_DAYS of *normal* daily rows before its first real row.
Rules (see docs/DATA_NOTE.md):
  * anchored on the DMA's first real row whose flag is `ok`, so there is no artificial step
    between generated and real data;
  * small weekly pattern (Fri/Sat weekend), +-1% metered noise, +-6% apparent-loss noise,
    +-1.2% night-flow noise; apparent loss stays small and steady; night flow < inflow/24;
  * every generated row has is_generated=True and _source='generated:<version>';
  * real rows are never modified.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import GEN_NOISE, HISTORY_DAYS, HISTORY_GENERATOR_VERSION, HISTORY_SEED, WEEKDAY_FACTOR
from .utils import iso


def generate_history(metrics: pd.DataFrame, dma_ids: list[str], days: int = HISTORY_DAYS,
                     seed: int = HISTORY_SEED) -> list[dict]:
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    real = metrics[~metrics["is_generated"].astype(bool)] if not metrics.empty else metrics
    for dma in sorted(dma_ids):
        r = real[real["dma_id"] == dma].sort_values("ts")
        if r.empty:
            continue
        ok = r[r["data_quality_flags"].map(lambda f: tuple(f) == ("ok",))]
        anchor = (ok if not ok.empty else r).iloc[0]
        m0 = float(anchor["metered_consumption_kl"])
        nf0 = float(anchor["night_flow_kl_h"])
        i0 = anchor["inflow_kl"]
        i0 = float(i0) if pd.notna(i0) else m0 * 1.03
        al0 = i0 - m0
        if al0 <= 0:
            al0 = 0.02 * i0
        dow0 = anchor["ts"].day_of_week
        level = m0 / (1.0 + WEEKDAY_FACTOR[dow0])
        first_day = r["ts"].min().normalize()
        for k in range(days, 0, -1):
            day = first_day - pd.Timedelta(days=k)
            wf = WEEKDAY_FACTOR[day.day_of_week]
            met = level * (1 + wf) * (1 + rng.normal(0, GEN_NOISE["metered"]))
            al = max(0.0, al0 * (1 + rng.normal(0, GEN_NOISE["apparent_loss"])))
            inflow = met + al
            nf = nf0 * (1 + rng.normal(0, GEN_NOISE["night_flow"]))
            nf = min(nf, 0.95 * inflow / 24.0)
            rows.append({
                "dma_id": dma,
                "ts": iso(day),
                "metered_consumption_kl": round(met, 1),
                "night_flow_kl_h": round(nf, 2),
                "inflow_kl": round(inflow, 1),
                "data_quality_flags": ["ok"],
                "_gen_label": "generated_normal",
            })
    return rows


def generator_source() -> str:
    return f"generated:{HISTORY_GENERATOR_VERSION}"
