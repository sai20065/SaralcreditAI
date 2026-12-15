"""
What a lender typically asks a small business to hand over for a term loan or working capital.

This is general practice, not any one bank's form: banks differ, so every line says so and the pack tells the owner to
confirm with the lender. A document is only reported as "seen" when its text or file name matches; absence of a match means
"not seen in your uploaded documents", never "you do not have it".
"""

from __future__ import annotations

import re

GENERAL = "general practice, confirm with your bank"

# level: required | conditional | optional
MSME_LOAN = [
    {"id": "pan", "label": "PAN of the owner or business", "level": "required", "patterns": [r"\b[A-Z]{5}\d{4}[A-Z]\b", r"permanent account number"]},
    {"id": "id_proof", "label": "Photo ID of the owner", "level": "required", "patterns": [r"aadhaar|aadhar", r"voter", r"passport", r"driving licen[cs]e"]},
    {"id": "address", "label": "Address proof of the business premises", "level": "required", "patterns": [r"electricity|power bill", r"rent agreement|lease", r"property tax|water bill"]},
    {"id": "udyam", "label": "Udyam registration certificate", "level": "required", "patterns": [r"udyam"]},
    {"id": "bank_statement", "label": "Bank statements for the last 6 to 12 months", "level": "required", "patterns": [r"bank statement|account statement|statement of account", r"\bifsc\b"]},
    {"id": "gst", "label": "GST registration certificate (if registered)", "level": "conditional", "patterns": [r"\bgstin\b|goods and services tax|gst registration"]},
    {"id": "trade_licence", "label": "Trade or shop licence (if your trade needs one)", "level": "conditional", "patterns": [r"trade licen[cs]e|shop and establishment|factory licen[cs]e|fssai"]},
    {"id": "quotation", "label": "Quotation or invoice for machinery or goods to be bought (term loan)", "level": "conditional", "patterns": [r"quotation|proforma|estimate"]},
    {"id": "partnership", "label": "Partnership deed or company papers (if not a proprietorship)", "level": "conditional", "patterns": [r"partnership deed|memorandum of association|certificate of incorporation"]},
    {"id": "financials", "label": "Books summary or financial statements prepared by an accountant (if available)", "level": "optional", "patterns": [r"balance sheet|profit and loss|financial statement"]},
]


def check(documents: list[tuple[str, str]], profile: list[dict] = MSME_LOAN) -> list[dict]:
    """documents: (file name, extracted text) pairs. Returns each requirement with seen=True/False."""
    out = []
    for req in profile:
        pats = [re.compile(p, re.I) for p in req["patterns"]]
        hit = next((name for name, text in documents if any(p.search(f"{name}\n{text or ''}") for p in pats)), None)
        out.append({"id": req["id"], "label": req["label"], "level": req["level"], "seen": hit is not None, "where": hit, "basis": GENERAL})
    return out
