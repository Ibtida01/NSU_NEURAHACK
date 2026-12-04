"""Synthetic labelled scenario bank for offline validation (never used by production ranking).

Generators (documented in docs/DATA_NOTE.md):
  * metric_case      : 35-day normal history + 4 recent days with an injected event
                       (normal, leak, slow_leak, billing, demand, combined)
  * report_burst     : viral reposts (copies, translations, edits) + independent multi-channel reports
                       in Bangla / English / Banglish with landmark typos, missing hints and coordinates
  * world            : the 8 data-pack DMAs with random situations (leak, decoys, report floods, stale feeds)
"""
from __future__ import annotations

import random

import numpy as np
import pandas as pd

from .config import GEN_NOISE, NIGHT_DAY_FACTOR_H, WEEKDAY_FACTOR
from .utils import iso

T0 = pd.Timestamp("2025-12-01T00:00:00Z")
METRIC_CLASSES = ["normal", "leak", "slow_leak", "billing", "demand", "combined"]


# --------------------------------------------------------------------------- metrics
def metric_rows(dma_id: str, rng: np.random.Generator, event: str, end_day: pd.Timestamp = T0,
                history_days: int = 35, recent_days: int = 4, size: float | None = None,
                base: dict | None = None) -> tuple[list[dict], dict]:
    """Daily rows; the event (if any) affects the last day (slow_leak ramps over recent_days)."""
    b = base or {}
    M = b.get("metered", rng.uniform(200, 900))
    al_ratio = b.get("al_ratio", rng.uniform(0.01, 0.06))
    nf_ratio = b.get("nf_ratio", rng.uniform(0.3, 0.7))
    AL = M * al_ratio
    NF = (M + AL) / 24 * nf_ratio
    days = history_days + recent_days
    info = {"event": event, "size": None}
    if event in ("leak", "combined"):
        info["size"] = size if size is not None else rng.uniform(0.06, 0.5)
    elif event == "small_leak":       # below single-day meter detectability; needs corroboration
        info["size"] = size if size is not None else rng.uniform(0.03, 0.06)
    elif event == "slow_leak":
        info["size"] = size if size is not None else rng.uniform(0.08, 0.25)
    elif event == "billing":
        info["size"] = size if size is not None else rng.uniform(0.10, 0.40)
    elif event == "demand":
        info["size"] = size if size is not None else rng.uniform(0.06, 0.20)
    if event == "combined":
        info["demand"] = rng.uniform(0.08, 0.20)
    rows = []
    for k in range(days):
        day = end_day - pd.Timedelta(days=days - 1 - k)
        wf = WEEKDAY_FACTOR[day.day_of_week]
        met = M * (1 + wf) * (1 + rng.normal(0, GEN_NOISE["metered"]))
        al = max(0.0, AL * (1 + rng.normal(0, GEN_NOISE["apparent_loss"])))
        nf = NF * (1 + rng.normal(0, GEN_NOISE["night_flow"]))
        inflow = met + al
        flags = ["ok"]
        last = k == days - 1
        ramp_pos = k - (days - recent_days)  # 0..recent_days-1 in the recent window
        if event in ("leak", "combined", "small_leak") and last:
            dnf = NF * info["size"]
            nf += dnf
            inflow += dnf * NIGHT_DAY_FACTOR_H
        if event == "slow_leak" and ramp_pos >= 0:
            frac = (ramp_pos + 1) / recent_days
            dnf = NF * info["size"] * frac
            nf += dnf
            inflow += dnf * NIGHT_DAY_FACTOR_H
        if event == "billing" and last:
            met *= 1 + info["size"]
            flags = ["billing_batch"] if rng.random() < 0.5 else ["ok"]   # half the artifacts are unflagged
        if event == "demand" and last:
            d = info["size"]
            inflow += met * d
            met *= 1 + d
        if event == "combined" and last:
            d = info["demand"]
            inflow += met * d
            met *= 1 + d
        nf = min(nf, 0.95 * inflow / 24)
        rows.append({"dma_id": dma_id, "ts": day, "metered_consumption_kl": round(met, 1),
                     "night_flow_kl_h": round(nf, 2), "inflow_kl": round(inflow, 1),
                     "data_quality_flags": tuple(flags), "is_generated": k < history_days,
                     "_source": "synth", "_gt_tag": event if last else "normal"})
    return rows, info


def metrics_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df["_ingest_seq"] = np.arange(len(df))
    return df


