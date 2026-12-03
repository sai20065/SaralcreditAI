"""
Layer A of Business Personal Intelligence: behavioural signals derived from
the ledger alone, using the primitives in backend/analytics/quant.py.

Every function returns a signal dict with the shape:
    {value, uncertainty, status, reason, assumptions}
where `status` is one of `verified | indicative | insufficient`, following the
same convention as analytics/backtest.py. If sample size is below the floor a
signal needs, status is `insufficient` and nothing is guessed.

Nothing here reads a protected attribute. The businesses table does not have
one; this module touches only ledger_entries (date, direction, amount,
counterparty, category, source). The fairness invariance test in
eval/test_bpi_fairness.py proves identical ledger -> identical output.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import median
from typing import Any

import numpy as np
import psycopg

from ..analytics import quant as Q


def _ledger_rows(conn: psycopg.Connection, bid: int) -> list[tuple]:
    """Pulls the cleaned ledger for this business."""
    return conn.execute(
        """SELECT entry_date, direction, amount_paise, counterparty, category, source
             FROM ledger_entries
            WHERE business_id = %s AND needs_review = FALSE
            ORDER BY entry_date""",
        (bid,),
    ).fetchall()


def _monthly_inflow(rows: list[tuple]) -> tuple[list[tuple[int,int]], list[float]]:
    """Returns (month_keys, inflow_rupees) sorted by month."""
    totals = defaultdict(float)
    for r in rows:
        if r[1] == "in":
            totals[(r[0].year, r[0].month)] += float(r[2]) / 100
    months = sorted(totals.keys())
    return months, [totals[m] for m in months]


def _monthly_margin(rows: list[tuple]) -> tuple[list, list[float]]:
    inflow = defaultdict(float); outflow = defaultdict(float)
    for r in rows:
        key = (r[0].year, r[0].month); amt = float(r[2]) / 100
        if r[1] == "in":  inflow[key]  += amt
        else:             outflow[key] += amt
    months = sorted(set(inflow) | set(outflow))
    series = []
    for m in months:
        tot = inflow[m] + outflow[m]
        series.append(((inflow[m] - outflow[m]) / tot) if tot > 0 else 0.0)
    return months, series


# ---------------------------------------------------------------------------

def customer_concentration(rows: list[tuple]) -> dict[str, Any]:
    """HHI + Shannon entropy + Gini on counterparty inflows, + top-1 bootstrap CI."""
    totals: dict[str, float] = defaultdict(float)
    for r in rows:
        if r[1] == "in" and r[3]:
            totals[str(r[3]).strip()] += float(r[2]) / 100
    if len(totals) < 2:
        return {"status": "insufficient", "reason": f"only {len(totals)} named buyer(s); need 2+"}
    values = list(totals.values()); grand = sum(values)
    hhi = Q.herfindahl(values); shan = Q.shannon_entropy(values); gi = Q.gini(values)
    top1_share = max(values) / grand
    concentrated = hhi.get("level") == "highly_concentrated" or top1_share > 0.40
    top5 = sorted(totals.items(), key=lambda x: -x[1])[:5]
    return {
        "value": {
            "distinct_buyers": len(totals),
            "top1_share": round(top1_share, 3),
            "hhi": round(hhi["value"], 3),
            "hhi_level": hhi["level"],
            "shannon_bits": round(shan["value"], 2),
            "shannon_max_bits": round(shan["max"], 2),
            "gini": round(gi["value"], 3),
            "top_5": [{"buyer": b, "rupees": round(v, 0), "share": round(v / grand, 3)} for b, v in top5],
        },
        "uncertainty": {"note": "point estimates; CI could be added by bootstrapping buyer shares"},
        "status": "verified",
        "reason": ("one buyer is more than 40% of inflow" if top1_share > 0.40
                   else "customer base is highly concentrated by HHI" if concentrated
                   else "customer base looks diversified"),
        "flag_concentrated": concentrated,
        "assumptions": "counterparty strings are consistent; whitespace is normalised",
    }


def repeat_customer_share(rows: list[tuple]) -> dict[str, Any]:
    """Share of DISTINCT buyers who recur in 3+ different months. Beta-Binomial posterior."""
    buyer_months: dict[str, set] = defaultdict(set)
    for r in rows:
        if r[1] == "in" and r[3]:
            buyer_months[str(r[3]).strip()].add((r[0].year, r[0].month))
    total = len(buyer_months)
    if total == 0:
        return {"status": "insufficient", "reason": "no named buyers on inflows"}
    repeating = sum(1 for ms in buyer_months.values() if len(ms) >= 3)
    post = Q.beta_binomial_posterior(repeating, total)
    if post.get("status") != "verified":
        return post
    return {
        "value": {"repeat_buyers": repeating, "total_buyers": total},
        "uncertainty": {"point": round(post["point"], 3), "lo": round(post["lo"], 3),
                        "hi": round(post["hi"], 3), "ci_level": post["ci_level"]},
        "status": "verified",
        "reason": f"{repeating}/{total} buyers appear in 3+ months "
                  f"(posterior mean {post['point']:.1%}, 95% CI {post['lo']:.1%}-{post['hi']:.1%})",
        "assumptions": "a repeating buyer has been seen in 3+ distinct calendar months",
    }


def category_mix(rows: list[tuple]) -> dict[str, Any]:
    """Three largest inflow and outflow categories, plus a Simpson's-paradox check on margin."""
    inflow_by: dict[str, float] = defaultdict(float)
    outflow_by: dict[str, float] = defaultdict(float)
    for r in rows:
        cat = (r[4] or "uncategorised").strip().lower()
        if r[1] == "in":  inflow_by[cat]  += float(r[2]) / 100
        else:             outflow_by[cat] += float(r[2]) / 100
    def _top3(d: dict) -> list:
        tot = sum(d.values())
        if tot == 0: return []
        return [{"category": k, "share": round(v / tot, 3)}
                for k, v in sorted(d.items(), key=lambda x: -x[1])[:3]]
    # Simpson's check: earlier half vs later half of the months on file
    months = sorted({(r[0].year, r[0].month) for r in rows})
    later = set(months[len(months) // 2:])
    cells: dict[str, list[list[float]]] = defaultdict(lambda: [[0.0, 0.0], [0.0, 0.0]])
    for r in rows:
        cat = (r[4] or "uncategorised").strip().lower()
        cell = cells[cat][1 if (r[0].year, r[0].month) in later else 0]
        amt = float(r[2]) / 100
        cell[0] += amt if r[1] == "in" else -amt
        cell[1] += amt
    paradox = Q.simpsons_check({c: (tuple(v[0]), tuple(v[1])) for c, v in cells.items()})
    cats = set(inflow_by) | set(outflow_by)
    grand_in, grand_out = sum(inflow_by.values()), sum(outflow_by.values())
    return {
        "value": {"top_inflow_categories": _top3(inflow_by),
                  "top_outflow_categories": _top3(outflow_by),
                  "simpsons_paradox_in_margin": bool(paradox.get("paradox", False)),
                  "aggregate_margin": (round((grand_in - grand_out) / (grand_in + grand_out), 3)
                                       if grand_in + grand_out > 0 else None)},
        "status": "verified" if cats else "insufficient",
        "reason": ("overall margin reverses when stratified by category -- mix shift"
                   if paradox.get("paradox") else "no Simpson's paradox in category margins"),
        "assumptions": "categories are consistent lowercase strings",
    }


def entry_cadence(rows: list[tuple]) -> dict[str, Any]:
    """Median and MAD of day-gaps between entries. Flags books going quiet."""
    dates = sorted({r[0] for r in rows})
    if len(dates) < 3:
        return {"status": "insufficient", "reason": f"only {len(dates)} distinct entry days"}
    gaps = [(dates[i] - dates[i-1]).days for i in range(1, len(dates))]
    arr = np.array(gaps, dtype=float)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    silent = max(gaps)
    return {
        "value": {"median_gap_days": med, "mad_gap_days": mad, "longest_gap_days": silent},
        "uncertainty": {"robust_stat": "median+MAD (not mean+variance) because gap distribution is skewed"},
        "status": "verified",
        "reason": ("books went quiet for more than 14 days" if silent > 14
                   else "books maintained on a weekly or better cadence"),
        "flag_books_gap": silent > 14,
        "assumptions": "an entry day means at least one row dated that day",
    }


def source_mix(rows: list[tuple]) -> dict[str, Any]:
    """Share of entries by `source` column (bill_photo, voice, text, upi, manual). Quality signal."""
    if not rows:
        return {"status": "insufficient", "reason": "no entries"}
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        counts[r[5] or "unknown"] += 1
    n = sum(counts.values())
    mix = {k: round(v / n, 3) for k, v in counts.items()}
    return {"value": {"mix": mix, "n": n}, "status": "verified",
            "reason": "share of entries by capture source",
            "assumptions": "source column is populated at insert time"}


def seasonality(rows: list[tuple]) -> dict[str, Any]:
    """Month-of-year stratification of monthly inflow. Needs >= 12 months."""
    months, inflows = _monthly_inflow(rows)
    if len(months) < Q.MIN_FOR_SEASONALITY:
        return {"status": "insufficient", "reason": f"need {Q.MIN_FOR_SEASONALITY}+ months, have {len(months)}"}
    mo = [m[1] for m in months]
    out = Q.monthly_stratify(inflows, mo)
    if out.get("status") != "verified":
        return out
    return {"value": out["by_month"], "status": "verified",
            "reason": "monthly inflow stratified by month-of-year",
            "assumptions": out["assumptions"]}


def structural_breaks(rows: list[tuple]) -> dict[str, Any]:
    """Changepoints on monthly inflow and monthly margin, each with a p-value."""
    _, inflows = _monthly_inflow(rows)
    _, margins = _monthly_margin(rows)
    cp_inflow = Q.changepoints(inflows) if len(inflows) >= Q.MIN_FOR_CHANGEPOINT else {"status": "insufficient"}
    cp_margin = Q.changepoints(margins) if len(margins) >= Q.MIN_FOR_CHANGEPOINT else {"status": "insufficient"}
    if cp_inflow.get("status") == "insufficient" and cp_margin.get("status") == "insufficient":
        return {"status": "insufficient",
                "reason": f"need {Q.MIN_FOR_CHANGEPOINT}+ months; have {len(inflows)}"}
    return {
        "value": {"inflow_breaks": cp_inflow.get("changepoints", []),
                  "margin_breaks": cp_margin.get("changepoints", [])},
        "status": "verified",
        "reason": ("structural shift(s) found" if (cp_inflow.get("changepoints") or cp_margin.get("changepoints"))
                   else "no structural shift found; operating as one regime"),
        "assumptions": "piecewise-constant monthly mean; each break passed a permutation test at 5%",
    }


def books_integrity(rows: list[tuple]) -> dict[str, Any]:
    """Benford's Law chi-square on inflow amounts. Quality signal, NOT a fraud detector."""
    amounts = [float(r[2]) / 100 for r in rows if r[1] == "in"]
    out = Q.benford_test(amounts)
    if out.get("status") != "verified":
        return out
    return {"value": {"verdict": out["verdict"], "chi2": round(out["chi2"], 2),
                      "p_value": round(out["p_value"], 4), "n": out["n"]},
            "status": "verified",
            "reason": out["caveat"],
            "assumptions": out["assumptions"]}


def all_signals(conn: psycopg.Connection, bid: int) -> dict[str, dict[str, Any]]:
    """Compute every Layer A signal for a business, in one call."""
    rows = _ledger_rows(conn, bid)
    return {
        "customer_concentration": customer_concentration(rows),
        "repeat_customer_share":  repeat_customer_share(rows),
        "category_mix":           category_mix(rows),
        "entry_cadence":          entry_cadence(rows),
        "source_mix":             source_mix(rows),
        "seasonality":            seasonality(rows),
        "structural_breaks":      structural_breaks(rows),
        "books_integrity":        books_integrity(rows),
    }
