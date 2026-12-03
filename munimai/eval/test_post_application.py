"""
The "after you apply" tracker: only what the owner reports, in order, with honest wording, and nothing invented.
Real Postgres, no model.
Run (from munimai/):  python -m pytest eval/test_post_application.py -v
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import date, timedelta

import psycopg
import pytest
from dotenv import load_dotenv

from backend import schema_ext
from backend.agents import journey

load_dotenv()


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    schema_ext.ensure(c)
    yield c
    c.rollback()
    c.close()


@pytest.fixture()
def bid(conn):
    b = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s) RETURNING id",
                     (f"+9195{uuid.uuid4().int % 100_000_000:08d}", "Tracker Test Unit")).fetchone()[0]
    conn.commit()
    return b


def _s(steps):
    return {s["key"]: s for s in steps}


def _ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def test_before_the_bank_file_nothing_is_asked_of_the_owner(conn, bid):
    s = _s(journey.tracker(conn, bid, ready=False))
    assert all(x["status"] == "pending" for x in s.values())


def test_when_the_file_is_ready_only_submission_is_asked_for(conn, bid):
    s = _s(journey.tracker(conn, bid, ready=True))
    assert s["submitted"]["status"] == "needs_you" and s["submitted"]["action"] == "report_submitted"
    assert [k for k, v in s.items() if v["status"] == "needs_you"] == ["submitted"]
    assert "cannot see the bank" in s["submitted"]["detail"]


def test_each_report_moves_the_next_step_forward(conn, bid):
    journey.report(conn, bid, "submitted", _ago(10))
    s = _s(journey.tracker(conn, bid, ready=True))
    assert s["submitted"]["status"] == "done" and s["submitted"]["reported_on"] == _ago(10)
    assert s["acknowledged"]["status"] == "needs_you" and s["sanctioned"]["status"] == "pending"
    journey.report(conn, bid, "acknowledged", _ago(8))
    s = _s(journey.tracker(conn, bid, ready=True))
    assert s["sanctioned"]["status"] == "needs_you" and "10 day(s) since you submitted" in s["sanctioned"]["detail"]
    journey.report(conn, bid, "sanctioned", _ago(2))
    journey.report(conn, bid, "disbursed", _ago(0))
    s = _s(journey.tracker(conn, bid, ready=True))
    assert all(v["status"] == "done" for k, v in s.items() if k != "queried")


def test_the_optional_bank_query_never_blocks_and_resolves_itself(conn, bid):
    journey.report(conn, bid, "submitted", _ago(20)); journey.report(conn, bid, "acknowledged", _ago(18))
    journey.report(conn, bid, "queried", _ago(12))
    s = _s(journey.tracker(conn, bid, ready=True))
    assert s["queried"]["status"] == "needs_you" and s["queried"]["action"] == "upload_docs"
    journey.report(conn, bid, "sanctioned", _ago(3))                       # sanctioned without ever reporting the query is also fine
    assert _s(journey.tracker(conn, bid, ready=True))["queried"]["status"] == "done"


def test_steps_cannot_be_skipped_or_dated_wrongly(conn, bid):
    with pytest.raises(ValueError, match="tell me first"):
        journey.report(conn, bid, "sanctioned", _ago(1))
    journey.report(conn, bid, "submitted", _ago(10))
    with pytest.raises(ValueError, match="earlier than"):
        journey.report(conn, bid, "acknowledged", _ago(11))
    with pytest.raises(ValueError, match="future"):
        journey.report(conn, bid, "acknowledged", (date.today() + timedelta(days=1)).isoformat())
    with pytest.raises(ValueError, match="year-month-day"):
        journey.report(conn, bid, "acknowledged", "05/12/2026")
    with pytest.raises(ValueError, match="do not know"):
        journey.report(conn, bid, "approved", _ago(1))
    journey.report(conn, bid, "acknowledged", _ago(5))
    with pytest.raises(ValueError, match="later than"):
        journey.report(conn, bid, "submitted", _ago(2))                    # would put submission after the acknowledgment


def test_a_mistaken_report_can_be_undone_but_not_under_a_later_step(conn, bid):
    journey.report(conn, bid, "submitted", _ago(10)); journey.report(conn, bid, "acknowledged", _ago(8))
    with pytest.raises(ValueError, match="remove 'bank or portal acknowledged it' first"):
        journey.undo(conn, bid, "submitted")
    journey.undo(conn, bid, "acknowledged"); journey.undo(conn, bid, "submitted")
    assert _s(journey.tracker(conn, bid, ready=True))["submitted"]["status"] == "needs_you"


def test_reports_belong_to_one_business(conn, bid):
    other = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s) RETURNING id",
                         (f"+9195{uuid.uuid4().int % 100_000_000:08d}", "Someone Else")).fetchone()[0]
    conn.commit()
    journey.report(conn, bid, "submitted", _ago(4))
    assert _s(journey.tracker(conn, other, ready=True))["submitted"]["status"] == "needs_you"


def test_the_plan_carries_the_tracker_and_the_chat_text_shows_it(conn, bid):
    plan = journey.advance(conn, bid)
    assert plan["total"] == 8 and [s["key"] for s in plan["after"]] == ["submitted", "acknowledged", "queried", "sanctioned", "disbursed"]
    assert "After you apply" not in journey.reply_text(plan)               # nothing to say until the plan is complete or the owner reports
    journey.report(conn, bid, "submitted", _ago(3))
    text = journey.reply_text(journey.advance(conn, bid))
    assert "After you apply (only what you have told me)" in text and "You told me you submitted it" in text


def test_no_waiting_time_is_promised_and_no_outcome_is_predicted(conn, bid):
    journey.report(conn, bid, "submitted", _ago(30)); journey.report(conn, bid, "acknowledged", _ago(28))
    text = " ".join(s["detail"] for s in journey.tracker(conn, bid, ready=True))
    assert "cannot predict" in text
    assert not re.search(r"\b(will be|within|usually|typically|normally)\b[^.]{0,40}\b\d+\s*(working\s*)?(day|week|month)", text, re.I)
    assert not re.search(r"\b(approved|guaranteed|will get)\b", text, re.I)


@pytest.mark.parametrize("cite", [journey._CITE_ID, journey._CITE_COMPLAINT])
def test_every_cited_clause_exists_in_the_knowledge_base(conn, cite):
    scheme, ref = cite.split(":", 1)
    n = conn.execute("SELECT count(*) FROM scheme_clauses WHERE scheme_code=%s AND clause_ref=%s", (scheme, ref)).fetchone()[0]
    assert n >= 1, f"{cite} is cited by the tracker but is not in scheme_clauses"
