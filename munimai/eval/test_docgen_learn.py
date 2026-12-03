"""
The documentation feedback loop: counts from real stored documents, weak spots called only with enough evidence,
and no owner text anywhere in the report. Real Postgres, no model.
Run (from munimai/):  python -m pytest eval/test_docgen_learn.py -v
"""

from __future__ import annotations

import json
import os
import uuid

import psycopg
import pytest
from dotenv import load_dotenv

from backend.docgen import learn, store

load_dotenv()


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    store.ensure(c)
    yield c
    c.rollback()
    c.close()


@pytest.fixture()
def bid(conn):
    b = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s) RETURNING id",
                     (f"+9193{uuid.uuid4().int % 100_000_000:08d}", "Secret Owner Name Pvt Ltd")).fetchone()[0]
    conn.commit()
    yield b
    conn.rollback()                                       # these tests commit flagged and low-rated documents; remove them so the real report is not polluted
    conn.execute("DELETE FROM businesses WHERE id=%s", (b,))      # cascades to the business's generated_documents
    conn.commit()


def _doc(conn, bid, kind="receivables_report", *, sections=(("identity", "ok"), ("receivables", "ok")), flags=(), rating=None,
         note="", reviewed=False):
    ir = {"sections": [{"key": k, "status": s} for k, s in sections]}
    did = store.save(conn, bid, kind, "pdf", {}, ir, "0" * 64, [{"code": c, "message": "Rs 9,99,999 owed by Secret Customer", "section": "receivables"} for c in flags], {}, "stub", 5)
    if rating:
        store.record_feedback(conn, bid, did, rating, note)
    if reviewed:
        store.mark_reviewed(conn, bid, did)
    return did


def test_a_business_with_no_documents_reports_nothing_and_calls_nothing_weak(conn, bid):
    r = learn.report(conn, [bid])
    assert r["documents"] == 0 and r["kinds"] == {} and r["weak_spots"] == []


def test_counts_per_kind_are_exact(conn, bid):
    _doc(conn, bid, rating=5, reviewed=True)
    _doc(conn, bid, rating=3, flags=("assumption_used",))
    _doc(conn, bid, "gst_summary")
    r = learn.report(conn, [bid])["kinds"]
    assert r["receivables_report"] == {"documents": 2, "reviewed": 1, "rated": 2, "mean_rating": 4.0, "with_flags": 1,
                                       "flag_codes": {"assumption_used": 1}, "insufficient_by_section": {}}
    assert r["gst_summary"]["documents"] == 1 and r["gst_summary"]["mean_rating"] is None


def test_a_weak_section_needs_enough_documents_before_it_is_called(conn, bid):
    thin = (("identity", "ok"), ("receivables", "insufficient"))
    _doc(conn, bid, sections=thin); _doc(conn, bid, sections=thin)
    assert learn.report(conn, [bid])["weak_spots"] == []                          # two documents prove nothing
    _doc(conn, bid, sections=thin)
    w = learn.report(conn, [bid])["weak_spots"]
    assert len(w) == 1 and w[0]["section"] == "receivables" and "3 of 3" in w[0]["what"] and w[0]["severity"] == "medium"


def test_a_section_that_is_usually_fine_is_not_called_weak(conn, bid):
    for i in range(4):
        _doc(conn, bid, sections=(("identity", "ok"), ("receivables", "insufficient" if i == 0 else "ok")))
    assert learn.report(conn, [bid])["weak_spots"] == []


def test_a_code_check_firing_in_real_use_is_the_top_alert(conn, bid):
    _doc(conn, bid, flags=("ungrounded_number",))
    for _ in range(3):
        _doc(conn, bid, kind="gst_summary", rating=1)
    w = learn.report(conn, [bid])["weak_spots"]
    assert w[0]["severity"] == "high" and "ungrounded_number" in w[0]["what"]
    assert any(x["kind"] == "gst_summary" and "1.0 out of 5" in x["what"] for x in w[1:])


def test_the_report_carries_no_owner_text_at_all(conn, bid):
    _doc(conn, bid, flags=("needs_owner_input",), rating=2, note="Secret Customer never pays, call 9876543210")
    for _ in range(2):
        _doc(conn, bid, flags=("needs_owner_input",), rating=2, note="Secret Customer never pays, call 9876543210")
    blob = json.dumps(learn.report(conn, [bid])) + learn.render(learn.report(conn, [bid]))
    for leaked in ("Secret", "9,99,999", "9876543210", "never pays", "Pvt Ltd"):
        assert leaked not in blob


def test_documents_without_a_stored_body_are_counted_but_have_no_section_data(conn, bid):
    store.save(conn, bid, "dpr", "pdf", {}, None, "0" * 64, [], {}, "dpr", 5)
    r = learn.report(conn, [bid])["kinds"]["dpr"]
    assert r["documents"] == 1 and r["insufficient_by_section"] == {}
