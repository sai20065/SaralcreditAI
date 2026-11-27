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
stall's cash flow does not have, and dressing MunimAI up in that language
would be the fastest way to get laughed at by anyone who actually does
quantitative finance. The techniques below (information theory, bootstrap,
Bayesian conjugate priors, changepoint detection, Benford's Law, causal
primitives) are the rigorous ones that genuinely apply at this scale.

Dependencies: numpy and Python stdlib only. No scipy, no ruptures.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Callable, Optional, Sequence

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

def _segment_cost(x: np.ndarray) -> float:
    """Gaussian negative-log-likelihood cost of fitting a single mean to x."""
    if x.size < 2:
        return 0.0
    var = float(np.var(x))
    if var <= 0:
        return 0.0
    return 0.5 * x.size * (math.log(2 * math.pi * var) + 1)


def changepoints(series: Sequence[float], min_seg: int = 3,
                 penalty: Optional[float] = None) -> dict:
    """Exact BIC-penalised changepoint search (dynamic programming) over a 1-D series.

    Feasible exactly because n is small (<= 24 months in our use case). Returns
    the month indices where the mean structurally shifted. A `penalty` of None
    uses BIC: log(n) per added changepoint.
    """
    arr = np.asarray(series, dtype=float)
    n = arr.size
    if n < MIN_FOR_CHANGEPOINT:
        return {"status": "insufficient", "n": int(n),
                "assumptions": f"at least {MIN_FOR_CHANGEPOINT} observations required"}
    if penalty is None:
        penalty = math.log(n)
    # dp[i] = min cost of segmenting arr[:i]; back[i] = last changepoint before i
    inf = float("inf")
    dp = [inf] * (n + 1); dp[0] = 0.0
    back = [0] * (n + 1)
    for i in range(min_seg, n + 1):
        for j in range(0, i - min_seg + 1):
            c = dp[j] + _segment_cost(arr[j:i]) + penalty
            if c < dp[i]:
                dp[i] = c; back[i] = j
    # recover
    cps: list[int] = []
    i = n
    while i > 0 and back[i] > 0:
        cps.append(back[i]); i = back[i]
    cps.sort()
    # annotate each changepoint with before-mean, after-mean, and a Welch's t p-value
    annotated = []
    boundaries = [0] + cps + [n]
    for k, cp in enumerate(cps):
        before = arr[boundaries[k]:cp]
        after = arr[cp:boundaries[k + 2]]
        annotated.append({
            "at_index": int(cp),
            "before_mean": float(np.mean(before)), "before_n": int(before.size),
            "after_mean": float(np.mean(after)), "after_n": int(after.size),
            "p_value": _welch_t_pvalue(before, after),
        })
    return {
        "changepoints": annotated, "n": int(n), "penalty": float(penalty),
        "status": "verified" if annotated else "verified_no_breaks",
        "assumptions": "piecewise-constant Gaussian means; BIC penalty",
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
    """Regularised incomplete beta I_x(a,b) via Lentz's continued fraction (Numerical Recipes)."""
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    front = math.exp(math.log(x) * a + math.log(1 - x) * b - lbeta) / a
    # Lentz's algorithm for the continued fraction
    f, c, d = 1.0, 1.0, 0.0
    for m in range(0, 200):
        m2 = 2 * m
        # even term
        aa = (m * (b - m) * x) / ((a + m2 - 1) * (a + m2))
        d = 1 + aa * d
        if abs(d) < 1e-30: d = 1e-30
        c = 1 + aa / c
        if abs(c) < 1e-30: c = 1e-30
        d = 1 / d; f *= d * c
        # odd term
        aa = -((a + m) * (a + b + m) * x) / ((a + m2) * (a + m2 + 1))
        d = 1 + aa * d
        if abs(d) < 1e-30: d = 1e-30
        c = 1 + aa / c
        if abs(c) < 1e-30: c = 1e-30
        d = 1 / d; delta = d * c; f *= delta
        if abs(delta - 1) < 1e-10: break
    return front * (f - 1)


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

def simpsons_check(groups: dict[str, tuple[float, float]]) -> dict:
    """Detects Simpson's paradox across a set of (numerator, denominator) groups.

    Input: {group_name: (numerator, denominator)}. Returns the aggregate ratio
    and the per-group ratios, and `paradox=True` if the aggregate trend goes the
    OPPOSITE way to the majority of groups (classic mix-shift reversal).
    """
    if not groups:
        return {"status": "insufficient", "assumptions": "at least one group required"}
    total_n = sum(n for n, _ in groups.values())
    total_d = sum(d for _, d in groups.values())
    if total_d <= 0:
        return {"status": "insufficient", "assumptions": "total denominator must be positive"}
    aggregate = total_n / total_d
    per_group = {}
    for g, (n, d) in groups.items():
        per_group[g] = (n / d) if d > 0 else None
    # paradox heuristic: aggregate is above the median per-group ratio, but every
    # non-null per-group ratio is below aggregate (or vice versa)
    valid = [r for r in per_group.values() if r is not None]
    paradox = False
    if valid:
        all_below = all(r < aggregate - 1e-9 for r in valid)
        all_above = all(r > aggregate + 1e-9 for r in valid)
        paradox = all_below or all_above
    return {
        "aggregate": float(aggregate), "per_group": per_group,
        "paradox": bool(paradox), "n_groups": len(groups),
        "status": "verified",
        "assumptions": "groups partition the data; a ratio-of-sums vs mean-of-ratios check",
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
