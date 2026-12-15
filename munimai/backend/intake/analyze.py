"""Run recognition and the cross-checks over a business's uploaded documents."""

from __future__ import annotations

from datetime import date
from typing import Optional

import psycopg

from ..docstore import mask_ids
from . import ids
from .classify import classify
from .crosscheck import Extracted, check, extract


def analyse(conn: psycopg.Connection, bid: int, today: Optional[date] = None) -> dict:
    today = today or date.today()
    biz = conn.execute("SELECT display_name, udyam_number, gstin FROM businesses WHERE id=%s", (bid,)).fetchone()
    rows = conn.execute("SELECT filename, text FROM documents WHERE business_id=%s ORDER BY id", (bid,)).fetchall()
    profile = {"business_name": biz[0] or "", "owner_name": "", "udyam": biz[1] or "", "gstin": biz[2] or ""}
    extracted: list[Extracted] = []
    for fn, text in rows:
        extracted.append(extract(fn or "", text or "", classify(fn or "", text or "")))
    docs = []
    for e in extracted:
        found = ([("PAN", ids.mask("pan", p), ids.pan_ok(p)) for p in e.pan] + [("GSTIN", g, ids.gstin_ok(g)) for g in e.gstin] +
                 [("Udyam", u, ids.udyam_ok(u)) for u in e.udyam] + [("Aadhaar", ids.mask("aadhaar", a), ids.aadhaar_ok(a)) for a in e.aadhaar if e.cls.type == "aadhaar"] +
                 [("IFSC", i, ids.ifsc_ok(i)) for i in e.ifsc[:1] if e.cls.type == "bank_statement"])
        docs.append({"file": mask_ids(e.name), "type": e.cls.type, "label": e.cls.label, "confidence": e.cls.confidence,
                     "purpose": e.cls.purpose, "identifiers": [{"kind": k, "value": v, "well_formed": ok} for k, v, ok in found]})
    findings = check(extracted, profile, today)
    unknown = [d["file"] for d in docs if d["type"] == "unknown"]
    return {"documents": docs, "findings": findings, "unrecognised": unknown,
            "by_type": sorted({d["type"] for d in docs if d["type"] != "unknown"}),
            "note": "Checks are mechanical: a well-formed number is not proof it is genuine, and a failed check is more likely a misread than a forgery."}
