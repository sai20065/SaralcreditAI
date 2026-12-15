"""
Personal intelligence: the fact timeline (with conflicts), the roadmap, the what-if formulas, nudges and the owner routes.
Real Postgres (run `python -m backend.migrate` first). Creates its own owners and removes them afterwards.
Run (from munimai/):  python -m pytest eval/test_intelligence.py -v
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from dotenv import load_dotenv

load_dotenv()

from backend import gateway as gw  # noqa: E402
from backend.intelligence import facts, nudges, roadmap, whatif  # noqa: E402
from backend.standards import ratios as R  # noqa: E402

try:
    from test_accounts import _add_books, _profile, owners  # noqa: E402,F401
except ImportError:                                              # run as a package
    from eval.test_accounts import _add_books, _profile, owners  # noqa: E402,F401


# ---------------------------------------------------------------- what-if (pure formulas)
def test_max_affordable_is_exactly_at_the_lenders_minimum():
    cash = 600_000.0
    cap = whatif.max_affordable(cash, 11.0, 36)
    sc = whatif.scenario(cash, cap, 11.0, 36)
    assert sc["coverage_low"] == pytest.approx(R.rule("dscr_min")["value"], rel=1e-3)
    assert whatif.scenario(cash, cap * 0.9, 11.0, 36)["verdict"] == "meets"
    assert whatif.scenario(cash, cap * 1.2, 11.0, 36)["verdict"] == "below"


def test_longer_period_supports_a_larger_loan():
    c = whatif.compare(500_000, 400_000, 11.0)
    caps = [x["max_affordable"] for x in c]
    assert caps == sorted(caps) and len(set(caps)) == len(caps)


def test_no_surplus_never_says_comfortable():
    a = whatif.advice(0, 100_000, 11.0)
    assert a["code"] == "no_surplus" and a["max"] == 0
    assert whatif.advice(-5, None, 11.0)["code"] == "no_surplus"


def test_advice_codes_follow_the_amount():
    cash = 600_000.0
    cap36 = whatif.max_affordable(cash, 11.0, 36)
    assert whatif.advice(cash, cap36 * 0.5, 11.0)["code"] == "within"
    assert whatif.advice(cash, cap36 * 1.2, 11.0)["code"] == "longer"
    assert whatif.advice(cash, cap36 * 10, 11.0)["code"] == "smaller"


def test_amounts_use_indian_grouping():
    assert whatif._inr(1039544) == "10,39,544" and whatif._inr(950) == "950" and whatif._inr(100000) == "1,00,000"


# ---------------------------------------------------------------- facts, roadmap, nudges on a real account
def test_roadmap_starts_with_everything_to_do_for_a_new_account(owners):
    a = owners()
    with gw.POOL.connection() as c:
        plan = roadmap.build(c, a.bid)
    ids = {s["id"] for s in plan["steps"]}
    assert {"doc_pan", "doc_id_proof", "books_12"} <= ids
    assert plan["done"] < plan["total"]
    assert all(s["points"] > 0 and s["why"] for s in plan["steps"])
    assert plan["next"] and plan["next"][0]["points"] >= plan["next"][-1]["points"]
    assert "not a credit score" in plan["note"]


def test_books_and_a_loan_amount_change_the_roadmap(owners):
    a = owners()
    a.post("/owner/profile", json=_profile(loan_amount="100000"))
    _add_books(a.bid, 6)
    with gw.POOL.connection() as c:
        plan = roadmap.build(c, a.bid)
    assert plan["months_of_books"] >= 5
    assert plan["afford"] and plan["afford"]["cash_year"] > 0
    step = next(s for s in plan["steps"] if s["id"] == "dscr")
    assert step["done"] is True                    # 5k a month surplus carries 1 lakh (about 1.2 lakh is the limit)
    a.post("/owner/profile", json=_profile(loan_amount="9000000"))
    with gw.POOL.connection() as c:
        step = next(s for s in roadmap.build(c, a.bid)["steps"] if s["id"] == "dscr")
    assert step["done"] is False and step["how"]


def test_stated_sales_that_disagree_with_the_books_raise_a_question(owners):
    a = owners()
    _add_books(a.bid, 6)                           # about 20,000 a month in
    with gw.POOL.connection() as c:
        c.execute("UPDATE businesses SET attrs = COALESCE(attrs,'{}'::jsonb) || %s::jsonb WHERE id=%s", ('{"monthly_sales": 90000}', a.bid))
        plan = roadmap.build(c, a.bid)
    keys = [x["key"] for x in plan["conflicts"]]
    assert "avg_monthly_inflow" in keys
    assert "Which should the pack use?" in plan["conflicts"][0]["question"]
    # close figures (within 10%) are not a conflict
    with gw.POOL.connection() as c:
        c.execute("UPDATE businesses SET attrs = attrs || %s::jsonb WHERE id=%s", ('{"monthly_sales": 20500}', a.bid))
        c.execute("DELETE FROM owner_facts WHERE business_id=%s AND key='monthly_sales_stated'", (a.bid,))
        assert "avg_monthly_inflow" not in [x["key"] for x in roadmap.build(c, a.bid)["conflicts"]]


def test_sync_is_idempotent(owners):
    a = owners()
    _add_books(a.bid, 3)
    with gw.POOL.connection() as c:
        facts.sync(c, a.bid)
        n1 = c.execute("SELECT count(*) FROM owner_facts WHERE business_id=%s", (a.bid,)).fetchone()[0]
        facts.sync(c, a.bid)
        facts.sync(c, a.bid)
        assert c.execute("SELECT count(*) FROM owner_facts WHERE business_id=%s", (a.bid,)).fetchone()[0] == n1


def test_nudges_for_quiet_and_gappy_books(owners):
    a = owners()
    with gw.POOL.connection() as c:
        assert nudges.build(c, a.bid)[0]["code"] == "no_books"
        today = date(2026, 12, 15)
        for d in (date(2026, 6, 10), date(2026, 9, 10)):             # July and August are missing
            c.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, source) VALUES (%s,%s,'in',100000,'t','manual')", (a.bid, d))
        codes = {n["code"] for n in nudges.build(c, a.bid, today)}
        assert {"quiet_books", "books_gap"} <= codes
        gap = next(n for n in nudges.build(c, a.bid, today) if n["code"] == "books_gap")["text"]
        assert "Jul 2026" in gap and "Aug 2026" in gap and "Sep" not in gap


# ---------------------------------------------------------------- routes
def test_routes_need_a_login():
    from fastapi.testclient import TestClient
    t = TestClient(gw.app)
    assert t.get("/owner/intelligence").status_code in (401, 403)
    assert t.post("/owner/whatif", json={"amount": 1}).status_code in (401, 403)
    assert t.delete("/owner/fact/1").status_code in (401, 403)


def test_intelligence_route_and_whatif(owners):
    a = owners()
    a.post("/owner/profile", json=_profile())
    _add_books(a.bid, 6)
    r = a.get("/owner/intelligence")
    assert r.status_code == 200
    body = r.json()
    assert body["roadmap"]["steps"] and "timeline" in body and isinstance(body["nudges"], list)
    w = a.post("/owner/whatif", json={"amount": 300000, "rate": 12}).json()
    assert w["ready"] and len(w["scenarios"]) == 4
    assert a.post("/owner/whatif", json={"amount": -4}).status_code == 422
    assert a.post("/owner/whatif", json={"amount": 5000, "tenures": [2]}).status_code == 422
    assert a.post("/owner/whatif", json={"amount": "abc"}).status_code == 422


def test_whatif_without_books_says_so_rather_than_guessing(owners):
    a = owners()
    w = a.post("/owner/whatif", json={"amount": 100000}).json()
    assert w["ready"] is False and "3 complete months" in w["reason"]


def test_owner_can_forget_a_fact_but_not_someone_elses(owners):
    a, b = owners(), owners()
    a.post("/owner/profile", json=_profile())
    tl = a.get("/owner/intelligence").json()["timeline"]
    assert tl
    assert b.delete(f"/owner/fact/{tl[0]['id']}").status_code == 404
    assert a.delete(f"/owner/fact/{tl[0]['id']}").status_code == 200
    assert a.delete(f"/owner/fact/{tl[0]['id']}").status_code == 404


def test_forgotten_fact_stays_forgotten_until_the_value_changes(owners):
    a = owners()
    a.post("/owner/profile", json=_profile(loan_amount="150000"))
    tl = a.get("/owner/intelligence").json()["timeline"]
    fact = next(t for t in tl if t["key"] == "loan_amount")
    assert a.delete(f"/owner/fact/{fact['id']}").status_code == 200
    again = a.get("/owner/intelligence").json()["timeline"]
    assert not [t for t in again if t["key"] == "loan_amount"]            # sync did not bring it back
    a.post("/owner/profile", json=_profile(loan_amount="175000"))         # a new value is a new fact
    assert [t["value"] for t in a.get("/owner/intelligence").json()["timeline"] if t["key"] == "loan_amount"] == ["175000"]


def test_roadmap_document_is_built_from_the_same_plan_and_respects_consent(owners, monkeypatch):
    from backend.docgen import sections as S
    a = owners()
    a.post("/owner/profile", json=_profile(loan_amount="100000"))
    _add_books(a.bid, 6)
    ctx = S.Ctx(language="en", as_of=date(2026, 12, 15), extras={"loan_amount_rupees": 100000})
    with gw.POOL.connection() as c:
        monkeypatch.setattr(S, "_has_consent", lambda conn, b: True)
        nxt, size, known = (S.SECTIONS[k](c, a.bid, ctx) for k in ("rr_next", "rr_loansize", "rr_known"))
        assert "steps done" in nxt.headline and "within what the surplus supports" in size.headline
        assert known.headline
        monkeypatch.setattr(S, "_has_consent", lambda conn, b: False)
        blocked = S.SECTIONS["rr_loansize"](c, a.bid, S.Ctx(language="en", as_of=date(2026, 12, 15)))
        assert blocked.status == "insufficient" and any(f.code == "no_consent" for f in blocked.flags)
