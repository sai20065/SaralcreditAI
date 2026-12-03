"""
The bank link: refuses empty books, freezes figures at sealing, logs visits,
and stops working when revoked or expired. Needs the live database.
Run (from munimai/):  python -m pytest eval/test_bank_view.py -v
"""

from __future__ import annotations

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import bank_view, proof, schema_ext

from eval.test_verifier import business, conn  # noqa: F401  (fixtures)


def _pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page()
    return doc.tobytes()


def _entry(conn, bid, direction, paise, source, day="2026-11-05"):
    conn.execute(
        "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, source)"
        " VALUES (%s,%s,%s,%s,'sales',%s)", (bid, day, direction, paise, source))
    conn.commit()


@pytest.fixture()
def shared(conn, business):
    schema_ext.ensure(conn)
    _entry(conn, business, "in", 500_00, "voice")
    _entry(conn, business, "in", 900_00, "bill_photo")
    link = bank_view.create_link(conn, business, _pdf)
    return business, link, link["url"].rsplit("/", 1)[1]


def test_empty_books_cannot_be_shared(conn, business):
    schema_ext.ensure(conn)
    with pytest.raises(ValueError):
        bank_view.create_link(conn, business, _pdf)


def test_page_labels_sources_and_pdf_is_the_sealed_one(conn, shared):
    _, _, token = shared
    link = bank_view.open_link(conn, token, "page", "1.2.3.4", "test")
    page = bank_view.render(link, token, proof.verify(conn, link["seal_token"]))
    assert "Told by the owner" in page and "Read from a bill photo" in page
    assert "Seal intact" in page and "Not included: no consent" in page
    assert proof.pdf_matches(conn, link["seal_token"], link["pdf"])


def test_figures_stay_frozen_and_later_changes_are_shown(conn, shared):
    bid, _, token = shared
    _entry(conn, bid, "in", 77_777_00, "text")
    link = bank_view.open_link(conn, token, "page", "", "")
    assert link["report"]["entries"] == 2
    page = bank_view.render(link, token, proof.verify(conn, link["seal_token"]))
    assert "77,777" not in page and "changed since sealing (1 entries)" in page


def test_visits_are_counted_and_only_the_owner_can_revoke(conn, shared):
    bid, link, token = shared
    bank_view.open_link(conn, token, "page", "1.2.3.4", "test")
    assert bank_view.list_links(conn, bid)[0]["visits"] == 1
    assert bank_view.revoke(conn, bid + 10_000_000, link["id"]) is False
    assert bank_view.revoke(conn, bid, link["id"]) is True
    assert bank_view.open_link(conn, token, "page", "", "") is None
    assert bank_view.list_links(conn, bid)[0]["status"] == "revoked"


def test_expired_link_is_refused_over_http(conn, shared):
    from backend import gateway
    _, link, token = shared
    client = TestClient(gateway.app)
    ok = client.get(f"/bank/{token}")
    assert ok.status_code == 200 and ok.headers["cache-control"] == "no-store"
    conn.execute("UPDATE bank_links SET expires_at = now() - interval '1 minute' WHERE id=%s", (link["id"],))
    conn.commit()
    assert client.get(f"/bank/{token}").status_code == 404
    assert client.get(f"/bank/{token}/file").status_code == 404


def test_a_month_without_entries_is_shown_not_skipped():
    entry = lambda day: [1, day, "in", 100, "", "", -1, "text"]
    got = bank_view._books([entry("2025-12-03"), entry("2026-02-09")])["months"]
    assert got == [["2025-12", 100, 0], ["2026-01", 0, 0], ["2026-02", 100, 0]]


def test_owner_text_is_escaped(conn, shared):
    _, _, token = shared
    link = bank_view.open_link(conn, token, "page", "", "")
    link["report"]["name"] = "<script>alert(1)</script>"
    page = bank_view.render(link, token, proof.verify(conn, link["seal_token"]))
    assert "<script>alert" not in page
