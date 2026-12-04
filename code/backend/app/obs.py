"""Observability: structured JSON logs, an in-memory event tail for the Ops page, Prometheus metrics."""
import json
import logging
import re
from collections import deque
from datetime import datetime, timezone

from prometheus_client import Counter, Histogram

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("platform")

EVENTS: deque = deque(maxlen=500)

_PII = [re.compile(r"\+?\d[\d\s-]{8,}\d"), re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")]


def redact(value):
    if isinstance(value, str):
        for pattern in _PII:
            value = pattern.sub("[redacted]", value)
    return value


def event(kind: str, **fields) -> None:
    """Log one structured event. Strings are PII-redacted before they leave the process."""
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": kind}
    entry.update({k: redact(v) for k, v in fields.items()})
    EVENTS.append(entry)
    log.info(json.dumps(entry, ensure_ascii=False, default=str))


REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "path", "status"])
LATENCY = Histogram("http_request_seconds", "HTTP latency", ["path"])
INGEST_ROWS = Counter("ingest_rows_total", "Ingested rows", ["entity", "result"])
ROLE_RUNS = Counter("role_runs_total", "Intelligence role runs", ["role", "result"])
ROLE_SECONDS = Histogram("role_run_seconds", "Role run time", ["role"])
FUSION_RUNS = Counter("fusion_runs_total", "Fusion runs", ["mode"])
CASE_EVENTS = Counter("case_events_total", "Case workflow events", ["action"])
