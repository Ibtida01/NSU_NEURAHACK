"""Schema-driven ingest: coerce CSV strings, validate against the JSON schemas, reject + log bad rows.

Known data-pack quirks handled here:
  * data_quality_flags is a pipe-separated string in CSV but an array in the schema
  * work_orders.assignee_role uses the literal string "null"
  * empty lat/lon / dma_id_hint / duplicate_of are nulls
  * ground_truth_tag is kept for offline validation only (stored as _gt_tag; roles never read it)
"""
from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from jsonschema import Draft202012Validator

from .config import ALLOWED_QUALITY_FLAGS, NULL_TOKENS
from .state import EngineState
import math

from .utils import clock_skew_error, iso, log_event, nz, parse_ts, redact

PRIMARY_KEYS = {
    "dma_master": ["dma_id"],
    "dma_metrics": ["dma_id", "ts"],
    "citizen_reports": ["report_id"],
    "work_orders": ["wo_id"],
    "pressure_events": ["event_id"],
    "critical_sites": ["site_id"],
    "crews": ["crew_id"],
    "landmark_gazetteer": ["landmark_id"],
}
DMA_REF_FIELDS = {
    "dma_metrics": "dma_id", "work_orders": "dma_id", "pressure_events": "dma_id",
    "critical_sites": "dma_id", "landmark_gazetteer": "dma_id",
}
TS_FIELDS = {
    "dma_metrics": ["ts"], "citizen_reports": ["ts"], "work_orders": ["opened_at", "closed_at"],
    "pressure_events": ["ts_start", "ts_end"], "crews": ["shift_start", "shift_end"],
}
CLOCK_FIELDS = {  # fields that move the data-driven clock forward
    "dma_metrics": ["ts"], "citizen_reports": ["ts"], "work_orders": ["opened_at", "closed_at"],
    "pressure_events": ["ts_start", "ts_end"],
}


@dataclass
class IngestReport:
    kind: str
    source: str
    accepted: int = 0
    duplicates_ignored: int = 0
    revised: int = 0
    rejected: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "kind": self.kind, "source": self.source, "accepted": self.accepted,
            "duplicates_ignored": self.duplicates_ignored, "revised": self.revised,
            "rejected_count": len(self.rejected), "rejected": self.rejected,
            "warnings": self.warnings,
        }


# --------------------------------------------------------------------------- schemas
class SchemaRegistry:
    def __init__(self, schema_dir: Path):
        self.schema_dir = Path(schema_dir)
        self._cache: dict[str, dict] = {}

    def schema(self, name: str) -> dict:
        if name not in self._cache:
            path = self.schema_dir / f"{name}.schema.json"
            with open(path, encoding="utf-8") as fh:
                self._cache[name] = json.load(fh)
        return self._cache[name]

    def validator(self, name: str) -> Draft202012Validator:
        return Draft202012Validator(self.schema(name))


def _prop_types(prop: dict) -> list[str]:
    t = prop.get("type")
    if t is None:
        return ["enum"] if "enum" in prop else ["string"]
    return t if isinstance(t, list) else [t]


def coerce_row(raw: dict, schema: dict, missing: list[str] | None = None) -> tuple[dict, list[str]]:
    """Turn CSV strings into typed JSON values according to the schema. Returns (record, errors).

    A blank optional field whose schema type does not allow null (e.g. inflow_kl) is left out of the
    record, i.e. treated as "not reported", instead of failing the whole row; its name goes to `missing`.
    Blank required fields are still errors.
    """
    props = schema.get("properties", {})
    required = set(schema.get("required", []))
    out: dict[str, Any] = {}
    errors: list[str] = []
    for key, value in raw.items():
        if key is None:
            errors.append("row has more columns than the header")
            continue
        key = key.strip()
        sval = value.strip() if isinstance(value, str) else value
        prop = props.get(key)
        if prop is None:          # extension / validation-only column, keep as-is
            out[key] = None if (isinstance(sval, str) and sval in NULL_TOKENS) else sval
            continue
        types = _prop_types(prop)
        if sval is None or (isinstance(sval, str) and sval in NULL_TOKENS):
            if "array" in types:
                out[key] = []
            elif key not in required and "null" not in types:
                if missing is not None:
                    missing.append(key)
            else:
                out[key] = None
            continue
        try:
            if "array" in types:
                out[key] = [t.strip() for t in str(sval).split("|") if t.strip()] if isinstance(sval, str) else list(sval)
            elif "integer" in types:
                f = float(sval)
                if not f.is_integer():
                    raise ValueError
                out[key] = int(f)
            elif "number" in types:
                f = float(sval)
                if not math.isfinite(f):
                    raise ValueError
                out[key] = f
            else:
                out[key] = str(sval)
        except (TypeError, ValueError):
            errors.append(f"{key}: expected {'/'.join(t for t in types if t != 'null')}, got {redact(sval)!r}")
            out[key] = sval
            continue
        if prop.get("format") == "date-time" and out[key] is not None:
            try:
                out[key] = iso(parse_ts(out[key]))
            except ValueError as exc:
                errors.append(f"{key}: {exc}")
    for req in schema.get("required", []):
        if out.get(req) is None or out.get(req) == []:
            errors.append(f"{req}: required value missing")
    return out, errors


