"""Small shared helpers (time, math, geo, text safety)."""
from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from .config import BANNED_WORDS, MAX_CLOCK_JUMP_H, WALL_CLOCK_TOLERANCE_H

log = logging.getLogger("nrw_engine")

_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
_ASCII_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


# --------------------------------------------------------------------------- time
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$")


def parse_ts(value: Any) -> pd.Timestamp:
    """Parse a strict ISO-8601 timestamp (must carry Z or an offset) into UTC."""
    if isinstance(value, pd.Timestamp):
        return value.tz_convert("UTC") if value.tzinfo else value.tz_localize("UTC")
    if isinstance(value, datetime):
        ts = pd.Timestamp(value)
        return ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")
    s = str(value).strip()
    if not _TS_RE.match(s):
        raise ValueError(f"invalid timestamp {s!r} (expected ISO-8601 with Z)")
    return pd.Timestamp(s).tz_convert("UTC")


def iso(ts: pd.Timestamp | None) -> str | None:
    if ts is None or (isinstance(ts, float) and math.isnan(ts)) or ts is pd.NaT:
        return None
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def hours_between(a: pd.Timestamp, b: pd.Timestamp) -> float:
    return (b - a).total_seconds() / 3600.0


def fmt_duration(minutes: float) -> str:
    minutes = int(round(minutes))
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    if h < 48:
        return f"{h}h{m:02d}m"
    return f"{h // 24}d{h % 24}h"


def nz(v: Any) -> Any:
    """Normalise pandas missing values (NaN / NaT / None) to None."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


# --------------------------------------------------------------------------- math
def clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return float(min(hi, max(lo, x)))


def sigmoid(x: float) -> float:
    return float(1.0 / (1.0 + math.exp(-x)))


def logit(p: float, eps: float = 1e-4) -> float:
    p = clip(p, eps, 1 - eps)
    return float(math.log(p / (1 - p)))


def robust_center_scale(values: np.ndarray, rel_floor: float = 0.01, abs_floor: float = 1e-6):
    """Median and MAD-based sigma with a floor (so a perfectly flat baseline is not infinitely sensitive)."""
    v = np.asarray(values, dtype=float)
    v = v[~np.isnan(v)]
    if v.size == 0:
        return float("nan"), float("nan")
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med)))
    sigma = max(1.4826 * mad, abs(med) * rel_floor, abs_floor)
    return med, sigma


# --------------------------------------------------------------------------- geo
def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return float(2 * r * math.asin(math.sqrt(a)))


def point_in_polygon(lat: float, lon: float, ring: list[list[float]]) -> bool:
    """Ray casting; ring is GeoJSON [[lon, lat], ...]."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):
            x_cross = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


# --------------------------------------------------------------------------- text
def to_bn_digits(x: Any) -> str:
    return str(x).translate(_BN_DIGITS)


def to_ascii_digits(s: str) -> str:
    return s.translate(_ASCII_DIGITS)


_PHONE_RE = re.compile(r"(\+?\d[\d\s-]{6,}\d)")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def redact(text: Any) -> str:
    """Redact phone numbers and e-mails before anything reaches a log line."""
    s = to_ascii_digits(str(text))
    s = _EMAIL_RE.sub("[email]", s)
    s = _PHONE_RE.sub("[phone]", s)
    return s


def safe_wording(text: str) -> str:
    """Guardrail: the engine never emits theft / illegal-use verdict language."""
    out = text
    for w in BANNED_WORDS:
        out = re.sub(re.escape(w), "[unusual pattern]", out, flags=re.IGNORECASE)
    return out


def contains_banned(text: str) -> bool:
    low = text.lower()
    return any(w.lower() in low for w in BANNED_WORDS)


# --------------------------------------------------------------------------- json
def jsonable(obj: Any) -> Any:
    """Convert numpy / pandas values into plain JSON types (recursively)."""
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, pd.Timestamp):
        return iso(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else round(f, 4)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if obj is pd.NaT:
        return None
    return obj


def log_event(event: str, level: int = logging.INFO, **fields: Any) -> None:
    """Structured (JSON) log line; text fields are redacted."""
    payload = {"event": event}
    for k, v in fields.items():
        payload[k] = redact(v) if isinstance(v, str) else jsonable(v)
    log.log(level, json.dumps(payload, ensure_ascii=False))


def clock_skew_error(ts: pd.Timestamp | None, clock: pd.Timestamp | None) -> str | None:
    """Reject impossible timestamps: after the wall clock, or a large jump ahead of the data clock."""
    if ts is None or pd.isna(ts):
        return None
    now = pd.Timestamp.now(tz="UTC")
    if ts > now + pd.Timedelta(hours=WALL_CLOCK_TOLERANCE_H):
        return f"timestamp {iso(ts)} is in the future (wall clock {iso(now)})"
    if clock is not None and ts > clock + pd.Timedelta(hours=MAX_CLOCK_JUMP_H):
        return (f"timestamp {iso(ts)} is {(ts - clock) / pd.Timedelta(hours=1):.0f} h ahead of the data clock "
                f"{iso(clock)} (limit {MAX_CLOCK_JUMP_H} h); likely a clock error")
    return None
