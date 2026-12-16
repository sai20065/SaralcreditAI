"""
Demo start: a company name and a GST number are all that is asked. No sign-in, English by default, other details optional.
Real Postgres (run `python -m backend.migrate` first). Removes the accounts it makes.
Run (from munimai/):  python -m pytest eval/test_quick_start.py -v
"""

from __future__ import annotations

import secrets

import pytest
from dotenv import load_dotenv

load_dotenv()

from fastapi.testclient import TestClient  # noqa: E402

from backend import gateway as gw  # noqa: E402


def _gstin() -> str:
    return "29" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5)) + f"{secrets.randbelow(10000):04d}" + "A1Z5"


@pytest.fixture()
def starts():
    made = []

    def go(company="Kavitha Paper Plates", gstin=None):
        c = TestClient(gw.app)
        g = gstin or _gstin()
        r = c.post("/auth/start", json={"company": company, "gstin": g})
        made.append(g)
        c.gstin = g
        return c, r

    yield go
    with gw.POOL.connection() as conn:
        for g in made:
            conn.execute("DELETE FROM owners WHERE gstin_key=%s", (g,))


def test_two_answers_open_an_account_with_no_phone_and_no_password(starts):
    c, r = starts()
    assert r.status_code == 200 and r.json()["is_new"] is True
    me = c.get("/auth/me").json()
    assert me["logged_in"] and me["profile"]["business_name"] == "Kavitha Paper Plates"
    assert me["profile"]["gstin"] == c.gstin and me["profile"]["phone"] == ""


def test_english_is_the_default_language(starts):
    c, _ = starts()
    with gw.POOL.connection() as conn:
        lang = conn.execute("SELECT b.language FROM businesses b JOIN owners o ON o.id=b.owner_id WHERE o.gstin_key=%s", (c.gstin,)).fetchone()[0]
    assert lang == "en"
    assert "munim_lang')||'en'" in (gw.Path(gw.__file__).parent.parent / "sim_ui_v2" / "app.js").read_text(encoding="utf-8")


def test_same_gst_number_comes_back_to_the_same_business(starts):
    c1, _ = starts("First Name Ltd")
    c2, r2 = starts("Typed Differently", gstin=c1.gstin)
    assert r2.json()["is_new"] is False
    assert c2.get("/auth/me").json()["profile"]["business_name"] == "First Name Ltd"        # the stored name is not overwritten


@pytest.mark.parametrize("company,gstin", [("", "29ABCDE1234F1Z5"), ("Shop", ""), ("Shop", "29ABCDE1234F1Z"), ("Shop", "not a gstin!!!!")])
def test_bad_answers_are_refused_with_a_plain_message(company, gstin):
    r = TestClient(gw.app).post("/auth/start", json={"company": company, "gstin": gstin})
    assert r.status_code == 422 and r.json()["detail"]


def test_lowercase_gstin_is_accepted_and_stored_upper(starts):
    g = _gstin()
    c, r = starts(gstin=g.lower())
    assert r.status_code == 200
    with gw.POOL.connection() as conn:
        assert conn.execute("SELECT 1 FROM owners WHERE gstin_key=%s", (g,)).fetchone()
    c.gstin = g


def test_saving_one_field_keeps_the_others(starts):
    c, _ = starts()
    assert c.post("/owner/profile", json={"business_name": "Kavitha Paper Plates", "district": "Mysuru", "loan_amount": "300000", "pan": "ABCDE1234F"}).status_code == 200
    r = c.post("/owner/profile", json={"business_name": "Kavitha Paper Plates Pvt"}).json()
    assert r["business_name"] == "Kavitha Paper Plates Pvt"
    assert (r["district"], r["loan_amount"], r["pan"], r["gstin"]) == ("Mysuru", 300000, "ABCDE1234F", c.gstin)


def test_the_other_routes_work_for_a_quick_start_account(starts):
    c, _ = starts()
    assert c.get("/owner/documents").status_code == 200
    assert c.get("/owner/intelligence").status_code == 200
    assert c.get("/owner/loanfile").status_code == 200


def test_the_start_dialog_asks_only_for_company_and_gst():
    js = (gw.Path(gw.__file__).parent.parent / "sim_ui_v2" / "account.js").read_text(encoding="utf-8")
    start = js[js.index("function loginDialog"):js.index("/* ---------- profile")]
    assert "/auth/start" in start and "acCompany" in start and "acGst" in start
    assert "acPhone" not in start and "/auth/login" not in start


def test_sector_tells_the_scheme_checker_what_the_business_does(starts):
    """Picking a sector and a loan need is enough for the scheme checker to run: a trader is 'trading', not 'manufacturing'."""
    from backend.agents import fit
    c, _ = starts()
    assert c.post("/owner/profile", json={"sector": "trading", "loan_amount": 500000}).status_code == 200
    with gw.POOL.connection() as conn:
        attrs = conn.execute("SELECT b.attrs FROM businesses b JOIN owners o ON o.id=b.owner_id WHERE o.gstin_key=%s", (c.gstin,)).fetchone()[0]
        assert attrs["activity"] == "trading" and attrs["loan_amount"] == 500000
        bid = conn.execute("SELECT b.id FROM businesses b JOIN owners o ON o.id=b.owner_id WHERE o.gstin_key=%s", (c.gstin,)).fetchone()[0]
        fits = {f.code: f.status for f in fit.FitAgent(conn).evaluate(bid, attrs)}
    assert fits["MUDRA"] == "eligible" and fits["STANDUP_INDIA"] == "not_eligible"


def test_invoice_with_bank_details_is_not_a_bank_statement():
    """A GST invoice prints the seller's IFSC. That must not turn it into a 'bank statement'."""
    from backend import docstore
    inv = "TAX INVOICE\nInvoice No: INV/2026-27/0148\nBill To: Anand Caterers\nBank: HDFC IFSC: HDFC0000549\nGrand Total 11800"
    stmt = "STATEMENT OF ACCOUNT\nOpening balance 5000\nClosing balance 9000\nIFSC SBIN0003301"
    assert docstore.classify(inv) == "invoice"
    assert docstore.classify(stmt) == "bank_statement"
