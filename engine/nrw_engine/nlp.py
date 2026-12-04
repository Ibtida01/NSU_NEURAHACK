"""Citizen-report NLP for Bangla / English / Banglish text.

  normalize -> detect language -> intent (lexicon + fuzzy, with negation) ->
  DMA resolution (hint, gazetteer alias with Bangla suffix tolerance, fuzzy alias, geo) ->
  dedup / amplification grouping (explicit duplicate_of, char n-gram TF-IDF cosine, social repost window)
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

from .config import R3
from .state import EngineState
from .utils import haversine_m, hours_between, nz, point_in_polygon, to_ascii_digits

_BN_RANGE = re.compile(r"[ঀ-৿]")
_LATIN = re.compile(r"[A-Za-z]")
BN_SUFFIXES = ("ের", "েরে", "য়", "য়ে", "তে", "ে", "র", "এ", "e", "er", "te", "y")

# --------------------------------------------------------------------------- normalisation


def normalize_text(text: str) -> str:
    t = unicodedata.normalize("NFC", str(text or ""))
    t = t.replace("ঁ", "")              # chandrabindu: বেড়িবাঁধ == বেড়িবাধ
    t = unicodedata.normalize("NFD", t)      # consistent nukta form (ড় / য়)
    t = unicodedata.normalize("NFC", t)
    t = to_ascii_digits(t).lower()
    chars = []
    for ch in t:
        cat = unicodedata.category(ch)
        chars.append(" " if (cat.startswith("P") or cat.startswith("S")) else ch)
    t = "".join(chars)
    # split digits glued to letters ("27e" -> "27 e")
    t = re.sub(r"(\d)([^\d\s])", r"\1 \2", t)
    t = re.sub(r"([^\d\s])(\d)", r"\1 \2", t)
    return re.sub(r"\s+", " ", t).strip()


def tokens(text_norm: str) -> list[str]:
    return text_norm.split()


# --------------------------------------------------------------------------- language
BANGLISH_STRONG = {
    "pani", "paani", "kom", "nai", "nei", "ashe", "ase", "ashena", "asena", "matro", "bhai", "khub", "ekdom",
    "onek", "kichu", "keno", "kothay", "lagche", "hocche", "hoche", "dorkar", "shomossha", "somossha", "chap",
    "bondho", "theke", "raat", "sokal", "bikal", "amader", "amar", "apnara", "bhalo", "valo", "kharap", "nosto",
    "fata", "fete", "ghola", "moyla", "ekhane", "okhane", "pawa", "jacche", "jay", "aschhe", "ashche",
}
BANGLISH_WEAK = {"e", "er", "te", "na", "o", "ki"}


def detect_language(text: str) -> str:
    bn = len(_BN_RANGE.findall(text))
    la = len(_LATIN.findall(text))
    if bn and la >= 3:
        return "mixed"
    if bn:
        return "bn"
    if not la:
        return "unknown"
    toks = tokens(normalize_text(text))
    score = sum(1.0 for t in toks if t in BANGLISH_STRONG) + sum(0.5 for t in toks if t in BANGLISH_WEAK)
    return "banglish" if score >= 1.0 else "en"


# --------------------------------------------------------------------------- phrase matching
def _tok_eq(text_tok: str, pat_tok: str, allow_suffix: bool) -> bool:
    if text_tok == pat_tok:
        return True
    if allow_suffix and text_tok.startswith(pat_tok) and len(pat_tok) >= 3:
        rest = text_tok[len(pat_tok):]
        return rest in BN_SUFFIXES or len(rest) <= 1
    return False


def find_phrase(toks: list[str], phrase_toks: list[str]) -> int:
    """Index of the first occurrence of phrase in toks (last token may carry a case suffix), or -1."""
    k = len(phrase_toks)
    for i in range(len(toks) - k + 1):
        ok = True
        for j in range(k):
            if not _tok_eq(toks[i + j], phrase_toks[j], allow_suffix=(j == k - 1)):
                ok = False
                break
        if ok:
            return i
    return -1


def fuzzy_phrase(toks: list[str], phrase: str, threshold: float = 86.0) -> bool:
    k = len(phrase.split())
    if len(phrase) < 5 or not _LATIN.search(phrase):
        return False
    for i in range(len(toks) - k + 1):
        if fuzz.ratio(" ".join(toks[i:i + k]), phrase) >= threshold:
            return True
    return False


# --------------------------------------------------------------------------- intents
INTENT_LEXICON = {
    "visible_leak": ["লিক", "লিকেজ", "পাইপ ফেটে", "পাইপ ফাটা", "ফুটো", "পানি পড়ছে", "পানি বের হচ্ছে", "রাস্তায় পানি",
                     "leak", "leaking", "leakage", "burst", "pipe burst", "pipe fata", "pipe fete", "rastay pani",
                     "water on road", "water gushing", "overflow"],
    "no_water": ["পানি নেই", "পানি নাই", "পানি আসে না", "পানি আসেনা", "পানি পাচ্ছি না", "পানি পাই না", "পানি বন্ধ",
                 "সাপ্লাই বন্ধ", "no water", "water nai", "water nei", "pani nai", "pani nei", "pani ase na",
                 "pani ashe na", "pani ashena", "line dry", "dry", "supply nai", "supply bondho", "without water",
                 "not getting water"],
    "low_pressure": ["চাপ কম", "চাপ খুব কম", "চাপ একদম কম", "পানির চাপ", "প্রেসার কম", "পানি কম", "low pressure",
                     "pressure low", "pressure kom", "chap kom", "pani kom", "kom pani", "trickle", "weak flow",
                     "very little water"],
    "dirty_water": ["ময়লা পানি", "ঘোলা পানি", "দুর্গন্ধ", "dirty water", "smell", "ghola pani", "moyla pani"],
    "waterlogging": ["জলাবদ্ধতা", "waterlogging", "water logging", "jolabaddhota", "flooded street"],
    "vague_help": ["help", "সাহায্য", "please", "water problem", "pani problem", "পানির সমস্যা"],
}
NEGATORS_AFTER = {"না", "নয়", "নাই", "নেই", "na", "nah", "not", "nai", "nei", "nahi"}
NEGATORS_BEFORE = {"no", "not", "na", "না", "নয়"}
NEGATABLE = {"visible_leak", "waterlogging", "dirty_water"}
INTENT_PRIORITY = ["visible_leak", "no_water", "low_pressure", "dirty_water", "waterlogging", "vague_help"]
SUPPLY_INTENTS = {"visible_leak", "no_water", "low_pressure"}

_LEX_NORM = {k: [normalize_text(p) for p in v] for k, v in INTENT_LEXICON.items()}


def classify_intents(text_norm: str) -> tuple[list[str], list[str]]:
    toks = tokens(text_norm)
    found, negated = [], []
    for intent, phrases in _LEX_NORM.items():
        hit = False
        for p in phrases:
            ptoks = p.split()
            idx = find_phrase(toks, ptoks)
            if idx < 0:
                if fuzzy_phrase(toks, p):
                    hit = True
                    break
                continue
            if intent in NEGATABLE:
                after = toks[idx + len(ptoks)] if idx + len(ptoks) < len(toks) else ""
                before = toks[idx - 1] if idx > 0 else ""
                if after in NEGATORS_AFTER or before in NEGATORS_BEFORE:
                    negated.append(intent)
                    continue
            hit = True
            break
        if hit:
            found.append(intent)
    found = [i for i in INTENT_PRIORITY if i in found]
    return found, negated


# --------------------------------------------------------------------------- gazetteer / DMA resolution
@dataclass
class Gazetteer:
    entries: list[dict] = field(default_factory=list)   # {dma_id, landmark, alias_norm, alias_toks}
    first_tok: dict = field(default_factory=dict)       # first token of multi-token alias -> {dma_ids}
    bn_name: dict = field(default_factory=dict)         # dma_id -> first Bangla alias (for alerts)
    en_name: dict = field(default_factory=dict)

    @classmethod
    def build(cls, gz: pd.DataFrame) -> "Gazetteer":
        g = cls()
        if gz.empty:
            return g
        for _, r in gz.iterrows():
            aliases = [a for a in str(r["aliases"]).split("|") if a.strip()] + [r["landmark"]]
            for a in aliases:
                n = normalize_text(a)
                if not n:
                    continue
                g.entries.append({"dma_id": r["dma_id"], "landmark": r["landmark"], "alias_norm": n,
                                  "alias_toks": n.split(), "raw": a})
                toks = n.split()
                if len(toks) > 1 and len(toks[0]) >= 4:
                    g.first_tok.setdefault(toks[0], set()).add(r["dma_id"])
                if _BN_RANGE.search(a) and r["dma_id"] not in g.bn_name:
                    g.bn_name[r["dma_id"]] = a
            g.en_name.setdefault(r["dma_id"], r["landmark"])
        # dedupe aliases
        seen, uniq = set(), []
        for e in sorted(g.entries, key=lambda e: -len(e["alias_norm"])):
            key = (e["dma_id"], e["alias_norm"])
            if key not in seen:
                seen.add(key)
                uniq.append(e)
        g.entries = uniq
        return g

    def match(self, text_norm: str) -> dict:
        toks = tokens(text_norm)
        exact: dict[str, str] = {}
        for e in self.entries:     # longest alias first
            if find_phrase(toks, e["alias_toks"]) >= 0:
                exact.setdefault(e["dma_id"], e["raw"])
        fuzzy: dict[str, str] = {}
        if not exact:
            for e in self.entries:
                if fuzzy_phrase(toks, e["alias_norm"], threshold=88.0):
                    fuzzy.setdefault(e["dma_id"], e["raw"])
        partial: set[str] = set()
        if not exact and not fuzzy:
            for t in toks:
                for ft, dmas in self.first_tok.items():
                    if _tok_eq(t, ft, allow_suffix=True):
                        partial |= dmas
        return {"exact": exact, "fuzzy": fuzzy, "partial": sorted(partial)}


def resolve_dma(rep: dict, gaz: Gazetteer, state: EngineState, known: set[str]) -> dict:
    """Return {dma_id, method, confidence, needs_review, candidates, reason}."""
    votes: dict[str, list[tuple[str, float]]] = {}

    def vote(dma, method, conf):
        votes.setdefault(dma, []).append((method, conf))

    hint = nz(rep.get("dma_id_hint"))
    if hint and hint in known:
        vote(hint, "hint", 0.9)
    text_norm = normalize_text(f"{nz(rep.get('landmark')) or ''} {rep.get('text') or ''}")
    m = gaz.match(text_norm)
    for dma in m["exact"]:
        vote(dma, "gazetteer", 0.85)
    for dma in m["fuzzy"]:
        vote(dma, "gazetteer_fuzzy", 0.7)
    lat, lon = nz(rep.get("lat")), nz(rep.get("lon"))
    if lat is not None and lon is not None:
        in_poly = [d for d, ring in state.boundaries.items() if point_in_polygon(lat, lon, ring)]
        if in_poly:
            vote(in_poly[0], "geo_polygon", 0.85)
        else:
            master = state.table("dma_master")
            dists = sorted((haversine_m(lat, lon, r["centroid_lat"], r["centroid_lon"]), r["dma_id"])
                           for _, r in master.iterrows())
            if dists and dists[0][0] <= R3["geo_centroid_max_m"] and (len(dists) == 1 or dists[1][0] >= 1.3 * dists[0][0]):
                vote(dists[0][1], "geo_centroid", 0.6)

    res = {"dma_id": None, "method": None, "confidence": 0.0, "needs_review": False,
           "candidates": [], "reason": None}
    if not votes:
        if len(m["partial"]) > 1:
            res.update(needs_review=True, candidates=m["partial"], reason="ambiguous_place_name")
        elif len(m["partial"]) == 1:
            res.update(dma_id=m["partial"][0], method="gazetteer_partial", confidence=0.45, needs_review=True,
                       candidates=m["partial"], reason="partial_place_name")
        else:
            res.update(needs_review=True, reason="no_location")
        return res
    if len(votes) == 1:
        dma, vs = next(iter(votes.items()))
        p_wrong = 1.0
        for _, c in vs:
            p_wrong *= (1 - c)
        res.update(dma_id=dma, method="+".join(v[0] for v in vs), confidence=round(min(0.98, 1 - p_wrong), 3),
                   candidates=[dma])
        return res
    # conflicting evidence -> prefer hint, then polygon, then gazetteer; flag for review
    order = ["hint", "geo_polygon", "gazetteer", "gazetteer_fuzzy", "geo_centroid"]
    best = min(votes.items(), key=lambda kv: min(order.index(v[0]) for v in kv[1]))
    res.update(dma_id=best[0], method="conflict:" + "+".join(v[0] for v in best[1]), confidence=0.5,
               needs_review=True, candidates=sorted(votes), reason="mapping_conflict")
    return res


# --------------------------------------------------------------------------- full processing
def process_reports(state: EngineState, gaz: Gazetteer | None = None) -> pd.DataFrame:
    """Enrich every report (language, intents, DMA) and assign dedup group ids."""
    rep = state.table("citizen_reports")
    if rep.empty:
        return pd.DataFrame()
    gaz = gaz or Gazetteer.build(state.table("landmark_gazetteer"))
    known = set(state.dma_ids)
    rows = []
    for _, r in rep.sort_values("ts").iterrows():
        d = r.to_dict()
        tn = normalize_text(d["text"])
        lang = detect_language(d["text"])
        intents, negated = classify_intents(tn)
        mapping = resolve_dma(d, gaz, state, known)
        given = d.get("language")
        mismatch = not ((given == lang) or (given == "en" and lang == "en") or (given == "mixed" and lang == "mixed"))
        rows.append({
            "report_id": d["report_id"], "ts": d["ts"], "channel": d["channel"], "text": d["text"],
            "text_norm": tn, "language_given": given, "language_detected": lang, "language_mismatch": bool(mismatch),
            "intents": intents, "negated_intents": negated,
            "primary_intent": intents[0] if intents else "unclear",
            "is_vague": not (set(intents) & SUPPLY_INTENTS),
            "landmark": nz(d.get("landmark")), "dma_id_hint": nz(d.get("dma_id_hint")),
            "lat": nz(d.get("lat")), "lon": nz(d.get("lon")), "duplicate_of": nz(d.get("duplicate_of")),
            "dma_id": mapping["dma_id"], "map_method": mapping["method"], "map_confidence": mapping["confidence"],
            "map_needs_review": mapping["needs_review"], "map_candidates": mapping["candidates"],
            "map_reason": mapping["reason"],
        })
    df = pd.DataFrame(rows)
    df["group_id"], df["dup_type"] = _group(df)
    return df


def _group(df: pd.DataFrame) -> tuple[list[str], list[str | None]]:
    n = len(df)
    parent = list(range(n))
    dup_type: list[str | None] = [None] * n

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            if ri < rj:
                parent[rj] = ri
            else:
                parent[ri] = rj

    idx = {rid: i for i, rid in enumerate(df["report_id"])}
    for i, d in enumerate(df["duplicate_of"]):
        if d and d in idx:
            union(i, idx[d])
            dup_type[i] = "explicit"
    if n > 1:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        texts = df["text_norm"].replace("", "_").tolist()
        X = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit_transform(texts)
        sim = cosine_similarity(X)
        ts = df["ts"].tolist()
        dma = df["dma_id"].tolist()
        lm = df["landmark"].tolist()
        ch = df["channel"].tolist()
        pi = df["primary_intent"].tolist()
        vague = df["is_vague"].tolist()
        for i in range(n):
            for j in range(i):
                same_place = (dma[i] is not None and dma[i] == dma[j]) or \
                             (dma[i] is None and dma[j] is None and lm[i] and lm[i] == lm[j])
                if not same_place:
                    continue
                dt_h = abs(hours_between(ts[j], ts[i]))
                # similar text from two *different* non-social channels (e.g. app vs call centre) is treated as two
                # people reporting the same problem, not as a copy
                copy_channel = ch[i] == ch[j] or "social" in (ch[i], ch[j])
                if dt_h <= R3["near_dup_window_h"] and sim[i, j] >= R3["near_dup_cosine"] and copy_channel:
                    if find(i) != find(j):
                        dup_type[i] = dup_type[i] or "near_duplicate"
                    union(i, j)
                elif (ch[i] == "social" and ch[j] == "social" and dt_h * 60 <= R3["social_group_window_min"]
                      and (pi[i] == pi[j] or vague[i] or vague[j])):
                    if find(i) != find(j):
                        dup_type[i] = dup_type[i] or "social_repost"
                    union(i, j)
    roots = [find(i) for i in range(n)]
    gid = [f"G-{df['report_id'].iloc[r]}" for r in roots]
    return gid, dup_type
