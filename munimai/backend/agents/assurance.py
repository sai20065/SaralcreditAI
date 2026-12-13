"""
Assurance agent — the trust layer's aggregator and the Certificate of Assurance.

Runs the four inspectors (backend/agents/inspectors.py), decides whether the file
is ready to seal under the **hard-gate-plus-caveats** policy, assembles the
per-claim **proof table** a bank relies on, and mints the **Certificate of
Assurance** when the required checks pass.

Policy:
  * Required (must pass to seal): identity (Udyam/PAN/GSTIN/consent), bill
    arithmetic + GSTIN + no duplicates, no financial-claim mismatch, cross-source
    hard agreement.
  * Soft (allowed, shown as caveats on the certificate): thin credit-bureau file
    and similar indicative items.
  * ready_to_seal  <=>  no blockers. Caveats never block.

Pure and deterministic — no model, no DB, no network — so it unit-tests like
bank_market.py and runs the same on the owner side (before sealing) and the bank
side (after unlocking).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from . import inspectors as I

GRADE_FULL = "fully_assured"
GRADE_CAVEAT = "assured_with_caveats"
GRADE_NOT_READY = "not_ready"

GRADE_LABEL = {
    GRADE_FULL: "Fully assured",
    GRADE_CAVEAT: "Assured with caveats",
    GRADE_NOT_READY: "Not ready to seal",
}


def _proof_table(bill: dict, fin: dict, idn: dict) -> list[dict]:
    """One row per owner claim: claim -> source -> recomputed -> status + proof."""
    table = []
    for c in fin.get("claims", []):
        table.append({
            "claim": c["claim"], "claimed": c["claimed"], "source": c["source"],
            "verified_as": c["recomputed"], "status": c["status"], "proof": c["proof"],
        })
    for c in idn.get("checks", []):
        if c["label"] in ("Udyam registration", "PAN", "GSTIN"):
            table.append({
                "claim": c["label"], "claimed": c["detail"], "source": "Issuing authority format + checksum",
                "verified_as": "valid" if c["ok"] else "INVALID", "status": "match" if c["ok"] else "mismatch",
                "proof": "checksum",
            })
    if bill.get("checked"):
        table.append({
            "claim": "Uploaded bills", "claimed": f"{bill['checked']} bill(s)",
            "source": "Per-invoice arithmetic + GSTIN + duplicate scan",
            "verified_as": f"{bill['passed']}/{bill['checked']} passed",
            "status": "match" if bill["ok"] else "mismatch", "proof": "per-bill hashes",
        })
    return table


# Short disclaimer shown on the certificate face itself (CCO roundtable point),
# in the three owner-facing languages. Kept terse so it fits on the cert card.
CERT_DISCLAIMER = {
    "en": "Private attestation by SaralcreditAI — not a government endorsement, credit score or lending decision.",
    "hi": "SaralcreditAI द्वारा निजी सत्यापन — यह सरकारी अनुमोदन, क्रेडिट स्कोर या ऋण निर्णय नहीं है।",
    "kn": "SaralcreditAI ಮೂಲಕ ಖಾಸಗಿ ದೃಢೀಕರಣ — ಇದು ಸರ್ಕಾರಿ ಅನುಮೋದನೆ, ಕ್ರೆಡಿಟ್ ಸ್ಕೋರ್ ಅಥವಾ ಸಾಲ ನಿರ್ಧಾರವಲ್ಲ.",
}


def assure(file: dict, signer=None) -> dict:
    """Full assurance result for one consented file, with the certificate when ready.

    ``signer`` is an optional callable (certificate dict -> signature dict) used to
    attach an Ed25519 attestation signature; see backend/agents/attestation.py.
    When omitted, the certificate is minted unsigned and the function stays pure
    and deterministic, so it unit-tests without any key material.
    """
    bill = I.bill_inspector(file)
    fin = I.financial_inspector(file)
    idn = I.identity_inspector(file)
    con = I.consistency_inspector(file)
    inspectors = {"bill": bill, "financial": fin, "identity": idn, "consistency": con}

    blockers: list[str] = []
    caveats: list[str] = []

    # --- required (hard) checks ---
    if not idn["ok"]:
        bad = [c["label"] for c in idn["checks"] if c["label"] in
               ("Udyam registration", "PAN", "GSTIN", "Consent") and not c["ok"]]
        blockers.append("Fix identity/consent: " + ", ".join(bad))
    if bill["unverifiable"]:
        blockers.append("Upload bills so purchases/sales can be verified")
    elif not bill["ok"]:
        for b in bill["bills"]:
            if not b["ok"]:
                blockers.append(f"Bill {b['id']}: " + "; ".join(b["reasons"]))
    if fin["unverifiable"]:
        blockers.append("No financial source data to verify the stated figures")
    elif not fin["ok"]:
        for c in fin["claims"]:
            if c["status"] == "mismatch":
                blockers.append(f"{c['claim']} does not match its source ({c['claimed']} vs {c['recomputed']})")
    if not con["ok"]:
        for r in con["rows"]:
            if not r["ok"] and not r["soft"]:
                blockers.append(f"Sources disagree: {r['label']} ({r['detail']})")

    # --- soft checks -> caveats ---
    for r in con.get("soft_flags", []):
        caveats.append(r["detail"])

    ready = not blockers
    grade = GRADE_NOT_READY if blockers else (GRADE_CAVEAT if caveats else GRADE_FULL)
    proof_table = _proof_table(bill, fin, idn)

    cert = None
    if ready:
        content = {
            "file_id": file.get("id"),
            "proofs": [[r["claim"], r["verified_as"], r["status"]] for r in proof_table],
            "grade": grade,
            "caveats": sorted(caveats),
        }
        digest = hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        now = datetime.now(timezone.utc)
        cert = {
            "id": "SCAI-" + digest[:10].upper(),
            "content_hash": "sha256:" + digest,
            "issued_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expires_in_days": file.get("expiryDays"),
            "grade": grade,
            "grade_label": GRADE_LABEL[grade],
            "checks_passed": [inspectors[k]["name"] for k in ("bill", "financial", "identity", "consistency")
                              if inspectors[k]["ok"]],
            "caveats": sorted(caveats),
            "issuer": ("SaralcreditAI — a private attestation that the data was captured "
                       "from the source shown and sealed unaltered. Not a government endorsement, "
                       "a credit score, a lending decision or a guarantee."),
            "disclaimer": dict(CERT_DISCLAIMER),
        }
        if signer is not None:
            sig = signer(cert)
            if sig:
                cert["signature"] = sig

    return {
        "file_id": file.get("id"),
        "grade": grade,
        "grade_label": GRADE_LABEL[grade],
        "ready_to_seal": ready,
        "blockers": blockers,
        "caveats": sorted(caveats),
        "proof_table": proof_table,
        "inspectors": inspectors,
        "certificate": cert,
    }
