"""
The document passport: the security check and the QR code on every generated document
(backend/docgen/security.py, backend/docgen/passport.py, the /verify/d/ routes in backend/gateway.py).

The checks and the stamping are pure and need no database. Issuing, verifying and withdrawing use the real Postgres with a throwaway
business. No model, no network, no Lyzr.

Run (from munimai/):  python -m pytest eval/test_document_passport.py -v
"""

from __future__ import annotations

import io
import json
import os
import zipfile
from datetime import datetime, timezone

import psycopg
import pymupdf
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from backend.docgen import passport, security, store
from test_docgen_sections import make_business

load_dotenv()

GSTIN_OTHER = "29ABCDE1234F1Z5"
ISSUED = datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc)
CHECKS = security.Security([security.Check("identity_masked", "Aadhaar and PAN numbers are masked", True)])


# ------------------------------------------------------------------------------------------------ small file builders
def pdf(text: str = "Monthly summary\nSales were 1,20,000 rupees.") -> bytes:
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    out = d.tobytes()
    d.close()
    return out


def docx(text: str = "Monthly summary") -> bytes:
    from docx import Document
    d = Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def xlsx(value="Monthly summary") -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active["A1"] = value
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def png() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(buf, "PNG")
    return buf.getvalue()


def stamp(fmt: str, data: bytes) -> bytes:
    return passport._STAMPERS[fmt](data, "ABCD1234", "http://127.0.0.1:8088/verify/d/abcd1234ef", CHECKS, "Test document", ISSUED)


def pdf_text(data: bytes) -> str:
    with pymupdf.open(stream=data, filetype="pdf") as d:
        return "\n".join(p.get_text() for p in d)


# ------------------------------------------------------------------------------------------------ the checks (no database)
def test_unmasked_aadhaar_and_pan_fail_but_phone_numbers_and_masked_ids_pass():
    assert not security.identity_masked("Aadhaar 2345 6789 0123").passed
    assert not security.identity_masked("PAN ABCDE1234F on file").passed
    assert security.identity_masked("Call +91 98765 43210 or +919876543210").passed
    from backend.docstore import mask_ids
    assert security.identity_masked("Aadhaar XXXX XXXX 0123, PAN XXXXX1234X").passed
    assert security.identity_masked(mask_ids("Aadhaar 2345 6789 0123, PAN ABCDE1234F")).passed      # what the app's own masking produces


def test_secret_patterns_and_this_machines_own_secret_values_fail():
    assert not security.no_secrets("password: hunter22secret").passed
    assert not security.no_secrets("-----BEGIN RSA PRIVATE KEY-----").passed
    assert not security.no_secrets("the key is zz-not-a-pattern-9f8e7d", secrets=["zz-not-a-pattern-9f8e7d"]).passed
    assert security.no_secrets("Sales were up 12 percent.", secrets=["zz-not-a-pattern-9f8e7d"]).passed


def test_internal_details_fail_and_the_failure_never_quotes_the_text():
    for bad in (r"C:\Users\owner\file.txt", "Traceback (most recent call last)", "psycopg.OperationalError", "http://localhost:8088",
                "10.1.2.3", "postgresql://user@host/db", "see the .env file"):
        c = security.no_internal_details(f"hello {bad} world")
        assert not c.passed, bad
        assert bad not in c.detail
    assert security.no_internal_details("Turnover grew in March; see the sales table.").passed


def test_pdf_with_a_script_is_active_content_and_a_plain_pdf_is_not():
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "hello")
    d.xref_set_key(d.pdf_catalog(), "OpenAction", "<</S/JavaScript/JS(app.alert\\(1\\))>>")
    bad = d.tobytes()
    d.close()
    assert security.pdf_text_and_active(bad)[1]
    assert security.pdf_text_and_active(pdf())[1] == []


def test_word_macros_and_excel_formulas_are_active_content():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<w:t>hi</w:t>")
        z.writestr("word/vbaProject.bin", b"x")
    assert security.docx_text_and_active(buf.getvalue())[1]
    assert security.docx_text_and_active(docx())[1] == []
    assert security.xlsx_text_and_active(xlsx("=1+1"))[1] == ["a formula in a cell"]
    assert security.xlsx_text_and_active(xlsx())[1] == []


def test_figures_sourced_is_a_note_not_a_block_and_delegated_documents_are_not_judged():
    flagged = security.figures_sourced([{"code": "ungrounded_number"}])
    assert not flagged.passed and not flagged.hard
    assert security.figures_sourced(None, applicable=False).passed
    s = security.Security([security.identity_masked("clean"), flagged])
    assert s.passed and "1 note" in s.summary()


