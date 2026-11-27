"""
Credit agent fairness: the scorecard must depend only on cash flow, never on who
the owner is.

PS 3.2 names this directly -- "any risk assessment has to be calibrated, fair
across gender and region, and explainable." There is no repayment-outcome data to
calibrate against yet (stated honestly in credit.py's limitation field), but
fairness-by-construction is checkable right now: the businesses table carries no
gender/caste/religion/region column at all (schema.sql), and CreditAgent.assess()
only ever reads ledger_entries. This test proves that in code, not just in a
comment -- two businesses with identical cash flow and different language/name
must get a byte-identical scorecard.

Run (from munimai/):  python -m pytest eval/test_credit_fairness.py -v
"""

from __future__ import annotations

import os
import uuid
from datetime import date
from dataclasses import asdict

import psycopg
import pytest
from dotenv import load_dotenv

from backend.agents.credit import CreditAgent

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


def _make_business(conn, display_name, language):
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, language) VALUES (%s,%s,%s)"
        " RETURNING id", (phone, display_name, language),
    ).fetchone()[0]
    conn.commit()
    return bid


def _same_cash_flow(conn, bid):
    for i in range(5):
        d = date(2026, 6 + i, 10)
        conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction,"
                     " amount_paise, category, source) VALUES (%s,%s,'in',4200000,'sales','manual')", (bid, d))
        conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction,"
                     " amount_paise, category, source) VALUES (%s,%s,'out',2800000,'costs','manual')", (bid, d))
    conn.commit()


def test_identical_cash_flow_scores_identically_regardless_of_language_or_name(conn):
    a = _make_business(conn, "Lakshmi Tailoring", "kn")
    b = _make_business(conn, "Mohammed Fabricators", "hi")
    _same_cash_flow(conn, a)
    _same_cash_flow(conn, b)

    view_a, _ = CreditAgent(conn).assess(a)
    view_b, _ = CreditAgent(conn).assess(b)

    # strip the identity-bearing fields that have nothing to do with scoring --
    # everything score-relevant must still match exactly
    da, db = asdict(view_a), asdict(view_b)
    assert da == db, "same cash flow produced different scores for different owners"


def test_scorecard_declares_its_own_fairness_basis_and_calibration_status(conn):
    bid = _make_business(conn, "Any Business", "en")
    _same_cash_flow(conn, bid)
    view, _ = CreditAgent(conn).assess(bid)
    assert view.calibrated is False, "must not claim calibration without real repayment data"
    assert "ledger_entries" in view.fairness_note
    assert "gender" in view.fairness_note or "region" in view.fairness_note