# --------------------------------------------------------------------------- reports
TEMPLATES = {
    "low_pressure": {"bn": ["{bn} এ পানির চাপ খুব কম", "{bn}-এ চাপ একদম কম", "{bn} এলাকায় পানির চাপ কম"],
                     "en": ["Low pressure near {en}", "very low pressure at {en} since morning"],
                     "banglish": ["{en} e pani kom ashe", "{en} e pressure kom", "{en} te chap kom bhai"]},
    "no_water": {"bn": ["{bn}-এ পানি নেই", "{bn} এ সারাদিন পানি আসে না"],
                 "en": ["No water in {en}", "{en} line dry", "no water at {en} today"],
                 "banglish": ["{en} e pani nai", "{en} te kal theke pani nei"]},
    "visible_leak": {"bn": ["{bn} রাস্তায় পাইপ ফেটে পানি পড়ছে"],
                     "en": ["Pipe burst near {en}, water on road", "leak on the main line at {en}"],
                     "banglish": ["{en} e pipe fete pani porche"]},
}


def _typo(s: str, rng: random.Random) -> str:
    if len(s) < 6 or not s.isascii():
        return s
    i = rng.randrange(1, len(s) - 1)
    op = rng.choice(["swap", "drop", "dup"])
    if op == "swap":
        return s[:i] + s[i + 1] + s[i] + s[i + 2:]
    if op == "drop":
        return s[:i] + s[i + 1:]
    return s[:i] + s[i] + s[i:]


def landmark_names(gaz: pd.DataFrame) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for _, r in gaz.iterrows():
        aliases = [a for a in r["aliases"].split("|") if a]
        bn = [a for a in aliases if not a.isascii()]
        en = [a for a in aliases if a.isascii() and len(a) >= 5]
        out.setdefault(r["dma_id"], []).append({"bn": bn or [r["landmark"]], "en": en or [r["landmark"]],
                                                "lat": r["lat"], "lon": r["lon"], "landmark": r["landmark"]})
    return out


def make_report(rid: str, ts: pd.Timestamp, dma: str, intent: str, lang: str, channel: str, lms: dict,
                rng: random.Random, hint_p: float = 0.5, geo_p: float = 0.5, typo_p: float = 0.2,
                landmark_p: float = 0.7) -> dict:
    lm = rng.choice(lms[dma])
    en = rng.choice(lm["en"])
    if rng.random() < typo_p:
        en = _typo(en, rng)
    text = rng.choice(TEMPLATES[intent][lang]).format(bn=rng.choice(lm["bn"]), en=en)
    jitter = lambda: rng.uniform(-0.0012, 0.0012)  # noqa: E731  ~ +-130 m
    geo = rng.random() < geo_p
    return {"report_id": rid, "ts": iso(ts), "channel": channel, "text": text,
            "language": "en" if lang in ("en", "banglish") else "bn",
            "landmark": lm["landmark"] if rng.random() < landmark_p else "",
            "dma_id_hint": dma if rng.random() < hint_p else "",
            "lat": round(lm["lat"] + jitter(), 5) if geo else "", "lon": round(lm["lon"] + jitter(), 5) if geo else "",
            "duplicate_of": "", "_truth_dma": dma, "_truth_intent": intent}


def viral_burst(prefix: str, t: pd.Timestamp, dma: str, lms: dict, rng: random.Random, n: int) -> list[dict]:
    intent = rng.choice(["no_water", "low_pressure"])
    lang = rng.choice(["bn", "en", "banglish"])
    orig = make_report(f"{prefix}-0", t, dma, intent, lang, "social", lms, rng)
    out = [orig]
    for k in range(1, n):
        ts = t + pd.Timedelta(minutes=rng.uniform(1, 40))
        mode = rng.random()
        if mode < 0.4:
            r = dict(orig)
            r["text"] = orig["text"] + rng.choice(["", "!!", " 😡", " #WASA"])
        elif mode < 0.7:
            r = make_report("", ts, dma, intent, rng.choice(["bn", "en", "banglish"]), "social", lms, rng)
        else:
            r = make_report("", ts, dma, intent, lang, "social", lms, rng)
        r["report_id"], r["ts"], r["channel"] = f"{prefix}-{k}", iso(ts), "social"
        r["duplicate_of"] = orig["report_id"] if rng.random() < 0.4 else ""
        out.append(r)
    for r in out:
        r["_truth_source"] = f"{prefix}-viral"
    return out


def independent_reports(prefix: str, t: pd.Timestamp, dma: str, lms: dict, rng: random.Random, n: int,
                        intents=("low_pressure", "no_water", "visible_leak")) -> list[dict]:
    out = []
    for k in range(n):
        ts = t + pd.Timedelta(minutes=rng.uniform(0, 300))
        ch = rng.choice(["app", "call_center", "ward_booth"])
        r = make_report(f"{prefix}-i{k}", ts, dma, rng.choice(list(intents)), rng.choice(["bn", "en", "banglish"]),
                        ch, lms, rng)
        r["_truth_source"] = r["report_id"]
        out.append(r)
    return out
