"""Template explanations (EN card, Bangla alert, Banglish alert).

Every number comes from a stored field already in the role outputs; nothing is invented.
All text passes the safe-wording guard (no theft / illegal-use verdict language).
"""
from __future__ import annotations

import math

import pandas as pd

from .roles.base import RoleOutput
from .utils import hours_between, safe_wording, to_bn_digits

CONF_BN = {"high": "উচ্চ", "medium": "মাঝারি", "low": "কম"}
CONF_BANGLISH = {"high": "beshi", "medium": "majhari", "low": "kom"}
INTENT_BN = {"low_pressure": "পানির চাপ কম থাকার", "no_water": "পানি না থাকার", "visible_leak": "পাইপ লিকের",
             "dirty_water": "ময়লা পানির"}
INTENT_BANGLISH = {"low_pressure": "panir chap kom", "no_water": "pani nai", "visible_leak": "pipe leak",
                   "dirty_water": "moyla pani"}
STEP_BN = {
    "acoustic_survey_verify": "শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো",
    "field_verification": "আগে মাঠে গিয়ে অভিযোগ যাচাই করা ও স্থানীয়ভাবে পানির চাপ পরীক্ষা করা",
    "billing_data_review": "বিলিং দলের সাথে বিলিং ব্যাচ ও মিটার রিডিং যাচাই করা (মাঠে দল পাঠানোর প্রয়োজন নেই)",
    "pressure_survey": "গুরুত্বপূর্ণ স্থানে পানির চাপ মেপে দেখা",
    "monitor_post_repair": "মেরামতের পর আগামী ৩ রাত রাতের প্রবাহ স্বাভাবিক থাকে কি না পর্যবেক্ষণ করা",
    "analyst_review": "এনআরডব্লিউ বিশ্লেষক দিয়ে অস্বাভাবিক প্যাটার্নটি পর্যালোচনা করা",
    "monitor": "পর্যবেক্ষণ চালিয়ে যাওয়া",
}
STEP_BANGLISH = {
    "acoustic_survey_verify": "acoustic crew pathiye pipe e leak ache kina jachai kora",
    "field_verification": "age mathe giye obhijog jachai o pressure check kora",
    "billing_data_review": "billing team er sathe billing batch o meter reading jachai (crew lagbe na)",
    "pressure_survey": "important point e pressure mapa",
    "monitor_post_repair": "meramot er por 3 rat night flow monitor kora",
    "analyst_review": "NRW analyst diye pattern review",
    "monitor": "monitor chalie jawa",
}


def _bn_num(x, nd=0) -> str:
    return to_bn_digits(f"{x:.{nd}f}")


def compact_evidence(roles: dict[str, RoleOutput], as_of: pd.Timestamp) -> list[str]:
    """Short evidence phrases for the operator card."""
    out = []
    R1, R2, R3 = roles.get("temporal"), roles.get("hydraulic"), roles.get("reports")
    if R1 is not None and R1.status in ("ok", "degraded") and R1.details:
        d = R1.details
        pct = d.get("pct", {})
        n = d.get("n_baseline")
        if "billing_artifact" in R1.patterns:
            m, i = pct.get("metered_consumption_kl"), pct.get("inflow_kl")
            if m is not None and i is not None:
                out.append(f"metered {m * 100:+.0f}% / inflow {i * 100:+.1f}% vs {n}d baseline (billing batch)")
        if "night_flow_uplift" in R1.patterns and pct.get("night_flow_kl_h") is not None:
            out.append(f"{pct['night_flow_kl_h'] * 100:+.0f}% night flow vs {n}d baseline")
        if "apparent_loss_rise" in R1.patterns and d.get("al_excess_kl") is not None:
            out.append(f"apparent loss +{d['al_excess_kl']:.0f} kL/day")
        if "demand_surge" in R1.patterns and pct.get("metered_consumption_kl") is not None:
            out.append(f"demand {pct['metered_consumption_kl'] * 100:+.0f}% (metered and inflow together)")
        if "normal" in R1.patterns and pct.get("night_flow_kl_h") is not None:
            out.append(f"night flow {pct['night_flow_kl_h'] * 100:+.1f}% vs baseline (flat)")
    if R3 is not None and R3.details.get("n_raw"):
        d = R3.details
        if d["n_raw"] == 1:
            age = hours_between(pd.Timestamp(d["last_ts"]), as_of)
            out.append(f"1 report {age:.0f}h ago")
        else:
            span = d.get("span_min", 0)
            span_txt = f"{span:.0f} min" if span < 120 else f"{span / 60:.0f}h"
            out.append(f"{d['n_raw']} reports ({d['n_independent']} independent) in {span_txt}")
    if R2 is not None and R2.details:
        wos = sorted(R2.details.get("work_orders", []), key=lambda w: -w["strength"])
        if wos:
            out.append(f"{wos[0]['wo_id']} open {wos[0]['age_days']:.0f}d")
        for e in R2.evidence:
            if e.code == "pressure_event":
                out.append(e.text.split(" from ")[0].replace("Pressure event ", "pressure event "))
        if R2.details.get("recent_repair"):
            rr = R2.details["recent_repair"]
            out.append(f"{rr['wo_id']} closed ({rr['resolution_code']})")
    return out


