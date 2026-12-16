"""
Peer benchmarking — places one MSME against its sector cohort, BCG/portfolio style.

Deterministic and pure. Computes the file's headline metrics from its own sealed
figures, then positions them against an indicative sector cohort (median + spread)
to produce percentile bars and a growth / financial-health quadrant. The cohort
numbers are a published, synthetic reference set — clearly labelled indicative, not
a claim about any real peer. Never a credit score.
"""

from __future__ import annotations

from typing import Any

from .bank_market import _num, _figure

# Indicative sector cohorts (synthetic reference medians + a rough spread), used
# only to position a file relatively. trade key -> metric -> (median, p10, p90).
_COHORTS: dict[str, dict[str, tuple[float, float, float]]] = {
    "tailoring": {"margin": (18, 10, 28), "inflow": (160000, 60000, 400000), "bureau": (710, 650, 780)},
    "kirana":    {"margin": (9, 5, 15),   "inflow": (380000, 120000, 900000), "bureau": (700, 640, 770)},
    "food":      {"margin": (28, 15, 42), "inflow": (75000, 30000, 200000),  "bureau": (690, 620, 760)},
    "manuf":     {"margin": (16, 8, 26),  "inflow": (520000, 180000, 1200000), "bureau": (725, 660, 790)},
    "services":  {"margin": (20, 10, 32), "inflow": (300000, 100000, 700000), "bureau": (715, 650, 785)},
    "_default":  {"margin": (16, 8, 28),  "inflow": (250000, 80000, 700000),  "bureau": (705, 640, 780)},
}

_METRIC_LABEL = {"margin": "Operating margin", "inflow": "Monthly inflow", "bureau": "Commercial bureau score"}
_METRIC_UNIT = {"margin": "%", "inflow": "₹", "bureau": ""}


def _pct_rank(value: float, lo: float, mid: float, hi: float) -> int:
    """A smooth, deterministic percentile from a p10/median/p90 anchor set."""
    if value <= lo:
        return max(2, round(10 * value / lo)) if lo else 2
    if value >= hi:
        return min(99, 90 + round(9 * (value - hi) / hi)) if hi else 99
    if value <= mid:
        return round(10 + 40 * (value - lo) / (mid - lo)) if mid > lo else 50
    return round(50 + 40 * (value - mid) / (hi - mid)) if hi > mid else 50


def _bureau(file: dict) -> float:
    for s in file.get("sources") or []:
        mu = str(s.get("mu", ""))
        if "score" in mu.lower():
            return _num(mu)
    ev = (file.get("evidence") or {}).get("bureau") or {}
    return _num(ev.get("score")) if ev else 0.0


def position(file: dict) -> dict:
    """Relative position of one file against its (indicative) sector cohort."""
    trade = str(file.get("tradeKey") or "_default")
    cohort = _COHORTS.get(trade, _COHORTS["_default"])
    vals = {
        "margin": _num(_figure(file, "margin")),
        "inflow": _num(_figure(file, "inflow")),
        "bureau": _bureau(file),
    }
    metrics = []
    for key, (mid, lo, hi) in cohort.items():
        v = vals.get(key, 0.0)
        if key == "bureau" and not v:       # no bureau file is not a low score
            continue
        p = _pct_rank(v, lo, mid, hi)
        metrics.append({
            "key": key, "name": _METRIC_LABEL[key], "unit": _METRIC_UNIT[key],
            "value": round(v), "peer_median": round(mid), "percentile": p,
            "better": v >= mid,
        })
    # Quadrant: x = financial health (margin+bureau percentile), y = scale (inflow percentile)
    health_parts = [m["percentile"] for m in metrics if m["key"] in ("margin", "bureau")]
    health = round(sum(health_parts) / len(health_parts))
    scale = next(m["percentile"] for m in metrics if m["key"] == "inflow")
    if health >= 50 and scale >= 50:
        label, note = "Star", "Strong margins and scale for its sector — a priority relationship."
    elif health >= 50 and scale < 50:
        label, note = "Build", "Healthy economics, room to grow — a good candidate for growth capital."
    elif health < 50 and scale >= 50:
        label, note = "Steady", "Good scale; margins trail peers — watch pricing and costs."
    else:
        label, note = "Watch", "Below cohort on both axes — structure carefully."
    callouts = []
    for m in metrics:
        if m["percentile"] >= 75:
            callouts.append(f"Top-quartile on {m['name'].lower()} for {trade if trade!='_default' else 'its sector'}.")
        elif m["percentile"] <= 25:
            callouts.append(f"Below cohort on {m['name'].lower()} — a point to probe.")
    return {
        "cohort": trade if trade != "_default" else "sector",
        "metrics": metrics,
        "quadrant": {"health": health, "scale": scale, "label": label, "note": note},
        "callouts": callouts,
        "basis": "Indicative sector cohort (synthetic reference). Relative positioning only — not a credit score.",
    }
