"""
TReDS in the Fit agent: rules bound to the RBI Directions clauses, books-based rule gated by consent, nothing guessed.
Real Postgres, no model.
Run (from munimai/):  python -m pytest eval/test_treds_fit.py -v
"""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta

import psycopg
import pytest
from dotenv import load_dotenv

from backend import schema_ext
from backend.agents import receivables
from backend.agents.fit import FitAgent, to_dict

load_dotenv()


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    schema_ext.ensure(c)
    yield c
    c.rollback()
    c.close()


def _business(conn, *, consent: bool, udyam: str | None = None) -> int:
    b = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name, udyam_number) VALUES (%s,%s,%s) RETURNING id",
                     (f"+9194{uuid.uuid4().int % 100_000_000:08d}", "TReDS Test Unit", udyam)).fetchone()[0]
    if consent:
        conn.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) "
                     "VALUES (%s,'loan_eligibility_assessment',%s, now() + interval '1 day','simulated')", (b, ["ledger"]))
    conn.commit()
    return b


def _sale(conn, bid, paise=5_000_000, days_ago=40) -> int:
    e = conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, source) "
                     "VALUES (%s,%s,'in',%s,'sales','Big Buyer Ltd','manual') RETURNING id",
                     (bid, date.today() - timedelta(days=days_ago), paise)).fetchone()[0]
    conn.commit()
    return e


def _treds(conn, bid, attrs):
    return next(f for f in FitAgent(conn).evaluate(bid, attrs, only=["TREDS"]))


def _crit(fit):
    return {c.label: c for c in fit.criteria}


def test_unpaid_invoice_plus_msme_meets_the_published_conditions(conn):
    bid = _business(conn, consent=True)
    receivables.mark_payment(conn, bid, _sale(conn, bid), "pending")
    f = _treds(conn, bid, {"msme_category": "small"})
    assert f.status == "eligible"
    c = _crit(f)
    assert "Rs 50,000" in c["An unpaid invoice to get financed"].why
    assert {x.status for x in f.criteria} == {"pass", "todo"}


def test_every_rule_resolves_to_a_current_rbi_clause(conn):
    bid = _business(conn, consent=True)
    f = _treds(conn, bid, {"msme_category": "micro"})
    assert len(f.criteria) == 4
    for c in f.criteria:
        assert c.clause_id, f"{c.label} is not bound to a clause in the knowledge base"
        assert c.source_url.startswith("https://www.rbi.org.in/"), c.source_url


def test_nothing_marked_means_unknown_not_a_guess(conn):
    bid = _business(conn, consent=True)
    _sale(conn, bid)                                          # a sale exists but the owner has not said whether it is paid
    f = _treds(conn, bid, {"msme_category": "small"})
    assert _crit(f)["An unpaid invoice to get financed"].status == "unknown" and f.status == "almost"


def test_books_are_not_read_without_consent(conn):
    bid = _business(conn, consent=False)
    receivables.mark_payment(conn, bid, _sale(conn, bid), "pending")
    f = _treds(conn, bid, {"msme_category": "small"})
    assert _crit(f)["An unpaid invoice to get financed"].status == "unknown"


def test_all_sales_paid_means_nothing_to_finance(conn):
    bid = _business(conn, consent=True)
    receivables.mark_payment(conn, bid, _sale(conn, bid), "paid", settled_on=date.today().isoformat())
    f = _treds(conn, bid, {"msme_category": "small"})
    assert f.status == "not_eligible" and "no invoice to get financed" in f.blockers[0]


def test_msme_status_comes_from_size_or_udyam_never_assumed(conn):
    bid = _business(conn, consent=True)
    assert _crit(_treds(conn, bid, {}))["An MSME seller"].status == "unknown"
    assert _crit(_treds(conn, bid, {"msme_category": "medium"}))["An MSME seller"].status == "pass"
    with_udyam = _business(conn, consent=True, udyam="UDYAM-KA-03-0001234")
    assert _crit(_treds(conn, with_udyam, {}))["An MSME seller"].status == "pass"


def test_the_how_to_text_states_only_what_the_directions_say(conn):
    bid = _business(conn, consent=True)
    d = to_dict(_treds(conn, bid, {"msme_category": "small"}))
    need = " ".join(c["need"] for c in d["criteria"])
    assert "without recourse" in need and "no insurance premium may be charged to you" in need
    assert "guarantee" not in need.lower() and "rate" not in need.lower().replace("authorised", "")   # no rates or promises invented
