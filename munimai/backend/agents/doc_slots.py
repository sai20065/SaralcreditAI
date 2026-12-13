"""
Slot manifests for the document skills: what must be known before a document is built, and what to ask when it is not.

Each skill folder can hold a SLOTS.json beside its SKILL.md:

  {"required": ["purpose"], "optional": ["loan_size"],
   "questions": {"purpose": {"en": ..., "hi": ..., "kn": ...}},
   "options":   {"purpose": [{"id": "loan", "label": {"en": ..., "hi": ..., "kn": ...}, "value": ..., "context": {...}}]},
   "defaults":  {"purpose": "loan"},                 # used after MAX_CLARIFIERS questions, and written on page 1 as assumed
   "context_keys": {"loan_size": "amount_rupees"}}   # slot name -> the DocAgent context key, where they differ

Like SKILL.md the files are read on every call, so an edit is live on the next request. A skill with no SLOTS.json
has no questions: the document is built straight away. The owner is never asked more than MAX_CLARIFIERS questions
for one request; after that the defaults are used and the document says so.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from typing import Optional

from .doc_skills import SKILLS_DIR

MAX_CLARIFIERS = 2
LANGS = ("en", "hi", "kn")
NUMERIC = frozenset({"loan_size", "amount"})
FREE_TEXT = frozenset({"bank", "scheme", "state", "activity", "project_name", "business_name"})

# intent -> document kind, for the intents that name one directly ("document" is planned from the text instead)
INTENT_KIND = {"dpr": "dpr", "application": "loan_application", "dossier": "bank_ready_pack",
               "receivables": "receivables_report", "compliance_check": "compliance_checklist"}
# these two intents are ordinary questions unless the owner asks for a file
FILE_WORDS = re.compile(r"\b(report|checklist|pdf|file|document|summary|download)\b|रिपोर्ट|चेकलिस्ट|ವರದಿ|ಚೆಕ್", re.I)

HINT = {
    "en": "I will ask at most 2 quick questions, then continue with a sensible default.",
    "hi": "मैं ज़्यादा से ज़्यादा 2 छोटे सवाल पूछूँगा, फिर एक उचित डिफ़ॉल्ट के साथ आगे बढ़ूँगा।",
    "kn": "ನಾನು ಗರಿಷ್ಠ 2 ಸಣ್ಣ ಪ್ರಶ್ನೆಗಳನ್ನು ಕೇಳುತ್ತೇನೆ, ನಂತರ ಸೂಕ್ತ ಡೀಫಾಲ್ಟ್‌ನೊಂದಿಗೆ ಮುಂದುವರಿಯುತ್ತೇನೆ.",
}
PROCEED = {
    "en": "I will proceed with a default for: {items}. It is marked as assumed on the first page, so please check it.",
    "hi": "मैं इनके लिए एक डिफ़ॉल्ट के साथ आगे बढ़ रहा हूँ: {items}। पहले पन्ने पर इसे अनुमानित लिखा है, कृपया जाँच लें।",
    "kn": "ನಾನು ಇವುಗಳಿಗೆ ಡೀಫಾಲ್ಟ್‌ನೊಂದಿಗೆ ಮುಂದುವರಿಯುತ್ತಿದ್ದೇನೆ: {items}. ಮೊದಲ ಪುಟದಲ್ಲಿ ಇದನ್ನು ಊಹಿಸಿದ್ದು ಎಂದು ಗುರುತಿಸಲಾಗಿದೆ, ದಯವಿಟ್ಟು ಪರಿಶೀಲಿಸಿ.",
}
ASSUMED_TAG = {"en": "ASSUMED (not confirmed by you)", "hi": "अनुमानित (आपने पुष्टि नहीं की)", "kn": "ಊಹಿಸಿದ್ದು (ನೀವು ದೃಢಪಡಿಸಿಲ್ಲ)"}
SLOT_LABEL = {
    "purpose": {"en": "purpose", "hi": "उद्देश्य", "kn": "ಉದ್ದೇಶ"},
    "bank": {"en": "bank", "hi": "बैंक", "kn": "ಬ್ಯಾಂಕ್"},
    "loan_size": {"en": "loan size", "hi": "लोन की राशि", "kn": "ಸಾಲದ ಮೊತ್ತ"},
    "period": {"en": "period", "hi": "अवधि", "kn": "ಅವಧಿ"},
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = re.sub(r"[\s‌‍]+", " ", s)
    return re.sub(r"[^\w\s]", "", s).strip()


def manifest(kind: str) -> Optional[dict]:
    p = SKILLS_DIR / kind / "SLOTS.json"
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    data.setdefault("required", []); data.setdefault("optional", []); data.setdefault("options", {})
    data.setdefault("questions", {}); data.setdefault("defaults", {}); data.setdefault("context_keys", {})
    return data


def lang_of(lang: str) -> str:
    return lang if lang in LANGS else "en"


def _label(o: dict, lang: str) -> str:
    lab = o.get("label") or {}
    return lab.get(lang_of(lang)) or lab.get("en") or o["id"]


def option_for(m: dict, slot: str, value) -> Optional[dict]:
    """The option a value stands for: by id, or by its label in any language. None when it is not one."""
    v = _norm(value)
    if not v:
        return None
    opts = m["options"].get(slot) or []
    for o in opts:
        if v == _norm(o["id"]) or any(v == _norm(t) for t in (o.get("label") or {}).values()):
            return o
    for o in opts:  # a model may answer "State Bank of India (SBI)" for the sbi option
        if any(_norm(t) and (_norm(t) in v or v in _norm(t)) for t in (o.get("label") or {}).values() if len(_norm(t)) >= 4 and len(v) >= 4):
            return o
    return None


def normalise(m: dict, slots: dict) -> dict:
    """Keep only values this manifest can use. Option slots become option ids; free-text and numeric slots stay as given;
    an option slot (purpose, period) holding something that is not one of its options is dropped, so it is asked."""
    out: dict = {}
    for k, v in (slots or {}).items():
        if v in (None, ""):
            continue
        if k in m["options"]:
            o = option_for(m, k, v)
            if o is not None:
                out[k] = o["id"]
            elif k in NUMERIC and isinstance(v, (int, float)):
                out[k] = int(v)
            elif k in FREE_TEXT:
                out[k] = str(v)
        elif k in NUMERIC:
            try:
                out[k] = int(float(str(v).replace(",", "")))
            except ValueError:
                pass
        elif k in FREE_TEXT:
            out[k] = str(v)
    return out


def missing_required(m: dict, slots: dict) -> list[str]:
    return [s for s in m["required"] if s not in slots]


def ask_payload(m: dict, slot: str, lang: str) -> dict:
    """The question and its options in every language: {"slot", "question_by_lang", "options": [{"id", "label_by_lang"}]}."""
    q = m["questions"].get(slot) or {"en": f"Please tell me the {slot}."}
    q = {l: q.get(l) or q.get("en") for l in LANGS}
    opts = [{"id": o["id"], "label_by_lang": {l: _label(o, l) for l in LANGS}} for o in (m["options"].get(slot) or [])][:4]
    return {"slot": slot, "question_by_lang": q, "options": opts}


def match_option(m: dict, slot: str, text: str) -> Optional[str]:
    o = option_for(m, slot, text)
    return o["id"] if o else None


def apply_defaults(m: dict, slots: dict) -> tuple[dict, list[str]]:
    """Fill every missing required slot from the manifest's defaults. Returns (slots, the slot names that were assumed)."""
    out, assumed = dict(slots), []
    for s in missing_required(m, slots):
        d = m["defaults"].get(s)
        if d is not None:
            out[s] = d
            assumed.append(s)
    return out, assumed


