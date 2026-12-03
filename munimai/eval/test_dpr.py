"""
Tests for backend/agents/dpr.py (the Detailed Project Report draft).

Uses a real Postgres fixture like test_behaviour.py and stub LLMs, so the model server is not needed.

Run (from munimai/):  python -m pytest eval/test_dpr.py -v
"""

from __future__ import annotations

import os
import re
import unicodedata
import uuid
from datetime import date
from fractions import Fraction

import psycopg
import pymupdf
import pytest
from dotenv import load_dotenv

from backend.agents.dpr import DprAgent, DprRequest, emi_paise, guard_paragraph, yearly_schedule
from backend.llm import LLMError, LLMResult

load_dotenv()


class StubLLM:
    def __init__(self, text: str) -> None:
        self.text, self.calls = text, []

    def chat(self, messages, **kw):
        self.calls.append(messages)
        return LLMResult(text=self.text, tokens_in=0, tokens_out=0, latency_ms=0)


class FailingLLM:
    def chat(self, messages, **kw):
        raise LLMError("model server down")


@pytest.fixture()
def conn():
    c = psycopg.connect(
        host=os.environ["PGHOST"], port=os.environ["PGPORT"],
        dbname=os.environ["PGDATABASE"], user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"], connect_timeout=20,
    )
    yield c
    c.rollback()
    c.close()


def _make_business(conn, months: int) -> int:
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s) RETURNING id",
                       (phone, "Test DPR Unit")).fetchone()[0]
    for m in range(1, months + 1):
        for direction, amt in (("in", 6_000_000), ("out", 4_000_000)):   # Rs 60,000 in, Rs 40,000 out each month
            conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise,"
                         " category, source) VALUES (%s,%s,%s,%s,'misc','manual')",
                         (bid, date(2026, m, 10), direction, amt))
    conn.commit()
    return bid


@pytest.fixture()
def business(conn):
    bid = _make_business(conn, 4)
    yield bid
    conn.rollback()
    conn.execute("DELETE FROM businesses WHERE id=%s", (bid,))
    conn.commit()


@pytest.fixture()
def thin_business(conn):
    bid = _make_business(conn, 2)
    yield bid
    conn.rollback()
    conn.execute("DELETE FROM businesses WHERE id=%s", (bid,))
    conn.commit()


def _text(pdf: bytes) -> str:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    out = " ".join(p.get_text() for p in doc)
    doc.close()
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", out))   # undo fi/fl ligatures


FULL = dict(scheme="PMEGP", activity="manufacturing", project_cost_rupees=800_000,
            own_contribution_rupees=200_000, employees=3, tenure_months=60,
            interest_rate_pct=12.0, product_or_service="jute bags")
GOOD_LLM = "Test DPR Unit makes jute bags and has kept books for 4 months."


