"""
The screen guide. Lyzr is faked; no credits. Needs the live database.
Run (from munimai/):  python -m pytest eval/test_guide.py -v
"""

from __future__ import annotations

import pytest

from backend import guide, schema_ext
from backend.agents import lyzr_guide
from backend.trace import Trace

from eval.test_verifier import business, conn  # noqa: F401  (fixtures)

PAGE = "https://udyamregistration.gov.in/x?token=SECRET123"


@pytest.mark.parametrize("url, ok", [
    (PAGE, True),
    ("https://www.mudra.org.in/FAQ", True),
    ("http://127.0.0.1:8088/ui/guide_demo.html", True),
    ("http://udyamregistration.gov.in/", False),          # not https
    ("https://gov.in.evil.com/", False),
    ("https://fakegov.in/", False),
    ("https://evil.com/?u=https://sbi.co.in", False),
    ("https://sbi.co.in@evil.com/", False),
    ("chrome://settings", False),
])
def test_only_listed_sites(url, ok):
    assert guide.allowed_site(url) is ok


def _read(conn, bid, fields, url=PAGE):
    return guide.read_page(conn, bid, guide.clean_outline({"url": url, "fields": fields}))


@pytest.fixture()
def owner(conn, business):
    schema_ext.ensure(conn)
    conn.execute("""UPDATE businesses SET display_name='Asha Tailors', gstin='29ABCDE1234F1Z5',
                    attrs='{"loan_amount":200000,"gender":"female","age":32}' WHERE id=%s""", (business,))
    conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, source)"
                 " VALUES (%s, CURRENT_DATE, 'in', 5000000, 'sales', 'voice')", (business,))
    conn.commit()
    return business


def test_stored_details_are_matched_to_labels(conn, owner):
    got = _read(conn, owner, ["Name of Enterprise *", "GSTIN", "Loan Amount (Rs)", "Gender", "Age", "Village"])
    assert {f["label"]: f["value"] for f in got["fill"]} == {
        "Name of Enterprise *": "Asha Tailors", "GSTIN": "29ABCDE1234F1Z5", "Loan Amount (Rs)": "200000",
        "Gender": "Woman", "Age": "32"}
    assert got["other"] == ["Village"]


@pytest.mark.parametrize("label", ["Aadhaar Number", "Enter OTP", "PAN of the owner", "Password",
                                   "Bank Account Number", "IFSC Code", "Captcha", "आधार संख्या"])
def test_secrets_are_never_filled(conn, owner, label):
    got = _read(conn, owner, [label])
    assert got["fill"] == [] and got["type_yourself"] == [label]


def test_turnover_needs_consent(conn, owner):
    assert _read(conn, owner, ["Annual Turnover"])["fill"] == []
    conn.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) VALUES "
                 "(%s,'loan_eligibility_assessment','{ledger}', now() + interval '1 day','simulated')", (owner,))
    conn.commit()
    assert _read(conn, owner, ["Annual Turnover"])["fill"][0]["value"] == "50000"


def test_nothing_is_given_for_another_site(conn, owner):
    got = _read(conn, owner, ["Name of Enterprise", "GSTIN"], url="https://evil.com/form")
    assert got["allowed"] is False and got["fill"] == []


def test_page_text_is_masked_and_the_query_string_is_not_sent():
    outline = guide.clean_outline({"url": PAGE, "title": "Welcome 9876543210",
                                   "headings": ["Aadhaar 1234 5678 9012", "mail a@b.com"], "fields": [], "buttons": []})
    text = lyzr_guide.prompt(outline, "What is this?")
    for secret in ("9876543210", "1234 5678 9012", "a@b.com", "SECRET123"):
        assert secret not in text


def test_other_businesses_never_reach_lyzr(conn, owner, monkeypatch):
    monkeypatch.setattr(lyzr_guide, "_call_lyzr", lambda text: pytest.fail("sent to Lyzr"))
    outline = guide.clean_outline({"url": PAGE})
    assert lyzr_guide.explain(conn, owner, outline, "What is this?", Trace(business_id=owner)) is None
