"""
The four Lyzr advisors: the model may order, word and choose; code decides, computes and gates. No Lyzr credits are spent here: the hosted
agent is replaced by a function returning whatever a misbehaving model might say, and each gate must drop it.
Run (from munimai/):  python -m pytest eval/test_lyzr_advisors.py -v
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import psycopg
import pytest
from dotenv import load_dotenv

load_dotenv()

from backend.agents import lyzr_advisors as adv  # noqa: E402
from backend.trace import Trace  # noqa: E402


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    yield c
    c.rollback()
    c.close()


@pytest.fixture()
def demo_id(conn):
    row = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone='web:lyzr-demo' AND is_synthetic").fetchone()
    if not row:
        pytest.skip("demo business is not seeded")
    return row[0]


def _tr():
    return Trace(business_id=None)


# ---- arithmetic and parsing: code only -----------------------------------------------------------------------------------
def test_emi_matches_the_textbook_value():
    assert adv.emi_paise(100_000 * 100, 12, 12) == 888_488          # Rs 8,884.88
    assert adv.emi_paise(120_000 * 100, 0, 12) == 10_000 * 100      # zero rate is a plain split


def test_emi_is_whole_paise_and_monotonic():
    a, b = adv.emi_paise(5_00_000 * 100, 10, 36), adv.emi_paise(5_00_000 * 100, 12, 36)
    assert isinstance(a, int) and a < b


def test_parse_loan_terms_reads_amount_rate_and_years():
    assert adv.parse_loan_terms("what is the EMI on 5 lakh for 3 years at 10%", None) == (500000, 10.0, 36, False)


def test_parse_loan_terms_flags_an_assumed_rate_and_uses_the_default_amount():
    amount, rate, months, assumed = adv.parse_loan_terms("what would my monthly repayment be", 200000)
    assert (amount, months, assumed) == (200000, 36, True) and rate == 12.0


def test_parse_loan_terms_months_and_indian_commas():
    assert adv.parse_loan_terms("emi for 2,00,000 over 24 months", None)[:3] == (200000, 12.0, 24)


@pytest.mark.parametrize("q,want", [
    ("what will my EMI be", "repay_plan"),
    ("which scheme suits me best?", "scheme_match"),
    ("what will the bank ask me", "bank_questions"),
    ("how do I register on Udyam", None),
])
def test_which_advisor(q, want):
    assert adv.which_advisor(q) == want


# ---- gates ---------------------------------------------------------------------------------------------------------------
def _fit(code, status, ids, fix=()):
    crit = [SimpleNamespace(clause_id=i) for i in ids]
    return SimpleNamespace(code=code, name=code.title(), status=status, cited_clause_ids=list(ids), criteria=crit,
                           to_fix=list(fix), blockers=[])


CL = {1: (1, "A", "a.1", "Loans up to Rs 10 lakh for micro units"), 2: (2, "B", "b.1", "No collateral needed"),
      3: (3, "C", "c.1", "Age 18 to 55")}
FITS = {"A": _fit("A", "eligible", [1]), "B": _fit("B", "almost", [2]), "C": _fit("C", "not_eligible", [3])}


def _pick(code="A", reason="It fits a micro unit.", step="Gather your Udyam papers.", ids=(1,)):
    return {"scheme_code": code, "reason": reason, "first_step": step, "clause_ids": list(ids)}


def test_a_good_pick_is_kept():
    assert len(adv._gate_picks([_pick()], FITS, CL, {})) == 1


@pytest.mark.parametrize("bad", [
    _pick(code="ZZZ"),                                   # invented scheme
    _pick(code="C", ids=(3,)),                           # scheme the checks say is not eligible
    _pick(ids=(2,)),                                     # clause belongs to another scheme
    _pick(ids=()),                                       # no clause behind it
    _pick(reason="You are eligible and will be approved."),
    _pick(reason="It lends up to Rs 99 lakh."),          # number nobody gave
    _pick(step="Do it, the bank will approve you."),
])
def test_bad_picks_are_dropped(bad):
    assert adv._gate_picks([bad], FITS, CL, {}) == []


def test_a_worse_status_cannot_outrank_a_better_one():
    out = adv._gate_picks([_pick("B", ids=(2,)), _pick("A")], FITS, CL, {})
    assert [p["scheme_code"] for p in out] == ["B"]      # A (eligible) after B (almost) is dropped


def test_doc_gate_only_keeps_papers_the_clause_names():
    clauses = {5: (5, "A", "a.1", "Applicants must submit an Aadhaar card and a recent bank statement.")}
    good = {"document": "Aadhaar card", "why": "It proves identity.", "clause_id": 5}
    invented = {"document": "Marriage certificate", "why": "Usually asked.", "clause_id": 5}
    wrong_clause = {"document": "Aadhaar card", "why": "Identity.", "clause_id": 99}
    out = adv._gate_docs([good, invented, wrong_clause], clauses)
    assert [d["document"] for d in out] == ["Aadhaar card"]


def test_on_file_marking_is_decided_by_code_from_uploaded_kinds():
    assert adv._on_file_kind("Aadhaar card") == "id_proof"
    assert adv._on_file_kind("Udyam registration certificate") == "udyam_certificate"
    assert adv._on_file_kind("Project report") is None


FACTS = [("books_quality.score", "62"), ("financial_health.entries", "20"), ("behaviour.top_customer_share", "45")]


def _q(**kw):
    base = {"question": "Why is one customer 45 percent of sales?", "why": "F3 shows concentration.",
            "fix": "Bring invoices for the other customers.", "facts": ["F3"]}
    return {**base, **kw}


def test_a_good_question_is_kept():
    assert len(adv._gate_questions([_q()], FACTS)) == 1


@pytest.mark.parametrize("bad", [
    _q(question="This file is approved."), _q(facts=[]), _q(facts=["F9"]), _q(why="Sales were Rs 7,77,777."),
    _q(fix="Your bank will approve you if you do."), _q(question="Is the file safe to send?", fix="You can safely submit it."),
])
def test_bad_questions_are_dropped(bad):
    assert adv._gate_questions([bad], FACTS) == []


# ---- repayment planner end to end (real ledger of the made-up business) -------------------------------------------------
def test_planner_returns_code_arithmetic_when_the_model_invents_a_number(conn, demo_id):
    bad = lambda p: json.dumps({"summary": "Your EMI is Rs 1,234 a month [F4]."})
    out = adv.plan_repayment(conn, demo_id, _tr(), 200000, 12, 36, rate_assumed=True, ask=bad)
    assert out["source"] == "local"
    assert f"Rs {adv.emi_paise(200000 * 100, 12, 36) // 100:,}" in out["text"]
    assert "assumed" in out["text"]


def test_planner_accepts_a_grounded_summary(conn, demo_id):
    emi = adv.emi_paise(200000 * 100, 12, 36) // 100
    good = lambda p: json.dumps({"summary": f"Over 36 months the EMI would be Rs {emi:,} [F4]."})
    out = adv.plan_repayment(conn, demo_id, _tr(), 200000, 12, 36, ask=good)
    assert out["source"] == "lyzr" and f"{emi:,}" in out["text"]


def test_planner_rejects_affordability_wording(conn, demo_id):
    emi = adv.emi_paise(200000 * 100, 12, 36) // 100
    bad = lambda p: json.dumps({"summary": f"The EMI of Rs {emi:,} is comfortably affordable [F4]."})
    assert adv.plan_repayment(conn, demo_id, _tr(), 200000, 12, 36, ask=bad)["source"] == "local"


def test_planner_survives_a_failing_model(conn, demo_id):
    def boom(p):
        raise TimeoutError("lyzr down")
    assert adv.plan_repayment(conn, demo_id, _tr(), 200000, 12, 36, ask=boom)["source"] == "local"


# ---- matcher end to end on the made-up business -------------------------------------------------------------------------
def test_matcher_falls_back_to_the_code_answer_when_the_model_returns_junk(conn, demo_id):
    out = adv.match_schemes(conn, demo_id, _tr(), ask=lambda p: "not json at all")
    assert out and out["source"] == "local" and out["text"]


# ---- who may be sent, and the spend cap ---------------------------------------------------------------------------------
def test_only_made_up_businesses_may_be_sent(conn, monkeypatch):
    monkeypatch.setenv("LYZR_ADVISORS", "1")
    assert adv._may_use_lyzr(conn, -1) is False


def test_nothing_is_sent_while_the_switch_is_off(conn, demo_id, monkeypatch):
    monkeypatch.delenv("LYZR_ADVISORS", raising=False)
    assert adv._may_use_lyzr(conn, demo_id) is False


def test_daily_cap_stops_calls(conn, demo_id, monkeypatch):
    monkeypatch.setenv("LYZR_ADVISORS", "1")
    monkeypatch.setenv("LYZR_ADVISORS_DAILY_CAP", "2")
    adv._spent.clear()
    assert [adv._may_use_lyzr(conn, demo_id) for _ in range(3)] == [True, True, False]
    adv._spent.clear()
