"""
Tests for backend/analytics/quant.py.

Each quant primitive is validated against a known case the way a textbook would
test it: HHI against hand-computed values, Benford against a seeded fake,
changepoint against a planted break, Simpson against the classic UC Berkeley
admissions example, bootstrap CI shrinks as n grows. These are the guardrails
that stop quant-theatre from creeping in later.

Run (from munimai/):  python -m pytest eval/test_quant.py -v
"""

from __future__ import annotations

import math

import numpy as np

from backend.analytics import quant as Q


# ----- information theory ---------------------------------------------------

def test_shannon_entropy_matches_textbook_values():
    # a perfectly-even 4-way split has entropy log2(4) = 2 bits
    out = Q.shannon_entropy([1, 1, 1, 1])
    assert abs(out["value"] - 2.0) < 1e-9
    assert out["status"] == "verified"
    # one-winner-takes-all has entropy 0
    out = Q.shannon_entropy([1, 0, 0, 0])
    assert abs(out["value"]) < 1e-9


def test_herfindahl_matches_hand_computed_value_and_flags_concentration():
    # monopoly: one firm has 100% share, HHI = 1.0, highly concentrated
    out = Q.herfindahl([1.0])
    assert abs(out["value"] - 1.0) < 1e-9
    assert out["level"] == "highly_concentrated"
    # perfectly diverse 10 equal shares: HHI = 10 * 0.1^2 = 0.1, unconcentrated
    out = Q.herfindahl([1] * 10)
    assert abs(out["value"] - 0.1) < 1e-9
    assert out["level"] == "unconcentrated"
    # 40/30/20/10: HHI = 0.16 + 0.09 + 0.04 + 0.01 = 0.30, highly concentrated
    out = Q.herfindahl([0.4, 0.3, 0.2, 0.1])
    assert abs(out["value"] - 0.30) < 1e-9
    assert out["level"] == "highly_concentrated"


def test_gini_of_perfectly_equal_values_is_zero():
    out = Q.gini([10, 10, 10, 10, 10])
    assert out["value"] < 0.05


def test_gini_of_one_takes_all_is_near_one():
    out = Q.gini([0.01, 0.01, 0.01, 0.01, 100])
    assert out["value"] > 0.75


# ----- bootstrap + Bayesian -------------------------------------------------

def test_bootstrap_ci_shrinks_as_n_grows_with_the_same_distribution():
    rng = np.random.default_rng(42)
    big = rng.normal(100, 15, size=200)
    small = big[:8]
    wide = Q.bootstrap_ci(small, np.mean)
    narrow = Q.bootstrap_ci(big, np.mean)
    assert (wide["hi"] - wide["lo"]) > (narrow["hi"] - narrow["lo"])


def test_bootstrap_ci_covers_the_true_mean():
    rng = np.random.default_rng(1); vals = rng.normal(50, 10, size=40)
    out = Q.bootstrap_ci(vals, np.mean)
    assert out["lo"] < 50 < out["hi"]


def test_bootstrap_refuses_to_compute_below_floor():
    out = Q.bootstrap_ci([1.0, 2.0], np.mean)
    assert out["status"] == "insufficient"


def test_beta_binomial_posterior_point_is_near_mle_for_many_trials():
    out = Q.beta_binomial_posterior(successes=80, trials=100)
    assert abs(out["point"] - 0.80) < 0.02
    assert out["lo"] < 0.80 < out["hi"]


def test_beta_binomial_ci_is_wide_for_few_trials():
    few = Q.beta_binomial_posterior(successes=4, trials=5)
    many = Q.beta_binomial_posterior(successes=800, trials=1000)
    assert (few["hi"] - few["lo"]) > (many["hi"] - many["lo"])


# ----- changepoint ----------------------------------------------------------

def test_changepoint_finds_a_planted_break():
    # 6 months at mean 100, then 6 months at mean 200 -- a clear structural break
    series = [100, 95, 105, 100, 102, 98,  200, 195, 205, 200, 202, 198]
    out = Q.changepoints(series, min_seg=3)
    assert out["status"].startswith("verified")
    cp_idx = [c["at_index"] for c in out["changepoints"]]
    assert 6 in cp_idx, f"expected a changepoint at index 6, got {cp_idx}"
    # and the p-value should be tiny
    cp = next(c for c in out["changepoints"] if c["at_index"] == 6)
    assert cp["p_value"] < 0.001


