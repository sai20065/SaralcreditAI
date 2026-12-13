"""
Intent and slots: what does this message want, and which details did the owner already give?

  classify_and_extract(text, lang_hint=None) -> {"intent", "slots", "confidence", "lang"}

Order:
  1. The regex router (backend/router.py). Zero latency, deterministic. If it names an intent that is
     unambiguous, that is the answer and no model is called.
  2. Otherwise one call to the Qwen2.5-7B boss already served on the lab box (vLLM, port 8077, GPU; no new model, no new VRAM) with a strict JSON prompt that lists
     the known intents and the slot names each one understands. Timeout 4 s. Anything wrong with the call or the
     JSON (unreachable, slow, off-schema, unknown intent) falls back to the router's answer. The model can
     never invent an intent or a slot name: both are checked against the tables below.
  3. Slot values the owner wrote in plain digits or scheme names are also read by code, so a document request
     like "DPR for a 5 lakh bank loan" does not have to wait for a model.

INTENT_SLOTS_LLM=0 turns step 2 off: the answer is then exactly what the router says (with code-read slots).
`requests` is imported only inside the model call: it is not a hard dependency of this module.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Optional

from .. import router

INTENTS = ("greeting", "thanks", "capability", "documents", "eligibility", "journey", "dpr", "dossier",
           "application", "document", "export", "receivables", "compliance_check", "fit", "readiness", "unknown")

# the slot names each intent understands; anything else a model returns is dropped
SLOT_NAMES: dict[str, tuple[str, ...]] = {
    "dpr": ("purpose", "loan_size", "scheme", "project_name", "activity", "business_name"),
    "application": ("purpose", "loan_size", "amount", "scheme", "bank", "business_name"),
    "dossier": ("purpose", "bank", "business_name"),
    "document": ("doc_kind", "purpose", "period", "bank", "scheme", "state", "format", "business_name"),
    "receivables": ("period", "business_name"),
    "compliance_check": ("state", "activity", "business_name"),
    "eligibility": ("scheme", "loan_size", "amount", "state", "purpose", "activity", "bank"),
    "fit": ("scheme", "state", "loan_size"),
    "readiness": ("period",),
    "journey": (),
    "documents": ("scheme", "bank"),
    "export": ("format",),
    "greeting": (), "thanks": (), "capability": (), "unknown": (),
}

# intents where the router's wording is specific enough to trust without asking a model
CONFIDENT = frozenset({"greeting", "thanks", "capability", "documents", "dpr", "dossier", "application", "document",
                       "export", "receivables", "compliance_check"})

DEFAULT_LLM_URL = "http://100.86.188.31:8077/v1"
DEFAULT_LLM_MODEL = "qwen2.5-7b"
LLM_TIMEOUT_S = float(os.environ.get("INTENT_SLOTS_TIMEOUT", "4"))


def llm_base() -> str:
    """INTENT_LLM_URL (an OpenAI-style base ending in /v1), read on every call so a test can point it elsewhere."""
    return os.environ.get("INTENT_LLM_URL", DEFAULT_LLM_URL).rstrip("/")


def llm_model() -> str:
    return os.environ.get("INTENT_LLM_MODEL", DEFAULT_LLM_MODEL)

_KN = re.compile(r"[ಀ-೿]")
_HI = re.compile(r"[ऀ-ॿ]")


def llm_enabled() -> bool:
    return os.environ.get("INTENT_SLOTS_LLM", "1") != "0"


def _detect_lang(text: str) -> str:
    """Script ranges: Kannada or Devanagari characters win, otherwise English."""
    kn, hi = len(_KN.findall(text or "")), len(_HI.findall(text or ""))
    if kn == 0 and hi == 0:
        return "en"
    return "kn" if kn >= hi else "hi"


# ------------------------------------------------------------------ slots read by code
_UNITS = {"lakh": 100_000, "lac": 100_000, "lakhs": 100_000, "crore": 10_000_000, "cr": 10_000_000, "crores": 10_000_000,
          "k": 1_000, "thousand": 1_000, "हज़ार": 1_000, "हजार": 1_000, "लाख": 100_000, "करोड़": 10_000_000, "करोड": 10_000_000,
          "ಸಾವಿರ": 1_000, "ಲಕ್ಷ": 100_000, "ಕೋಟಿ": 10_000_000}
_AMT = re.compile(r"(?:rs\.?|₹|inr|रु\.?|ರೂ\.?)?\s*(\d+(?:[.,]\d+)?)\s*(lakhs?|lac|crores?|cr|k|thousand|हज़ार|हजार|लाख|करोड़|करोड|ಸಾವಿರ|ಲಕ್ಷ|ಕೋಟಿ)",
                  re.I)
_DIGITS = str.maketrans({c: str(i) for i, c in enumerate("०१२३४५६७८९")} | {c: str(i) for i, c in enumerate("೦೧೨೩೪೫೬೭೮೯")})
_PLAIN_AMT = re.compile(r"(?:rs\.?|₹|inr|रु\.?|ರೂ\.?)\s*(\d[\d,]*)", re.I)

_SCHEME_WORDS = {
    "pmegp": "PMEGP", "mudra": "MUDRA", "cgtmse": "CGTMSE", "svanidhi": "PM SVANidhi", "stand-up": "Stand-Up India",
    "stand up": "Stand-Up India", "startup india": "Startup India", "vishwakarma": "PM Vishwakarma", "nsic": "NSIC",
    "मुद्रा": "MUDRA", "ಮುದ್ರಾ": "MUDRA", "पीएमईजीपी": "PMEGP", "ಪಿಎಂಇಜಿಪಿ": "PMEGP", "स्वनिधि": "PM SVANidhi",
}
_BANKS = {"sbi": "State Bank of India", "state bank": "State Bank of India", "canara": "Canara Bank", "bank of baroda": "Bank of Baroda",
          "hdfc": "HDFC Bank", "icici": "ICICI Bank", "union bank": "Union Bank of India", "pnb": "Punjab National Bank",
          "एसबीआई": "State Bank of India", "ಎಸ್‌ಬಿಐ": "State Bank of India", "ಕೆನರಾ": "Canara Bank", "कैनरा": "Canara Bank"}
_STATES = ["andhra pradesh", "assam", "bihar", "chhattisgarh", "delhi", "goa", "gujarat", "haryana", "himachal pradesh",
           "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra", "odisha", "punjab", "rajasthan",
           "tamil nadu", "telangana", "uttar pradesh", "uttarakhand", "west bengal"]
_STATE_ML = {"कर्नाटक": "Karnataka", "ಕರ್ನಾಟಕ": "Karnataka", "महाराष्ट्र": "Maharashtra", "ಮಹಾರಾಷ್ಟ್ರ": "Maharashtra",
             "तमिलनाडु": "Tamil Nadu", "ತಮಿಳುನಾಡು": "Tamil Nadu", "गुजरात": "Gujarat", "ಗುಜರಾತ್": "Gujarat"}
_PURPOSE = [
    ("loan", [r"\bbank\b", r"\bloan\b", r"बैंक", r"लोन", r"ऋण", r"कर्ज", r"ಬ್ಯಾಂಕ್", r"ಸಾಲ"]),
    ("scheme", [r"\bscheme\b", r"\bsubsid", r"\bpmegp\b", r"\bmudra\b", r"योजना", r"सब्सिडी", r"ಯೋಜನೆ", r"ಸಬ್ಸಿಡಿ"]),
    ("own", [r"\bmy own\b", r"\bplanning\b", r"\binternal\b", r"\bfor myself\b", r"अपने लिए", r"अपनी योजना", r"ನನ್ನ ಸ್ವಂತ", r"ನನಗಾಗಿ"]),
]
_PERIOD = [
    ("this_month", [r"\bthis month\b", r"इस महीने", r"ಈ ತಿಂಗಳ"]),
    ("last_month", [r"\blast month\b", r"पिछले महीने", r"ಕಳೆದ ತಿಂಗಳ"]),
    ("last_quarter", [r"\bquarter\b", r"तिमाही", r"ತ್ರೈಮಾಸಿಕ"]),
]


DOC_INTENTS = frozenset({"dpr", "application", "dossier", "document"})


def regex_slots(text: str, intent: Optional[str] = None) -> dict:
    """Details the owner wrote outright, read by code. Nothing is inferred; a missing detail stays missing.
    `purpose` is read only for document requests ("DPR for a bank loan"); in a scheme question the word loan says nothing."""
    t = (text or "").translate(_DIGITS)
    low = t.lower()
    slots: dict = {}
    m = _AMT.search(t)
    if m:
        try:
            slots["loan_size"] = int(float(m.group(1).replace(",", "")) * _UNITS[m.group(2).lower()])
        except (ValueError, KeyError):
            pass
    else:
        m = _PLAIN_AMT.search(t)
        if m:
            slots["loan_size"] = int(m.group(1).replace(",", ""))
    for word, name in _SCHEME_WORDS.items():
        if word in low:
            slots["scheme"] = name
            break
    for word, name in _BANKS.items():
        if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", low) if word.isascii() else word in t:
            slots["bank"] = name
            break
    for st in _STATES:
        if st in low:
            slots["state"] = st.title()
            break
    else:
        for word, name in _STATE_ML.items():
            if word in t:
                slots["state"] = name
                break
    for pid, pats in _PERIOD:
        if any(re.search(p, low) for p in pats):
            slots["period"] = pid
            break
    if intent in DOC_INTENTS:
        for pid, pats in _PURPOSE:
            if any(re.search(p, low) for p in pats):
                slots["purpose"] = pid
                break
    return slots


# ------------------------------------------------------------------ the model call
_PROMPT = (
    "You read one message from an Indian micro-business owner (English, Hindi or Kannada) and return JSON only.\n"
    "Choose exactly one intent from this list, with the slots it understands:\n{table}\n"
    "Intent meanings: greeting=hello; thanks=thank you; capability=what can you do or which languages; "
    "documents=which papers to send; eligibility=am I eligible, loan or scheme question; journey=what to do next; "
    "dpr=wants a detailed project report; dossier=wants the bank file or loan file; application=wants a loan "
    "application or letter to the bank; document=wants a named report or checklist or summary as a file; "
    "export=save the last answer as PDF or image; receivables=who owes me money; compliance_check=which "
    "registrations or licences are needed; fit=why am I not eligible or what would make me eligible; "
    "readiness=how ready are my books or credit; unknown=none of these.\n"
    "Rules: fill a slot ONLY if the owner stated it. Never guess. Numbers for loan_size and amount are plain "
    "rupees as integers (5 lakh = 500000). purpose is one of loan, scheme, own. period is one of this_month, "
    "last_month, last_quarter. Copy scheme, bank, state, project_name, business_name, activity as written.\n"
    'Return exactly: {{"intent": "<intent>", "slots": {{}}, "confidence": <0 to 1>}}'
)


def _table() -> str:
    return "\n".join(f"- {i}: {', '.join(SLOT_NAMES[i]) or '(no slots)'}" for i in INTENTS)


def _clean_slots(intent: str, raw) -> dict:
    allowed = SLOT_NAMES.get(intent, ())
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k not in allowed or v is None or isinstance(v, (dict, list, bool)):
            continue
        if isinstance(v, str):
            v = v.strip()[:120]
            if not v or v.lower() in ("null", "none", "unknown", "n/a"):
                continue
        if k in ("loan_size", "amount"):
            try:
                v = int(float(str(v).replace(",", "")))
            except ValueError:
                continue
            if not 0 < v < 10**11:
                continue
        out[k] = v
    return out


def _parse_llm(content: str) -> Optional[dict]:
    """The model's reply as a checked dict, or None when anything is off-schema."""
    content = re.sub(r"<think>.*?</think>", "", content or "", flags=re.S).strip()
    try:
        data = json.loads(content)
    except ValueError:
        m = re.search(r"\{.*\}", content, re.S)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return None
    if not isinstance(data, dict) or data.get("intent") not in INTENTS:
        return None
    try:
        conf = max(0.0, min(1.0, float(data.get("confidence", 0.7))))
    except (TypeError, ValueError):
        conf = 0.7
    return {"intent": data["intent"], "slots": _clean_slots(data["intent"], data.get("slots")), "confidence": conf}


