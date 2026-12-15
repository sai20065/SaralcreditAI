"""Bank-standard credit maths, checked against figures worked out by hand."""

import pytest

from backend.standards import ratios as r


def test_emi_matches_the_textbook_figure_and_the_schedule_clears_to_zero():
    # Rs 5,00,000 at 11% for 36 months: instalment 16,369.36 by the standard reducing-balance formula
    assert r.emi(500000, 11, 36) == pytest.approx(16369.36, abs=0.01)
    rows = r.amortisation(500000, 11, 36)
    assert rows[-1]["closing"] == pytest.approx(0, abs=1e-6)
    assert sum(x["principal"] for x in rows) == pytest.approx(500000, abs=1e-6)
    assert rows[0]["interest"] == pytest.approx(500000 * 0.11 / 12, abs=1e-6)       # month-1 interest is balance x rate / 12


def test_zero_rate_loan_is_simple_division():
    assert r.emi(120000, 0, 12) == pytest.approx(10000)


def test_moratorium_pays_only_interest_then_amortises_over_the_rest():
    rows = r.amortisation(240000, 12, 24, moratorium_months=6)
    assert all(x["principal"] == 0 for x in rows[:6])
    assert rows[5]["closing"] == pytest.approx(240000)
    assert rows[-1]["closing"] == pytest.approx(0, abs=1e-6)
    assert rows[6]["payment"] == pytest.approx(r.emi(240000, 12, 18), abs=0.01)
    with pytest.raises(ValueError):
        r.amortisation(100000, 12, 12, moratorium_months=12)


def test_yearly_debt_service_adds_up():
    sched = r.amortisation(500000, 11, 36)
    years = r.yearly_debt_service(sched)
    assert [y["year"] for y in years] == [1, 2, 3]
    assert sum(y["principal"] for y in years) == pytest.approx(500000, abs=1e-6)
    assert years[0]["debt_service"] == pytest.approx(12 * r.emi(500000, 11, 36), abs=0.01)


def test_dscr_uses_the_sidbi_formula():
    # (3,00,000 + 1,00,000 + 1,00,000) / (2,00,000 + 1,00,000) = 5/3
    assert r.dscr(300000, 100000, 100000, 200000) == pytest.approx(5 / 3)
    assert r.dscr(100000, 0, 0, 0) is None                      # no debt service: no ratio, not infinity


def test_balance_sheet_ratios_and_their_guards():
    assert r.current_ratio(660000, 500000) == pytest.approx(1.32)
    assert r.quick_ratio(660000, 160000, 500000) == pytest.approx(1.0)
    assert r.tol_tnw(900000, 300000) == pytest.approx(3.0)
    assert r.tol_tnw(900000, 0) is None and r.tol_tnw(900000, -50000) is None   # negative net worth has no meaningful ratio
    assert r.debt_equity(400000, 200000) == pytest.approx(2.0)
    assert r.interest_coverage(250000, 100000) == pytest.approx(2.5)
    assert r.foir(18000, 60000) == pytest.approx(0.3)
    assert r.current_ratio(1, 0) is None


def test_working_capital_days_and_cycle():
    inv = r.days(200000, 1200000)          # inventory over cost of sales
    rec = r.days(300000, 1800000)
    pay = r.days(150000, 1200000)
    assert inv == pytest.approx(60.8333, abs=1e-3) and rec == pytest.approx(60.8333, abs=1e-3)
    oc = r.operating_cycle(inv, rec, pay)
    assert oc["gross_days"] == pytest.approx(121.6667, abs=1e-3)
    assert oc["net_days"] == pytest.approx(121.6667 - 45.625, abs=1e-3)


def test_turnover_method_splits_need_into_bank_and_borrower_shares():
    t = r.turnover_method(3000000)                 # Rs 30 lakh turnover
    assert t["need"] == pytest.approx(750000)      # 25%
    assert t["bank_limit"] == pytest.approx(600000)  # 20%
    assert t["borrower_margin"] == pytest.approx(150000)  # 5%
    assert t["applicable"] is True
    assert r.turnover_method(300_000_000)["applicable"] is False   # Rs 30 crore turnover: limit above the Rs 5 crore ceiling


def test_break_even_and_margin_of_safety():
    be = r.break_even(600000, 40)
    assert be == pytest.approx(1500000)
    assert r.margin_of_safety(2000000, be) == pytest.approx(0.25)
    assert r.break_even(600000, 0) is None and r.margin_of_safety(0, be) is None


def test_means_of_finance_and_sensitivity():
    m = r.means_of_finance(1000000, 250000, 50000)
    assert m["bank_loan"] == 700000 and m["promoter_pct"] == pytest.approx(0.25)
    years = r.yearly_debt_service(r.amortisation(700000, 11, 36))
    s = r.dscr_sensitivity(500000, years)
    assert s[0]["shock"] == 0.0 and s[0]["year1"] == pytest.approx(500000 / years[0]["debt_service"])
    assert s[2]["year1"] == pytest.approx(0.8 * s[0]["year1"])


def test_judge_reads_a_ratio_against_the_rule_and_a_lender_override():
    assert r.judge("dscr", 1.3)["verdict"] == "meets"
    assert r.judge("dscr", 1.2)["verdict"] == "below"
    assert r.judge("dscr", 1.3, {"dscr_min": 1.5})["verdict"] == "below"
    assert r.judge("dscr", 1.3, {"dscr_min": 1.5})["threshold_status"] == "lender profile"
    assert r.judge("dscr", None)["verdict"] == "not_assessable"
    assert r.judge("tol_tnw", 3.5)["verdict"] == "meets" and r.judge("tol_tnw", 4.5)["verdict"] == "below"
    assert r.judge("current_ratio", 1.33)["verdict"] == "meets"


def test_rounding_is_half_up_like_a_printed_statement():
    assert [r.round_rupee(x) for x in (0.5, 1.5, 2.5, 2.49, 1234.5)] == [1, 2, 3, 2, 1235]


def test_every_rule_has_a_source_a_valid_status_and_unverified_rules_carry_no_number():
    book = r.rulebook()
    assert book["version"]
    for rid, rule in book["rules"].items():
        assert rule["source"], rid
        assert rule["status"] in {"official", "typical", "reported", "unverified"}, rid
        if rule["status"] == "unverified":
            assert rule["value"] is None, f"{rid} must not carry a number it cannot source"
        if rule["status"] == "official":
            assert rule["url"] or "kb/" in rule["source"], f"{rid} official but no primary reference"


def test_mudra_tiers_match_the_scheme_text_in_the_knowledge_base():
    import json
    from pathlib import Path
    kb = json.dumps(json.loads((Path(__file__).resolve().parents[1] / "backend/kb/mudra.json").read_text(encoding="utf-8")), ensure_ascii=False)
    tiers = r.rule("mudra_tiers")["value"]
    assert tiers["Shishu"][1] == 50000 and "upto Rs 50,000" in kb
    assert tiers["Tarun"] == [500000, 1000000] and "above 5 lakh and upto 10 lakh" in kb
    assert tiers["Tarun Plus"][1] == 2000000 and "10 lakh to 20 lakh" in kb