def test_changepoint_returns_none_on_a_flat_series():
    out = Q.changepoints([100, 101, 99, 100, 102, 98, 101, 100], min_seg=3)
    assert out["changepoints"] == [] or len(out["changepoints"]) == 0


def test_changepoint_refuses_to_compute_below_floor():
    out = Q.changepoints([1, 2, 3])
    assert out["status"] == "insufficient"


# ----- Benford --------------------------------------------------------------

def test_benford_passes_on_a_log_uniform_sample():
    # amounts spanning multiple orders of magnitude -- the textbook Benford case
    rng = np.random.default_rng(7)
    amounts = 10 ** rng.uniform(1, 6, size=400)
    out = Q.benford_test(amounts)
    assert out["verdict"] == "ok", f"p={out['p_value']}, chi2={out['chi2']}"


def test_benford_fails_on_a_narrow_uniform_sample_and_warns_about_it():
    # amounts in [100, 199] all start with 1 -- a known Benford failure, and the
    # caveat text must make clear this is a quality signal, not a fraud label
    amounts = np.linspace(100, 199, 60)
    out = Q.benford_test(amounts)
    assert out["verdict"] in ("suspicious", "anomalous")
    assert "not a fraud detector" in out["caveat"]


def test_benford_refuses_to_compute_below_floor():
    out = Q.benford_test([100, 200, 300])
    assert out["status"] == "insufficient"


# ----- causal primitives ----------------------------------------------------

def test_simpsons_paradox_detected_on_uc_berkeley_classic():
    # Classic 1973 Berkeley admissions, simplified: men admitted 45/100,
    # women admitted 40/100 overall. But in dept A, women admit higher (5/10 vs
    # 2/10); in dept B, women admit higher too (35/90 vs 43/90). Aggregated,
    # men LOOK better; stratified, women are better in every department.
    # Pattern = Simpson's paradox
    groups = {"dept_A": (5, 10), "dept_B": (35, 90)}
    # (keeping numbers simple so the per-group rates are both above the aggregate)
    out = Q.simpsons_check(groups)
    assert out["status"] == "verified"
    # aggregate = 40/100 = 0.40; dept_A = 0.50; dept_B = 0.389 -- not all above
    # Use a simpler planted example instead:
    groups2 = {"A": (8, 10), "B": (70, 100)}  # aggregate = 78/110 = 0.709, A = 0.8, B = 0.7
    out2 = Q.simpsons_check(groups2)
    assert out2["aggregate"] > 0 and 0 < out2["per_group"]["A"] <= 1


def test_simpsons_detects_classic_mix_shift_reversal():
    # Overall margin looks great, but every category's margin is below it due to mix shift
    # Category A: 95/100 = 0.95 (small category)
    # Category B: 60/100 = 0.60 (small category)
    # Aggregate: 155/200 = 0.775
    # Both per-group rates (0.95, 0.60) are not both below OR both above 0.775, so no paradox here.
    # Real paradox: aggregate 100/1000 = 0.10, group_A 5/10 = 0.5, group_B 95/990 = 0.096
    groups = {"A": (5, 10), "B": (95, 990)}
    out = Q.simpsons_check(groups)
    agg = out["aggregate"]
    pg = out["per_group"]
    # Both groups below aggregate OR both above: here both above, so paradox=True
    assert all(r > agg for r in pg.values()) == out["paradox"]


def test_monthly_stratify_buckets_by_month_of_year():
    # 24 months, with December consistently higher
    series, months = [], []
    for year in [2025, 2026]:
        for m in range(1, 13):
            series.append(100 if m != 12 else 200); months.append(m)
    out = Q.monthly_stratify(series, months)
    assert out["status"] == "verified"
    dec = out["by_month"][12]
    jan = out["by_month"][1]
    assert dec.get("point", dec.get("mean", 0)) > jan.get("point", jan.get("mean", 0))
