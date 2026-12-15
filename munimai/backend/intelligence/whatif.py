"""
"What if I ask for a different amount or period?", answered with fixed formulas on the owner's own cash surplus.

Coverage = yearly cash surplus / yearly loan payments. Nothing here is a model's opinion; the same inputs always give the same answer.
"""

from __future__ import annotations

from typing import Optional

from ..standards import ratios as R


def _inr(x: float) -> str:
    n = str(int(R.round_rupee(x)))
    if len(n) <= 3:
        return n
    head, tail = n[:-3], n[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:]); head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def _target(profile: Optional[dict]) -> float:
    return float((profile or {}).get("dscr_min", R.rule("dscr_min")["value"]))


def scenario(cash_year: float, amount: float, rate: float, tenure: int, moratorium: int = 0, profile: Optional[dict] = None) -> dict:
    sched = R.amortisation(amount, rate, tenure, moratorium)
    years = R.yearly_debt_service(sched)
    cov = [(cash_year / y["debt_service"]) if y["debt_service"] else None for y in years]
    low = min((c for c in cov if c is not None), default=None)
    j = R.judge("dscr", low, profile)
    return {"amount": amount, "tenure": tenure, "rate": rate, "emi": R.emi(amount, rate, tenure - moratorium),
            "coverage_low": low, "verdict": j["verdict"], "threshold": j["threshold"], "monthly_left": cash_year / 12 - R.emi(amount, rate, tenure - moratorium)}


def max_affordable(cash_year: float, rate: float, tenure: int, profile: Optional[dict] = None) -> float:
    """Largest loan whose yearly payments the cash surplus covers at the lender's usual minimum (no moratorium)."""
    if cash_year <= 0 or tenure <= 0:
        return 0.0
    emi_max = cash_year / 12 / _target(profile)
    r = rate / 1200.0
    if r == 0:
        return emi_max * tenure
    f = (1 + r) ** tenure
    return emi_max * (f - 1) / (r * f)


def compare(cash_year: float, amount: float, rate: float, tenures=(24, 36, 48, 60), profile: Optional[dict] = None) -> list[dict]:
    return [{**scenario(cash_year, amount, rate, t, profile=profile), "max_affordable": max_affordable(cash_year, rate, t, profile)} for t in tenures]


def advice(cash_year: float, asked: Optional[float], rate: float, tenure: int = 36, profile: Optional[dict] = None) -> dict:
    """One plain recommendation, with the numbers it rests on."""
    cap = max_affordable(cash_year, rate, tenure, profile)
    if cash_year <= 0:
        return {"code": "no_surplus", "text": "The books show no cash surplus yet, so no loan size can be shown as comfortable. Record more sales and costs first.", "max": 0.0}
    if asked is None:
        return {"code": "no_ask", "text": f"At {tenure} months and {rate:g}%, the surplus supports a loan of up to about Rs {_inr(cap)}.", "max": cap}
    if asked <= cap:
        return {"code": "within", "text": f"Rs {_inr(asked)} is within what the surplus supports at {tenure} months (about Rs {_inr(cap)}).", "max": cap}
    longer = max_affordable(cash_year, rate, 60, profile)
    if asked <= longer:
        return {"code": "longer", "text": f"Rs {_inr(asked)} is above what {tenure} months supports (about Rs {_inr(cap)}) but within a 60-month loan (about Rs {_inr(longer)}).", "max": cap}
    return {"code": "smaller", "text": f"Rs {_inr(asked)} is more than the surplus supports even over 60 months (about Rs {_inr(longer)}). A smaller amount or more of your own money would help.", "max": cap}