def _schema_errors(validator: Draft202012Validator, record: dict) -> list[str]:
    msgs = []
    for err in sorted(validator.iter_errors(record), key=lambda e: list(e.path)):
        where = ".".join(str(p) for p in err.path) or "(row)"
        msgs.append(f"{where}: {err.message}")
    return msgs


def read_csv_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


# --------------------------------------------------------------------------- core
def validate_records(kind: str, rows: Iterable[dict], registry: SchemaRegistry,
                     state: EngineState, source: str) -> tuple[list[dict], IngestReport]:
    schema = registry.schema(kind)
    validator = registry.validator(kind)
    report = IngestReport(kind=kind, source=source)
    valid: list[dict] = []
    known_dmas = set(state.dma_ids)
    for i, raw in enumerate(rows, start=2):  # row 1 is the CSV header
        raw = dict(raw)
        missing: list[str] = []
        if all(isinstance(v, str) for v in raw.values() if v is not None):
            rec, errors = coerce_row(raw, schema, missing)
        else:  # already-typed records (API / JSON); still coerce via string round trip
            rec, errors = coerce_row({k: ("" if v is None else ("|".join(v) if isinstance(v, list) else str(v)))
                                      for k, v in raw.items()}, schema, missing)
        if missing and not errors:
            report.warnings.append({"row": i, "warning": f"optional field(s) {missing} blank: treated as not reported"})
        if not errors:
            errors = _schema_errors(validator, rec)
        # semantic checks
        if not errors:
            ref = DMA_REF_FIELDS.get(kind)
            if ref and known_dmas and rec.get(ref) not in known_dmas:
                errors.append(f"{ref}: {rec.get(ref)!r} is not in dma_master")
            if kind == "dma_metrics":
                bad = [f for f in rec.get("data_quality_flags", []) if f not in ALLOWED_QUALITY_FLAGS]
                if bad:
                    errors.append(f"data_quality_flags: unknown flag(s) {bad}")
                if not rec.get("data_quality_flags"):
                    errors.append("data_quality_flags: empty")
            if kind == "citizen_reports":
                hint = rec.get("dma_id_hint")
                if hint and known_dmas and hint not in known_dmas:
                    report.warnings.append({"row": i, "warning": f"dma_id_hint {hint!r} unknown; will be re-mapped"})
                    rec["dma_id_hint"] = None
                lat, lon = rec.get("lat"), rec.get("lon")
                if (lat is None) != (lon is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180)):
                    report.warnings.append({"row": i, "warning": "lat/lon incomplete or out of range; ignored"})
                    rec["lat"], rec["lon"] = None, None
        if not errors:
            for col in CLOCK_FIELDS.get(kind, []):
                if rec.get(col):
                    skew = clock_skew_error(parse_ts(rec[col]), state.clock)
                    if skew:
                        errors.append(f"{col}: {skew}")
            if kind == "work_orders" and rec.get("opened_at") and rec.get("closed_at") and \
                    parse_ts(rec["closed_at"]) < parse_ts(rec["opened_at"]):
                errors.append("closed_at: before opened_at")
        if kind == "dma_metrics" and not errors:
            inflow, nf = rec.get("inflow_kl"), rec.get("night_flow_kl_h")
            if inflow is not None and nf is not None and nf >= inflow / 24.0:
                report.warnings.append({"row": i, "warning": "night_flow >= average hourly inflow (implausible); kept, flagged"})
                rec["_implausible"] = True
        if errors:
            rej = {"source": source, "kind": kind, "row": i, "reasons": errors,
                   "record": {k: redact(v) for k, v in raw.items() if k is not None}}
            report.rejected.append(rej)
            state.rejects.append(rej)
            log_event("ingest.rejected", logging.WARNING, kind=kind, source=source, row=i, reasons=errors)
            continue
        rec["_row"] = i
        valid.append(rec)
    return valid, report


