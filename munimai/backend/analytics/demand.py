"""
Market-demand pattern recognition, in code. The "demand trend" half of the Math agent.

Two halves, kept strictly apart so neither can launder the other:

  1. INTERNAL demand pattern (this module, deterministic) — how the owner's OWN product demand
     is moving, read off the monthly sales series built in analytics/series.py: trend direction and
     strength, recent momentum, volatility, and (when passed in) seasonality. A label is assigned by
     fixed thresholds here — the Gemma/Qwen model never decides it.

  2. EXTERNAL market demand (analytics/market.py, grounded web) — the sector's reported demand/growth,
     kept only when the number appears in a sentence quoted verbatim from the page.

`reading()` joins the two into a plain, non-judgemental sentence for the owner and a one-line
lendability note for a bank. Like market facts, this is CONTEXT only: it is shown beside the
credit / readiness view and never changes the loan number. Results on short histories are labelled
indicative; nothing is guessed below the sample-size floor.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import numpy as np

from . import series as S

# sample-size floors (same convention as analytics/backtest.py and quant.py)
MIN_MONTHS = 6            # below this, a trend is indicative only
MIN_FOR_SIGNAL = 3        # below this, insufficient

# classification thresholds (percent-per-month on sales, and ratios)
TREND_UP = 3.0            # >= +3%/month average slope => rising
TREND_DOWN = -3.0         # <= -3%/month => falling
VOLATILE_CV = 0.50        # coefficient of variation above this => volatile
MOMENTUM_FLAT = 2.0       # |last-3 vs prior-3| within this % => flat momentum

LABELS = ("growing", "steady", "seasonal", "volatile", "declining", "insufficient")


def _primary(series: dict) -> tuple[str, np.ndarray]:
    """The series that best stands in for product demand: taxable sales, else sales count, else net cash."""
    for key in ("sales", "sales_count", "net_cash"):
        v = series.get(key)
        if v is None:
            continue
        arr = np.asarray(v, dtype=float)
        if np.isfinite(arr).any() and float(np.nansum(np.abs(arr))) > 0:
            return key, arr
    return "sales", np.asarray(series.get("sales", []), dtype=float)


def _trend_pct_per_month(y: np.ndarray) -> Optional[float]:
    """Least-squares slope as a percentage of the mean level, per month. None if undefined."""
    x = np.arange(y.size, dtype=float)
    ok = np.isfinite(y)
    if ok.sum() < 2:
        return None
    mean = float(np.mean(y[ok]))
    if mean == 0:
        return None
    slope = float(np.polyfit(x[ok], y[ok], 1)[0])
    return 100.0 * slope / abs(mean)


def _momentum_pct(y: np.ndarray) -> Optional[float]:
    """Mean of the last 3 months vs the 3 before it, as a percentage. None if too short."""
    fin = y[np.isfinite(y)]
    if fin.size < 6:
        return None
    last3 = float(np.mean(fin[-3:]))
    prev3 = float(np.mean(fin[-6:-3]))
    if prev3 == 0:
        return None
    return 100.0 * (last3 - prev3) / abs(prev3)


def _cv(y: np.ndarray) -> Optional[float]:
    fin = y[np.isfinite(y)]
    if fin.size < 3:
        return None
    mean = float(np.mean(fin))
    if mean == 0:
        return None
    return float(np.std(fin)) / abs(mean)


def _repeats_yearly(y: np.ndarray) -> bool:
    """True only if the last 12 months move with the 12 before them. Needs two full years: one year of
    books cannot show that anything repeats, so it is never called seasonal."""
    if y.size < 24 or not np.isfinite(y[-24:]).all():
        return False
    x = np.arange(24, dtype=float)
    rest = y[-24:] - np.polyval(np.polyfit(x, y[-24:], 1), x)        # take the straight-line trend out first
    a, b = rest[:12], rest[12:]
    mean = abs(float(np.mean(y[-24:])))
    if mean == 0 or float(np.std(rest)) / mean < 0.10 or np.std(a) == 0 or np.std(b) == 0:
        return False
    return float(np.corrcoef(a, b)[0, 1]) >= 0.6


def load(conn, bid: int, today: date) -> tuple[list, dict]:
    """Monthly series for demand: complete months only, without the empty tail after the books stop
    (a half-finished or not-yet-entered month is not a fall in demand)."""
    end = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    months, s = S.load(conn, bid, end, n_months=24)
    last = len(months)
    while last and s["sales_count"][last - 1] + s["purchase_count"][last - 1] == 0:
        last -= 1
    return months[:last], {k: v[:last] for k, v in s.items()}


def classify(months, series: dict) -> dict:
    """Label the owner's own product-demand pattern from the monthly series. Deterministic.

    Returns a signal dict in the same shape as behaviour.py:
        {value, status, reason, assumptions, label}
    """
    key, y = _primary(series)
    n = int(np.isfinite(y).sum())
    if n < MIN_FOR_SIGNAL:
        return {"status": "insufficient", "label": "insufficient",
                "reason": f"only {n} month(s) of demand history; need {MIN_FOR_SIGNAL}+",
                "assumptions": "demand is proxied by monthly taxable sales"}

    trend = _trend_pct_per_month(y)
    momentum = _momentum_pct(y)
    cv = _cv(y)
    seasonal = _repeats_yearly(y)
    status = "verified" if n >= MIN_MONTHS else "indicative"

    # label by fixed thresholds, in priority order. Volatility is checked first: a noisy series can show a
    # spurious slope, and demand you cannot see through the swings should not be called "growing".
    if seasonal:
        label, reason = "seasonal", "demand repeats with the calendar (this year moves with last year)"
    elif cv is not None and cv >= VOLATILE_CV:
        label, reason = "volatile", f"sales swing a lot month to month (variation {cv:.0%} of the average)"
    elif trend is not None and trend <= TREND_DOWN and (momentum is None or momentum <= 0):
        label, reason = "declining", f"sales trend {trend:+.0f}%/month and recent months are not recovering"
    elif trend is not None and trend >= TREND_UP and (momentum is None or momentum >= -MOMENTUM_FLAT):
        label, reason = "growing", f"sales trend {trend:+.0f}%/month" + (f", recent momentum {momentum:+.0f}%" if momentum is not None else "")
    else:
        label, reason = "steady", "demand is broadly flat, without a strong rise, fall or swing"

    return {
        "value": {
            "proxy": key,
            "months": n,
            "trend_pct_per_month": None if trend is None else round(trend, 1),
            "momentum_pct": None if momentum is None else round(momentum, 1),
            "volatility_cv": None if cv is None else round(cv, 2),
            "seasonal": seasonal,
        },
        "label": label,
        "status": status,
        "reason": reason + ("" if n >= MIN_MONTHS else f" (indicative only, {n} months)"),
        "assumptions": "demand is proxied by monthly taxable sales; thresholds are fixed in code, not model-chosen",
    }


# --- external market demand: pick the growth/demand facts out of stored market_facts ---
_GROWTH_WORDS = ("growth", "cagr", "demand", "market size", "expand", "forecast")


def market_growth_facts(conn, sector: Optional[str], limit: int = 6) -> list[dict]:
    """Latest grounded market facts for this sector that look like DEMAND/GROWTH facts (not margins).
    Read-only; never fetches. Shape matches profile._market_context rows."""
    if not sector:
        return []
    try:
        rows = conn.execute(
            """SELECT DISTINCT ON (metric) metric, value, value_high, unit, quote, url, official
                 FROM market_facts WHERE sector = %s ORDER BY metric, fetched_at DESC LIMIT 40""",
            (sector,)).fetchall()
    except Exception:
        return []
    out = []
    for r in rows:
        metric = (r[0] or "").lower()
        if any(w in metric for w in _GROWTH_WORDS):
            out.append({"metric": r[0], "value": float(r[1]) if r[1] is not None else None,
                        "value_high": float(r[2]) if r[2] is not None else None,
                        "unit": r[3], "quote": r[4], "url": r[5],
                        "label": "official" if r[6] else "not_official"})
    out.sort(key=lambda f: f["label"] != "official")     # an official source is quoted first
    return out[:limit]


_OWN_PHRASE = {
    "growing": "Your own product demand is growing",
    "steady": "Your own product demand is steady",
    "seasonal": "Your own product demand follows a seasonal pattern",
    "volatile": "Your own product demand swings month to month",
    "declining": "Your own product demand is easing",
    "insufficient": "There isn't enough history yet to read your product demand",
}


def _fmt_fact(f: dict) -> str:
    val = f"{f['value']:g}" if f.get("value") is not None else "?"
    if f.get("value_high") is not None:
        val += f"–{f['value_high']:g}"
    return (f"{f.get('metric', 'market demand')} {val}{f.get('unit') or ''}").strip()


def reading(internal: dict, growth_facts: list[dict]) -> dict:
    """Join the internal pattern and the external grounded facts into plain text.
    Context only — this never produces or alters a loan figure."""
    label = internal.get("label", "insufficient")
    own = _OWN_PHRASE.get(label, _OWN_PHRASE["insufficient"])
    numbers = [v for v in (internal.get("value") or {}).values() if isinstance(v, (int, float)) and not isinstance(v, bool)]

    owner_bits = [own + "."]
    bank_bits = [f"Product demand (own books): {label}."]
    if growth_facts:
        best = growth_facts[0]
        src = "official source" if best.get("label") == "official" else "unofficial source"
        owner_bits.append(f"The wider market reports: {_fmt_fact(best)} ({src}).")
        bank_bits.append(f"Sector demand: {_fmt_fact(best)} ({src}).")
        for f in growth_facts:
            if f.get("value") is not None:
                numbers.append(f["value"])
            if f.get("value_high") is not None:
                numbers.append(f["value_high"])
    else:
        owner_bits.append("No grounded market-demand figure was found for your sector yet.")

    return {
        "label": label,
        "status": internal.get("status", "insufficient"),
        "owner_text": " ".join(owner_bits),
        "bank_line": " ".join(bank_bits),
        "internal": internal,
        "market": growth_facts,
        "allowed_numbers": numbers,
        "note": ("Market-demand context from your books and public web pages. It is shown beside the "
                 "credit and readiness view and never changes the loan figure. Please confirm with your CA."),
    }
