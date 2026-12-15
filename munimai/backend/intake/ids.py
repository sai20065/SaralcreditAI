"""
Identifier formats and checksums, the way a bank's back office checks them before anything else.

Everything here is a mechanical check: a number that passes is well-formed, not proven genuine (only the issuing authority can say
that), and a number that fails is more likely misread or mistyped than forged. Output that leaves this module is masked.
"""

from __future__ import annotations

import re
from typing import Optional

PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
UDYAM_RE = re.compile(r"\b(UDYAM-[A-Z]{2}-\d{2}-\d{7})\b")
IFSC_RE = re.compile(r"\b([A-Z]{4}0[A-Z0-9]{6})\b")
PIN_RE = re.compile(r"(?<!\d)([1-9]\d{5})(?!\d)")
AADHAAR_RE = re.compile(r"(?<!\d)(\d{4}\s?\d{4}\s?\d{4})(?!\d)")
PAN_HOLDER = {"P": "individual", "C": "company", "H": "Hindu undivided family", "F": "firm", "A": "association of persons",
              "T": "trust", "B": "body of individuals", "L": "local authority", "J": "artificial juridical person", "G": "government"}

_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
      [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1], [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
      [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
      [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1], [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]
_GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def verhoeff_ok(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def aadhaar_ok(raw: str) -> bool:
    digits = re.sub(r"\s", "", raw)
    return len(digits) == 12 and digits[0] not in "01" and verhoeff_ok(digits)


def gstin_ok(g: str) -> bool:
    """15 characters; the last is a check character over the first 14 (base-36 weighted sum)."""
    if not GSTIN_RE.fullmatch(g):
        return False
    total = 0
    for i, ch in enumerate(g[:14]):
        v = _GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _GST_CHARS[(36 - total % 36) % 36] == g[14]


def pan_ok(p: str) -> bool:
    return bool(PAN_RE.fullmatch(p)) and p[3] in PAN_HOLDER


def pan_of_gstin(g: str) -> Optional[str]:
    return g[2:12] if GSTIN_RE.fullmatch(g or "") else None


def udyam_ok(u: str) -> bool:
    return bool(re.fullmatch(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", u or ""))


def ifsc_ok(i: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", i or ""))


def mask(kind: str, value: str) -> str:
    """What may be shown or stored in a report: the last four characters only for PAN and Aadhaar, the whole value for the rest."""
    v = re.sub(r"\s", "", value or "")
    if kind in ("pan", "aadhaar"):
        return ("X" * max(0, len(v) - 4)) + v[-4:]
    return value