# ------------------------------------------------------------------------------------------------ stamping (no database)
def test_pdf_gets_the_code_on_every_page_a_qr_and_a_verification_page():
    out = stamp("pdf", pdf())
    with pymupdf.open(stream=out, filetype="pdf") as d:
        assert d.page_count == 2
        assert all("ABCD1234" in p.get_text() for p in d)
        assert d[1].get_images()                                              # the QR on the verification page
    text = pdf_text(out)
    assert "Document verification" in text and "/verify/d/abcd1234ef" in text and "Sales were 1,20,000 rupees." in text


def test_a_busy_first_page_gets_no_small_qr_but_still_the_verification_page():
    d = pymupdf.open()
    page = d.new_page()
    page.insert_textbox(pymupdf.Rect(30, page.rect.height - 110, page.rect.width - 30, page.rect.height - 30), "footer text " * 40, fontsize=9)
    out = stamp("pdf", d.tobytes())
    d.close()
    with pymupdf.open(stream=out, filetype="pdf") as s:
        assert not s[0].get_images() and s[-1].get_images()


def test_word_excel_json_and_image_files_carry_the_code_and_a_qr():
    from docx import Document
    from openpyxl import load_workbook
    d = Document(io.BytesIO(stamp("docx", docx())))
    assert "Document verification" in "\n".join(p.text for p in d.paragraphs) and d.inline_shapes and "ABCD1234" in d.sections[0].header.paragraphs[0].text
    wb = load_workbook(io.BytesIO(stamp("xlsx", xlsx())))
    assert "Verification" in wb.sheetnames and wb["Verification"]._images and wb.worksheets[0]["A1"].value == "Monthly summary"
    j = json.loads(stamp("json", json.dumps({"a": 1}).encode()))
    assert j["a"] == 1 and j["verification"]["document_code"] == "ABCD1234" and j["verification"]["security"]["passed"]
    from PIL import Image
    assert Image.open(io.BytesIO(stamp("png", png()))).height > 300


def test_a_stamped_file_still_passes_its_own_security_check():
    for fmt, data in (("pdf", pdf()), ("docx", docx()), ("xlsx", xlsx()), ("json", b'{"a": 1}')):
        text, problems = security.read_file(stamp(fmt, data), fmt)
        assert problems == [], fmt
        assert security.identity_masked(text).passed and security.no_internal_details(text.replace("127.0.0.1", "x")).passed, fmt


def test_the_verify_page_escapes_everything_it_shows_and_says_so_when_unknown():
    info = {"token": "t", "kind": "k", "title": "<script>alert(1)</script>", "fmt": "pdf", "business": "<b>Shop</b>", "issued_at": ISSUED,
            "revoked": False, "revoked_at": None, "review_status": "draft", "file_sha256": "ab" * 32,
            "security": {"passed": True, "checks": [{"code": "x", "label": "A <i>label</i>", "passed": True, "hard": True, "detail": ""}]}}
    page = passport.render_page(info, "t")
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page and "<b>Shop</b>" not in page
    assert "Draft: not yet reviewed" in page and "Security check passed" in page
    assert "Not recognised" in passport.render_page(None, "nope")
    assert "Withdrawn by the owner" in passport.render_page({**info, "revoked": True}, "t")
    assert "NOT the one issued" in passport.render_page(info, "t", matched=False)


# ------------------------------------------------------------------------------------------------ issuing, verifying, withdrawing
@pytest.fixture(scope="module")
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    passport.ensure(c)
    c._made = []                                                                # type: ignore[attr-defined]
    yield c
    c.rollback()
    for bid in c._made:
        c.execute("DELETE FROM businesses WHERE id=%s", (bid,))
    c.commit()
    c.close()


@pytest.fixture(scope="module")
def biz(conn):
    return make_business(conn, name="Passport Test Unit", months=1, receivables=False)


@pytest.fixture(autouse=True)
def audit_file(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "AUDIT_PATH", tmp_path / "docgen_audit.jsonl")
    return tmp_path / "docgen_audit.jsonl"


def count_seals(conn, bid) -> int:
    return conn.execute("SELECT count(*) FROM document_seals WHERE business_id=%s", (bid,)).fetchone()[0]


