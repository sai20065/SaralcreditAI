"""
Exact reading of invoices and payment screenshots, the OCR clean-up, and the paper types that used to be
confused. Pure functions on made-up text: no database, no model, no OCR engine.
"""

from __future__ import annotations

from backend import docstore, ocr, router
from backend.intake import bills, crosscheck
from backend.intake.classify import classify

INVOICE = """TAX INVOICE - INWARD SUPPLY (ISSUED UNDER SECTION 31 OF CGST ACT, 2017)
Sample Hardware Distributors
GSTIN: 29AABCN6418R1Z4
Invoice No.:
 SHD/2026-27/0042
Invoice Date:
 10/12/2026
Details of Receiver (Billed To)
Name:
 M/s Kavitha Paper Plates
Total Taxable Value
1,65,000.00
Add: CGST @ 9%
14,850.00
Add: SGST @ 9%
14,850.00
Add: IGST @ 0%
0.00
Grand Total (Incl. Tax)
₹ 1,94,700.00
"""
SALE = (INVOICE.replace("Sample Hardware Distributors", "M/s Kavitha Paper Plates", 1)
        .replace("SHD/2026-27/0042", "INV/2026-27/0007").replace(" M/s Kavitha Paper Plates\nTotal", " Anand Caterers\nTotal"))
RECEIPT = """Payment  Successful
₹22,600
Paid to  Kavitha Paper Plates
UTR / UPI Ref No: 510234850921
Date & Time:  03 Apr 2025, 11:14 AM
Note: Order #INV/2025-26/001
"""


def test_two_invoices_in_one_file_are_read_separately():
    pieces = bills.split_invoices(INVOICE + "Receiver acknowledgement\n" + SALE)
    assert len(pieces) == 2
    first, second = (bills.parse_tax_invoice(p) for p in pieces)
    assert (first["invoice_no"], first["amount_rupees"], first["gst_rate_percent"], first["date"]) == (
        "SHD/2026-27/0042", 194700.0, 18.0, "2026-12-10")
    assert first["seller_name"] == "Sample Hardware Distributors" and first["buyer_name"] == "M/s Kavitha Paper Plates"
    assert second["seller_name"] == "M/s Kavitha Paper Plates" and second["buyer_name"] == "Anand Caterers"
    assert first["doubt"] is None


def test_totals_that_do_not_add_up_are_flagged_and_unclear_layouts_are_left_to_the_model():
    assert "do not add up" in bills.parse_tax_invoice(INVOICE.replace("1,94,700.00", "2,94,700.00"))["doubt"]
    assert bills.parse_tax_invoice("bill from a shop, total 500") is None


def test_payment_screenshot():
    p = bills.parse_payment_receipt(RECEIPT)
    assert (p["amount_rupees"], p["seller_name"], p["date"], p["external_ref"], p["invoice_no"]) == (
        22600.0, "Kavitha Paper Plates", "2025-04-03", "upi:510234850921", "INV/2025-26/001")
    assert bills.parse_payment_receipt(INVOICE) is None


def test_rupee_sign_read_as_a_digit_is_put_back_only_in_receipts():
    assert "₹22,600" in ocr.tidy("Payment Successful\n222,600\nUPI Ref")
    assert "₹22,600" in ocr.tidy("Payment Successful\n722,600\nUPI Ref")
    assert "222,600" in ocr.tidy("Quantity shipped 222,600 units")
    assert "2,22,600" in ocr.tidy("Payment Successful UPI 2,22,600")


def test_look_alike_letters_in_fixed_shape_numbers_are_repaired_and_words_are_left_alone():
    assert "29AABTC0738L1ZV" in ocr.tidy("Registration Number :29AABTCO738LIZV")
    assert "HMIPR0864Q" in ocr.tidy("PAN HMIPRO864Q")
    for words in ("ACKNOWLEDGEMENT", "INDIRANAGARPOST", "DESCRIPTIONOFGOODS", "BOOKSELLER"):
        assert words in ocr.tidy(words)


def test_papers_that_quote_other_papers_are_not_confused():
    cibil = "CIBIL Commercial Credit Report\nUdyam Reg. No. UDYAM-KR-03-0000001 registration"
    assert docstore.classify(cibil) == "credit_report" and classify("c.pdf", cibil).type == "credit_report"
    page = "LEDGER  ACCOUNT  Some Caterers\nParticulars  Debit (Dr)  Credit (Cr)\nTo Sales Inv. 22,600\nOpening Balance"
    assert docstore.classify(page) == "account_book" and classify("p.png", page).type == "account_book"
    itr = "INDIAN INCOME TAX RETURN ACKNOWLEDGEMENT\nAssessment Year 2025-26\nINCOME TAX DEPARTMENT"
    assert docstore.classify(itr) == "itr" and classify("i.png", itr).type == "itr"
    assert docstore.classify(RECEIPT) == "payment_receipt"


def test_one_bad_gstin_on_many_papers_is_reported_once():
    paper = "GSTIN 29AABTC0738L1ZV"
    found = crosscheck.check([crosscheck.extract(n, paper, classify(n, paper)) for n in ("a.pdf", "b.pdf", "c.pdf")],
                             {}, __import__("datetime").date(2026, 12, 16))
    assert len([f for f in found if f["code"] == "gstin_checksum"]) == 1


def test_document_questions_go_to_the_checklist_unless_a_scheme_is_named():
    assert router.classify("What documents do I need for a formal loan?") == "documents"
    assert router.classify("What documents do I need for PMEGP?") == "eligibility"


def test_bank_balance_is_not_shown_as_crore():
    from backend.agents.docqa import plain_balances
    assert plain_balances("Closing balance \u20b9 4,68,950.00 Cr") == "Closing balance \u20b9 4,68,950.00 (credit balance)"
    assert plain_balances("Turnover 2.50 Cr") == "Turnover 2.50 Cr"
