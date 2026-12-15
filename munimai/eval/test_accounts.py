"""
Owner accounts, the server-built loan file, marketplace listings, the AA sandbox and certificate signing.
Real Postgres (run `python -m backend.migrate` first). Creates its own owners and removes them afterwards.
Run (from munimai/):  python -m pytest eval/test_accounts.py -v
"""

from __future__ import annotations

import io
import random
import uuid
from datetime import date, timedelta

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from PIL import Image

load_dotenv()

from backend import accounts, gateway as gw, sample_files  # noqa: E402

GSTIN = "29ABCDE1234F1ZW"


def _phone() -> str:
    return "90000" + f"{random.randrange(100000):05d}"


@pytest.fixture()
def owners():
    """Make logged-in clients; delete everything they created."""
    made = []

    def make(name="Test Owner"):
        client = TestClient(gw.app)
        phone = _phone()
        assert client.post("/auth/login", json={"phone": phone, "name": name}).status_code == 200
        with gw.POOL.connection() as c:
            oid, bid = c.execute("SELECT o.id, b.id FROM owners o JOIN businesses b ON b.owner_id=o.id WHERE o.phone=%s",
                                 ("+91" + phone,)).fetchone()
        made.append((oid, bid))
        client.bid, client.fid, client.phone = bid, f"KA-OWN-{bid}", phone
        return client

    yield make
    with gw.POOL.connection() as c:
        for oid, bid in made:
            fid = f"KA-OWN-{bid}"
            for t in ("market_unlocks", "market_events", "market_threads", "market_revoked"):
                c.execute(f"DELETE FROM {t} WHERE file_id=%s", (fid,))
            c.execute("DELETE FROM owners WHERE id=%s", (oid,))


def _profile(**over) -> dict:
    return {"business_name": "Test Paper Plates", "sector": "paper_products", "district": "Bengaluru", "area": "Peenya",
            "gstin": GSTIN, "udyam": "UDYAM-KR-03-0012345", "pan": "ABCDE1234F", "loan_amount": "450000",
            "loan_purpose": "paper rolls", **over}


def _add_books(bid: int, months: int = 6) -> None:
    with gw.POOL.connection() as c:
        for i in range(1, months + 1):
            day = date.today().replace(day=10) - timedelta(days=30 * i)
            for direction, paise in (("in", 2_000_000), ("out", 1_500_000)):
                c.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, source)"
                          " VALUES (%s,%s,%s,%s,'test','manual')", (bid, day, direction, paise))


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (2400, 1600), (20, 120, 110)).save(out, "JPEG")
    return out.getvalue()


@pytest.mark.parametrize("raw,want", [("98765 43210", "+919876543210"), ("+91-9876543210", "+919876543210"),
                                      ("09876543210", "+919876543210"), ("12345 67890", None), ("abc", None)])
def test_phone_numbers(raw, want):
    assert accounts.normalize_phone(raw) == want


def test_login_sessions_and_logout(owners):
    a = owners()
    assert a.get("/auth/me").json()["logged_in"] is True
    stranger = TestClient(gw.app)
    assert stranger.get("/auth/me").json()["logged_in"] is False
    assert stranger.get("/owner/loanfile").status_code == 401
    forged = stranger.get("/sim/profile", headers={"X-Munim-Id": f"acct-{'0' * 24}-{a.bid}"})
    assert forged.json()["name"] != "Test Paper Plates"
    token = a.cookies.get("scai_session")
    assert a.post("/auth/logout").status_code == 200
    stranger.cookies.set("scai_session", token)
    assert stranger.get("/auth/me").json()["logged_in"] is False


def test_each_owner_has_their_own_profile_and_memory(owners):
    a, b = owners("A"), owners("B")
    a.post("/owner/profile", json=_profile(business_name="Alpha Plates"))
    b.post("/owner/profile", json=_profile(business_name="Beta Threads"))
    assert a.get("/sim/profile").json()["name"] == "Alpha Plates"
    assert b.get("/sim/profile").json()["name"] == "Beta Threads"
    with gw.POOL.connection() as c:
        gw._memory.record_turn(c, a.bid, "I need a loan of 3 lakh for my kirana", "ok", "general", "en")
    assert a.get("/sim/memory").json()["turns"] == 1
    assert b.get("/sim/memory").json()["turns"] == 0


def test_profile_rejects_bad_numbers_and_strips_markup(owners):
    a = owners()
    assert "GSTIN" in a.post("/owner/profile", json=_profile(gstin="12")).json()["error"]
    saved = a.post("/owner/profile", json=_profile(business_name='<img src=x onerror="alert(1)">Plates')).json()
    assert not set('<>"') & set(saved["business_name"])
    a.post("/sim/profile", json={"name": "Plates", "gstin": "<svg onload=a>"})  # the older, unchecked route
    assert "<" not in str(a.get("/owner/loanfile").json()["file"])


