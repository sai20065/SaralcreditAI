"""
Tests for backend/agents/receivables.py (deterministic receivables aging + days-to-collect).

Every expectation below is computed by hand from the seeded rows. Real Postgres, a unique phone per test.

Run (from munimai/):  python -m pytest eval/test_receivables.py -v
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, timedelta

import psycopg
import pytest
from dotenv import load_dotenv

from backend import schema_ext
from backend.agents import receivables as R
from backend.analytics.grounding import ungrounded_numbers
from backend.pdfdoc import inr

load_dotenv()

AS_OF = date(2026, 6, 30)


@pytest.fixture()
def conn():
    c = psycopg.connect(
        host=os.environ["PGHOST"], port=os.environ["PGPORT"],
        dbname=os.environ["PGDATABASE"], user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"], connect_timeout=20,
    )
    schema_ext.ensure(c)
    yield c
    c.rollback(); c.close()


def _business(conn, name="Receivables Test Unit"):
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s) RETURNING id",
                       (phone, name)).fetchone()[0]
    conn.commit()
    return bid


@pytest.fixture()
def business(conn):
    return _business(conn)


def _sale(conn, bid, d, paise, party, status=None, due=None, settled=None, direction="in"):
    return conn.execute(
        "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category,"
        " counterparty, source, payment_status, due_date, settled_on)"
        " VALUES (%s,%s,%s,%s,'sales',%s,'manual',%s,%s,%s) RETURNING id",
        (bid, d, direction, paise, party, status, due, settled)).fetchone()[0]


def _seed_main(conn, bid):
    """10 sales: 5 paid (gaps 10,20,25,30,45 days), 3 pending 40d old with a past due date, 2 pending 100d old."""
    for i, gap in enumerate((10, 20, 25, 30, 45)):
        sold = AS_OF - timedelta(days=200 - i)
        _sale(conn, bid, sold, 10000, f"Paid Buyer {i}", "paid", settled=sold + timedelta(days=gap))
    d40, d100 = AS_OF - timedelta(days=40), AS_OF - timedelta(days=100)
    past = AS_OF - timedelta(days=10)
    _sale(conn, bid, d40, 10000, "Alpha", "pending", due=past)
    _sale(conn, bid, d40, 20000, "Beta", "pending", due=past)
    _sale(conn, bid, d40, 30000, "Alpha", "pending", due=past)
    _sale(conn, bid, d100, 50000, "Gamma", "pending")
    _sale(conn, bid, d100, 5000, "Delta", "pending")
    conn.commit()


def test_ensure_is_idempotent(conn):
    R.ensure(conn); R.ensure(conn)
    cols = {r[0] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name='ledger_entries'").fetchall()}
    assert {"payment_status", "due_date", "settled_on"} <= cols


def test_aging_overdue_top_and_dso_with_known_rows(conn, business):
    _seed_main(conn, business)
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)

    # pending = 10000+20000+30000 (40d) + 50000+5000 (100d)
    assert v.total_pending_paise == 115000
    assert v.aging_buckets["0-30"] == {"paise": 0, "count": 0}
    assert v.aging_buckets["31-60"] == {"paise": 60000, "count": 3}
    assert v.aging_buckets["61-90"] == {"paise": 0, "count": 0}
    assert v.aging_buckets["90+"] == {"paise": 55000, "count": 2}
    # all 3 forty-day rows are past due_date; both hundred-day rows pass the assumed 30 days
    assert v.overdue_paise == 115000
    # by party: Gamma 50000, Alpha 10000+30000, Beta 20000, Delta 5000
    assert v.top_overdue == [
        {"counterparty": "Gamma", "paise": 50000, "oldest_days": 100},
        {"counterparty": "Alpha", "paise": 40000, "oldest_days": 40},
        {"counterparty": "Beta", "paise": 20000, "oldest_days": 40},
        {"counterparty": "Delta", "paise": 5000, "oldest_days": 100},
    ]
    # HHI = (50^2 + 40^2 + 20^2 + 5^2) / 115^2 = 4525 / 13225
    assert v.concentration["status"] == "verified"
    assert v.concentration["value"] == pytest.approx(4525 / 13225, abs=1e-3)
    assert v.concentration["level"] == "highly_concentrated"
    # DSO: gaps 10,20,25,30,45 -> median 25, n=5
    assert v.dso["status"] == "verified" and v.dso["n"] == 5
    assert v.dso["value"] == 25.0
    assert v.dso["uncertainty"]["lo"] <= 25.0 <= v.dso["uncertainty"]["hi"]
    # two rows had no due date -> the 30-day assumption was used and is disclosed
    assert v.status == "indicative"
    assert any("30-day" in a and "2 unpaid" in a for a in v.assumptions)
    assert v.as_of == "2026-06-30"


def test_not_yet_due_is_not_overdue_and_out_rows_are_ignored(conn, business):
    _sale(conn, business, AS_OF - timedelta(days=10), 7000, "Fresh", "pending")            # within 30d terms
    _sale(conn, business, AS_OF - timedelta(days=40), 9000, "Promised", "pending",
          due=AS_OF + timedelta(days=5))                                                    # due in future
    _sale(conn, business, AS_OF - timedelta(days=95), 99999, "Supplier", "pending", direction="out")
    conn.commit()
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)
    assert v.total_pending_paise == 16000
    assert v.overdue_paise == 0 and v.top_overdue == []
    assert v.aging_buckets["0-30"] == {"paise": 7000, "count": 1}
    assert v.aging_buckets["31-60"] == {"paise": 9000, "count": 1}
    assert v.aging_buckets["90+"] == {"paise": 0, "count": 0}
    assert v.dso["status"] == "insufficient" and v.dso["value"] is None


def test_null_counterparty_groups_as_unnamed_customer(conn, business):
    _sale(conn, business, AS_OF - timedelta(days=50), 1000, None, "pending")
    _sale(conn, business, AS_OF - timedelta(days=60), 2000, "  ", "pending")
    conn.commit()
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)
    assert v.top_overdue == [{"counterparty": "Unnamed customer", "paise": 3000, "oldest_days": 60}]


def test_unmarked_rows_are_unknown_never_overdue(conn, business):
    for i in range(20):
        _sale(conn, business, AS_OF - timedelta(days=100 + i), 10000, f"Old Buyer {i}")     # payment_status NULL
    conn.commit()
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)
    assert v.status == "insufficient"
    assert v.overdue_paise == 0 and v.total_pending_paise == 0 and v.top_overdue == []
    assert "no sales are marked as unpaid yet" in v.reason.lower()
    assert R.reply_text(v).startswith("No sales are marked as unpaid yet")


def test_dso_insufficient_below_quant_floor(conn, business):
    _sale(conn, business, AS_OF - timedelta(days=50), 5000, "Slow", "pending")
    for i in range(3):                                           # one below MIN_FOR_BOOTSTRAP (4)
        sold = AS_OF - timedelta(days=90 + i)
        _sale(conn, business, sold, 1000, "Quick", "paid", settled=sold + timedelta(days=7))
    conn.commit()
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)
    assert v.dso["status"] == "insufficient" and v.dso["n"] == 3 and v.dso["value"] is None
    assert v.total_pending_paise == 5000


def test_mark_payment_validation_and_success(conn):
    a, b = _business(conn), _business(conn)
    mine = _sale(conn, a, AS_OF, 1000, "X")
    out_entry = _sale(conn, a, AS_OF, 1000, "Supplier", direction="out")
    theirs = _sale(conn, b, AS_OF, 1000, "Y")
    conn.commit()
    with pytest.raises(ValueError):
        R.mark_payment(conn, a, out_entry, "pending")
    with pytest.raises(ValueError):
        R.mark_payment(conn, a, theirs, "pending")               # another business's entry
    with pytest.raises(ValueError):
        R.mark_payment(conn, a, mine, "overdue")                 # bad status
    with pytest.raises(ValueError):
        R.mark_payment(conn, a, mine, "paid", settled_on=AS_OF - timedelta(days=1))   # before the sale
    with pytest.raises(ValueError):
        R.mark_payment(conn, a, 10**12, "pending")               # no such entry
    assert conn.execute("SELECT payment_status FROM ledger_entries WHERE id=%s", (theirs,)).fetchone()[0] is None

    r = R.mark_payment(conn, a, mine, "pending", due_date=AS_OF + timedelta(days=15))
    assert r == {"entry_id": mine, "payment_status": "pending",
                 "due_date": (AS_OF + timedelta(days=15)).isoformat(), "settled_on": None}
    r = R.mark_payment(conn, a, mine, "paid", settled_on="2026-07-04")
    assert r["payment_status"] == "paid" and r["settled_on"] == "2026-07-04"
    assert r["due_date"] == (AS_OF + timedelta(days=15)).isoformat()      # kept


def test_fairness_identical_ledgers_give_identical_output(conn):
    a = _business(conn, "Sharma General Store")
    b = _business(conn, "Fatima Tailoring Works")
    for bid in (a, b):
        _seed_main(conn, bid)
    ag = R.ReceivablesAgent(conn)
    da, db = R.to_dict(ag.assess(a, AS_OF)), R.to_dict(ag.assess(b, AS_OF))
    assert da == db
    assert R.reply_text(ag.assess(a, AS_OF)) == R.reply_text(ag.assess(b, AS_OF))
    json.dumps(da)                                                         # JSON-safe


def _allowed_numbers(d) -> list[float]:
    """Every number in the computed dict, plus rupee forms of the paise fields."""
    import re
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", json.dumps(d))]

    def walk(o, key=""):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, (int, float)) and "paise" in key:
            nums.append(o / 100)
    walk(d)
    return nums


def test_reply_text_is_grounded_in_computed_values(conn, business):
    _seed_main(conn, business)
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)
    text = R.reply_text(v)
    assert inr(v.total_pending_paise) in text and inr(v.overdue_paise) in text
    assert ungrounded_numbers(text, _allowed_numbers(R.to_dict(v))) == []
    assert "Gamma" in text and "median of 25" in text
    assert text.rstrip().splitlines()[-1].startswith("Assumptions:")       # ends with the assumptions line


def test_reply_text_without_assumptions_has_no_assumptions_line(conn, business):
    d = AS_OF - timedelta(days=45)
    _sale(conn, business, d, 12345, "Solo", "pending", due=AS_OF - timedelta(days=5))
    conn.commit()
    v = R.ReceivablesAgent(conn).assess(business, AS_OF)
    assert v.status == "verified" and v.assumptions == []
    text = R.reply_text(v)
    assert "Assumptions" not in text
    assert ungrounded_numbers(text, _allowed_numbers(R.to_dict(v))) == []
