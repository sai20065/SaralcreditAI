"""
The made-up MSMEs in testdata/synthetic_msmes/: the files exist, say they are synthetic, and agree with their own books and manifests.
No database, no model.

Run (from munimai/):  python -m pytest eval/test_synthetic_msmes.py -v      (build first: python -m testdata.synthetic_msmes.build)
"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from backend.docstore import classify, extract_facts
from backend.pdfdoc import inr
from testdata.synthetic_msmes.build import BANNER, UNITS, gstin, split_tax

ROOT = Path(__file__).resolve().parent.parent / "testdata" / "synthetic_msmes"
SLUGS = [u["slug"] for u in UNITS]

if not all((ROOT / s / "manifest.json").exists() for s in SLUGS):         # the files are not committed: build them, deterministically
    from testdata.synthetic_msmes.build import build_unit
    for _u in UNITS:
        build_unit(_u)


def _manifest(slug: str) -> dict:
    return json.loads((ROOT / slug / "manifest.json").read_text(encoding="utf-8"))


def _text(p: Path) -> str:
    side = p.with_suffix(p.suffix + ".txt")
    if side.exists():
        return side.read_text(encoding="utf-8")
    with pymupdf.open(p) as d:
        return "\n".join(pg.get_text() for pg in d)


def test_there_are_between_50_and_60_documents_and_every_listed_file_exists():
    total = 0
    for s in SLUGS:
        m = _manifest(s)
        total += len(m["files"])
        assert m["documents"] == len(m["files"])
        for f in m["files"]:
            assert (ROOT / s / f["file"]).stat().st_size > 1000, f["file"]
    assert 50 <= total <= 60


def test_the_mix_covers_certificates_bills_handwriting_and_upi():
    names = [f["file"] for s in SLUGS for f in _manifest(s)["files"]]
    for part in ("udyam_certificate", "gst_registration_certificate", "pan_card", "trade_licence", "invoices/sales_", "invoices/purchase_",
                 "handwritten_cashbook", "phonepe_style_statement", "phonepe_style_screenshot", "bank_account_statement", "gstr3b"):
        assert any(part in n for n in names), part
    assert any(n.endswith(".jpg") and "invoices" in n for n in names), "no photographed bill"


@pytest.mark.parametrize("slug", SLUGS)
def test_every_pdf_says_it_is_synthetic(slug):
    for f in _manifest(slug)["files"]:
        p = ROOT / slug / f["file"]
        if p.suffix == ".pdf":
            assert "SYNTHETIC TEST DOCUMENT" in " ".join(_text(p).split()), f["file"]


@pytest.mark.parametrize("slug", SLUGS)
def test_identifiers_are_in_the_real_format_and_agree_with_the_certificates(slug):
    m = _manifest(slug)
    unit = next(u for u in UNITS if u["slug"] == slug)
    assert m["gstin"] == gstin(unit["code"], unit["pan"]) and len(m["gstin"]) == 15
    assert extract_facts(_text(ROOT / slug / "certificates" / "gst_registration_certificate.pdf"))["gstin"] == m["gstin"]
    assert extract_facts(_text(ROOT / slug / "certificates" / "udyam_certificate.pdf"))["udyam"] == m["udyam"]
    assert classify(_text(ROOT / slug / "certificates" / "udyam_certificate.pdf")) == "udyam_certificate"
    assert classify(_text(ROOT / slug / "certificates" / "gst_registration_certificate.pdf")) == "gst_certificate"


@pytest.mark.parametrize("slug", SLUGS)
def test_manifest_totals_equal_the_books_and_every_invoice_adds_up(slug):
    m = _manifest(slug)
    books = json.loads((ROOT / slug / "books.json").read_text(encoding="utf-8"))
    assert m["entries"] == len(books)
    assert m["money_in_rupees"] == sum(b["gross"] for b in books if b["direction"] == "in") / 100
    assert m["money_out_rupees"] == sum(b["gross"] for b in books if b["direction"] == "out") / 100
    assert all(isinstance(b["gross"], int) and b["gross"] > 0 for b in books)
    for f in (x for x in m["files"] if "invoice_no" in x["facts"]):
        t = f["facts"]
        assert round(t["taxable_rupees"] + t["gst_rupees"], 2) == t["gross_rupees"], f["file"]
        assert inr(round(t["gross_rupees"] * 100)) in " ".join(_text(ROOT / slug / f["file"]).split()), f["file"]   # the bill shows its own total
    assert split_tax(10500, 500) == (10000, 500) and split_tax(777, None) == (777, 0)


def test_the_planted_problems_are_really_in_the_books():
    m = _manifest("sri-ganesh-stores")
    books = json.loads((ROOT / "sri-ganesh-stores" / "books.json").read_text(encoding="utf-8"))
    dup = next(p for p in m["planted_issues"] if p["kind"] == "duplicate_purchase_invoice")
    assert sum(1 for b in books if b["invoice"] == dup["invoice"] and b["gross"] == dup["amount_rupees"] * 100) == 2
    assert any(b["party_gstin"] and not b["invoice"] and b["direction"] == "out" for b in books)
    assert _manifest("lakshmi-tailoring")["planted_issues"] == []


def test_the_real_auditor_finds_every_planted_problem_and_nothing_else_serious():
    from datetime import date
    from backend.agents.auditor import audit_rows
    for slug in SLUGS:
        books = json.loads((ROOT / slug / "books.json").read_text(encoding="utf-8"))
        rows = [dict(id=i, entry_date=date.fromisoformat(b["date"]), direction=b["direction"], amount_paise=b["gross"], category=b["category"],
                     counterparty=b["party"], gst_rate_bp=b["rate_bp"], needs_review=False, invoice_no=b["invoice"] or None,
                     counterparty_gstin=b["party_gstin"] or None) for i, b in enumerate(books, 1)]
        found = {(f.rule, f.severity) for f in audit_rows(rows, [], date(2026, 12, 3))} - {("no_2b_loaded", "info")}
        planted = {(p["auditor_rule"], p["severity"]) for p in _manifest(slug)["planted_issues"]}
        assert found == planted, (slug, found, planted)
