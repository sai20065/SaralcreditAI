"""
Infographic enhancer: enriches a generated PDF with contextual charts and
statistical callout boxes.

Three-stage pipeline:
  1. **Analyse** — scan the Doc's structured sections and query live business
     data to find chart opportunities.
  2. **Select** — a Lyzr agent (or local model, or rule-based fallback) picks
     the best charts from the opportunities.
  3. **Render** — draw the selected charts into the PDF using the existing
     pure-PyMuPDF chart library (backend/reports/charts.py).

Every chart uses data already computed by agents or queried from the ledger.
Nothing is invented. Captions are grounded against the data they describe.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Optional, Sequence

import pymupdf

from ..reports import charts as C
from ..reports import components as P
from ..reports import styles as S
from . import ir

# ---------------------------------------------------------------------------
# Chart registry — every chart type the enhancer can use
# ---------------------------------------------------------------------------

CHART_REGISTRY: dict[str, dict[str, Any]] = {
    # --- trend / time-series ---
    "sparkline":        {"family": "trend",       "min_points": 2,  "draw": "_draw_sparkline"},
    "line_chart":       {"family": "trend",       "min_points": 3,  "draw": "_draw_line_chart"},
    "area_chart":       {"family": "trend",       "min_points": 3,  "draw": "_draw_area_chart"},
    "step_chart":       {"family": "trend",       "min_points": 3,  "draw": "_draw_step_chart"},
    "band_chart":       {"family": "trend",       "min_points": 3,  "draw": "_draw_band_chart"},
    "multi_line":       {"family": "trend",       "min_points": 3,  "draw": "_draw_multi_line"},
    # --- bar / ranking ---
    "h_bars":           {"family": "bar",         "min_points": 2,  "draw": "_draw_h_bars"},
    "v_bars":           {"family": "bar",         "min_points": 2,  "draw": "_draw_v_bars"},
    "grouped_bars":     {"family": "bar",         "min_points": 2,  "draw": "_draw_grouped_bars"},
    "stacked_bar":      {"family": "bar",         "min_points": 2,  "draw": "_draw_stacked_bar"},
    "diverging_bars":   {"family": "bar",         "min_points": 2,  "draw": "_draw_diverging_bars"},
    "lollipop":         {"family": "bar",         "min_points": 2,  "draw": "_draw_lollipop"},
    "bullet":           {"family": "bar",         "min_points": 1,  "draw": "_draw_bullet"},
    "pareto":           {"family": "bar",         "min_points": 3,  "draw": "_draw_pareto"},
    # --- proportion ---
    "donut":            {"family": "proportion",  "min_points": 2,  "draw": "_draw_donut"},
    "pie":              {"family": "proportion",  "min_points": 2,  "draw": "_draw_pie"},
    "waffle":           {"family": "proportion",  "min_points": 2,  "draw": "_draw_waffle"},
    "funnel":           {"family": "proportion",  "min_points": 2,  "draw": "_draw_funnel"},
    "treemap":          {"family": "proportion",  "min_points": 2,  "draw": "_draw_treemap"},
    "stacked_area":     {"family": "proportion",  "min_points": 3,  "draw": "_draw_stacked_area"},
    # --- comparison ---
    "comparison_bars":  {"family": "comparison",  "min_points": 2,  "draw": "_draw_comparison_bars"},
    "slope":            {"family": "comparison",  "min_points": 2,  "draw": "_draw_slope"},
    "dumbbell":         {"family": "comparison",  "min_points": 2,  "draw": "_draw_dumbbell"},
    "tornado":          {"family": "comparison",  "min_points": 2,  "draw": "_draw_tornado"},
    # --- statistical ---
    "gauge":            {"family": "stat",        "min_points": 1,  "draw": "_draw_gauge"},
    "benford":          {"family": "stat",        "min_points": 9,  "draw": "_draw_benford"},
    "histogram":        {"family": "stat",        "min_points": 5,  "draw": "_draw_histogram"},
    "box_plot":         {"family": "stat",        "min_points": 5,  "draw": "_draw_box_plot"},
    "dot_strip":        {"family": "stat",        "min_points": 3,  "draw": "_draw_dot_strip"},
    "range_bar":        {"family": "stat",        "min_points": 1,  "draw": "_draw_range_bar"},
    "scatter":          {"family": "stat",        "min_points": 3,  "draw": "_draw_scatter"},
    "bubble":           {"family": "stat",        "min_points": 3,  "draw": "_draw_bubble"},
    # --- metric / KPI ---
    "kpi_card":         {"family": "metric",      "min_points": 1,  "draw": "_draw_kpi_card"},
    "metric_card":      {"family": "metric",      "min_points": 1,  "draw": "_draw_metric_card"},
    "progress_bar":     {"family": "metric",      "min_points": 1,  "draw": "_draw_progress_bar"},
    "traffic_light":    {"family": "metric",      "min_points": 1,  "draw": "_draw_traffic_light"},
    # --- flow / structure ---
    "waterfall":        {"family": "flow",        "min_points": 3,  "draw": "_draw_waterfall"},
    "timeline":         {"family": "flow",        "min_points": 2,  "draw": "_draw_timeline"},
    "heatmap":          {"family": "flow",        "min_points": 4,  "draw": "_draw_heatmap"},
    "radar":            {"family": "flow",        "min_points": 3,  "draw": "_draw_radar"},
}

# 40 chart types total


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class ChartOpportunity:
    section_key: str
    chart_types_possible: list[str]
    data: dict
    reason: str
    priority: float  # 0.0 – 1.0


@dataclass
class ChartSelection:
    opportunity_idx: int
    chart_type: str
    caption: str


# ---------------------------------------------------------------------------
# Stage 1 — analyse
# ---------------------------------------------------------------------------

def _extract_figure_values(doc: ir.Doc) -> dict[str, list[ir.Figure]]:
    by_section: dict[str, list[ir.Figure]] = defaultdict(list)
    for sec in doc.sections:
        for blk in sec.blocks:
            if isinstance(blk, ir.FigureRow):
                by_section[sec.key].extend(blk.figures)
    return dict(by_section)


def _monthly_series(conn, bid: int) -> dict[str, list[float]]:
    rows = conn.execute(
        """SELECT date_trunc('month', entry_date)::date AS m, direction,
                  SUM(amount_paise) AS total
             FROM ledger_entries
            WHERE business_id = %s AND needs_review = FALSE
         GROUP BY m, direction ORDER BY m""",
        (bid,),
    ).fetchall()
    inflow, outflow, months = [], [], []
    by_month: dict = defaultdict(lambda: {"in": 0, "out": 0})
    for r in rows:
        by_month[r[0]][r[1]] += int(r[2])
    for m in sorted(by_month):
        months.append(str(m))
        inflow.append(by_month[m]["in"] / 100)
        outflow.append(by_month[m]["out"] / 100)
    margin = [i - o for i, o in zip(inflow, outflow)]
    return {"months": months, "inflow": inflow, "outflow": outflow, "margin": margin}


def _safe_behaviour(conn, bid: int) -> dict:
    try:
        from ..agents.behaviour import all_signals
        return all_signals(conn, bid)
    except Exception:
        return {}


def analyse(doc: ir.Doc, conn, business_id: int) -> list[ChartOpportunity]:
    opps: list[ChartOpportunity] = []
    series = _monthly_series(conn, business_id)
    signals = _safe_behaviour(conn, business_id)
    fig_map = _extract_figure_values(doc)
    n_months = len(series.get("inflow", []))

    # --- time series opportunities ---
    if n_months >= 3:
        opps.append(ChartOpportunity(
            section_key="financial_summary",
            chart_types_possible=["sparkline", "line_chart", "area_chart", "step_chart"],
            data={"values": series["inflow"], "labels": series["months"], "series_name": "Monthly income"},
            reason="Shows income trend over time",
            priority=0.95,
        ))
    if n_months >= 3 and any(v != 0 for v in series["outflow"]):
        opps.append(ChartOpportunity(
            section_key="financial_summary",
            chart_types_possible=["multi_line", "stacked_area", "grouped_bars", "comparison_bars", "dumbbell"],
            data={"series": {"Income": series["inflow"], "Expenses": series["outflow"]},
                  "labels": series["months"], "pair_labels": ("Income", "Expenses"),
                  "pairs": list(zip(series["months"], series["inflow"], series["outflow"]))},
            reason="Income vs expenses comparison over time",
            priority=0.90,
        ))
    if n_months >= 3 and any(v != 0 for v in series["margin"]):
        opps.append(ChartOpportunity(
            section_key="financial_summary",
            chart_types_possible=["waterfall"],
            data={"items": [("Income", sum(series["inflow"]), "start"),
                            ("Expenses", sum(series["outflow"]), "subtract"),
                            ("Net", sum(series["margin"]), "total")]},
            reason="Bridges income to net profit",
            priority=0.85,
        ))

    if n_months >= 3 and any(v < 0 for v in series["margin"]):
        opps.append(ChartOpportunity(
            section_key="financial_summary",
            chart_types_possible=["diverging_bars", "step_chart", "v_bars"],
            data={"items": list(zip(series["months"], series["margin"])), "values": series["margin"], "labels": series["months"]},
            reason="Months that made a profit and months that made a loss",
            priority=0.88,
        ))

    # --- customer concentration ---
    cc = signals.get("customer_concentration", {})
    if cc.get("status") in ("verified", "indicative"):
        val = cc.get("value", {})
        shares = val.get("shares", [])
        if len(shares) >= 2:
            opps.append(ChartOpportunity(
                section_key="behaviour",
                chart_types_possible=["donut", "pie", "h_bars", "waffle", "treemap"],
                data={"slices": [(s[0], s[1]) for s in shares[:8]]},
                reason="Buyer concentration — who pays how much",
                priority=0.80,
            ))
        hhi = val.get("hhi", 0)
        if hhi > 0:
            opps.append(ChartOpportunity(
                section_key="behaviour",
                chart_types_possible=["gauge", "bullet", "kpi_card", "metric_card"],
                data={"value": hhi, "max_val": 1.0, "label": "HHI", "threshold": 0.25},
                reason="Concentration index as a single metric",
                priority=0.70,
            ))

    # --- category mix ---
    cm = signals.get("category_mix", {})
    if cm.get("status") in ("verified", "indicative"):
        cats = cm.get("value", {}).get("top_categories", [])
        if len(cats) >= 2:
            opps.append(ChartOpportunity(
                section_key="behaviour",
                chart_types_possible=["donut", "pie", "funnel", "treemap", "waffle", "h_bars"],
                data={"slices": [(c["category"], c["total_rupees"]) for c in cats]},
                reason="Spending or income breakdown by category",
                priority=0.75,
            ))

    # --- source mix ---
    sm = signals.get("source_mix", {})
    if sm.get("status") in ("verified", "indicative"):
        shares = sm.get("value", {}).get("sources", [])
        if len(shares) >= 2:
            opps.append(ChartOpportunity(
                section_key="behaviour",
                chart_types_possible=["donut", "pie", "h_bars", "waffle"],
                data={"slices": [(s[0], s[1]) for s in shares]},
                reason="How entries are recorded (voice, photo, text, etc.)",
                priority=0.55,
            ))

    # --- books integrity (Benford) ---
    bi = signals.get("books_integrity", {})
    if bi.get("status") in ("verified", "indicative"):
        obs = bi.get("value", {}).get("observed", [])
        exp = bi.get("value", {}).get("expected", [])
        if len(obs) == 9 and len(exp) == 9:
            opps.append(ChartOpportunity(
                section_key="books_quality",
                chart_types_possible=["benford", "comparison_bars", "dumbbell"],
                data={"observed": obs, "expected": exp, "pair_labels": ("Expected", "Observed"),
                      "pairs": [(str(i + 1), exp[i], obs[i]) for i in range(9)],
                      "verdict": bi.get("value", {}).get("verdict", "")},
                reason="Benford's Law leading-digit check",
                priority=0.65,
            ))

    # --- structural breaks ---
    sb = signals.get("structural_breaks", {})
    if sb.get("status") == "verified":
        breaks = sb.get("value", {}).get("inflow_breaks", [])
        if breaks and n_months >= 3:
            opps.append(ChartOpportunity(
                section_key="behaviour",
                chart_types_possible=["sparkline", "line_chart", "area_chart", "timeline"],
                data={"values": series["inflow"], "labels": series["months"],
                      "markers": [b["index"] for b in breaks if isinstance(b, dict)]},
                reason="Highlights where the business structurally changed",
                priority=0.78,
            ))

    # --- section-level figures → KPI tiles ---
    for sec_key, figs in fig_map.items():
        numeric_figs = [f for f in figs if isinstance(f.value, (int, float)) and f.value != 0]
        if 2 <= len(numeric_figs) <= 6:
            opps.append(ChartOpportunity(
                section_key=sec_key,
                chart_types_possible=["kpi_card", "metric_card", "progress_bar", "traffic_light", "gauge"],
                data={"metrics": [{"label": f.label, "value": f.value, "text": f.text, "unit": f.unit}
                                  for f in numeric_figs]},
                reason=f"Key figures for {sec_key.replace('_', ' ')}",
                priority=0.50,
            ))

    # --- DSO / receivables as a figure if present ---
    for sec in doc.sections:
        if sec.key in ("receivables", "receivables_report"):
            for blk in sec.blocks:
                if isinstance(blk, ir.Table) and len(blk.rows) >= 2:
                    items = []
                    for row in blk.rows:
                        if len(row) >= 2 and row[1].value is not None and not row[0].text.strip().lower().startswith("total"):
                            items.append((row[0].text, float(row[1].value)))
                    if items:
                        opps.append(ChartOpportunity(
                            section_key="receivables",
                            chart_types_possible=["h_bars", "lollipop", "v_bars", "pareto"],
                            data={"items": items},
                            reason="Aging buckets or counterparty breakdown",
                            priority=0.72,
                        ))
                        break

    # --- entry cadence ---
    ec = signals.get("entry_cadence", {})
    if ec.get("status") in ("verified", "indicative"):
        med = ec.get("value", {}).get("median_days", 0)
        if med > 0:
            opps.append(ChartOpportunity(
                section_key="books_quality",
                chart_types_possible=["gauge", "bullet", "kpi_card", "progress_bar"],
                data={"value": med, "max_val": 30, "label": "Entry cadence (days)"},
                reason="How regularly the owner records entries",
                priority=0.45,
            ))

    # --- seasonality as heatmap ---
    sn = signals.get("seasonality", {})
    if sn.get("status") == "verified":
        strat = sn.get("value", {}).get("stratified", [])
        if len(strat) >= 6:
            opps.append(ChartOpportunity(
                section_key="behaviour",
                chart_types_possible=["heatmap", "v_bars", "radar", "grouped_bars"],
                data={"values": strat, "labels": ["Jan","Feb","Mar","Apr","May","Jun",
                                                   "Jul","Aug","Sep","Oct","Nov","Dec"][:len(strat)]},
                reason="Month-of-year seasonal pattern",
                priority=0.60,
            ))

    for o in opps:                                     # offer a chart type only if it really draws from this data
        o.chart_types_possible = [t for t in o.chart_types_possible if _drawable(t, o.data)]
    opps = [o for o in opps if o.chart_types_possible]
    opps.sort(key=lambda o: -o.priority)
    return opps


def _drawable(chart_type: str, data: dict) -> bool:
    drawer = _DRAWERS.get(chart_type)
    if drawer is None:
        return False
    scratch = pymupdf.open()
    try:
        return drawer(scratch.new_page(width=S.PAGE_W, height=S.PAGE_H), S.MARGIN_L, 80, data, S.CONTENT_W) > 80
    except Exception:
        return False
    finally:
        scratch.close()


# ---------------------------------------------------------------------------
# Stage 2 — select (Lyzr / local model / rule-based fallback)
# ---------------------------------------------------------------------------

def _rule_based_select(opps: list[ChartOpportunity], max_charts: int = 8) -> list[ChartSelection]:
    seen_families: set[str] = set()
    out: list[ChartSelection] = []
    for i, opp in enumerate(opps):
        if len(out) >= max_charts:
            break
        pick = opp.chart_types_possible[0]
        family = CHART_REGISTRY.get(pick, {}).get("family", "")
        if family in seen_families and len(out) >= 3:
            continue
        seen_families.add(family)
        out.append(ChartSelection(i, pick, opp.reason))
    return out


def select_charts(opps: list[ChartOpportunity], doc: ir.Doc, *, llm=None, conn=None, business_id: Optional[int] = None,
                  max_charts: int = 8) -> list[ChartSelection]:
    """The Lyzr chart-picker (made-up businesses, LYZR_CHARTS=1), else the local model, else fixed rules. The picker sees only the
    shape of the data and its answer is gated in agents/lyzr_chartpicker.py; the charts are drawn from the data in `opps`."""
    if not opps:
        return []
    try:
        from ..agents import lyzr_chartpicker
        picks = lyzr_chartpicker.pick(conn, business_id, opps, doc.audience, local=llm, max_n=max_charts)
    except ImportError:
        picks = None
    if picks:
        return [ChartSelection(p.idx, p.chart_type, p.caption or opps[p.idx].reason) for p in picks]
    return _rule_based_select(opps, max_charts)


# ---------------------------------------------------------------------------
# Stage 3 — render charts into the PDF
# ---------------------------------------------------------------------------

_PALETTE = S.CHART_PALETTE


def _tick(label) -> str:
    """A date label such as 2026-03-01 as 'Mar 26'; anything else as given, shortened."""
    try:
        return date.fromisoformat(str(label)[:10]).strftime("%b %y")
    except ValueError:
        return str(label)[-7:]


def _x_axis(page, x, y, labels, w) -> None:
    """About five month labels under a time-series chart; nothing if there are no labels."""
    n = len(labels or [])
    if n < 2:
        return
    step = w / (n - 1)
    for i in range(0, n, max(1, n // 5)):
        page.insert_text((x + i * step - 10, y), _tick(labels[i]), fontsize=7, color=S.DARK_GRAY)


def _pairs(data) -> list[tuple[str, float, float]]:
    return [(str(a), float(b), float(c)) for a, b, c in data.get("pairs", [])]


def _color_for(i: int) -> tuple:
    return _PALETTE[i % len(_PALETTE)]


def _draw_caption(page, x, y, text: str) -> float:
    page.insert_text((x, y), text, fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
    return y + S.SPACING_SM


def _draw_sparkline(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", data.get("series", {}).get(list(data.get("series", {}).keys() or [""])[0], []))
    if len(vals) < 2:
        return y
    return C.draw_sparkline(page, x, y, values=vals, width=w, height=S.SPARKLINE_H + 10)


def _draw_line_chart(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    labels = data.get("labels", [])
    if len(vals) < 3:
        return y
    h = 80
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    n = len(vals)
    step = w / max(n - 1, 1)
    pts = [pymupdf.Point(x + i * step, y + h - ((v - mn) / rng) * (h - 20) - 10) for i, v in enumerate(vals)]
    shape = page.new_shape()
    shape.draw_polyline(pts)
    shape.finish(color=S.ACCENT_TEAL, width=2, fill=None)
    shape.commit()
    for i, p in enumerate(pts):
        page.draw_circle(p, 2.5, color=None, fill=S.ACCENT_TEAL)
    if labels:
        for i in range(0, len(labels), max(1, len(labels) // 5)):
            page.insert_text((x + i * step - 8, y + h + 8), str(labels[i])[-5:],
                             fontsize=7, color=S.DARK_GRAY)
    return y + h + S.SPACING_MD


def _draw_area_chart(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    if len(vals) < 3:
        return y
    end = C.draw_sparkline(page, x, y, values=vals, width=w, height=60, fill=True, show_endpoints=True)
    _x_axis(page, x, end + 1, data.get("labels"), w)
    return end + 10


def _draw_step_chart(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    if len(vals) < 3:
        return y
    h = 70
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    n = len(vals)
    step = w / max(n - 1, 1)
    shape = page.new_shape()
    for i in range(len(vals) - 1):
        y1 = y + h - ((vals[i] - mn) / rng) * (h - 16) - 8
        y2 = y + h - ((vals[i + 1] - mn) / rng) * (h - 16) - 8
        x1, x2 = x + i * step, x + (i + 1) * step
        shape.draw_line(pymupdf.Point(x1, y1), pymupdf.Point(x2, y1))
        shape.draw_line(pymupdf.Point(x2, y1), pymupdf.Point(x2, y2))
    shape.finish(color=S.ACCENT_TEAL, width=1.5)
    shape.commit()
    _x_axis(page, x, y + h + 8, data.get("labels"), w)
    return y + h + S.SPACING_MD


def _draw_band_chart(page, x, y, data, w=S.CONTENT_W) -> float:
    if not (data.get("values") and data.get("lo") and data.get("hi")):
        return y
    return C.draw_band_chart(page, x, y, values=data["values"], lo=data["lo"], hi=data["hi"], width=w)


def _draw_multi_line(page, x, y, data, w=S.CONTENT_W) -> float:
    all_series = data.get("series", {})
    labels = data.get("labels", [])
    if not all_series:
        return y
    h = 80
    all_vals = [v for vs in all_series.values() for v in vs]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn or 1
    for ci, (name, vals) in enumerate(all_series.items()):
        if len(vals) < 2:
            continue
        step = w / max(len(vals) - 1, 1)
        pts = [pymupdf.Point(x + i * step, y + h - ((v - mn) / rng) * (h - 20) - 10) for i, v in enumerate(vals)]
        shape = page.new_shape()
        shape.draw_polyline(pts)
        shape.finish(color=_color_for(ci), width=1.8, fill=None)
        shape.commit()
        page.insert_text((pts[-1].x + 4, pts[-1].y + 3), name, fontsize=7, color=_color_for(ci))
    _x_axis(page, x, y + h + 8, labels, w)
    return y + h + S.SPACING_MD


def _draw_h_bars(page, x, y, data, w=S.CONTENT_W) -> float:
    items = data.get("items", [(s[0], s[1]) for s in data.get("slices", [])])
    if not items:
        return y
    return C.draw_h_bars(page, x, y, items=items[:10], width=w)


def _draw_v_bars(page, x, y, data, w=S.CONTENT_W) -> float:
    items = data.get("items", [(s[0], s[1]) for s in data.get("slices", [])])
    if not items:
        return y
    h = 90
    mx = max(abs(v) for _, v in items) or 1
    n = len(items)
    bw = min(w / n * 0.6, 40)
    gap = (w - n * bw) / max(n + 1, 1)
    for i, (label, val) in enumerate(items[:10]):
        bx = x + gap + i * (bw + gap)
        bh = abs(val) / mx * (h - 20)
        col = S.ACCENT_TEAL if val >= 0 else S.DANGER
        page.draw_rect(pymupdf.Rect(bx, y + h - 16 - bh, bx + bw, y + h - 16), color=None, fill=col)
        page.insert_text((bx, y + h - 3), str(label)[:8], fontsize=7, color=S.DARK_GRAY)
    return y + h + S.SPACING_SM


def _draw_grouped_bars(page, x, y, data, w=S.CONTENT_W) -> float:
    series, labels = data.get("series") or {}, data.get("labels") or []
    if len(series) < 2 or not labels:
        return y
    groups = [(str(lab), [float(v[i]) for v in series.values()]) for i, lab in enumerate(labels) if all(len(v) > i for v in series.values())]
    return C.draw_grouped_bars(page, x, y, groups=groups[:12], series_names=list(series),
                               colors=[_color_for(i) for i in range(len(series))], width=w)


def _draw_stacked_bar(page, x, y, data, w=S.CONTENT_W) -> float:
    slices = data.get("slices", [])
    if len(slices) < 2:
        return y
    total = sum(s[1] for s in slices) or 1
    vals = [(s[0], s[1], _color_for(i)) for i, s in enumerate(slices)]
    return C.draw_stacked_bar(page, x, y, label="", values=vals, total=total, width=w)


def _draw_diverging_bars(page, x, y, data, w=S.CONTENT_W) -> float:
    items = [(str(a), float(b)) for a, b in data.get("items", [])]
    return C.draw_diverging_bars(page, x, y, items=items[:12], width=w) if len(items) >= 2 else y


def _draw_lollipop(page, x, y, data, w=S.CONTENT_W) -> float:
    items = data.get("items", [(s[0], s[1]) for s in data.get("slices", [])])
    if not items:
        return y
    mx = max(abs(v) for _, v in items) or 1
    label_w = 100
    bar_area = w - label_w - 10
    gap = 18
    for label, val in items[:8]:
        page.insert_text((x, y + 10), str(label)[:15], fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bw = abs(val) / mx * bar_area
        bx = x + label_w
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(bx, y + 7), pymupdf.Point(bx + bw, y + 7))
        shape.finish(color=S.ACCENT_TEAL, width=2)
        shape.commit()
        page.draw_circle(pymupdf.Point(bx + bw, y + 7), 4, color=None, fill=S.ACCENT_TEAL)
        y += gap
    return y + S.SPACING_SM


def _draw_bullet(page, x, y, data, w=S.CONTENT_W) -> float:
    val = data.get("value", 0)
    mx = data.get("max_val", 100)
    label = data.get("label", "")
    threshold = data.get("threshold", mx * 0.5)
    h = 24
    page.insert_text((x, y + 14), label, fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
    bx = x + 100
    bar_w = w - 110
    page.draw_rect(pymupdf.Rect(bx, y + 2, bx + bar_w, y + h), color=None, fill=S.LIGHT_GRAY)
    if mx > 0:
        tw = threshold / mx * bar_w
        page.draw_rect(pymupdf.Rect(bx, y + 6, bx + tw, y + h - 4), color=None, fill=S.MID_GRAY)
        vw = min(val / mx, 1.0) * bar_w
        page.draw_rect(pymupdf.Rect(bx, y + 8, bx + vw, y + h - 6), color=None, fill=S.ACCENT_TEAL)
    return y + h + S.SPACING_MD


def _draw_pareto(page, x, y, data, w=S.CONTENT_W) -> float:
    items = sorted(data.get("items", []), key=lambda t: -t[1])
    if len(items) < 3:
        return y
    return C.draw_h_bars(page, x, y, items=items[:8], width=w)


def _draw_donut(page, x, y, data, w=S.CONTENT_W) -> float:
    slices = data.get("slices", [])
    if len(slices) < 2:
        return y
    cx = x + min(w * 0.3, 100)
    cy = y + S.DONUT_RADIUS + 4
    chart_slices = [(s[0], s[1], _color_for(i)) for i, s in enumerate(slices[:8])]
    return C.draw_donut(page, cx, cy, slices=chart_slices, legend_x=cx + S.DONUT_RADIUS + 20)


def _draw_pie(page, x, y, data, w=S.CONTENT_W) -> float:
    slices = data.get("slices", [])
    if len(slices) < 2:
        return y
    cx = x + min(w * 0.3, 100)
    cy = y + S.DONUT_RADIUS + 4
    return C.draw_pie(page, cx, cy, slices=[(s[0], s[1], _color_for(i)) for i, s in enumerate(slices[:8])],
                      legend_x=cx + S.DONUT_RADIUS + 20)


def _draw_waffle(page, x, y, data, w=S.CONTENT_W) -> float:
    slices = data.get("slices", [])
    if len(slices) < 2:
        return y
    total = sum(s[1] for s in slices) or 1
    cell = 8
    gap = 2
    cols = int(w // (cell + gap))
    rows = 10
    idx = 0
    color_map = []
    for i, (_, val) in enumerate(slices):
        count = max(1, round(val / total * cols * rows))
        color_map.extend([_color_for(i)] * count)
    color_map = color_map[:cols * rows]
    for r in range(rows):
        for c in range(cols):
            ci = r * cols + c
            col = color_map[ci] if ci < len(color_map) else S.LIGHT_GRAY
            rx = x + c * (cell + gap)
            ry = y + r * (cell + gap)
            page.draw_rect(pymupdf.Rect(rx, ry, rx + cell, ry + cell), color=None, fill=col)
    ly = y + rows * (cell + gap) + 4
    for i, (label, _) in enumerate(slices[:6]):
        page.draw_rect(pymupdf.Rect(x + i * 80, ly, x + i * 80 + 8, ly + 8), color=None, fill=_color_for(i))
        page.insert_text((x + i * 80 + 11, ly + 7), str(label)[:10], fontsize=7, color=S.DARK_GRAY)
    return ly + S.SPACING_MD


def _draw_funnel(page, x, y, data, w=S.CONTENT_W) -> float:
    slices = sorted(data.get("slices", []), key=lambda s: -s[1])
    if len(slices) < 2:
        return y
    mx = slices[0][1] or 1
    h_each = 22
    for i, (label, val) in enumerate(slices[:6]):
        bw = (val / mx) * w * 0.8
        bx = x + (w - bw) / 2
        page.draw_rect(pymupdf.Rect(bx, y, bx + bw, y + h_each - 2), color=None, fill=_color_for(i))
        page.insert_text((bx + bw + 6, y + 12), f"{label} ({C._format_num(val)})",
                         fontsize=8, color=S.BODY_TEXT)
        y += h_each
    return y + S.SPACING_SM


def _draw_treemap(page, x, y, data, w=S.CONTENT_W) -> float:
    slices = sorted(data.get("slices", []), key=lambda s: -s[1])
    if len(slices) < 2:
        return y
    total = sum(s[1] for s in slices) or 1
    h = 80
    bx = x
    for i, (label, val) in enumerate(slices[:8]):
        bw = max((val / total) * w, 10)
        if bx + bw > x + w:
            break
        page.draw_rect(pymupdf.Rect(bx, y, bx + bw, y + h), color=S.WHITE, fill=_color_for(i))
        if bw > 30:
            page.insert_text((bx + 4, y + 14), str(label)[:int(bw / 5)], fontsize=8, color=S.WHITE)
        bx += bw
    return y + h + S.SPACING_SM


def _draw_stacked_area(page, x, y, data, w=S.CONTENT_W) -> float:
    series = data.get("series") or {}
    if not series or any(len(v) < 2 for v in series.values()):
        return y
    return C.draw_stacked_area(page, x, y, series=[(n, [float(t) for t in v], _color_for(i)) for i, (n, v) in enumerate(series.items())], width=w)


def _draw_comparison_bars(page, x, y, data, w=S.CONTENT_W) -> float:
    pairs = _pairs(data)
    return C.draw_comparison_bars(page, x, y, items=pairs[:12], labels=tuple(data.get("pair_labels", ("A", "B"))), width=w) if len(pairs) >= 2 else y


def _draw_slope(page, x, y, data, w=S.CONTENT_W) -> float:
    items = data.get("items", [(s[0], s[1]) for s in data.get("slices", [])])
    if len(items) < 2:
        return y
    h = 70
    vals = [v for _, v in items]
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    x1, x2 = x + 60, x + w - 60
    for i, (label, val) in enumerate(items[:6]):
        yp = y + h - ((val - mn) / rng) * (h - 16) - 8
        col = _color_for(i)
        page.draw_circle(pymupdf.Point(x1, yp), 4, color=None, fill=col)
        page.insert_text((x1 - 55, yp + 3), str(label)[:8], fontsize=8, color=S.BODY_TEXT)
    if len(items) >= 2:
        y1 = y + h - ((items[0][1] - mn) / rng) * (h - 16) - 8
        y2 = y + h - ((items[-1][1] - mn) / rng) * (h - 16) - 8
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(x1, y1), pymupdf.Point(x2, y2))
        shape.finish(color=S.ACCENT_TEAL, width=2)
        shape.commit()
    return y + h + S.SPACING_SM


def _draw_dumbbell(page, x, y, data, w=S.CONTENT_W) -> float:
    pairs = _pairs(data)
    return C.draw_dumbbell(page, x, y, items=pairs[:12], width=w) if len(pairs) >= 2 else y


def _draw_tornado(page, x, y, data, w=S.CONTENT_W) -> float:
    pairs = _pairs(data)
    return C.draw_tornado(page, x, y, items=pairs[:10], width=w) if len(pairs) >= 2 else y


def _draw_gauge(page, x, y, data, w=S.CONTENT_W) -> float:
    val = data.get("value", 0)
    mx = data.get("max_val", 100)
    label = data.get("label", "")
    cx = x + min(w * 0.3, 100)
    cy = y + S.GAUGE_RADIUS + 4
    return C.draw_gauge(page, cx, cy, value=val, max_val=mx, label=label)


def _draw_benford(page, x, y, data, w=S.CONTENT_W) -> float:
    obs = data.get("observed", [])
    exp = data.get("expected", [])
    if len(obs) == 9 and len(exp) == 9:
        return C.draw_benford(page, x, y, observed=obs, expected=exp, width=w)
    return y


def _draw_histogram(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    if len(vals) < 5:
        return y
    h = 70
    n_bins = min(10, len(vals) // 2)
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    bin_w = rng / n_bins
    counts = [0] * n_bins
    for v in vals:
        bi = min(int((v - mn) / bin_w), n_bins - 1)
        counts[bi] += 1
    mc = max(counts) or 1
    bw = w / n_bins
    for i, c in enumerate(counts):
        bh = c / mc * (h - 16)
        bx = x + i * bw
        page.draw_rect(pymupdf.Rect(bx + 1, y + h - 16 - bh, bx + bw - 1, y + h - 16),
                        color=None, fill=S.ACCENT_TEAL)
    return y + h + S.SPACING_SM


def _draw_box_plot(page, x, y, data, w=S.CONTENT_W) -> float:
    import numpy as np
    vals = np.array(data.get("values", []), dtype=float)
    if len(vals) < 5:
        return y
    h = 40
    q1, med, q3 = float(np.percentile(vals, 25)), float(np.median(vals)), float(np.percentile(vals, 75))
    lo, hi = float(vals.min()), float(vals.max())
    rng = hi - lo or 1
    bx = x + 10
    bw = w - 20
    def px(v): return bx + (v - lo) / rng * bw
    mid_y = y + h // 2
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(px(lo), mid_y), pymupdf.Point(px(hi), mid_y))
    shape.finish(color=S.MID_GRAY, width=1)
    shape.commit()
    page.draw_rect(pymupdf.Rect(px(q1), y + 6, px(q3), y + h - 6), color=S.ACCENT_TEAL, fill=(*S.ACCENT_TEAL[:3],))
    shape2 = page.new_shape()
    shape2.draw_line(pymupdf.Point(px(med), y + 6), pymupdf.Point(px(med), y + h - 6))
    shape2.finish(color=S.WHITE, width=2)
    shape2.commit()
    return y + h + S.SPACING_MD


def _draw_dot_strip(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    if len(vals) < 3:
        return y
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    h = 24
    for v in vals[:30]:
        px = x + (v - mn) / rng * (w - 10)
        page.draw_circle(pymupdf.Point(px, y + h // 2), 3, color=None, fill=(*S.ACCENT_TEAL[:2], S.ACCENT_TEAL[2]))
    return y + h + S.SPACING_SM


def _draw_range_bar(page, x, y, data, w=S.CONTENT_W) -> float:
    val = data.get("value", 0)
    mx = data.get("max_val", 100)
    label = data.get("label", "")
    h = 20
    page.insert_text((x, y + 14), label, fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
    bx = x + 100
    bar_w = w - 110
    page.draw_rect(pymupdf.Rect(bx, y + 4, bx + bar_w, y + h), color=None, fill=S.LIGHT_GRAY)
    if mx > 0:
        vw = min(val / mx, 1.0) * bar_w
        page.draw_rect(pymupdf.Rect(bx, y + 4, bx + vw, y + h), color=None, fill=S.ACCENT_TEAL)
    return y + h + S.SPACING_SM


def _draw_scatter(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    if len(vals) < 3:
        return y
    h = 70
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    for i, v in enumerate(vals[:20]):
        px = x + (i / max(len(vals) - 1, 1)) * (w - 10)
        py = y + h - ((v - mn) / rng) * (h - 16) - 8
        page.draw_circle(pymupdf.Point(px, py), 4, color=None, fill=S.ACCENT_TEAL)
    return y + h + S.SPACING_SM


def _draw_bubble(page, x, y, data, w=S.CONTENT_W) -> float:
    bubbles = data.get("bubbles", [])
    return C.draw_bubble(page, x, y, bubbles=bubbles[:20], width=w) if len(bubbles) >= 3 else y


def _tiles(page, x, y, cards, w, height, draw) -> float:
    """Two tiles per row, each half the width, so a long value such as 'Rs 1,04,612.00' is never clipped."""
    cw = (w - 10) / 2 if len(cards) > 1 else min(w, 240)
    for i, c in enumerate(cards):
        draw(page, x + (i % 2) * (cw + 10), y + (i // 2) * (height + 8), c, cw, i)
    rows = (len(cards) + 1) // 2
    return y + rows * (height + 8) + S.SPACING_SM


def _draw_kpi_card(page, x, y, data, w=S.CONTENT_W) -> float:
    metrics = data.get("metrics") or [{"label": data.get("label", ""), "text": str(data.get("value", ""))}]
    cards = [m for m in metrics[:6] if m.get("label") and m.get("text")]
    if not cards:
        return y
    return _tiles(page, x, y, cards, w, 50,
                  lambda pg, cx, cy, m, cw, i: C.draw_kpi_card(pg, cx, cy, label=m["label"], value=m["text"], width=cw, accent=_color_for(i)))


def _draw_metric_card(page, x, y, data, w=S.CONTENT_W) -> float:
    metrics = data.get("metrics") or [{"label": data.get("label", ""), "text": str(data.get("value", ""))}]
    cards = [m for m in metrics[:6] if m.get("label") and m.get("text")]
    if not cards:
        return y
    return _tiles(page, x, y, cards, w, 65,
                  lambda pg, cx, cy, m, cw, i: C.draw_metric_card(pg, cx, cy, label=m["label"], value=m["text"], width=cw))


def _draw_progress_bar(page, x, y, data, w=S.CONTENT_W) -> float:
    if not isinstance(data.get("value"), (int, float)):
        return y
    return C.draw_progress_bar(page, x, y, value=float(data["value"]), max_val=float(data.get("max_val") or 100),
                               label=str(data.get("label", "")), width=w)


def _draw_traffic_light(page, x, y, data, w=S.CONTENT_W) -> float:
    metrics = data.get("metrics", [])
    for m in metrics[:6]:
        status = "ok" if isinstance(m.get("value"), (int, float)) and m["value"] > 0 else "insufficient"
        C.draw_status_dot(page, x, y + 5, status=status)
        page.insert_text((x + 12, y + 9), f"{m['label']}: {m['text']}", fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        y += 18
    return y + S.SPACING_SM


def _draw_waterfall(page, x, y, data, w=S.CONTENT_W) -> float:
    items = data.get("items", [])
    if len(items) < 3:
        return y
    return C.draw_waterfall(page, x, y, items=items, width=w)


def _draw_timeline(page, x, y, data, w=S.CONTENT_W) -> float:
    labels = data.get("labels", [])
    markers = data.get("markers", [])
    if len(labels) < 2:
        return y
    h = 30
    n = len(labels)
    step = w / max(n - 1, 1)
    mid_y = y + h // 2
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(x, mid_y), pymupdf.Point(x + w, mid_y))
    shape.finish(color=S.MID_GRAY, width=1.5)
    shape.commit()
    for i in range(n):
        px = x + i * step
        col = S.DANGER if i in markers else S.ACCENT_TEAL
        page.draw_circle(pymupdf.Point(px, mid_y), 4, color=None, fill=col)
        if i % max(1, n // 5) == 0:
            page.insert_text((px - 8, mid_y + 14), str(labels[i])[-5:], fontsize=7, color=S.DARK_GRAY)
    return y + h + S.SPACING_MD


def _draw_heatmap(page, x, y, data, w=S.CONTENT_W) -> float:
    vals = data.get("values", [])
    labels = data.get("labels", [])
    if len(vals) < 4:
        return y
    n = len(vals)
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    cell_w = min(w / n, 50)
    cell_h = 30
    for i, v in enumerate(vals):
        t = (v - mn) / rng
        col = S._lerp(S.NEAR_WHITE, S.ACCENT_TEAL, t)
        cx = x + i * cell_w
        page.draw_rect(pymupdf.Rect(cx, y, cx + cell_w - 1, y + cell_h), color=None, fill=col)
        page.insert_text((cx + 2, y + 18), C._format_num(v), fontsize=7, color=S.BODY_TEXT)
        if i < len(labels):
            page.insert_text((cx + 2, y + cell_h + 8), str(labels[i])[:4], fontsize=7, color=S.DARK_GRAY)
    return y + cell_h + 14 + S.SPACING_SM


def _draw_radar(page, x, y, data, w=S.CONTENT_W) -> float:
    import math
    vals = data.get("values", [])
    labels = data.get("labels", [])
    if len(vals) < 3:
        return y
    n = len(vals)
    r = min(w * 0.3, 60)
    cx, cy = x + w * 0.4, y + r + 10
    mn, mx = min(vals), max(vals)
    rng = mx - mn or 1
    pts = []
    for i, v in enumerate(vals):
        angle = 2 * math.pi * i / n - math.pi / 2
        frac = (v - mn) / rng
        px = cx + r * frac * math.cos(angle)
        py = cy + r * frac * math.sin(angle)
        pts.append(pymupdf.Point(px, py))
        lx = cx + (r + 14) * math.cos(angle)
        ly = cy + (r + 14) * math.sin(angle)
        if i < len(labels):
            page.insert_text((lx - 10, ly + 3), str(labels[i])[:6], fontsize=7, color=S.DARK_GRAY)
    if len(pts) >= 3:
        shape = page.new_shape()
        shape.draw_polyline(pts + [pts[0]])
        shape.finish(color=S.ACCENT_TEAL, width=1.5, fill=(*S.ACCENT_TEAL, ), fill_opacity=0.15, closePath=True)
        shape.commit()
    return y + 2 * r + 20 + S.SPACING_SM


# dispatch table
_DRAWERS = {name: globals()[meta["draw"]] for name, meta in CHART_REGISTRY.items()
            if meta["draw"] in globals()}


# ---------------------------------------------------------------------------
# Statistical callout boxes
# ---------------------------------------------------------------------------

def add_callouts(page: pymupdf.Page, x: float, y: float,
                 signals: dict, *, width: float = S.CONTENT_W) -> float:
    callouts: list[tuple[str, str, tuple]] = []

    cc = signals.get("customer_concentration", {})
    if cc.get("status") == "verified":
        hhi = cc.get("value", {}).get("hhi", 0)
        if hhi > 0.25:
            callouts.append((
                f"High buyer concentration (HHI {hhi:.3f})",
                "Income depends on a small number of customers. Banks watch this.",
                S.WARNING,
            ))

    sb = signals.get("structural_breaks", {})
    if sb.get("status") == "verified":
        breaks = sb.get("value", {}).get("inflow_breaks", [])
        if breaks:
            callouts.append((
                "Structural change detected in income",
                "Income pattern shifted — not a gradual trend.",
                S.INFO_BLUE,
            ))

    bi = signals.get("books_integrity", {})
    if bi.get("status") == "verified":
        verdict = bi.get("value", {}).get("verdict", "")
        p = bi.get("value", {}).get("p", 0)
        if verdict == "ok":
            callouts.append((
                f"Benford test passed (p={p:.2f})",
                "Leading-digit distribution matches expected pattern.",
                S.SUCCESS,
            ))
        elif verdict == "anomalous":
            callouts.append((
                f"Benford test flagged (p={p:.2f})",
                "Leading-digit distribution is unusual — a quality signal, not an accusation.",
                S.WARNING,
            ))

    ec = signals.get("entry_cadence", {})
    if ec.get("status") == "verified":
        med = ec.get("value", {}).get("median_days", 0)
        if med > 14:
            callouts.append((
                f"Entry cadence: {med:.0f} days between records",
                "More frequent recording strengthens the financial picture.",
                S.WARNING,
            ))

    for title, body, accent in callouts[:4]:
        if P.needs_new_page(y, 50):
            break
        box_h = 36
        page.draw_rect(pymupdf.Rect(x, y, x + width, y + box_h), color=None, fill=S.NEAR_WHITE)
        page.draw_rect(pymupdf.Rect(x, y, x + 3, y + box_h), color=None, fill=accent)
        page.insert_text((x + 10, y + 14), title, fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        page.insert_text((x + 10, y + 26), body, fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
        y += box_h + S.SPACING_SM

    return y


# ---------------------------------------------------------------------------
# Render into PDF
# ---------------------------------------------------------------------------

def render_charts(pdf_bytes: bytes, selections: list[ChartSelection],
                  opps: list[ChartOpportunity]) -> bytes:
    if not selections:
        return pdf_bytes
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    page = doc.new_page(width=S.PAGE_W, height=S.PAGE_H)

    # section title
    y = S.MARGIN_T
    page.insert_text((S.MARGIN_L, y), "Visual Summary", fontsize=S.SECTION_TITLE, color=S.PRIMARY)
    y += S.SPACING_LG

    page.draw_rect(pymupdf.Rect(S.MARGIN_L, y, S.MARGIN_L + S.CONTENT_W, y + 1),
                   color=None, fill=S.LIGHT_GRAY)
    y += S.SPACING_MD

    for sel in selections:
        if sel.opportunity_idx >= len(opps):
            continue
        opp = opps[sel.opportunity_idx]
        drawer = _DRAWERS.get(sel.chart_type)
        if drawer is None:
            continue

        needed = 120
        if P.needs_new_page(y, needed):
            page = doc.new_page(width=S.PAGE_W, height=S.PAGE_H)
            y = S.MARGIN_T

        y = _draw_caption(page, S.MARGIN_L, y, sel.caption)
        y = drawer(page, S.MARGIN_L, y, opp.data, S.CONTENT_W)
        y += S.SPACING_SM

    out = doc.tobytes()
    doc.close()
    return out


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def enhance(pdf_bytes: bytes, doc: ir.Doc, conn, business_id: int,
            *, llm=None, trace=None) -> bytes:
    opps = analyse(doc, conn, business_id)
    if not opps:
        return pdf_bytes

    signals = _safe_behaviour(conn, business_id)

    sels = select_charts(opps, doc, llm=llm, conn=conn, business_id=business_id, max_charts=8)
    result = render_charts(pdf_bytes, sels, opps)

    # add callout page if there are interesting signals
    callout_items = [s for s in ("customer_concentration", "structural_breaks", "books_integrity", "entry_cadence")
                     if signals.get(s, {}).get("status") in ("verified", "indicative")]
    if callout_items:
        cdoc = pymupdf.open(stream=result, filetype="pdf")
        page = cdoc.new_page(width=S.PAGE_W, height=S.PAGE_H)
        y = S.MARGIN_T
        page.insert_text((S.MARGIN_L, y), "Statistical Insights", fontsize=S.SECTION_TITLE, color=S.PRIMARY)
        y += S.SPACING_LG
        y = add_callouts(page, S.MARGIN_L, y, signals)
        result = cdoc.tobytes()
        cdoc.close()

    return result
