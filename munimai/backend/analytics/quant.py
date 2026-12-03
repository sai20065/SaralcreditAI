"""
Quantitative primitives for Business Personal Intelligence.

What this is: a small library of well-known statistical techniques chosen
specifically because they are *valid on small-N business ledger data* (12 months
x 30-100 rows/month). Every function returns its uncertainty and names its
assumptions, because the whole reason for adding quant is to be MORE honest
about what the numbers mean, not less. If a technique's sample-size floor is
not met, the function returns {"status": "insufficient"} without computing.

What this is NOT: GARCH, Kalman, options Greeks, or any high-frequency
derivative technique. Those methods need signal-to-noise ratios that a tea
stall's cash flow does not have, and dressing SaralCredit AI up in that language
would be the fastest way to get laughed at by anyone who actually does
quantitative finance. The techniques below (information theory, bootstrap,
Bayesian conjugate priors, changepoint detection, Benford's Law, causal
primitives) are the rigorous ones that genuinely apply at this scale.

Dependencies: numpy and Python stdlib only. No scipy, no ruptures.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Callable, Sequence

import numpy as np

# -- sample-size floors (same convention as analytics/backtest.py MIN_MONTHS) --
MIN_FOR_BOOTSTRAP = 4
MIN_FOR_CHANGEPOINT = 6
MIN_FOR_BENFORD = 30     # Benford is unreliable below this
MIN_FOR_SEASONALITY = 12
BOOTSTRAP_N = 2000       # 5000 would be nicer but 2000 is enough for 95% CI at this N


# ===========================================================================
#  Information theory: concentration measures
# ===========================================================================

def shannon_entropy(shares: Sequence[float]) -> dict:
    """Shannon entropy in bits of a share distribution (shares sum to 1 or any positive total).

    Interpretation: perfectly diverse N-way split = log2(N) bits; one-winner-takes-all = 0.
    """
    arr = np.asarray([s for s in shares if s > 0], dtype=float)
    if arr.size == 0:
        return {"status": "insufficient", "assumptions": "at least one positive share"}
    p = arr / arr.sum()
    bits = float(-np.sum(p * np.log2(p)))
    max_bits = math.log2(arr.size) if arr.size > 1 else 0.0
    return {
        "value": bits, "max": max_bits, "n_categories": int(arr.size),
        "unit": "bits", "status": "verified",
        "assumptions": "shares are non-negative and independent",
    }


def herfindahl(shares: Sequence[float]) -> dict:
    """Herfindahl-Hirschman Index (HHI) of a share distribution, normalised to [0, 1].

    DOJ/FTC thresholds (on their 0-10000 scale, we return 0-1):
      < 0.15  = unconcentrated
      0.15-0.25 = moderately concentrated
      > 0.25  = highly concentrated   <-- our "concentrated" flag
    """
    arr = np.asarray([s for s in shares if s > 0], dtype=float)
    if arr.size == 0:
        return {"status": "insufficient", "assumptions": "at least one positive share"}
    p = arr / arr.sum()
    hhi = float(np.sum(p * p))
    if hhi >= 0.25:
        level = "highly_concentrated"
    elif hhi >= 0.15:
        level = "moderately_concentrated"
    else:
        level = "unconcentrated"
    return {
        "value": hhi, "level": level, "n_categories": int(arr.size),
        "unit": "index_0_to_1", "status": "verified",
        "assumptions": "shares are non-negative; thresholds are DOJ/FTC convention",
    }


def gini(values: Sequence[float]) -> dict:
    """Gini coefficient of a value distribution, 0 (perfectly equal) to ~1 (one takes all)."""
    arr = np.sort(np.asarray([v for v in values if v > 0], dtype=float))
    n = arr.size
    if n < 2:
        return {"status": "insufficient", "assumptions": "at least 2 positive values"}
    # standard small-sample formula
    cum = np.cumsum(arr)
    g = (n + 1 - 2 * np.sum(cum) / cum[-1]) / n
    return {
        "value": float(g), "n": int(n), "unit": "index_0_to_1", "status": "verified",
        "assumptions": "values are non-negative; small-sample Gini (not population)",
    }


# ===========================================================================
#  Bootstrap + Bayesian uncertainty
# ===========================================================================

def bootstrap_ci(values: Sequence[float], stat: Callable[[np.ndarray], float] = np.mean,
                 n_resamples: int = BOOTSTRAP_N, ci: float = 0.95,
                 seed: int = 20261127) -> dict:
    """Non-parametric bootstrap CI for any statistic of a 1-D sample.

    Returns {point, lo, hi} with a seeded RNG so results are reproducible across
    runs (important for the fairness invariance test).
    """
    arr = np.asarray([v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))],
                     dtype=float)
    n = arr.size
    if n < MIN_FOR_BOOTSTRAP:
        return {"status": "insufficient", "n": int(n),
                "assumptions": f"at least {MIN_FOR_BOOTSTRAP} observations required"}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_resamples, n))
    resample_stats = np.apply_along_axis(stat, 1, arr[idx])
    alpha = (1 - ci) / 2
    lo = float(np.quantile(resample_stats, alpha))
    hi = float(np.quantile(resample_stats, 1 - alpha))
    point = float(stat(arr))
    return {
        "point": point, "lo": lo, "hi": hi, "ci_level": ci, "n": int(n),
        "n_resamples": n_resamples, "status": "verified",
        "assumptions": "observations are iid; bootstrap percentile method",
    }


def beta_binomial_posterior(successes: int, trials: int,
                            prior_alpha: float = 1.0, prior_beta: float = 1.0,
                            ci: float = 0.95) -> dict:
    """Bayesian posterior for a rate (repeat-customer share, consent rate, etc).

    Uses the Jeffreys/uniform prior Beta(1,1) by default (uninformative).
    Posterior = Beta(a + s, b + (n - s)); mean and credible interval returned.
    CI uses numerical inverse-CDF on a dense grid (no scipy needed).
    """
    if trials < 0 or successes < 0 or successes > trials:
        return {"status": "insufficient",
                "assumptions": "0 <= successes <= trials and trials >= 0"}
    if trials == 0:
        return {"status": "insufficient", "n": 0,
                "assumptions": "at least 1 trial required for a posterior"}
    a = prior_alpha + successes
    b = prior_beta + (trials - successes)
    mean = a / (a + b)
    # analytic variance of Beta
    var = a * b / (((a + b) ** 2) * (a + b + 1))
    # numerical quantile from Beta CDF (regularised incomplete beta), computed on a grid
    grid = np.linspace(1e-4, 1 - 1e-4, 2001)
    # Beta pdf proportional to x^(a-1) (1-x)^(b-1); normalise discretely
    log_pdf = (a - 1) * np.log(grid) + (b - 1) * np.log(1 - grid)
    log_pdf -= log_pdf.max()
    pdf = np.exp(log_pdf)
    cdf = np.cumsum(pdf)
    cdf /= cdf[-1]
    alpha = (1 - ci) / 2
    lo = float(grid[np.searchsorted(cdf, alpha)])
    hi = float(grid[np.searchsorted(cdf, 1 - alpha)])
    return {
        "point": float(mean), "lo": lo, "hi": hi, "ci_level": ci,
        "posterior_alpha": float(a), "posterior_beta": float(b), "variance": float(var),
        "n": int(trials), "status": "verified",
        "assumptions": f"trials are iid Bernoulli; Beta({prior_alpha},{prior_beta}) prior",
    }


# ===========================================================================
#  Changepoint detection (hand-rolled, exact for small n)
# ===========================================================================

def _best_split(x: np.ndarray, min_seg: int) -> tuple[int, float]:
    """Split point with the largest pooled two-sample t statistic."""
    n = x.size
    ks = np.arange(min_seg, n - min_seg + 1)
    c1 = np.cumsum(x); c2 = np.cumsum(x * x)
    left, left2 = c1[ks - 1], c2[ks - 1]
    right, right2 = c1[-1] - left, c2[-1] - left2
    rss = (left2 - left ** 2 / ks) + (right2 - right ** 2 / (n - ks))
    rss = np.maximum(rss, 1e-12)
    diff = left / ks - right / (n - ks)
    t = np.abs(diff) / np.sqrt(rss / (n - 2) * (1 / ks + 1 / (n - ks)))
    i = int(np.argmax(t))
    return int(ks[i]), float(t[i])


def changepoints(series: Sequence[float], min_seg: int = 3, alpha: float = 0.05,
                 n_perm: int = 999, seed: int = 20261127) -> dict:
    """Binary segmentation with a permutation test on each candidate break.

    A break is kept only if shuffled copies of the same segment rarely produce a
    split as strong, so on independent noise false alarms stay near `alpha`.
    """
    arr = np.asarray(series, dtype=float)
    n = arr.size
    if n < MIN_FOR_CHANGEPOINT:
        return {"status": "insufficient", "n": int(n),
                "assumptions": f"at least {MIN_FOR_CHANGEPOINT} observations required"}
    rng = np.random.default_rng(seed)
    found: dict[int, float] = {}

    def search(lo: int, hi: int) -> None:
        seg = arr[lo:hi]
        if seg.size < 2 * min_seg or np.ptp(seg) == 0:
            return
        k, stat = _best_split(seg, min_seg)
        hits = sum(_best_split(rng.permutation(seg), min_seg)[1] >= stat - 1e-9 for _ in range(n_perm))
        p = (hits + 1) / (n_perm + 1)
        if p <= alpha:
            found[lo + k] = p
            search(lo, lo + k)
            search(lo + k, hi)

    search(0, n)
    cps = sorted(found)
    annotated = []
    boundaries = [0] + cps + [n]
    for k, cp in enumerate(cps):
        before = arr[boundaries[k]:cp]
        after = arr[cp:boundaries[k + 2]]
        annotated.append({
            "at_index": int(cp),
            "before_mean": float(np.mean(before)), "before_n": int(before.size),
            "after_mean": float(np.mean(after)), "after_n": int(after.size),
            "p_value": float(found[cp]),
        })
    return {
        "changepoints": annotated, "n": int(n), "alpha": float(alpha),
        "status": "verified" if annotated else "verified_no_breaks",
        "assumptions": "months are independent around a piecewise-constant mean; "
                       "a steady trend can also show up as a break",
    }


def _welch_t_pvalue(a: np.ndarray, b: np.ndarray) -> float:
    """Two-sided p-value for Welch's t-test using a stdlib Student-t CDF approximation."""
    na, nb = a.size, b.size
    if na < 2 or nb < 2:
        return float("nan")
    va = float(np.var(a, ddof=1)); vb = float(np.var(b, ddof=1))
    if va + vb == 0:
        return 1.0
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return 1.0
    t = (float(np.mean(a)) - float(np.mean(b))) / se
    # Welch-Satterthwaite df
    num = (va / na + vb / nb) ** 2
    den = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
    df = num / den if den > 0 else na + nb - 2
    # Two-sided p-value via regularised incomplete beta, Abramowitz & Stegun 26.5.27
    x = df / (df + t * t)
    p = _reg_incomplete_beta(df / 2, 0.5, x)
    return float(max(0.0, min(1.0, p)))