def test_pdf_opens_and_cost_table_matches_request(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    pdf = agent.build(business, DprRequest(**FULL))
    assert pdf.startswith(b"%PDF")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    assert len(doc) >= 2
    doc.close()
    txt = _text(pdf)
    assert "8,00,000.00" in txt      # project cost
    assert "2,00,000.00" in txt      # own contribution
    assert "6,00,000.00" in txt      # derived loan = cost - own
    assert "25.0% of project cost" in txt and "75.0% of project cost" in txt
    assert "Manufacturing" in txt
    assert "Subsidy and margin-money terms: confirm on the scheme's official page" in txt
    assert "not a bank-accepted form" in txt


def test_blanks_and_missing_list_when_omitted(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    req = DprRequest()
    miss = agent.missing(business, req)
    joined = " | ".join(miss)
    for needle in ("Activity type", "Total project cost", "Your own contribution", "Loan amount",
                   "Interest rate", "What you make or sell", "Number of employees"):
        assert needle in joined
    txt = _text(agent.build(business, req))
    assert "________" in txt
    assert "Still needed from you" in txt
    assert "Rate to be confirmed with bank" in txt
    assert "Monthly instalment" not in txt          # no EMI without a rate
    assert "Please confirm whether your activity is manufacturing, service or trading" in txt


def test_unrecognised_activity_is_not_guessed(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    req = DprRequest(**{**FULL, "activity": "retail shop"})
    assert any("Activity type" in m for m in agent.missing(business, req))
    txt = _text(agent.build(business, req))
    assert "Please confirm whether your activity" in txt
    assert "Retail shop" not in txt


def test_missing_shrinks_when_filled(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    assert not any("Total project cost" in m or "Interest rate" in m or "Activity type" in m
                   for m in agent.missing(business, DprRequest(**FULL)))


def test_emi_matches_hand_computation():
    # Rs 5,00,000 at 12% a year for 60 months. Exact value from rational arithmetic, rounded to the paisa.
    P, r, n = 500_000 * 100, Fraction(12, 1200), 60
    exact = P * r * (1 + r) ** n / ((1 + r) ** n - 1)
    assert emi_paise(P, 12.0, n) == round(exact) == 1_112_222    # Rs 11,122.22
    assert emi_paise(1_000_000, 0, 10) == 100_000                 # zero rate: straight division


def test_schedule_clears_the_loan():
    sched = yearly_schedule(60_000_000, 12.0, 60)
    assert len(sched) == 5
    assert sum(y["principal"] for y in sched) == 60_000_000
    assert sched[-1]["closing"] == 0


def test_emi_in_pdf_only_with_rate(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    txt = _text(agent.build(business, DprRequest(**FULL)))
    assert "owner's assumption" in txt
    assert "Rs 13,346.67" in txt      # Rs 6,00,000 at 12% for 60 months = 1,112,222 * 1.2 = 13,346.67 (hand: 600000/500000 x 11,122.22)


def test_guard_rejects_invented_numbers_and_claims():
    facts = "Business: Test DPR Unit. Months of books: 4. Average monthly sales in the books: Rs 60,000."
    assert guard_paragraph("The unit has 4 months of books and sales of Rs 60,000.", facts)
    assert guard_paragraph("Sales grew 35 percent.", facts) is None
    assert guard_paragraph("It plans 12 new jobs.", facts) is None
    assert guard_paragraph("It will receive a subsidy.", facts) is None
    assert guard_paragraph("", facts) is None


def test_invented_number_triggers_template_fallback(conn, business):
    stub = StubLLM("The market is growing 37 percent a year and Rs 9999 of demand awaits.")
    agent = DprAgent(conn, stub)
    txt = _text(agent.build(business, DprRequest(**FULL)))
    assert len(stub.calls) == 2
    assert agent.fallbacks == ["project: guard rejected", "market: guard rejected"]
    assert "37" not in txt and "9999" not in txt
    assert "The owner will add any further description" in txt


def test_good_paragraph_is_used(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    txt = _text(agent.build(business, DprRequest(**FULL)))
    assert agent.fallbacks == []
    assert "makes jute bags and has kept books for 4 months" in txt


def test_llm_prompt_contains_only_code_facts(conn, business):
    stub = StubLLM(GOOD_LLM)
    DprAgent(conn, stub).build(business, DprRequest(**FULL))
    user = stub.calls[0][1]["content"]
    assert "Test DPR Unit" in user and "jute bags" in user and "manufacturing" in user
    assert "Rs 60,000" in user and "Months of books: 4" in user
    assert "800000" not in user and "8,00,000" not in user      # request amounts are not sent to the model


def test_llm_failure_uses_template(conn, business):
    agent = DprAgent(conn, FailingLLM())
    pdf = agent.build(business, DprRequest(**FULL))
    assert pdf.startswith(b"%PDF")
    assert agent.fallbacks == ["project: model error", "market: model error"]
    txt = _text(pdf)
    assert "Test DPR Unit is a manufacturing business" in txt
    assert "average monthly sales of Rs 60,000.00" in txt


def test_fewer_than_three_months(conn, thin_business):
    agent = DprAgent(conn, FailingLLM())
    req = DprRequest(**FULL)
    assert any("3 months of books" in m for m in agent.missing(thin_business, req))
    txt = _text(agent.build(thin_business, req))
    assert "Not enough books yet for actuals" in txt
    assert "60,000.00" not in txt        # no misleading average from 2 months
    assert "Not enough books yet to show even an illustrative scenario" in txt


def test_projection_is_flat_and_growth_is_explicit(conn, business):
    agent = DprAgent(conn, StubLLM(GOOD_LLM))
    flat = _text(agent.build(business, DprRequest(**FULL)))
    assert "illustrative scenario, not a forecast" in flat
    assert "7,20,000.00" in flat and "No growth is assumed" in flat   # 60,000 x 12
    grown = _text(agent.build(business, DprRequest(**FULL, growth_pct=10)))
    assert "yearly growth of 10%" in grown and "not a forecast" in grown
    assert "7,92,000.00" in grown                                      # year 2: +10%
