"""
Credit-appraisal calculators the way a bank officer would do them by hand.

Pure functions, no database and no model. Money is in rupees (float is fine for ratios; the report layer rounds
half-up to whole rupees when it prints). Every function that can divide by zero returns None instead of a made-up number,
so a document shows "not assessable" rather than a wrong figure.

Thresholds live in rules.json, each with a source and a status, and a lender can override them with a profile.
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path
from typing import Optional

RULES_PATH = Path(__file__).with_name("rules.json")


@lru_cache(maxsize=1)
def rulebook() -> dict:
    data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    return {"version": data["version"], "note": data["note"], "rules": {r["id"]: r for r in data["rules"]}}


def rule(rule_id: str) -> dict:
    return rulebook()["rules"][rule_id]


def round_rupee(x: float) -> int:
    """Half-up rounding to whole rupees, the way a printed statement rounds."""
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _div(a: float, b: float) -> Optional[float]:
    return None if not b else a / b


# ---- loan arithmetic ---------------------------------------------------------------------------------------------

def emi(principal: float, annual_rate_pct: float, months: int) -> float:
    """Equated monthly instalment on a reducing balance: P*r*(1+r)^n / ((1+r)^n - 1)."""
    if months <= 0 or principal <= 0:
        return 0.0
    r = annual_rate_pct / 1200.0
    if r == 0:
        return principal / months
    f = (1 + r) ** months
    return principal * r * f / (f - 1)


def amortisation(principal: float, annual_rate_pct: float, months: int, moratorium_months: int = 0) -> list[dict]:
    """Month-by-month schedule. During a moratorium only interest is paid; the instalment then runs over the remaining months."""
    rows, bal, r = [], float(principal), annual_rate_pct / 1200.0
    repay_months = months - moratorium_months
    if repay_months <= 0:
        raise ValueError("moratorium must be shorter than the tenure")
    pay = emi(principal, annual_rate_pct, repay_months)
    for m in range(1, months + 1):
        interest = bal * r
        if m <= moratorium_months:
            princ, paid = 0.0, interest
        else:
            princ = pay - interest
            paid = pay
        if m == months:                       # clear rounding drift on the last instalment
            princ = bal
            paid = princ + interest
        rows.append({"month": m, "opening": bal, "interest": interest, "principal": princ, "payment": paid, "closing": bal - princ})
        bal -= princ
    return rows


def yearly_debt_service(schedule: list[dict]) -> list[dict]:
    """Group a monthly schedule into loan years: interest, principal and total debt service per year."""
    out: dict[int, dict] = {}
    for row in schedule:
        y = (row["month"] - 1) // 12 + 1
        d = out.setdefault(y, {"year": y, "interest": 0.0, "principal": 0.0})
        d["interest"] += row["interest"]
        d["principal"] += row["principal"]
    for d in out.values():
        d["debt_service"] = d["interest"] + d["principal"]
    return [out[k] for k in sorted(out)]


# ---- coverage and leverage ---------------------------------------------------------------------------------------

def dscr(pat: float, depreciation: float, interest_term_loan: float, principal_repayment: float) -> Optional[float]:
    """(PAT + depreciation + interest on term loan) / (principal repayment + interest on term loan)."""
    return _div(pat + depreciation + interest_term_loan, principal_repayment + interest_term_loan)


def interest_coverage(ebit: float, interest: float) -> Optional[float]:
    return _div(ebit, interest)


def current_ratio(current_assets: float, current_liabilities: float) -> Optional[float]:
    return _div(current_assets, current_liabilities)


def quick_ratio(current_assets: float, inventory: float, current_liabilities: float) -> Optional[float]:
    return _div(current_assets - inventory, current_liabilities)


def tol_tnw(total_outside_liabilities: float, tangible_net_worth: float) -> Optional[float]:
    """None when net worth is zero or negative: the ratio has no meaning then and a bank reads that as a red flag, not a number."""
    return None if tangible_net_worth <= 0 else total_outside_liabilities / tangible_net_worth


def debt_equity(long_term_debt: float, net_worth: float) -> Optional[float]:
    return None if net_worth <= 0 else long_term_debt / net_worth


def foir(monthly_obligations: float, monthly_net_income: float) -> Optional[float]:
    """Fixed obligations to income ratio, as a fraction."""
    return _div(monthly_obligations, monthly_net_income)


# ---- working capital ---------------------------------------------------------------------------------------------

def days(balance: float, flow: float, period_days: int = 365) -> Optional[float]:
    """Days a balance represents: inventory over cost of sales, receivables over sales, payables over purchases."""
    x = _div(balance, flow)
    return None if x is None else x * period_days


def operating_cycle(inventory_days: float, receivable_days: float, payable_days: float) -> dict:
    gross = inventory_days + receivable_days
    return {"gross_days": gross, "net_days": gross - payable_days}


def turnover_method(projected_turnover: float, bank_pct: Optional[float] = None, borrower_margin_pct: Optional[float] = None) -> dict:
    """Working capital by the turnover (Nayak) method: need = 25% of turnover, of which the bank lends 20% and the borrower brings 5%.

    Valid up to the ceiling in rules.json; above it the result carries applicable=False so a document cannot present it as a norm."""
    bank_pct = rule("turnover_method_pct")["value"] if bank_pct is None else bank_pct
    margin_pct = rule("turnover_method_margin_pct")["value"] if borrower_margin_pct is None else borrower_margin_pct
    bank_limit = projected_turnover * bank_pct / 100.0
    return {
        "projected_turnover": projected_turnover,
        "need": projected_turnover * (bank_pct + margin_pct) / 100.0,
        "bank_limit": bank_limit,
        "borrower_margin": projected_turnover * margin_pct / 100.0,
        "applicable": bank_limit <= rule("turnover_method_ceiling")["value"],
        "basis": rule("turnover_method_pct")["source"],
    }


# ---- project ------------------------------------------------------------------------------------------------------

def break_even(fixed_costs: float, contribution_margin_pct: float) -> Optional[float]:
    """Revenue at which contribution covers fixed costs."""
    return None if contribution_margin_pct <= 0 else fixed_costs / (contribution_margin_pct / 100.0)


def margin_of_safety(revenue: float, break_even_revenue: Optional[float]) -> Optional[float]:
    """Fraction of revenue that can fall before the business stops covering its fixed costs."""
    return None if break_even_revenue is None or revenue <= 0 else (revenue - break_even_revenue) / revenue


def means_of_finance(project_cost: float, promoter_contribution: float, other_sources: float = 0.0) -> dict:
    """Sources against uses. The bank loan is what remains; negative means the plan over-funds the project."""
    loan = project_cost - promoter_contribution - other_sources
    return {"project_cost": project_cost, "promoter_contribution": promoter_contribution, "other_sources": other_sources,
            "bank_loan": loan, "promoter_pct": _div(promoter_contribution, project_cost)}


def dscr_sensitivity(base_cash_available: float, yearly_service: list[dict], shocks: tuple[float, ...] = (0.0, -0.1, -0.2, -0.3)) -> list[dict]:
    """DSCR for each loan year if cash available to service debt falls by each shock (0.1 means 10% lower)."""
    out = []
    for s in shocks:
        row = {"shock": s}
        for y in yearly_service:
            row[f"year{y['year']}"] = _div(base_cash_available * (1 + s), y["debt_service"])
        out.append(row)
    return out


# ---- reading a ratio against a rule --------------------------------------------------------------------------------

def judge(metric: str, value: Optional[float], profile: Optional[dict] = None) -> dict:
    """Compare one ratio with the lender's threshold. `profile` overrides rules.json, e.g. {"dscr_min": 1.5}.
    The verdict is "meets", "below" or "not_assessable"; the answer always says whose threshold it is and its status."""
    table = {"dscr": ("dscr_min", "min"), "current_ratio": ("current_ratio_min", "min"), "tol_tnw": ("tol_tnw_max", "max")}
    rid, kind = table[metric]
    r = rule(rid)
    limit = (profile or {}).get(rid, r["value"])
    if value is None:
        verdict = "not_assessable"
    elif kind == "min":
        verdict = "meets" if value >= limit else "below"
    else:
        verdict = "meets" if value <= limit else "below"
    return {"metric": metric, "value": value, "threshold": limit, "direction": kind, "verdict": verdict,
            "threshold_status": "lender profile" if profile and rid in profile else r["status"], "source": r["source"]}