def test_listing_unlock_and_withdrawal(owners):
    a, bank = owners(), TestClient(gw.app)
    refused = a.post("/owner/listing", json={"listed": True}).json()
    assert refused["ok"] is False
    a.post("/owner/profile", json=_profile())
    _add_books(a.bid)
    mine = a.get("/owner/loanfile").json()
    assert {f["k"]: f["v"] for f in mine["file"]["figures"]}["Avg monthly inflow"] == "₹20,000"
    assert mine["file"]["trust"] == "indicative" and mine["blockers"]

    photo = a.post("/owner/photo", files={"file": ("p.jpg", _jpeg(), "image/jpeg")}, data={"kind": "photo"}).json()
    assert bank.get(photo["url"]).status_code == 404  # not listed yet

    assert a.post("/owner/listing", json={"listed": True}).json()["ok"]
    card = next(f for f in bank.get("/bankapi/listings").json()["files"] if f["id"] == a.fid)
    assert GSTIN not in str(card) and "ABCDE1234F" not in str(card) and card["figures"] == []
    pic = bank.get(photo["url"])
    assert pic.status_code == 200 and max(Image.open(io.BytesIO(pic.content)).size) == 1280

    lender = "bank-" + uuid.uuid4().hex[:8]
    assert bank.get(f"/bankapi/file/{a.fid}?bank_id={lender}").status_code == 403
    assert bank.post("/bankapi/unlock", json={"bank_id": lender, "file_id": a.fid, "fee": 500}).json()["ok"]
    full = bank.get(f"/bankapi/file/{a.fid}?bank_id={lender}").json()["file"]
    assert full["evidence"]["identity"]["gstin"] == GSTIN
    for path in ("/bankapi/portfolio", "/bankapi/note", "/bankapi/questions", "/bankapi/pack"):
        assert bank.post(path, json=full).status_code == 200, path

    q = bank.post("/bankapi/ask", json={"bank_id": lender, "file_id": a.fid, "question": "Any other loans?"}).json()["message"]
    reply = {"file_id": a.fid, "q_id": q["id"], "text": "No."}
    assert bank.post("/ownerapi/answer", json=reply).status_code == 403
    assert bank.post("/ownerapi/revoke", json={"file_id": a.fid}).status_code == 403
    assert a.post("/ownerapi/answer", json=reply).json()["message"]["answer"] == "No."
    assert any(e["kind"] == "unlock" for e in a.get("/owner/loanfile").json()["access_log"])

    a.post("/owner/listing", json={"listed": False})
    assert bank.get(f"/bankapi/file/{a.fid}?bank_id={lender}").status_code == 403
    assert bank.get(photo["url"]).status_code == 404
    assert not bank.post("/bankapi/unlock", json={"bank_id": "bank-other", "file_id": a.fid}).json()["ok"]


def test_sandbox_aa_never_touches_the_books(owners):
    a = owners()
    _add_books(a.bid, 3)
    count = lambda: gw.POOL.connection().__enter__().execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s", (a.bid,)).fetchone()[0]
    with gw.POOL.connection() as c:
        before = c.execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s", (a.bid,)).fetchone()[0]
    handle = a.post("/owner/aa/request", json={"months": 6}).json()["handle"]
    assert a.post(f"/owner/aa/{handle}/decide", json={"approve": True}).json()["status"] == "approved"
    got = a.get("/owner/aa").json()["consents"][0]
    assert got["simulated"] is True and got["summary"]["txn_count"] > 0
    with gw.POOL.connection() as c:
        assert c.execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s", (a.bid,)).fetchone()[0] == before
    a.post(f"/owner/aa/{handle}/revoke")
    assert a.get("/owner/aa").json()["consents"][0]["summary"] is None


def test_invented_figures_are_not_signed_but_sample_files_are():
    client = TestClient(gw.app)
    sample = sample_files.load_from_data_js()[0]
    cert = client.post("/bankapi/assurance", json=sample).json()["certificate"]
    assert cert["signature"] and cert["sample"] is True
    forged = {**sample, "evidence": {**sample["evidence"], "aa": {"avg_monthly_inflow": 9_000_000},
                                     "ledger": {"avg_monthly_inflow": 9_000_000, "avg_monthly_margin_pct": 24}},
              "figures": [{"k": "Avg monthly inflow", "v": "90,00,000"}, {"k": "Existing EMIs", "v": "None"}]}
    got = client.post("/bankapi/assurance", json=forged).json()["certificate"]
    assert got is None or ("signature" not in got and got["preview"] is True)


def test_portfolio_does_not_show_zero_as_bank_data_for_an_account_file():
    """An owner account with no books must read as 'no books yet', never as a Rs 0 bank figure."""
    from backend.agents import portfolio
    own = {"id": "KA-OWN-1", "trade": "Paper", "owner": "T", "need": 450000, "figures": [], "evidence": {}}
    tiles = {t["k"]: t for t in portfolio.build(own)["executive_summary"]["tiles"]}
    assert tiles["Monthly inflow"]["v"] == "\u2014" and "no books" in tiles["Monthly inflow"]["sub"]
    assert "Account Aggregator" not in tiles["Monthly inflow"]["sub"]