def card_en(item: dict, roles: dict[str, RoleOutput], as_of: pd.Timestamp) -> str:
    ev = compact_evidence(roles, as_of)
    impact = []
    band = item.get("nrw_band_kl_day")
    if band:
        impact.append(f"NRW band {band[0]:.0f}-{band[1]:.0f} kL/day")
    sites = sorted(item.get("critical_sites") or [], key=lambda s: s["distance_m"])
    if sites:
        s = sites[0]
        impact.append(f"{s['site_type']} within {s['distance_m']}m")
    lines = [
        f"PRIORITY CASE: {item['dma_id']} | Rank #{item.get('rank', '?')}",
        f"Assessment: {item['decision_label']}",
        f"Pattern: {item['headline']}",
        f"Evidence: {'; '.join(ev) if ev else 'no anomalous evidence'}",
        f"Impact: {'; '.join(impact) if impact else 'no critical site / loss estimate'}",
        f"Next step: {item['next_step']['label']}",
        f"Confidence: {item['confidence']} ({item['confidence_value']:.2f})"
        + ("; human review required" if item["review_required"] else ""),
    ]
    for c in item.get("caveats", [])[:3]:
        lines.append(f"Caveat: {c}")
    if item.get("conflicts"):
        lines.append("Signals disagree: " + "; ".join(c["detail"] for c in item["conflicts"]))
    alts = [h for h in item.get("hypotheses", [])[:3]]
    if alts:
        lines.append("Alternatives considered: " + ", ".join(f"{h['hypothesis']} {h['plausibility']:.2f}" for h in alts))
    return safe_wording("\n".join(lines))