def _reg_incomplete_beta(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a,b), continued fraction (Numerical Recipes betacf)."""
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log(1 - x))
    if x >= (a + 1) / (a + b + 2):
        return 1.0 - front * _beta_cf(b, a, 1 - x) / b
    return front * _beta_cf(a, b, x) / a


def _beta_cf(a: float, b: float, x: float) -> float:
    tiny = 1e-30
    c = 1.0
    d = 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((a - 1 + m2) * (a + m2)),
                   -(a + m) * (a + b + m) * x / ((a + m2) * (a + 1 + m2))):
            d = 1 + aa * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c
            if abs(c) < tiny: c = tiny
            delta = d * c
            h *= delta
        if abs(delta - 1) < 1e-12: break
    return h


# ===========================================================================
#  Benford's Law (books-integrity signal, NEVER labelled "fraud detection")
# ===========================================================================

_BENFORD_EXPECTED = [math.log10(1 + 1 / d) for d in range(1, 10)]


def benford_test(amounts: Sequence[float]) -> dict:
    """Chi-square test of leading-digit frequencies against Benford's expected distribution.

    This is a QUALITY signal, not a fraud detector. Honest books that happen to
    cover a narrow amount range will fail Benford; cooked books can pass it. Use
    the output to flag ledgers worth double-checking, never to accuse.
    """
    leads = []
    for v in amounts:
        try:
            x = abs(float(v))
        except (TypeError, ValueError):
            continue
        if x <= 0: continue
        # leading non-zero digit
        while x < 1: x *= 10
        while x >= 10: x /= 10
        d = int(x)
        if 1 <= d <= 9:
            leads.append(d)
    n = len(leads)
    if n < MIN_FOR_BENFORD:
        return {"status": "insufficient", "n": int(n),
                "assumptions": f"at least {MIN_FOR_BENFORD} positive amounts required"}
    counts = Counter(leads)
    observed = np.array([counts.get(d, 0) for d in range(1, 10)], dtype=float)
    expected = np.array(_BENFORD_EXPECTED) * n
    chi2 = float(np.sum((observed - expected) ** 2 / expected))
    # df = 9 - 1 = 8; use Wilson-Hilferty approximation to chi-square p-value, no scipy
    df = 8
    z = ((chi2 / df) ** (1 / 3) - (1 - 2 / (9 * df))) / math.sqrt(2 / (9 * df))
    # one-sided p from standard normal survival
    p = 0.5 * math.erfc(z / math.sqrt(2))
    verdict = "ok" if p >= 0.05 else ("suspicious" if p >= 0.01 else "anomalous")
    return {
        "chi2": chi2, "df": df, "p_value": p, "verdict": verdict,
        "observed": observed.tolist(), "expected": expected.tolist(),
        "n": int(n), "status": "verified",
        "assumptions": "amounts span multiple orders of magnitude (if not, this test is misleading)",
        "caveat": "This is a books-quality signal, not a fraud detector. Honest narrow-range ledgers can fail it.",
    }


# ===========================================================================
#  Causal-inference primitives
# ===========================================================================

def simpsons_check(groups: dict[str, tuple[tuple[float, float], tuple[float, float]]]) -> dict:
    """Simpson's paradox between two periods.

    Input: {group: ((num_before, den_before), (num_after, den_after))}.
    paradox=True when the overall ratio moves one way while the ratio inside
    every group moves the other way (a mix shift).
    """
    usable = {g: v for g, v in groups.items() if v[0][1] > 0 and v[1][1] > 0}
    if len(usable) < 2:
        return {"status": "insufficient",
                "assumptions": "at least 2 groups present in both periods"}

    def total(period: int) -> float:
        return sum(v[period][0] for v in usable.values()) / sum(v[period][1] for v in usable.values())

    before, after = total(0), total(1)
    change = after - before
    per_group = {g: v[1][0] / v[1][1] - v[0][0] / v[0][1] for g, v in usable.items()}
    moved = per_group.values()
    paradox = ((change > 1e-9 and all(d < -1e-9 for d in moved))
               or (change < -1e-9 and all(d > 1e-9 for d in moved)))
    return {
        "aggregate_before": float(before), "aggregate_after": float(after),
        "per_group_change": per_group, "paradox": bool(paradox), "n_groups": len(usable),
        "status": "verified",
        "assumptions": "compares only groups present in both periods",
    }


def monthly_stratify(series: Sequence[float], months: Sequence[int]) -> dict:
    """Group a monthly series by month-of-year (1-12) and return mean+bootstrap CI per bucket.

    Use before quoting a YoY comparison: if a month's bucket has only 1 observation,
    its CI is (nan, nan) and status is marked indicative.
    """
    arr = np.asarray(series, dtype=float); mo = np.asarray(months, dtype=int)
    if arr.size < MIN_FOR_SEASONALITY:
        return {"status": "insufficient", "n": int(arr.size),
                "assumptions": f"at least {MIN_FOR_SEASONALITY} observations required"}
    buckets: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    for v, m in zip(arr, mo, strict=False):
        if 1 <= int(m) <= 12:
            buckets[int(m)].append(float(v))
    out = {}
    for m, vals in buckets.items():
        if not vals:
            out[m] = {"status": "insufficient", "n": 0}
        elif len(vals) < MIN_FOR_BOOTSTRAP:
            out[m] = {"status": "indicative", "n": len(vals), "mean": float(np.mean(vals))}
        else:
            out[m] = bootstrap_ci(vals)
    return {"by_month": out, "n": int(arr.size), "status": "verified",
            "assumptions": "ignores year effects; buckets with few observations are indicative"}