def _value(m: dict, slot: str, v):
    o = option_for(m, slot, v) if slot in m["options"] else None
    if o is None:
        return v
    return o.get("value", o["id"]) if "value" in o else _label(o, "en")


def _month(period: str, today: Optional[date] = None) -> str:
    t = today or date.today()
    if period == "last_month":
        y, mo = (t.year - 1, 12) if t.month == 1 else (t.year, t.month - 1)
        return f"{y:04d}-{mo:02d}"
    return f"{t.year:04d}-{t.month:02d}"


def to_context(kind: str, m: dict, slots: dict, allowed: Optional[set] = None, today: Optional[date] = None) -> dict:
    """Slots -> the DocAgent context. Option contexts first, then the explicit slots on top; keys the skill does not take are dropped."""
    ctx: dict = {}
    for slot, v in slots.items():
        o = option_for(m, slot, v) if slot in m["options"] else None
        if o is not None and o.get("context"):
            ctx.update(o["context"])
    for slot, v in slots.items():
        if slot == "period":
            ctx["month"] = _month(_value(m, slot, v) if isinstance(_value(m, slot, v), str) else str(v), today)
            continue
        key = m["context_keys"].get(slot, slot)
        val = _value(m, slot, v)
        if slot == "purpose" and "scheme" in ctx:
            ctx.setdefault("purpose", val)           # the option's own scheme text stays; purpose is kept for skills that take it
            continue
        ctx[key] = val
    if allowed is not None:
        ctx = {k: v for k, v in ctx.items() if k in allowed}
    return ctx


def assumed_notes(m: dict, assumed: list[str], slots: dict, lang: str) -> list[str]:
    """One printable line per assumed slot, in the owner's language: 'ASSUMED ...: purpose = For a bank loan'."""
    lang = lang_of(lang)
    out = []
    for s in assumed:
        o = option_for(m, s, slots.get(s))
        val = _label(o, lang) if o else str(slots.get(s))
        out.append(f"{SLOT_LABEL.get(s, {}).get(lang, s)}: {val}")
    return out


def proceed_line(m: dict, assumed: list[str], slots: dict, lang: str) -> str:
    return PROCEED[lang_of(lang)].format(items="; ".join(assumed_notes(m, assumed, slots, lang)))