def _to_frame(kind: str, records: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    for col in TS_FIELDS.get(kind, []):
        if col in df.columns:
            df[col] = df[col].map(lambda v: parse_ts(v) if isinstance(v, str) else pd.NaT)
    if kind == "dma_metrics":
        df["data_quality_flags"] = df["data_quality_flags"].map(lambda v: tuple(v) if isinstance(v, (list, tuple)) else ("ok",))
        if "ground_truth_tag" in df.columns:   # validation-only; renamed so no role can use it by accident
            df = df.rename(columns={"ground_truth_tag": "_gt_tag"})
        for c in ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl"):
            if c not in df.columns:
                df[c] = float("nan")
            df[c] = df[c].astype(float)
    return df


def _same_record(a: dict, b: dict, cols: list[str]) -> bool:
    for c in cols:
        va, vb = a.get(c), b.get(c)
        if isinstance(va, float) and isinstance(vb, float) and pd.isna(va) and pd.isna(vb):
            continue
        if va != vb:
            return False
    return True


def ingest_records(state: EngineState, registry: SchemaRegistry, kind: str, rows: Iterable[dict],
                   source: str, extra_cols: dict | None = None) -> IngestReport:
    """Validate and append rows of one entity kind into the state."""
    valid, report = validate_records(kind, rows, registry, state, source)
    if not valid:
        return report
    df_new = _to_frame(kind, valid)
    for k, v in (extra_cols or {}).items():
        df_new[k] = v
    df_new["_source"] = source
    df_new["is_generated"] = df_new.get("is_generated", False)
    existing = state.table(kind)
    pk = PRIMARY_KEYS[kind]
    keep_rows = []
    compare_cols = [c for c in df_new.columns if not c.startswith("_") and c not in ("is_generated",)]
    for _, row in df_new.iterrows():
        rowd = row.to_dict()
        dup = None
        if not existing.empty:
            mask = pd.Series(True, index=existing.index)
            for c in pk:
                mask &= existing[c] == rowd[c]
            if mask.any():
                dup = existing[mask].iloc[-1].to_dict()
        if dup is None and keep_rows:
            for prev in keep_rows:
                if all(prev[c] == rowd[c] for c in pk):
                    dup = prev
        if dup is not None:
            if _same_record(dup, rowd, compare_cols):
                report.duplicates_ignored += 1
                continue
            if kind == "dma_metrics":     # revision of a reading: keep both, latest wins in current view
                report.revised += 1
                state.add_audit("metric_revised", "dma_metrics", f"{rowd['dma_id']}@{iso(rowd['ts'])}", source=source)
            else:
                rej = {"source": source, "kind": kind, "row": rowd.get("_row"),
                       "reasons": [f"duplicate primary key {[rowd[c] for c in pk]} with different content "
                                   f"(use an update file for changes)"], "record": {c: redact(rowd.get(c)) for c in pk}}
                report.rejected.append(rej)
                state.rejects.append(rej)
                log_event("ingest.rejected", logging.WARNING, kind=kind, source=source, reasons=rej["reasons"])
                continue
        rowd["_ingest_seq"] = state.next_seq()
        keep_rows.append(rowd)
    if keep_rows:
        add = pd.DataFrame(keep_rows)
        state.tables[kind] = add if existing.empty else pd.concat([existing, add], ignore_index=True)
        report.accepted = len(keep_rows)
        for col in CLOCK_FIELDS.get(kind, []):
            if col in add.columns:
                state.advance_clock(add[col].dropna().max() if add[col].notna().any() else None)
        state.bump()
    log_event("ingest.accepted", kind=kind, source=source, accepted=report.accepted,
              rejected=len(report.rejected), duplicates=report.duplicates_ignored, revised=report.revised)
    return report


def ingest_csv(state: EngineState, registry: SchemaRegistry, kind: str, path: Path,
               source: str | None = None, extra_cols: dict | None = None) -> IngestReport:
    path = Path(path)
    return ingest_records(state, registry, kind, read_csv_rows(path), source or path.name, extra_cols)


def load_boundaries(state: EngineState, path: Path) -> int:
    with open(path, encoding="utf-8") as fh:
        gj = json.load(fh)
    n = 0
    for feat in gj.get("features", []):
        dma = feat.get("properties", {}).get("dma_id")
        geom = feat.get("geometry", {})
        if dma and geom.get("type") == "Polygon":
            state.boundaries[dma] = geom["coordinates"][0]
            n += 1
    return n


def init_sensors_from_events(state: EngineState) -> None:
    """Seed the sensor-status table from pressure_events (feed_status per sensor)."""
    pe = state.table("pressure_events")
    if pe.empty:
        return
    for _, ev in pe.sort_values("ts_start").iterrows():
        sid = nz(ev.get("sensor_id"))     # may be NaN when the optional column was blank
        if not sid:
            continue
        state.sensors[sid] = {
            "sensor_id": sid, "dma_id": ev["dma_id"],
            "feed_status": nz(ev.get("feed_status")) or "live",
            "last_live_at": None,      # unknown until a feed-status message arrives
            "source": "pressure_events",
        }
