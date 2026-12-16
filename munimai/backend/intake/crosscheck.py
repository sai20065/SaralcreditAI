"""
Read identifiers, names, addresses and dates from the text of each paper, then check the papers against each other.

What a back-office checker does first: do the PAN, name and address agree across papers, does a number pass its own checksum,
is the proof recent enough. Findings say what was seen and what to do; they never say a paper is forged or genuine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

from . import ids
from .classify import Classification

_TITLES = {"shri", "smt", "sri", "mr", "mrs", "ms", "m/s", "messrs", "kumari", "dr", "the"}
_NAME_LINE = re.compile(r"(?im)^\s*(?:name|नाम|consumer name|account holder(?: name)?|holder name|name of (?:the )?(?:enterprise|firm|unit|applicant|proprietor)|proprietor)\s*[:\-]\s*(.+?)\s*$")
_DATE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b|\b(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})\b")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
RECENT_DAYS = 90      # general practice for address proof; each lender sets its own


@dataclass
class Extracted:
    name: str
    cls: Classification
    pan: list[str] = field(default_factory=list)
    gstin: list[str] = field(default_factory=list)
    udyam: list[str] = field(default_factory=list)
    aadhaar: list[str] = field(default_factory=list)
    ifsc: list[str] = field(default_factory=list)
    pin: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    dates: list[date] = field(default_factory=list)


def _dates(text: str) -> list[date]:
    out = []
    for m in _DATE.finditer(text):
        try:
            if m.group(1):
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            else:
                d, mo, y = int(m.group(4)), _MONTHS[m.group(5).lower()[:3]], int(m.group(6))
            out.append(date(y, mo, d))
        except (ValueError, KeyError):
            continue
    return out


def extract(name: str, text: str, cls: Classification) -> Extracted:
    t = text or ""
    aad = [re.sub(r"\s", "", m.group(1)) for m in ids.AADHAAR_RE.finditer(t)]
    return Extracted(
        name=name, cls=cls,
        pan=list(dict.fromkeys(ids.PAN_RE.findall(t))), gstin=list(dict.fromkeys(ids.GSTIN_RE.findall(t))),
        udyam=list(dict.fromkeys(ids.UDYAM_RE.findall(t))), aadhaar=[a for a in dict.fromkeys(aad)],
        ifsc=list(dict.fromkeys(ids.IFSC_RE.findall(t))), pin=list(dict.fromkeys(ids.PIN_RE.findall(t))),
        names=[m.group(1).strip() for m in _NAME_LINE.finditer(t)], dates=_dates(t))


def _tokens(s: str) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split() if w not in _TITLES and len(w) > 1}


def name_match(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _f(sev: str, code: str, msg: str, fix: str) -> dict:
    return {"severity": sev, "code": code, "message": msg, "fix": fix}


def check(docs: list[Extracted], profile: dict, today: date) -> list[dict]:
    """profile: {"business_name","owner_name","udyam","gstin"} as the owner entered them (any may be empty)."""
    out: list[dict] = []
    label = lambda d: d.cls.label if d.cls.type != "unknown" else d.name   # noqa: E731

    bad_gstin: dict[str, list[str]] = {}                     # one finding per number, however many papers carry it
    for d in docs:                                           # numbers that fail their own checksum
        for g in d.gstin:
            if not ids.gstin_ok(g) and label(d) not in bad_gstin.setdefault(g, []):
                bad_gstin[g].append(label(d))
        for a in d.aadhaar:
            if d.cls.type == "aadhaar" and not ids.aadhaar_ok(a):
                out.append(_f("high", "aadhaar_checksum", f"The Aadhaar number on {label(d)} does not pass its check digit.", "Upload a clearer scan."))
        for p in d.pan:
            if not ids.pan_ok(p):
                out.append(_f("medium", "pan_format", f"A PAN on {label(d)} is not in the standard format.", "Check for a misread letter or digit."))

    for where in bad_gstin.values():
        out.append(_f("high", "gstin_checksum", f"The GSTIN on {', '.join(where)} does not pass its check digit.",
                      "Check the number against the certificate; it may be mistyped or misread."))

    pans = {p: d for d in docs for p in d.pan if ids.pan_ok(p)}
    if len(pans) > 1:
        out.append(_f("high", "pan_mismatch", "Different PAN numbers appear across your papers (" + ", ".join(ids.mask("pan", p) for p in pans) + ").",
                      "A business and its owner can each have a PAN. If these should be the same person, correct the paper that is wrong."))
    for d in docs:                                           # the PAN inside a GSTIN is the registrant's PAN
        for g in d.gstin:
            inner = ids.pan_of_gstin(g)
            if inner and pans and inner not in pans and ids.gstin_ok(g):
                out.append(_f("medium", "gstin_pan", "The PAN inside the GSTIN is different from the PAN on your other papers.",
                              "Normal if the business PAN differs from the owner's PAN; otherwise correct one of them."))

    if profile.get("udyam"):
        seen = {u for d in docs for u in d.udyam}
        if seen and profile["udyam"] not in seen:
            out.append(_f("high", "udyam_mismatch", "The Udyam number in your profile is not the one on your Udyam certificate.", "Correct the profile or upload the right certificate."))
    if profile.get("gstin"):
        seen = {g for d in docs for g in d.gstin}
        if seen and profile["gstin"] not in seen:
            out.append(_f("high", "gstin_mismatch", "The GSTIN in your profile is not the one on your GST certificate.", "Correct the profile or upload the right certificate."))

    targets = [x for x in (profile.get("business_name"), profile.get("owner_name")) if x]
    if targets:
        for d in docs:
            for n in d.names:
                if max(name_match(n, t) for t in targets) < 0.34:
                    out.append(_f("medium", "name_differs", f"The name on {label(d)} ('{n}') does not match your business or your name.",
                                  "Lenders need names to agree across papers. Upload a paper in the same name, or add a note explaining the difference."))
                    break

    pins = {p for d in docs if d.cls.type in ("utility_bill", "rent_agreement", "trade_licence", "udyam", "gst_certificate") for p in d.pin}
    if len(pins) > 1:
        out.append(_f("medium", "pin_differs", "Your address papers show different PIN codes (" + ", ".join(sorted(pins)) + ").", "Check they are for the same premises."))

    for d in docs:
        if d.cls.type in ("utility_bill", "bank_statement") and d.dates:
            newest = max(x for x in d.dates if x <= today) if any(x <= today for x in d.dates) else None
            if newest and (today - newest).days > RECENT_DAYS:
                out.append(_f("info", "stale_proof", f"The latest date on {label(d)} is {newest:%d %b %Y}, more than {RECENT_DAYS} days ago.",
                              "Lenders usually want recent proof (general practice, each lender sets its own). Upload a newer one if you have it."))
    return out
