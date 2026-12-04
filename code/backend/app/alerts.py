"""Bangla / English alert template. Used only when the ML layer does not supply alert text.

Every number comes from the queue item's own evidence or fields (s15: no invented readings).
"""

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
BN_BAND = {"High": "উচ্চ", "Medium": "মাঝারি", "Low": "কম"}
BN_STEP = {
    "acoustic_survey": "শব্দ শনাক্তকারী দল পাঠিয়ে পাইপে লিক আছে কি না যাচাই করা",
    "pressure_survey": "চাপ জরিপ দল পাঠিয়ে চাপ যাচাই করা",
    "meter_audit": "মিটার ও বিলিং তথ্য পর্যালোচনা করা",
    "excavation_repair": "যাচাইয়ের পর মেরামত দল পাঠানো",
}


def _band(c: float) -> str:
    return "High" if c >= 0.75 else "Medium" if c >= 0.45 else "Low"


def _bn(x) -> str:
    return str(x).translate(BN_DIGITS)


def render(item: dict, name: str) -> dict:
    ev = {e.get("code") or e.get("field"): e for e in item.get("evidence", [])}  # display or contract shape
    en, bn = [f"{name} ({item['dma_id']}): unusual pattern, suspected loss — needs verification."], \
             [f"{name} ({item['dma_id']}) এলাকায় অস্বাভাবিক প্যাটার্ন, সম্ভাব্য পানি অপচয় — যাচাই প্রয়োজন।"]

    nf = ev.get("night_flow_kl_h")
    if nf and nf.get("delta") is not None:
        pct = round(nf["delta"] * 100)
        en.append(f"Night flow {pct:+d}% vs baseline ({nf['value']} vs {nf['baseline']} kL/h).")
        bn.append(f"রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে {_bn(abs(pct))}% {'বেশি' if pct >= 0 else 'কম'}।")
    window, reports = next(((f, e) for f, e in ev.items() if f and f.startswith("unique_reports")), (None, None))
    if reports:
        window = window.rsplit("_", 1)[-1]
        en.append(f"{reports['value']} unique citizen reports in {window}.")
        bn.append(f"গত {_bn(window.rstrip('h'))} ঘণ্টায় {_bn(reports['value'])}টি আলাদা অভিযোগ এসেছে।")
    feed = item.get("feed")
    if feed and feed.get("feed_status") != "live":
        en.append(f"Pressure feed {feed['feed_status']} (last live {feed['last_live_at']}).")
        bn.append("পানির চাপের সেন্সর থেকে তথ্য আসতে দেরি হচ্ছে।")

    band = _band(item["confidence"])
    en.append(f"Confidence: {band}.")
    bn.append(f"তাই এই মূল্যায়নের ওপর আস্থা {BN_BAND[band]}।")
    if item.get("next_step"):
        en.append(f"Next safe step: {item['next_step']}.")
    step_bn = BN_STEP.get(item.get("next_step_crew_type") or "")
    if step_bn:
        bn.append(f"পরবর্তী নিরাপদ পদক্ষেপ: {step_bn}।")
    return {"alert_en": " ".join(en), "alert_bn": " ".join(bn), "alert_source": "template"}
