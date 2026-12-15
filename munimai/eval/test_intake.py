"""Document recognition and cross-checks, on made-up papers."""

from datetime import date

import pytest

from backend.intake import ids
from backend.intake.classify import classify
from backend.intake.crosscheck import check, extract, name_match

TODAY = date(2026, 12, 15)
_GST = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_for(pan: str, state="29", entity="1") -> str:
    base = f"{state}{pan}{entity}Z"
    total = 0
    for i, ch in enumerate(base):
        v = _GST.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return base + _GST[(36 - total % 36) % 36]


def aadhaar_for(first11: str) -> str:
    for d in range(10):
        if ids.verhoeff_ok(first11 + str(d)):
            n = first11 + str(d)
            return f"{n[:4]} {n[4:8]} {n[8:]}"


PAN = "ABCPE1234F"
GSTIN = gstin_for(PAN)
AADHAAR = aadhaar_for("23456789012")


def test_checksums():
    assert ids.gstin_ok(GSTIN) and not ids.gstin_ok(GSTIN[:-1] + ("A" if GSTIN[-1] != "A" else "B"))
    bad = AADHAAR[:-1] + str((int(AADHAAR[-1]) + 1) % 10)
    assert ids.aadhaar_ok(AADHAAR) and not ids.aadhaar_ok(bad)
    assert ids.verhoeff_ok("2363") and not ids.verhoeff_ok("2364")
    assert ids.pan_ok(PAN) and not ids.pan_ok("ABCXE1234F") and not ids.pan_ok("abcpe1234f")
    assert ids.udyam_ok("UDYAM-KR-03-0054321") and not ids.udyam_ok("UDYAM-KR-3-54321")
    assert ids.ifsc_ok("SAMP0000123") and not ids.ifsc_ok("SAMP1000123")
    assert ids.pan_of_gstin(GSTIN) == PAN


def test_identifiers_are_masked_in_output():
    assert ids.mask("pan", PAN) == "XXXXXX234F" and ids.mask("aadhaar", AADHAAR) == "XXXXXXXX" + AADHAAR[-4:]
    assert ids.mask("gstin", GSTIN) == GSTIN


PAPERS = {
    "pan_card": f"INCOME TAX DEPARTMENT\nPermanent Account Number\n{PAN}\nName: Kavitha R",
    "aadhaar": f"Unique Identification Authority of India\nAadhaar\nName: Kavitha R\n{AADHAAR}",
    "udyam": "UDYAM REGISTRATION CERTIFICATE\nUdyam Registration Number UDYAM-KR-03-0054321\nName of Enterprise: Kavitha Paper Plates\nPeenya 560058",
    "gst_certificate": f"Government of India Registration Certificate Goods and Services Tax\nGSTIN {GSTIN}\nLegal name Kavitha Paper Plates",
    "bank_statement": "Account Statement\nOpening balance 1,20,000\nClosing balance 2,10,000\nIFSC SAMP0000123\nWithdrawal Deposit 12/11/2026",
    "utility_bill": "BESCOM electricity bill\nConsumer No 123456\nUnits consumed 420\nBangalore 560058",
    "rent_agreement": "RENT AGREEMENT between the lessor and the lessee. Monthly rent Rs 25,000",
    "quotation": "QUOTATION No 44 for plate making die. Valid till 31 Jan 2027",
    "invoice": "TAX INVOICE\nInvoice No 981\nQty 40\nGrand total 36,000",
    "financial_statements": "Balance Sheet and Profit and Loss account. Chartered Accountant",
}


@pytest.mark.parametrize("kind", list(PAPERS))
def test_each_paper_is_recognised(kind):
    c = classify("scan.pdf", PAPERS[kind])
    assert c.type == kind, (kind, c)
    assert 0 < c.confidence <= 0.97 and c.evidence


