"""Ingest: parse CSV/JSON -> coerce types from the schema -> validate -> store, or reject + log.

This is input hygiene only. No interpretation of the data happens here.
"""
import csv
import io
import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from . import cases, config, db
from .obs import INGEST_ROWS, event

# entity -> key columns (records table primary key). work_orders live in the cases table.
KEYS = {
    "dma_master": ["dma_id"],
    "dma_metrics": ["dma_id", "ts"],
    "citizen_reports": ["report_id"],
    "work_orders": ["wo_id"],
    "pressure_events": ["event_id"],
    "critical_sites": ["site_id"],
    "crews": ["crew_id"],
    "landmark_gazetteer": ["landmark_id"],
}
JSON_ENTITIES = {"pressure_feed_status", "work_order_update"}
ENTITIES = set(KEYS) | JSON_ENTITIES

STARTER_FILES = [  # load order matters: dma_master first (DMA reference check)
    ("dma_master", "dma_master.csv"), ("dma_metrics", "dma_metrics.csv"),
    ("citizen_reports", "citizen_reports.csv"), ("work_orders", "work_orders.csv"),
    ("pressure_events", "pressure_events.csv"), ("critical_sites", "critical_sites.csv"),
    ("crews", "crews.csv"), ("landmark_gazetteer", "landmark_gazetteer.csv"),
]


@lru_cache
def schema(entity: str) -> dict:
    return json.loads((config.DATA_DIR / "schemas" / f"{entity}.schema.json").read_text())


@lru_cache
def validator(entity: str) -> Draft202012Validator:
    return Draft202012Validator(schema(entity))


def known_dmas() -> set[str]:
    return {r["dma_id"] for r in db.get_records("dma_master")}


def coerce(row: dict, props: dict) -> dict:
    """CSV strings -> schema types. Empty and literal 'null' become missing. Bad values stay strings so validation fails."""
    out = {}
    for k, v in row.items():
        if k is None:
            continue
        v = v.strip() if isinstance(v, str) else v
        if v in ("", "null", None):
            continue
        spec = props.get(k, {})
        types = spec.get("type", [])
        types = types if isinstance(types, list) else [types]
        if "array" in types and isinstance(v, str):
            v = v.split("|")
        elif "integer" in types:
            try:
                v = int(v)
            except ValueError:
                pass
        elif "number" in types:
            try:
                v = float(v)
            except ValueError:
                pass
        out[k] = v
    return out


def _bad_time(value) -> bool:
    try:
        datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return False
    except ValueError:
        return True


def check(entity: str, rec: dict, dmas: set[str]) -> list[str]:
    errors = [f"{'.'.join(map(str, e.path)) or 'row'}: {e.message}" for e in validator(entity).iter_errors(rec)]
    props = schema(entity).get("properties", {})
    for field, spec in props.items():
        if spec.get("format") == "date-time" and field in rec and _bad_time(rec[field]):
            errors.append(f"{field}: invalid timestamp '{rec[field]}'")
    if entity != "dma_master" and "dma_id" in rec and rec["dma_id"] not in dmas:
        errors.append(f"dma_id: unknown DMA '{rec['dma_id']}'")
    return errors


def _reject(entity, source, row_number, reasons, raw):
    db.q("INSERT INTO rejects (entity, source, row_number, reasons, raw, ts) VALUES (?,?,?,?,?,?)",
         (entity, source, row_number, json.dumps(reasons), json.dumps(raw, ensure_ascii=False), db.now()))
    INGEST_ROWS.labels(entity, "rejected").inc()
    event("ingest_rejected", entity=entity, source=source, row=row_number, reasons=reasons)


def ingest_rows(entity: str, rows: list[dict], source: str, generated=False) -> dict:
    """Validate + store rows of one entity. Returns {"accepted": n, "rejected": n}."""
    props = schema(entity).get("properties", {})
    dmas = known_dmas()
    accepted = rejected = 0
    for i, raw in enumerate(rows, start=2):  # row 1 is the CSV header
        rec = coerce(raw, props)
        if generated:
            rec.pop("is_generated", None)
        errors = check(entity, rec, dmas)
        if errors:
            _reject(entity, source, i, errors, raw)
            rejected += 1
            continue
        if entity == "dma_master":
            dmas.add(rec["dma_id"])
        if entity == "work_orders":
            cases.upsert_work_order(rec, source)
        else:
            key = "|".join(str(rec[k]) for k in KEYS[entity])
            db.put_record(entity, key, rec, source, generated=generated, overwrite=not generated)
        INGEST_ROWS.labels(entity, "accepted").inc()
        accepted += 1
    event("ingest_accepted", entity=entity, source=source, accepted=accepted, rejected=rejected)
    return {"accepted": accepted, "rejected": rejected}


def ingest_json(entity: str, doc: dict, source: str) -> dict:
    errors = list(validator(entity).iter_errors(doc))
    if errors:
        _reject(entity, source, 0, [e.message for e in errors], doc)
        return {"accepted": 0, "rejected": 1}
    if entity == "work_order_update":
        ok = cases.apply_work_order_update(doc, source)
        if not ok:
            _reject(entity, source, 0, [f"wo_id: unknown work order '{doc['wo_id']}'"], doc)
            return {"accepted": 0, "rejected": 1}
        return {"accepted": 1, "rejected": 0}
    # pressure_feed_status: sensors -> feed_status records, overlays -> dma_flag_overlays records
    for s in doc["sensors"]:
        db.put_record("feed_status", s["sensor_id"], {**s, "global_ingest_status": doc["global_ingest_status"]}, source)
    for o in doc["dma_metric_overlay"]:
        db.put_record("dma_flag_overlays", f"{o['dma_id']}|{o['ts']}", o, source)
    n = len(doc["sensors"]) + len(doc["dma_metric_overlay"])
    INGEST_ROWS.labels(entity, "accepted").inc(n)
    event("ingest_accepted", entity=entity, source=source, accepted=n, rejected=0)
    return {"accepted": n, "rejected": 0}


def ingest_bytes(entity: str, content: bytes, source: str, generated=False) -> dict:
    if entity not in ENTITIES:
        raise ValueError(f"unknown entity '{entity}'")
    text = content.decode("utf-8-sig")
    if entity in JSON_ENTITIES:
        return ingest_json(entity, json.loads(text), source)
    return ingest_rows(entity, list(csv.DictReader(io.StringIO(text))), source, generated)


def ingest_file(entity: str, path: Path, generated=False) -> dict:
    return ingest_bytes(entity, path.read_bytes(), path.name, generated)


def load_starter() -> None:
    for entity, name in STARTER_FILES:
        ingest_file(entity, config.DATA_DIR / "samples" / name)
    if config.HISTORY_FILE.exists():  # generated history never overwrites original rows
        ingest_file("dma_metrics", config.HISTORY_FILE, generated=True)
