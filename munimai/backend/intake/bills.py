"""
Exact reading of the two papers that carry money in a fixed layout: a typed GST tax invoice and a UPI payment
screenshot. No model is involved, so it is instant and every figure is copied, never guessed. Anything these
do not recognise goes to the ledger worker as before.

One upload can hold several invoices (a purchase and the matching sale stapled into one PDF), so the text is
split first and each invoice is recorded on its own.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

_TITLE = re.compile(r"(?m)^[ \t]*TAX INVOICE\b")
_TOTAL = re.compile(r"Grand Total[^\d\n₹]*\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d{1,2})?)", re.I)
_TAXABLE = re.compile(r"Total Taxable Value\s*(?:₹|Rs\.?)?\s*([\d,]+\.\d{2})", re.I)
_TAX = re.compile(r"\b(CGST|SGST|IGST)\s*@\s*([\d.]+)\s*%\s*(?:₹|Rs\.?)?\s*([\d,]+\.\d{2})", re.I)
_INVOICE_NO = re.compile(r"(?:Invoice|Bill)\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,})", re.I)
_INVOICE_DATE = re.compile(r"Invoice Date\s*[:\-]?\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", re.I)
_GSTIN = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def _money(s: str) -> float:
    return float(s.replace(",", ""))


def _iso(d: int, m: int, y: int) -> Optional[str]:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def split_invoices(text: str) -> list[str]:
    """One piece per invoice. Text before the first title stays with the first piece."""
    starts = [m.start() for m in _TITLE.finditer(text or "")]
    if len(starts) < 2:
        return [text]
    cuts = [0] + starts[1:] + [len(text)]
    pieces = [text[a:b] for a, b in zip(cuts, cuts[1:])]
    # a title repeated on a continuation page has no total of its own: keep it with the invoice before it
    merged: list[str] = []
    for piece in pieces:
        if merged and not _TOTAL.search(merged[-1]):
            merged[-1] += piece
        else:
            merged.append(piece)
    return merged


def _seller(lines: list[str]) -> Optional[str]:
    """The issuer's name is the first line under the title block."""
    for i, line in enumerate(lines):
        if _TITLE.match(line):
            for name in lines[i + 1:i + 4]:
                if not re.search(r"ISSUED UNDER|CGST ACT|^\d{4}\)|^\(", name, re.I):
                    return name
            break
    return None


def _buyer(lines: list[str]) -> Optional[str]:
    seen_billed_to = False
    for i, line in enumerate(lines):
        if re.search(r"billed to|bill to|^buyer", line, re.I):
            seen_billed_to = True
            m = re.match(r"(?:bill(?:ed)? to|buyer)\s*[:\-]\s*(.{3,})", line, re.I)
            if m:
                return m.group(1)
        elif seen_billed_to and re.match(r"name\s*:", line, re.I):
            rest = line.split(":", 1)[1].strip()
            return rest or (lines[i + 1] if i + 1 < len(lines) else None)
    return None


def parse_tax_invoice(piece: str) -> Optional[dict]:
    """The fields of one typed tax invoice, or None when the layout is not clear enough to be sure."""
    total = _TOTAL.search(piece or "")
    number = _INVOICE_NO.search(piece or "")
    if not total or not number:
        return None
    lines = [ln.strip() for ln in piece.splitlines() if ln.strip()]
    seller, buyer = _seller(lines), _buyer(lines)
    if not seller or not buyer:
        return None
    amount = _money(total.group(1))
    taxes = [(float(rate), _money(value)) for _, rate, value in _TAX.findall(piece)]
    charged = [(r, v) for r, v in taxes if v > 0]
    taxable = _TAXABLE.search(piece)
    doubt = None
    if taxable and charged and abs(_money(taxable.group(1)) + sum(v for _, v in charged) - amount) > 1:
        doubt = "the taxable value and tax on this invoice do not add up to its total"
    gstins = _GSTIN.findall(piece)
    d = _INVOICE_DATE.search(piece)
    return {"seller_name": seller, "buyer_name": buyer, "amount_rupees": amount,
            "invoice_no": number.group(1), "date": _iso(int(d.group(1)), int(d.group(2)), int(d.group(3))) if d else None,
            "gst_rate_percent": sum(r for r, _ in charged) if charged else None, "category": None,
            "seller_gstin": gstins[0] if gstins else None,
            "buyer_gstin": next((g for g in gstins[1:] if g != gstins[0]), None) if gstins else None,
            "doubt": doubt}


