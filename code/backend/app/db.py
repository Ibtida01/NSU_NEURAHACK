"""SQLite storage (stdlib). One connection guarded by a lock.

ponytail: single connection + global lock; fine for a single-node demo at modest load.
Move to Postgres + a pool if write concurrency matters.
"""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
  entity TEXT, key TEXT, data TEXT, source TEXT, generated INTEGER DEFAULT 0, ingested_at TEXT,
  PRIMARY KEY (entity, key));
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY, dma_id TEXT, type TEXT, status TEXT, priority_hint TEXT,
  opened_at TEXT, sla_hours_remaining REAL, assignee_role TEXT, owner TEXT, assigned_crew TEXT,
  next_step TEXT, closed_at TEXT, resolution_code TEXT, notes TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, ts TEXT, actor TEXT, action TEXT,
  from_status TEXT, to_status TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS rejects (
  id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT, source TEXT, row_number INTEGER,
  reasons TEXT, raw TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS batches (
  batch_id TEXT PRIMARY KEY, status TEXT, ingested_at TEXT, accepted INTEGER, rejected INTEGER, changes TEXT);
CREATE TABLE IF NOT EXISTS snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, data TEXT);
"""


class DBUnavailable(Exception):
    pass


_lock = threading.Lock()
_conn: sqlite3.Connection | None = None
simulate_failure = False  # toggled from the Ops page to demo the DB-issue resilience path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> None:
    global _conn
    _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    _conn.executescript(SCHEMA)


def reset() -> None:
    with _lock:
        for table in ("records", "cases", "audit", "rejects", "batches", "snapshots"):
            _conn.execute(f"DELETE FROM {table}")
        _conn.commit()


def q(sql: str, params=(), one=False):
    """Run a query. Returns list[dict] (or one dict/None). Raises DBUnavailable on any DB problem."""
    if simulate_failure or _conn is None:
        raise DBUnavailable("database unavailable")
    try:
        with _lock:
            cur = _conn.execute(sql, params)
            rows = [dict(r) for r in cur.fetchall()]
            _conn.commit()
    except sqlite3.Error as exc:
        raise DBUnavailable(str(exc)) from exc
    return (rows[0] if rows else None) if one else rows


def put_record(entity: str, key: str, data: dict, source: str, generated=False, overwrite=True) -> None:
    verb = "INSERT OR REPLACE" if overwrite else "INSERT OR IGNORE"
    q(f"{verb} INTO records VALUES (?,?,?,?,?,?)",
      (entity, key, json.dumps(data, ensure_ascii=False), source, int(generated), now()))


def get_records(entity: str) -> list[dict]:
    rows = q("SELECT data, generated FROM records WHERE entity=?", (entity,))
    return [{**json.loads(r["data"]), "is_generated": bool(r["generated"])} for r in rows]