_down_until = 0.0         # circuit breaker: after a failed call the model is skipped for a while, so a dead box costs 4 s once, not per message
BREAKER_S = float(os.environ.get("INTENT_SLOTS_BREAKER_S", "30"))


def _call_llm(text: str) -> Optional[dict]:
    global _down_until
    if time.time() < _down_until:
        return None
    try:
        import requests
    except ImportError:  # pragma: no cover
        return None
    body = {
        "model": llm_model(),
        "messages": [{"role": "system", "content": _PROMPT.format(table=_table())},
                     {"role": "user", "content": (text or "")[:600]}],
        "temperature": 0.0, "max_tokens": 200,
        "response_format": {"type": "json_object"},
    }
    try:
        r = requests.post(llm_base() + "/chat/completions", json=body, timeout=LLM_TIMEOUT_S)
        r.raise_for_status()
        return _parse_llm(r.json()["choices"][0]["message"]["content"])
    except Exception:
        _down_until = time.time() + BREAKER_S
        return None


def reachable(timeout: float = 2.0) -> bool:
    try:
        import requests
        return requests.get(llm_base() + "/models", timeout=timeout).ok
    except Exception:
        return False


# ------------------------------------------------------------------ the one entry point
def classify_and_extract(text: str, lang_hint: Optional[str] = None) -> dict:
    lang = lang_hint if lang_hint in ("en", "hi", "kn") else _detect_lang(text)
    routed = router.classify(text)
    slots = regex_slots(text, routed)
    scheme_named = "scheme" in slots
    if routed != "unknown" and (routed in CONFIDENT or (routed == "eligibility" and scheme_named)):
        return {"intent": routed, "slots": _only_allowed(routed, slots), "confidence": 0.95, "lang": lang}
    if llm_enabled():
        got = _call_llm(text)
        if got is not None and got["intent"] != "unknown":
            merged = {**_only_allowed(got["intent"], regex_slots(text, got["intent"])), **got["slots"]}  # the model's reading wins where both gave a value
            return {"intent": got["intent"], "slots": merged, "confidence": got["confidence"], "lang": lang}
    return {"intent": routed, "slots": _only_allowed(routed, slots), "confidence": 0.6 if routed != "unknown" else 0.2, "lang": lang}


def _only_allowed(intent: str, slots: dict) -> dict:
    allowed = SLOT_NAMES.get(intent, ())
    return {k: v for k, v in slots.items() if k in allowed}