def is_payment_receipt(text: str) -> bool:
    low = re.sub(r"[ \t]+", " ", (text or "").lower())
    return "payment successful" in low or ("paid to" in low and ("upi ref" in low or "upi id" in low))


def parse_payment_receipt(text: str) -> Optional[dict]:
    """A UPI app's "payment successful" screen. The payee is the seller; the invoice number in the note, if any,
    links the money to the bill so the same sale is not counted twice."""
    if not is_payment_receipt(text):
        return None
    payee = re.search(r"Paid to\s*:?[ \t]+([^\n]+)", text, re.I)
    amount = re.search(r"₹\s*([\d,]+(?:\.\d{1,2})?)", text)
    doubt = None
    if not amount:
        amount = re.search(r"(?m)^\s*([\d,]{2,}(?:\.\d{1,2})?)\s*$", text)
        doubt = "the rupee sign was not clear, so please check the amount"
    if not amount or not payee:
        return None
    d = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})\b", text)
    utr = re.search(r"UPI\s*Ref(?:\s*No)?\.?\s*:?\s*(\d{9,})", text, re.I)
    txn = re.search(r"\b(T\d{15,})\b", text)
    bill = re.search(r"\b((?:INV|BILL)[/\-][A-Z0-9/\-]+)", text, re.I)
    ref = utr.group(1) if utr else (txn.group(1) if txn else None)
    return {"seller_name": re.split(r"\s{2,}", payee.group(1).strip())[0], "buyer_name": None,
            "amount_rupees": _money(amount.group(1)), "invoice_no": bill.group(1) if bill else None,
            "date": _iso(int(d.group(1)), _MONTHS.get(d.group(2).lower(), 0), int(d.group(3))) if d else None,
            "gst_rate_percent": None, "category": "UPI receipt",
            "external_ref": f"upi:{ref}" if ref else None, "doubt": doubt}


def record(agent, business_id: int, text: str, *, trace=None) -> list:
    """Every money entry in one upload, through the LedgerAgent. Parsed exactly where possible."""
    receipt = parse_payment_receipt(text)
    if receipt:
        return [agent.from_text(business_id, text, source="upi", source_media_id="sim", trace=trace, parsed=receipt)]
    entries = []
    for piece in split_invoices(text):
        entries.append(agent.from_text(business_id, piece, source="bill_photo", source_media_id="sim",
                                       trace=trace, parsed=parse_tax_invoice(piece)))
    return entries


def reply_text(entries: list) -> str:
    """What the owner is told: what went into the books, what was already there, what needs a look."""
    new = [e for e in entries if not e.duplicate]
    parts = []
    for e in new:
        money = f"Rs {e.amount_paise / 100:,.2f} ({e.direction}, {e.category})"
        if e.gst_rate_bp:
            money += f", GST {e.gst_rate_bp / 100:.0f}%"
        if e.needs_review:
            parts.append(f"I've recorded a draft entry of {money} but need you to check it: {e.review_reason}.")
        else:
            parts.append(f"Recorded: {money}. Added to your books.")
    old = len(entries) - len(new)
    if old:
        parts.append("That is already in your books, so I did not add it again." if old == 1 and not new
                     else f"{old} {'entry was' if old == 1 else 'entries were'} already in your books, so not added again.")
    return "\n".join(parts)
