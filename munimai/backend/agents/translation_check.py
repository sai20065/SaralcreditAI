"""
Translation Checker (local agent: code rules plus the BGE-M3 embedding service, no new model, no paid API).

The product reasons in English and translates the finished reply into Hindi or Kannada with Bhashini. A machine translation can silently
change a figure ("5 lakh" becoming "15 lakh") or drop the meaning of a sentence. This agent compares the English reply with the
translated one before it ships:

  1. Every number in the English body must still be there (Devanagari and Kannada digits are read as normal digits, and "5 lakh" counts as
     5 or 500000).
  2. The two texts must mean the same thing: cosine similarity of their BGE-M3 vectors (multilingual) has to clear THRESHOLD.

It never edits the translation. When a check fails the gateway keeps the translated reply and sends the English one beside it with a
plain "check the English line" note, so the owner always has the exact wording. If the embedding service is down, only the number check
runs and the result says so.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Optional

from .. import embed_client

# Calibrated on 24 real Bhashini translations (12 answers x Hindi, Kannada): correct pairs scored 0.707 or more; the 528 wrong pairings
# (same loan topics, so hard negatives) peaked at 0.678 with a 95th percentile of 0.602. 0.66 passes every correct pair with margin.
THRESHOLD = 0.66
_DIGITS = {**{chr(0x0966 + i): str(i) for i in range(10)},   # Devanagari
           **{chr(0x0CE6 + i): str(i) for i in range(10)}}   # Kannada
_UNIT = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "लाख": 1e5, "ಲಕ್ಷ": 1e5, "ಲಕ್ಷಗಳು": 1e5,
         "crore": 1e7, "crores": 1e7, "करोड़": 1e7, "करोड": 1e7, "ಕೋಟಿ": 1e7}
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SOURCES = re.compile(r"\(Sources:.*", re.S)


def _ascii_digits(s: str) -> str:
    return "".join(_DIGITS.get(ch, ch) for ch in s)


def numbers(text: str) -> list[tuple[float, float]]:
    """(plain value, value after a following lakh/crore word) for each number in the text."""
    t = _ascii_digits(_SOURCES.sub("", text or ""))
    out = []
    for m in _NUM.finditer(t):
        try:
            v = float(m.group().replace(",", ""))
        except ValueError:
            continue
        nxt = re.match(r"\s*([^\s\d.,;:()]+)", t[m.end():])
        mult = _UNIT.get(nxt.group(1).lower().rstrip(".,")) if nxt else None
        out.append((v, v * mult if mult else v))
    return out


def missing_numbers(en: str, local: str) -> list[float]:
    have = {x for pair in numbers(local) for x in pair}
    return [plain for plain, scaled in numbers(en) if plain not in have and scaled not in have]


def _cos(a: list[float], b: list[float]) -> float:
    d = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return d / (na * nb) if na and nb else 0.0


def similarity(en: str, local: str) -> Optional[float]:
    vecs = embed_client.embed([_SOURCES.sub("", en or "").strip(), _SOURCES.sub("", local or "").strip()])
    if not vecs or len(vecs) != 2:
        return None
    return _cos(vecs[0], vecs[1])


@dataclass
class Check:
    ok: bool
    similarity: Optional[float] = None
    missing: list[float] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    meaning_checked: bool = True


def check(reply_en: str, reply_local: str, threshold: float = THRESHOLD) -> Check:
    miss = missing_numbers(reply_en, reply_local)
    sim = similarity(reply_en, reply_local)
    reasons = []
    if miss:
        reasons.append("number_missing")
    if sim is not None and sim < threshold:
        reasons.append("meaning_drift")
    return Check(ok=not reasons, similarity=sim, missing=miss, reasons=reasons, meaning_checked=sim is not None)