def alert_bn(item: dict, roles: dict[str, RoleOutput], as_of: pd.Timestamp, place_bn: str | None) -> str:
    R1, R2, R3 = roles.get("temporal"), roles.get("hydraulic"), roles.get("reports")
    place = place_bn or item.get("dma_name") or item["dma_id"]
    parts = []
    if R3 is not None and R3.details.get("n_raw"):
        d = R3.details
        first = pd.Timestamp(d["first_ts"])
        hrs = max(1, math.ceil(hours_between(first, as_of)))
        top = max(d["intents"], key=d["intents"].get) if d.get("intents") else None
        what = INTENT_BN.get(top, "পানি সংক্রান্ত")
        s = f"{place} এলাকায় গত {to_bn_digits(hrs)} ঘণ্টায় {what} {to_bn_digits(d['n_raw'])}টি অভিযোগ এসেছে"
        if d["n_independent"] < d["n_raw"]:
            s += f" (স্বতন্ত্র উৎস {to_bn_digits(d['n_independent'])}টি; বাকিগুলো একই অভিযোগের পুনরাবৃত্তি)"
        parts.append(s + "।")
    if R1 is not None and R1.details:
        pct = R1.details.get("pct", {})
        nf = pct.get("night_flow_kl_h")
        if "billing_artifact" in R1.patterns and pct.get("metered_consumption_kl") is not None:
            parts.append(f"{item['dma_id']} এলাকায় মিটারকৃত ব্যবহার হঠাৎ {_bn_num(pct['metered_consumption_kl'] * 100)}% "
                         f"বেড়েছে কিন্তু সরবরাহ প্রায় অপরিবর্তিত; এটি সম্ভবত বিলিং ব্যাচের তথ্যগত ত্রুটি, পানি অপচয় নয়।")
        if "night_flow_uplift" in R1.patterns and nf is not None:
            parts.append(f"{item['dma_id']} এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে {_bn_num(nf * 100)}% বেশি।")
        if "demand_surge" in R1.patterns:
            parts.append("একই সময়ে চাহিদা বেড়েছে (ব্যবহার ও সরবরাহ দুটোই বেড়েছে), তবে রাতের প্রবাহ বৃদ্ধি "
                         "শুধু চাহিদা দিয়ে ব্যাখ্যা করা যায় না।" if "night_flow_uplift" in R1.patterns else
                         "চাহিদা বেড়েছে (ব্যবহার ও সরবরাহ দুটোই বেড়েছে); এটি নিজে কোনো অপচয় নির্দেশ করে না।")
        if "normal" in R1.patterns and item["decision"] == "report_driven_suspicion":
            parts.append(f"তবে {item['dma_id']} এলাকার রাতের প্রবাহ ও সরবরাহের হিসাব স্বাভাবিক আছে।")
    if R2 is not None:
        for s in R2.details.get("sensors", []):
            if s["feed_status"] == "stale" and s.get("staleness_min") is not None:
                parts.append(f"পানির চাপ মাপার সেন্সর থেকে তথ্য আসতে {_bn_num(s['staleness_min'])} মিনিট দেরি হচ্ছে।")
            elif s["feed_status"] == "offline":
                parts.append("পানির চাপ মাপার সেন্সর বর্তমানে বন্ধ (অফলাইন) আছে।")
        if R2.details.get("recent_repair"):
            parts.append(f"{R2.details['recent_repair']['wo_id']} কাজটি মেরামতের পর বন্ধ করা হয়েছে।")
    lead = "তাই " if (item["degraded"] or item["conflicts"] or item["confidence"] != "high") else ""
    parts.append(f"{lead}এই মূল্যায়নের ওপর আস্থা {CONF_BN[item['confidence']]}।")
    parts.append(f"পরবর্তী নিরাপদ পদক্ষেপ হলো {STEP_BN[item['next_step']['code']]}।")
    if item["review_required"]:
        parts.append("চূড়ান্ত সিদ্ধান্ত নিয়ন্ত্রণ কক্ষের দায়িত্বপ্রাপ্ত কর্মকর্তার।")
    return safe_wording(" ".join(parts))


def alert_banglish(item: dict, roles: dict[str, RoleOutput], as_of: pd.Timestamp, place: str | None) -> str:
    R1, R2, R3 = roles.get("temporal"), roles.get("hydraulic"), roles.get("reports")
    place = place or item.get("dma_name") or item["dma_id"]
    parts = []
    if R3 is not None and R3.details.get("n_raw"):
        d = R3.details
        hrs = max(1, math.ceil(hours_between(pd.Timestamp(d["first_ts"]), as_of)))
        top = max(d["intents"], key=d["intents"].get) if d.get("intents") else None
        parts.append(f"{place} elakay gotto {hrs} ghontay {INTENT_BANGLISH.get(top, 'pani niye')} er "
                     f"{d['n_raw']}ti obhijog (alada uthso {d['n_independent']}ti).")
    if R1 is not None and R1.details:
        nf = R1.details.get("pct", {}).get("night_flow_kl_h")
        if "night_flow_uplift" in R1.patterns and nf is not None:
            parts.append(f"Rater probaho shabhabik er cheye {nf * 100:.0f}% beshi.")
        if "billing_artifact" in R1.patterns:
            parts.append("Billing batch er karone meter reading beshi dekhacche, eta data error, pani opochoy na.")
    if R2 is not None:
        for s in R2.details.get("sensors", []):
            if s["feed_status"] == "stale" and s.get("staleness_min") is not None:
                parts.append(f"Pressure sensor theke data {s['staleness_min']:.0f} min deri.")
            elif s["feed_status"] == "offline":
                parts.append("Pressure sensor offline.")
    parts.append(f"Assessment er upor ashta {CONF_BANGLISH[item['confidence']]}.")
    parts.append(f"Porer nirapod podokkhep: {STEP_BANGLISH[item['next_step']['code']]}.")
    return safe_wording(" ".join(parts))
