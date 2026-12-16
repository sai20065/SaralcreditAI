"""
What is this paper? A scored match over the words and identifiers on it, never a guess dressed up as certainty.

Each document type has weighted evidence. The type with the most evidence wins, but only when it clears a minimum and leads the
runner-up; otherwise the answer is "unknown" and the owner is asked. Confidence is the share of the winner's evidence found.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import ids

# type -> (label, [(pattern, weight)], what a lender uses it for)
TYPES: dict[str, tuple[str, list[tuple[str, float]], str]] = {
    "pan_card": ("PAN card", [(r"income tax department", 2), (r"permanent account number", 2), (r"\b[A-Z]{5}\d{4}[A-Z]\b", 1.5)], "identity"),
    "itr": ("Income tax return acknowledgement", [(r"income tax return", 4), (r"assessment year", 1), (r"\bitr-?[1-7v]\b", 1)], "financials"),
    "tds_certificate": ("TDS certificate", [(r"form no\.? ?16a|form 16a", 4), (r"tax deducted at source", 1.5)], "financials"),
    "credit_report": ("Credit report", [(r"credit report", 3), (r"\bcibil\b", 2), (r"credit score|msme rank", 1)], "credit history"),
    "payment_receipt": ("Payment receipt", [(r"payment successful", 3), (r"upi ref|upi id", 2), (r"paid to", 1)], "books"),
    "account_book": ("Account book page", [(r"ledger account|cash book", 4), (r"particulars", 1), (r"\bdebit\b|\bcredit\b", 1)], "books"),
    "aadhaar": ("Aadhaar", [(r"unique identification authority", 2), (r"\baadhaa?r\b", 2), (r"आधार", 2), (r"(?<!\d)\d{4}\s\d{4}\s\d{4}(?!\d)", 1.5)], "identity"),
    "voter_id": ("Voter ID", [(r"election commission", 2), (r"\bepic\b", 1.5), (r"elector'?s photo identity", 2)], "identity"),
    "passport": ("Passport", [(r"republic of india", 1), (r"\bpassport\b", 2), (r"place of birth", 1)], "identity"),
    "driving_licence": ("Driving licence", [(r"driving licen[cs]e", 2.5), (r"transport department", 1), (r"\bdl no\b", 1.5)], "identity"),
    "udyam": ("Udyam registration", [(r"udyam registration", 2.5), (r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", 3), (r"ministry of micro", 1)], "business registration"),
    "gst_certificate": ("GST registration certificate", [(r"goods and services tax", 1.5), (r"registration certificate", 1), (r"\bgstin\b", 1.5),
                                                          (r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", 2), (r"form gst reg", 3)], "business registration"),
    "bank_statement": ("Bank statement", [(r"statement of account|account statement", 2.5), (r"opening balance", 1.5), (r"closing balance", 1.5),
                                          (r"\bifsc\b", 1), (r"withdrawal|deposit", 1), (r"\bbalance\b", 0.5)], "cash flow"),
    "utility_bill": ("Electricity or utility bill", [(r"electricity|power supply|bescom|\bmescom\b|\bhescom\b|\btneb\b", 2), (r"consumer (no|number)", 1.5),
                                                    (r"units consumed|meter reading", 1.5), (r"\brr no\b", 2), (r"water (bill|supply)|property tax", 1.5)], "address"),
    "rent_agreement": ("Rent or lease agreement", [(r"rent agreement|lease deed|leave and licen[cs]e", 3), (r"\blessor\b|\blessee\b|\btenant\b|\blandlord\b", 1.5), (r"monthly rent", 1)], "address"),
    "trade_licence": ("Trade or shop licence", [(r"trade licen[cs]e", 3), (r"shop and establishment", 3), (r"factory licen[cs]e", 3), (r"\bfssai\b|food safety", 2)], "business registration"),
    "quotation": ("Quotation", [(r"quotation", 2.5), (r"proforma invoice", 2.5), (r"estimate (no|number)", 1.5), (r"valid (for|till|until)", 1)], "project cost"),
    "invoice": ("Invoice or bill", [(r"tax invoice|invoice (no|number)", 2.5), (r"bill (no|number)", 1.5), (r"\bqty\b|quantity", 1), (r"grand total|total amount", 1)], "books"),
    "partnership_deed": ("Partnership deed", [(r"partnership deed", 3), (r"\bpartners?\b", 1), (r"profit sharing", 1.5)], "constitution"),
    "incorporation": ("Company papers", [(r"certificate of incorporation", 3), (r"memorandum of association", 3), (r"\bcin\b", 1)], "constitution"),
    "financial_statements": ("Financial statements", [(r"balance sheet", 2.5), (r"profit and loss|profit & loss", 2.5), (r"chartered accountant", 1.5)], "financials"),
}
MIN_EVIDENCE = 2.0
MIN_LEAD = 0.75


@dataclass
class Classification:
    type: str
    label: str
    confidence: float
    evidence: list[str]
    purpose: str
    runner_up: str = ""


def classify(name: str, text: str) -> Classification:
    blob = re.sub(r"[ \t]+", " ", f"{name}\n{text or ''}")  # OCR rows keep column gaps
    scored = []
    for key, (label, pats, purpose) in TYPES.items():
        hit, total, found = 0.0, sum(w for _, w in pats), []
        for pat, w in pats:
            flags = 0 if "[A-Z]" in pat and "(?i)" not in pat else re.I
            if re.search(pat, blob, flags):
                hit += w
                found.append(pat if len(pat) < 30 else pat[:27] + "...")
        if key == "aadhaar":     # the number only counts as evidence when its checksum holds
            nums = [m.group(1) for m in ids.AADHAAR_RE.finditer(blob)]
            if not any(ids.aadhaar_ok(n) for n in nums):
                hit = max(0.0, hit - 1.5)
        scored.append((hit, total, key, found))
    scored.sort(reverse=True)
    best, second = scored[0], scored[1]
    if best[0] < MIN_EVIDENCE or best[0] - second[0] < MIN_LEAD:
        return Classification("unknown", "Not recognised", 0.0, [], "", TYPES[best[2]][0] if best[0] >= 1 else "")
    label, _, purpose = TYPES[best[2]]
    return Classification(best[2], label, round(min(0.97, best[0] / best[1]), 2), best[3], purpose, TYPES[second[2]][0] if second[0] > 0 else "")