def test_nonsense_and_thin_papers_are_not_forced_into_a_type():
    assert classify("x.jpg", "lorem ipsum dolor sit amet").type == "unknown"
    assert classify("x.jpg", "").type == "unknown"
    assert classify("note.txt", "Deposit slip").type == "unknown"           # one weak word is not evidence


def test_an_aadhaar_lookalike_with_a_bad_checksum_loses_its_number_evidence():
    good = classify("a.jpg", "Aadhaar\n" + AADHAAR)
    bad = classify("a.jpg", "Aadhaar\n2345 6789 0124")
    assert good.confidence >= bad.confidence


def docs(*kinds, extra=None):
    out = [extract(f"{k}.pdf", PAPERS[k], classify(f"{k}.pdf", PAPERS[k])) for k in kinds]
    return out + (extra or [])


PROFILE = {"business_name": "Kavitha Paper Plates", "owner_name": "Kavitha R", "udyam": "UDYAM-KR-03-0054321", "gstin": GSTIN}


def codes(findings):
    return {f["code"] for f in findings}


def test_consistent_papers_raise_nothing_serious():
    f = check(docs("pan_card", "aadhaar", "udyam", "gst_certificate"), PROFILE, TODAY)
    assert not [x for x in f if x["severity"] in ("high", "medium")], f


def test_different_pans_are_flagged_and_masked():
    other = "ZZZPZ9999Z"
    extra = [extract("other.pdf", f"INCOME TAX DEPARTMENT\nPermanent Account Number\n{other}", classify("other.pdf", f"INCOME TAX DEPARTMENT\nPermanent Account Number\n{other}"))]
    f = check(docs("pan_card", extra=extra), PROFILE, TODAY)
    msg = next(x["message"] for x in f if x["code"] == "pan_mismatch")
    assert "pan_mismatch" in codes(f) and PAN not in msg and other not in msg


def test_profile_numbers_must_match_the_certificates():
    f = check(docs("udyam", "gst_certificate"), {**PROFILE, "udyam": "UDYAM-KR-03-0000001", "gstin": gstin_for("QQQPQ1234Q")}, TODAY)
    assert {"udyam_mismatch", "gstin_mismatch"} <= codes(f)


def test_misread_gstin_is_reported_as_misread_not_forged():
    bad = GSTIN[:-1] + ("A" if GSTIN[-1] != "A" else "B")
    paper = PAPERS["gst_certificate"].replace(GSTIN, bad)
    f = check([extract("g.pdf", paper, classify("g.pdf", paper))], {}, TODAY)
    hit = next(x for x in f if x["code"] == "gstin_checksum")
    assert "mistyped or misread" in hit["fix"] and "forged" not in hit["message"].lower()


def test_name_on_a_paper_that_differs_from_the_business_is_flagged():
    paper = "UDYAM REGISTRATION CERTIFICATE UDYAM-KR-03-0054321\nName of Enterprise: Sunrise Garments Export"
    f = check([extract("u.pdf", paper, classify("u.pdf", paper))], PROFILE, TODAY)
    assert "name_differs" in codes(f)
    assert name_match("Shri Kavitha R", "kavitha r") == 1.0 and name_match("Kavitha R", "Ravi K") < 0.5


def test_stale_address_proof_is_info_not_an_accusation():
    paper = "BESCOM electricity bill Consumer No 123456 Units consumed 420 bill date 01/06/2026"
    f = check([extract("b.pdf", paper, classify("b.pdf", paper))], {}, TODAY)
    hit = next(x for x in f if x["code"] == "stale_proof")
    assert hit["severity"] == "info" and "each lender sets its own" in hit["fix"]


def test_different_pin_codes_across_address_papers():
    a = "BESCOM electricity bill Consumer No 1 Units consumed 4 Bangalore 560058"
    b = "UDYAM REGISTRATION CERTIFICATE UDYAM-KR-03-0054321 Mysuru 570001"
    f = check([extract("a", a, classify("a", a)), extract("b", b, classify("b", b))], {}, TODAY)
    assert "pin_differs" in codes(f)