def test_every_format_is_checked_stamped_and_recorded(conn, biz):
    before = count_seals(conn, biz)
    for fmt, data in (("pdf", pdf()), ("docx", docx()), ("xlsx", xlsx()), ("json", b'{"a": 1}'), ("png", png())):
        pp = passport.issue(conn, biz, data, fmt, "business_profile", title="Test", extra_text="source text")
        assert len(pp.token) == 20 and pp.code == pp.token[:8].upper() and pp.url.endswith("/verify/d/" + pp.token)
        assert pp.security.passed and pp.info()["path"] == "/verify/d/" + pp.token
        assert passport.file_matches(conn, pp.token, pp.data) and not passport.file_matches(conn, pp.token, data), fmt
    assert count_seals(conn, biz) == before + 5


def test_a_document_that_fails_a_hard_check_is_not_released_and_leaves_no_record(conn, biz, audit_file):
    make_business(conn, name="Another Unit", months=1, receivables=False, gstin=GSTIN_OTHER)     # the GSTIN belongs to a different business
    before = count_seals(conn, biz)
    for bad in (pdf("Aadhaar 2345 6789 0123"), pdf("password: hunter22secret"), pdf(f"Buyer GSTIN {GSTIN_OTHER}")):
        with pytest.raises(passport.SecurityError) as e:
            passport.issue(conn, biz, bad, "pdf", "business_profile")
        assert "2345" not in str(e.value) and "hunter22" not in str(e.value) and GSTIN_OTHER not in str(e.value)
    assert count_seals(conn, biz) == before
    log = audit_file.read_text(encoding="utf-8")
    assert log.count("security_blocked") == 3 and "2345" not in log and "hunter22" not in log


def test_a_business_may_show_its_own_gstin_but_not_anothers(conn):
    mine = make_business(conn, name="Own Id Unit", months=1, receivables=False, gstin="29PQRSX5678L1Z3")
    assert passport.issue(conn, mine, pdf("GSTIN 29PQRSX5678L1Z3"), "pdf", "business_profile").security.passed


def test_withdrawing_a_document_makes_every_file_issued_for_it_verify_as_withdrawn(conn, biz):
    a = passport.issue(conn, biz, pdf(), "pdf", "business_profile", doc_id=910001)
    b = passport.issue(conn, biz, docx(), "docx", "business_profile", doc_id=910001)
    c = passport.issue(conn, biz, pdf(), "pdf", "business_profile", doc_id=910002)
    assert passport.verify(conn, a.token)["revoked"] is False
    assert passport.revoke(conn, biz, 910001) == 2 and passport.revoke(conn, biz, 910001) == 0
    assert passport.verify(conn, a.token)["revoked"] and passport.verify(conn, b.token)["revoked"]
    assert not passport.verify(conn, c.token)["revoked"]
    assert passport.revoke(conn, biz + 10_000_000, 910002) == 0                 # another business cannot withdraw it
    assert passport.verify(conn, "no-such-token") is None


def test_the_verify_page_never_shows_the_document_content(conn, biz):
    pp = passport.issue(conn, biz, pdf("Confidential turnover figure 98,76,543 rupees"), "pdf", "business_profile", title="Profile")
    page = passport.render_page(passport.verify(conn, pp.token), pp.token)
    assert "98,76,543" not in page and "Passport Test Unit" in page and pp.token in page


# ------------------------------------------------------------------------------------------------ the routes
def test_the_verify_routes_confirm_a_real_file_reject_a_changed_one_and_do_not_know_a_made_up_code(conn, biz):
    conn.commit()                                   # importing the gateway runs table setup on its own connection, which must not wait on this one
    from backend import gateway as gw
    pp = passport.issue(conn, biz, pdf(), "pdf", "business_profile", title="Route test")
    conn.commit()                                   # the routes read the seal on another connection
    client = TestClient(gw.app)
    page = client.get(f"/verify/d/{pp.token}")
    assert page.status_code == 200 and "Issued by SaralcreditAI" in page.text and "Security check passed" in page.text
    same = client.post(f"/verify/d/{pp.token}/check", files={"file": ("a.pdf", pp.data)})
    assert "identical to the one issued" in same.text
    changed = client.post(f"/verify/d/{pp.token}/check", files={"file": ("a.pdf", pp.data + b" ")})
    assert "NOT the one issued" in changed.text
    assert "Not recognised" in client.get("/verify/d/0123456789abcdef0123").text
    assert "Not recognised" in client.post("/verify/d/0123456789abcdef0123/check", files={"file": ("a.pdf", b"x")}).text
