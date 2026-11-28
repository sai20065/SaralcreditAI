"""
Tests for backend/agents/behaviour.py (Layer A of Business Personal Intelligence).

Each signal is tested against a hand-rolled ledger fixture with a known answer,
the same way test_quant.py tests the primitives it builds on.

Run (from munimai/):  python -m pytest eval/test_behaviour.py -v
"""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta

import psycopg
import pytest
from dotenv import load_dotenv

from backend.agents import behaviour as B

load_dotenv()


@pytest.fixture()
def conn():
    c = psycopg.connect(
        host=os.environ["PGHOST"], port=os.environ["PGPORT"],
        dbname=os.environ["PGDATABASE"], user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"], connect_timeout=20,
    )
    yield c
    c.rollback(); c.close()


@pytest.fixture()
def business(conn):
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s)"
        " RETURNING id", (phone, "Behaviour Test Unit"),
    ).fetchone()[0]
    conn.commit()
    return bid


def _insert(conn, bid, d, direction, amount_paise, counterparty=None, category="misc", source="manual"):
    conn.execute(
        "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise,"
        " counterparty, category, source) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (bid, d, direction, amount_paise, counterparty, category, source),
    )


def test_customer_concentration_flags_one_big_buyer(conn, business):
    # one buyer is 80% of inflow -- must flag as concentrated
    for i in range(8):
        _insert(conn, business, date(2026, 1, 1 + i), "in", 100000, "Big Buyer")
    for i in range(2):
        _insert(conn, business, date(2026, 1, 20 + i), "in", 25000, f"Small Buyer {i}")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.customer_concentration(rows)
    assert out["status"] == "verified"
    assert out["flag_concentrated"] is True
    assert out["value"]["top1_share"] > 0.7


def test_customer_concentration_does_not_flag_diffuse_buyers(conn, business):
    for i in range(10):
        _insert(conn, business, date(2026, 1, 1 + i), "in", 50000, f"Buyer {i}")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.customer_concentration(rows)
    assert out["status"] == "verified"
    assert out["flag_concentrated"] is False


def test_customer_concentration_insufficient_with_one_buyer(conn, business):
    _insert(conn, business, date(2026, 1, 1), "in", 50000, "Only Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.customer_concentration(rows)
    assert out["status"] == "insufficient"


def test_entry_cadence_flags_a_two_week_gap(conn, business):
    # entries on day 1, then nothing until day 20 (19-day gap)
    _insert(conn, business, date(2026, 1, 1), "in", 10000, "Buyer")
    _insert(conn, business, date(2026, 1, 2), "in", 10000, "Buyer")
    _insert(conn, business, date(2026, 1, 20), "in", 10000, "Buyer")
    _insert(conn, business, date(2026, 1, 21), "in", 10000, "Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.entry_cadence(rows)
    assert out["status"] == "verified"
    assert out["flag_books_gap"] is True
    assert out["value"]["longest_gap_days"] >= 18


def test_entry_cadence_does_not_flag_daily_entries(conn, business):
    for i in range(10):
        _insert(conn, business, date(2026, 1, 1) + timedelta(days=i), "in", 10000, "Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.entry_cadence(rows)
    assert out["status"] == "verified"
    assert out["flag_books_gap"] is False


def test_seasonality_insufficient_below_twelve_months(conn, business):
    for mo in range(6):
        _insert(conn, business, date(2026, 1 + mo, 10), "in", 50000, "Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.seasonality(rows)
    assert out["status"] == "insufficient"


def test_structural_breaks_insufficient_below_floor(conn, business):
    for mo in range(3):
        _insert(conn, business, date(2026, 1 + mo, 10), "in", 50000, "Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.structural_breaks(rows)
    assert out["status"] == "insufficient"


def test_structural_breaks_finds_a_planted_jump(conn, business):
    # 6 months at ~50k, then 6 months at ~150k
    for mo in range(6):
        _insert(conn, business, date(2026, 1 + mo, 10), "in", 50000, "Buyer")
    for mo in range(6, 12):
        y, m = (2026, mo + 1) if mo < 12 else (2027, mo - 11)
        _insert(conn, business, date(y, m, 10), "in", 150000, "Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.structural_breaks(rows)
    assert out["status"] == "verified"
    assert len(out["value"]["inflow_breaks"]) >= 1


def test_books_integrity_insufficient_below_floor(conn, business):
    for i in range(5):
        _insert(conn, business, date(2026, 1, 1 + i), "in", 50000, "Buyer")
    conn.commit()
    rows = B._ledger_rows(conn, business)
    out = B.books_integrity(rows)
    assert out["status"] == "insufficient"


def test_all_signals_returns_every_key_even_when_thin(conn, business):
    _insert(conn, business, date(2026, 1, 1), "in", 50000, "Buyer")
    conn.commit()
    out = B.all_signals(conn, business)
    expected_keys = {"customer_concentration", "repeat_customer_share", "category_mix",
                     "entry_cadence", "source_mix", "seasonality", "structural_breaks",
                     "books_integrity"}
    assert set(out.keys()) == expected_keys
    # thin data -> every signal must be a dict with a status, never raise
    for k, v in out.items():
        assert "status" in v, f"{k} missing status"
