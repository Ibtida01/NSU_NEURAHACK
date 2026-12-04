"""In-memory engine state: every entity table plus provenance, overlays and audit trail.

The backend can persist any of this; the engine itself only needs it in memory.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .utils import iso

ENTITY_KINDS = [
    "dma_master", "dma_metrics", "citizen_reports", "work_orders", "pressure_events",
    "critical_sites", "crews", "landmark_gazetteer",
]


@dataclass
class EngineState:
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    boundaries: dict[str, list] = field(default_factory=dict)      # dma_id -> GeoJSON outer ring
    sensors: dict[str, dict] = field(default_factory=dict)         # sensor_id -> status record
    quality_overlays: list[dict] = field(default_factory=list)     # flag-only overlays (scenario C)
    audit: list[dict] = field(default_factory=list)
    rejects: list[dict] = field(default_factory=list)
    global_ingest_status: str = "ok"
    clock: pd.Timestamp | None = None        # data-driven "now" (max observed timestamp)
    snapshot_ts: pd.Timestamp | None = None  # when the baseline snapshot (SLA hours etc.) was taken
    version: int = 0
    seq: int = 0

    # ------------------------------------------------------------------ helpers
    def table(self, kind: str) -> pd.DataFrame:
        return self.tables.get(kind, pd.DataFrame())

    def next_seq(self) -> int:
        self.seq += 1
        return self.seq

    def bump(self) -> None:
        self.version += 1

    def advance_clock(self, ts: pd.Timestamp | None) -> None:
        if ts is None or pd.isna(ts):
            return
        if self.clock is None or ts > self.clock:
            self.clock = ts

    def add_audit(self, event: str, entity: str, entity_id: str, **details: Any) -> dict:
        rec = {
            "audit_id": f"AUD-{len(self.audit) + 1:05d}",
            "event": event,
            "entity": entity,
            "entity_id": entity_id,
            "at": iso(self.clock),
            "state_version": self.version,
            **details,
        }
        self.audit.append(rec)
        return rec

    @property
    def dma_ids(self) -> list[str]:
        m = self.table("dma_master")
        return list(m["dma_id"]) if not m.empty else []

    def dma_row(self, dma_id: str) -> dict:
        m = self.table("dma_master")
        rows = m[m["dma_id"] == dma_id]
        return rows.iloc[0].to_dict() if not rows.empty else {}

    def zone_of(self, dma_id: str) -> str | None:
        return self.dma_row(dma_id).get("zone_code")

    def current_metrics(self) -> pd.DataFrame:
        """One row per (dma_id, ts): the latest ingested revision."""
        m = self.table("dma_metrics")
        if m.empty:
            return m
        return (m.sort_values(["_ingest_seq"])
                 .drop_duplicates(["dma_id", "ts"], keep="last")
                 .sort_values(["dma_id", "ts"])
                 .reset_index(drop=True))

    def active_overlay(self, dma_id: str, obs_ts: pd.Timestamp) -> dict | None:
        """Latest flag-only overlay that applies to the observation at obs_ts.

        An overlay applies to the last known reading at the time it was issued; a newer
        observation (obs_ts after the overlay) supersedes it.
        """
        best = None
        for ov in self.quality_overlays:
            if ov["dma_id"] != dma_id:
                continue
            if ov["applied_at"] < obs_ts:
                continue
            if self.clock is not None and ov["applied_at"] > self.clock:
                continue
            if best is None or ov["applied_at"] > best["applied_at"]:
                best = ov
        return best

    def sensors_for(self, dma_id: str) -> list[dict]:
        return [s for s in self.sensors.values() if s.get("dma_id") == dma_id]
