"""
Intelligence Report generator — consulting-grade PDF.

Builds a full multi-page report from the BusinessProfile and recommendations,
with charts, metric tiles, callout boxes and professional formatting inspired
by McKinsey, Morgan Stanley, BCG, EY and Bain & Company.

Every number in this report comes from the profile data; the LLM never writes
a figure. Charts are drawn with PyMuPDF's drawing API, no external library.
"""

from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any, Optional

import pymupdf
import psycopg

from ..agents.profile import BusinessProfile, assemble as profile_assemble
from ..agents.recommendations import suggest as rec_suggest, to_list as rec_to_list
from ..trace import Trace
from . import charts as C
from . import components as P
from . import styles as S


def _exec_headline(fin: dict, books: dict, beh: dict, recs: list) -> str:
    """Data-driven headline for the executive summary — pyramid principle."""
    band = fin.get("band", "")
    trend = fin.get("trend", "")
    n_critical = sum(1 for r in recs if r.severity in ("critical", "warn"))
    cc = beh.get("customer_concentration", {})
    hhi = (cc.get("value") or {}).get("hhi", 0) if cc.get("status") == "verified" else 0

    if band == "strong" and trend == "rising":
        return "Strong and Growing — Ready for the Next Step"
    if band == "strong":
        return "Solid Foundation — A Few Areas to Strengthen"
    if band == "fair" and hhi > 0.25:
        return "Fair Cash Flow, But Income Is Concentrated"
    if band == "fair" and n_critical:
        return f"Fair Position — {n_critical} Action Item{'s' if n_critical > 1 else ''} to Address"
    if band == "fair":
        return "Fair Position With Room to Grow"
    if band in ("thin", "insufficient"):
        return "Early Stage — Building the Track Record"
    return "Business Intelligence Summary"


def _analysis_points(signals: dict, section: str) -> list[str]:
    """Generate pointwise text insights from the data for a given section."""
    points = []
    if section == "concentration":
        cc = signals.get("customer_concentration", {})
        if cc.get("status") == "verified":
            v = cc.get("value", {})
            hhi = v.get("hhi", 0)
            top1 = v.get("top1_share", 0)
            if hhi > 0.25:
                points.append(f"High buyer concentration (HHI {hhi:.3f}) means income "
                              "depends on a small number of customers — a risk if any one leaves.")
            elif hhi < 0.15:
                points.append(f"Well-diversified buyer base (HHI {hhi:.3f}). No single "
                              "customer dominates revenue.")
            if top1 > 0.4:
                points.append(f"The top buyer accounts for {top1:.0%} of total income. "
                              "Consider actively acquiring new customers to reduce this dependency.")
            rcs = signals.get("repeat_customer_share", {})
            if rcs.get("status") == "verified":
                rv = rcs.get("value", {})
                ru = rcs.get("uncertainty", {})
                rate = ru.get("point", 0)
                if rate >= 0.7:
                    verdict = "suggesting stable customer relationships."
                elif rate >= 0.4:
                    verdict = "some repeat business, but room to build loyalty."
                else:
                    verdict = "most customers so far are one-time buyers."
                points.append(f"{rv.get('repeat_buyers', 0)} repeat buyers (3+ months) out of "
                              f"{rv.get('total_buyers', 0)} total — a {rate:.0%} retention rate, "
                              f"{verdict}")
    elif section == "financial":
        pass  # credit factors already carry reasons
    elif section == "books":
        ec = signals.get("entry_cadence", {})
        if ec.get("status") == "verified":
            v = ec.get("value", {})
            median = v.get("median_gap_days", 0)
            if median > 14:
                points.append(f"Entries are logged every {median} days on average — gaps longer "
                              "than two weeks make it harder for a bank to trust the books.")
            else:
                points.append(f"Regular book-keeping with a {median}-day median gap between entries.")
    elif section == "benford":
        bi = signals.get("books_integrity", {})
        if bi.get("status") == "verified":
            v = bi.get("value", {})
            verdict = v.get("verdict", "")
            if verdict == "ok":
                points.append("Transaction amounts follow the expected Benford distribution — "
                              "a positive quality signal for the books.")
            elif verdict == "anomalous":
                points.append("Leading-digit distribution deviates from Benford's Law. This is "
                              "a quality flag, not a fraud indicator — it can happen with narrow "
                              "price ranges or round-number invoicing.")
    elif section == "breaks":
        sb = signals.get("structural_breaks", {})
        if sb.get("status") == "verified":
            v = sb.get("value", {})
            inflow = v.get("inflow_breaks", [])
            margin = v.get("margin_breaks", [])
            if not inflow and not margin:
                points.append("No structural breaks detected — the business has been operating "
                              "in one consistent regime throughout the analysis period.")
            else:
                for bp in inflow:
                    direction = "up" if bp.get("after_mean", 0) > bp.get("before_mean", 0) else "down"
                    points.append(f"Cash inflow shifted {direction} at month {bp['at_index']}: "
                                  f"from Rs {bp['before_mean']:.0f} to Rs {bp['after_mean']:.0f} average "
                                  f"(p={bp.get('p_value', 'N/A')}).")
    return points


def _safe(d: dict, *keys, default="—"):
    v = d
    for k in keys:
        if isinstance(v, dict):
            v = v.get(k)
        else:
            return default
    return v if v is not None else default


def _inr_lakhs(paise: float) -> str:
    v = paise / 100
    if abs(v) >= 1_00_00_000:
        return f"Rs {v / 1_00_00_000:.2f} Cr"
    if abs(v) >= 1_00_000:
        return f"Rs {v / 1_00_000:.2f} L"
    if abs(v) >= 1000:
        return f"Rs {v / 1000:.1f}K"
    return f"Rs {v:.0f}"


def build(conn: psycopg.Connection, business_id: int, *,
          trace: Optional[Trace] = None) -> bytes:
    """Build the full Intelligence Report PDF. Returns PDF bytes."""
    profile = profile_assemble(conn, business_id, trace=trace)
    recs = rec_suggest(conn, business_id, profile)
    p = asdict(profile)
    identity = p.get("identity") or {}
    fin = p.get("financial_health") or {}
    books = p.get("books_quality") or {}
    beh = p.get("behaviour") or {}
    market = p.get("market_context") or []
    demand = p.get("demand") or {}

    doc = pymupdf.open()
    P.reset_exhibit_counter()

    # -----------------------------------------------------------------------
    # Page 1: Cover
    # -----------------------------------------------------------------------
    cover = P.new_page(doc)
    biz_name = identity.get("display_name") or f"Business #{business_id}"
    sector = identity.get("sector") or ""
    state = identity.get("state") or ""
    P.draw_cover(cover,
                 title="Business Intelligence Report",
                 subtitle=f"{sector} — {state}" if sector and state else sector or state,
                 business_name=biz_name,
                 date_str=time.strftime("%d %B %Y"),
                 report_type="INTELLIGENCE REPORT")

    # -----------------------------------------------------------------------
    # Page 2: Executive Summary (BCG Key Takeaways + EY metric row)
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    headline = _exec_headline(fin, books, beh, recs)
    y = P.draw_section_header(page, y, title=headline, exhibit=False)

    # build takeaway bullets from the profile
    bullets = []
    band = fin.get("band", "—")
    r_band = books.get("band", "—")
    bullets.append(f"Credit band: {band.upper()}.  Books quality: {r_band.replace('_', ' ').title()}.")

    cc = beh.get("customer_concentration", {})
    if cc.get("status") == "verified":
        v = cc.get("value", {})
        bullets.append(f"Customer concentration (HHI): {v.get('hhi', '—')} "
                       f"({v.get('hhi_level', '').replace('_', ' ')}). "
                       f"Top buyer: {int(v.get('top1_share', 0) * 100)}% of income.")

    ec = beh.get("entry_cadence", {})
    if ec.get("status") == "verified":
        v = ec.get("value", {})
        bullets.append(f"Books cadence: median {v.get('median_gap_days', '—')} days between entries, "
                       f"longest gap {v.get('longest_gap_days', '—')} days.")

    bi = beh.get("books_integrity", {})
    if bi.get("status") == "verified":
        verdict = (bi.get("value") or {}).get("verdict", "—")
        bullets.append(f"Leading-digit (Benford) check: {verdict}.")

    n_recs = len(recs)
    critical_recs = sum(1 for r in recs if r.severity in ("critical", "warn"))
    bullets.append(f"{n_recs} recommendations generated, {critical_recs} need attention.")

    y = P.draw_takeaways_box(page, y, bullets=bullets)
    y += S.SPACING_SM

    # At-a-glance metric row
    metrics = []
    if fin.get("score") is not None:
        metrics.append({"label": "Credit Score", "value": str(fin["score"]),
                        "unit": "/ 100", "status": "verified"})
    if books.get("score") is not None:
        metrics.append({"label": "Books Score", "value": str(books["score"]),
                        "unit": "/ 100", "status": "verified"})
    if fin.get("avg_monthly_inflow_paise"):
        metrics.append({"label": "Avg Monthly In", "value": _inr_lakhs(fin["avg_monthly_inflow_paise"]),
                        "status": "verified"})
    if fin.get("suggested_emi_paise"):
        metrics.append({"label": "Affordable EMI", "value": _inr_lakhs(fin["suggested_emi_paise"]),
                        "status": "verified"})
    if metrics:
        y = P.draw_metric_row(page, y, metrics=metrics[:4])

    # Limitations note
    y = P.draw_muted_text(page, y, p.get("limitation", ""))
    y = P.draw_muted_text(page, y, p.get("fairness_note", ""))

    # -----------------------------------------------------------------------
    # Page 3: Business Identity & Financial Health
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    y = P.draw_section_header(page, y, title="Business Identity")

    id_rows = [
        ["Business Name", str(identity.get("display_name", "—"))],
        ["Sector", str(identity.get("sector", "—"))],
        ["State", str(identity.get("state", "—"))],
        ["GSTIN", "On file" if identity.get("has_gstin") else "Not provided"],
        ["Udyam", "On file" if identity.get("has_udyam") else "Not provided"],
        ["Employees", str(identity.get("employees") or "—")],
    ]
    y = P.draw_table(page, y, headers=["Field", "Value"],
                     rows=id_rows, col_widths=[180, 315])
    y += S.SPACING_MD

    # Financial Health
    y = P.draw_section_header(page, y, title="Financial Health")

    if fin.get("status") == "insufficient":
        y = P.draw_body_text(page, y, f"Insufficient data: {fin.get('reason', '')}")
    else:
        # Credit metrics
        fin_metrics = []
        for key, label in [("avg_monthly_inflow_paise", "Avg Monthly Inflow"),
                           ("avg_monthly_net_paise", "Avg Monthly Net"),
                           ("suggested_emi_paise", "Affordable EMI")]:
            if fin.get(key):
                fin_metrics.append({"label": label, "value": _inr_lakhs(fin[key])})
        if fin.get("trend"):
            fin_metrics.append({"label": "Trend", "value": fin["trend"].title()})
        if fin_metrics:
            y = P.draw_metric_row(page, y, metrics=fin_metrics[:4])

        # Credit factors breakdown
        factors = fin.get("factors") or []
        if factors:
            y = P.draw_subsection(page, y, title="Credit Factor Breakdown")
            # CreditAgent.to_dict() factors carry {name, points, reason} only --
            # no human label or max_points (that richer shape belongs to
            # ReadinessAgent's factors, used in the Books Quality table below).
            factor_rows = [[f.get("name", "").replace("_", " ").title(),
                            str(f.get("points", "")),
                            (f.get("reason") or "")[:60]]
                           for f in factors[:10]]
            y = P.draw_table(page, y, headers=["Factor", "Points", "Reason"],
                             rows=factor_rows,
                             col_widths=[140, 50, 305],
                             align=["l", "r", "l"])

        # Band gauge
        if fin.get("band"):
            band_val = {"strong": 85, "fair": 60, "needs_work": 35, "weak": 15}.get(fin["band"], 50)
            band_col = S.BAND_COLOR.get(fin["band"], S.ACCENT_TEAL)
            y += S.SPACING_SM
            C.draw_gauge(page, S.MARGIN_L + 60, y + S.GAUGE_RADIUS,
                         value=band_val, label=f"Credit: {fin['band'].upper()}",
                         color=band_col)
            # readiness gauge next to it
            if books.get("band"):
                r_val = {"ready": 90, "getting_there": 60, "not_ready": 25}.get(books["band"], 50)
                r_col = S.BAND_COLOR.get(books["band"], S.ACCENT_TEAL)
                C.draw_gauge(page, S.MARGIN_L + 220, y + S.GAUGE_RADIUS,
                             value=r_val, label=f"Books: {books['band'].replace('_', ' ').upper()}",
                             color=r_col)
            y += S.GAUGE_RADIUS * 2 + S.SPACING_LG

    # -----------------------------------------------------------------------
    # Page 4: Customer & Revenue Concentration
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    # Personalised headline for this section
    cc_check = beh.get("customer_concentration", {})
    cc_hhi = (cc_check.get("value") or {}).get("hhi", 0) if cc_check.get("status") == "verified" else 0
    cc_title = ("Buyer Concentration Is a Key Risk" if cc_hhi > 0.25
                else "Diversified Customer Base" if cc_hhi < 0.15
                else "Customer & Revenue Analysis")
    y = P.draw_section_header(page, y, title=cc_title)

    cc = beh.get("customer_concentration", {})
    if cc.get("status") == "verified":
        v = cc.get("value", {})
        # concentration metrics
        conc_metrics = [
            {"label": "Distinct Buyers", "value": str(v.get("distinct_buyers", "—"))},
            {"label": "HHI Index", "value": f"{v.get('hhi', 0):.3f}",
             "sublabel": v.get("hhi_level", "").replace("_", " ")},
            {"label": "Top-1 Share", "value": f"{int(v.get('top1_share', 0) * 100)}%",
             "status": "anomalous" if v.get("top1_share", 0) > 0.4 else "verified"},
            {"label": "Shannon Entropy", "value": f"{v.get('shannon_bits', 0):.1f} bits",
             "sublabel": f"max {v.get('shannon_max_bits', 0):.1f}"},
        ]
        y = P.draw_metric_row(page, y, metrics=conc_metrics)

        # top buyers bar chart
        top5 = v.get("top_5", [])
        if top5:
            y = P.draw_subsection(page, y, title="Top Buyers by Revenue Share")
            items = [(b["buyer"][:20], b["share"]) for b in top5]
            y = C.draw_h_bars(page, S.MARGIN_L, y, items=items,
                              max_val=1.0, value_fmt="pct",
                              bar_color=S.CHART_PALETTE[0])
    else:
        y = P.draw_body_text(page, y, f"Customer data: {cc.get('reason', 'insufficient data')}")

    y += S.SPACING_SM

    # Repeat customer share
    rcs = beh.get("repeat_customer_share", {})
    if rcs.get("status") == "verified":
        u = rcs.get("uncertainty", {})
        y = P.draw_subsection(page, y, title="Repeat Customer Analysis")
        y = P.draw_body_text(page, y,
                             f"Repeat buyers (3+ months): {rcs['value']['repeat_buyers']} "
                             f"of {rcs['value']['total_buyers']} "
                             f"(posterior mean {u.get('point', 0):.1%}, "
                             f"95% CI {u.get('lo', 0):.1%}–{u.get('hi', 0):.1%})")

    # Category mix
    cm = beh.get("category_mix", {})
    if cm.get("status") == "verified":
        y += S.SPACING_SM
        y = P.draw_subsection(page, y, title="Revenue Category Mix")
        top_in = (cm.get("value") or {}).get("top_inflow_categories", [])
        if top_in:
            slices = [(c["category"].title(), c["share"],
                       S.CHART_PALETTE[i % len(S.CHART_PALETTE)])
                      for i, c in enumerate(top_in)]
            y = C.draw_donut(page, S.MARGIN_L + S.DONUT_RADIUS + 10, y + S.DONUT_RADIUS + 5,
                             slices=slices)
        if (cm.get("value") or {}).get("simpsons_paradox_in_margin"):
            y = P.draw_body_text(page, y,
                                 "⚠ Simpson's paradox detected: overall margin reverses when "
                                 "broken down by category. This suggests a mix shift, not genuine "
                                 "improvement in any single category.", color=S.WARNING)

    # Pointwise analysis for this section
    conc_points = _analysis_points(beh, "concentration")
    if conc_points:
        y += S.SPACING_SM
        if P.needs_new_page(y, len(conc_points) * 16 + 20):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_subsection(page, y, title="What This Means")
        for pt in conc_points:
            y = P.draw_body_text(page, y, f"• {pt}", indent=10)

    # -----------------------------------------------------------------------
    # Page 5: Books Quality & Operational Signals
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    y = P.draw_section_header(page, y, title="Books Quality & Operational Signals")

    # Books quality metrics
    if books.get("score") is not None:
        bk_metrics = [
            {"label": "Books Score", "value": str(books["score"]), "unit": "/ 100"},
            {"label": "Total Entries", "value": str(books.get("entries", "—"))},
            {"label": "Band", "value": books.get("band", "—").replace("_", " ").title(),
             "status": books.get("band", "")},
        ]
        gst_issues = books.get("gst_issues")
        if gst_issues is not None:
            bk_metrics.append({"label": "GST Issues", "value": str(gst_issues),
                               "status": "anomalous" if gst_issues > 0 else "verified"})
        y = P.draw_metric_row(page, y, metrics=bk_metrics[:4])

    # Books quality factors
    bk_factors = books.get("factors") or []
    if bk_factors:
        y = P.draw_subsection(page, y, title="Quality Factor Breakdown")
        rows = [[f.get("label", ""), str(f.get("points", "")),
                 str(f.get("max_points", "")), (f.get("reason") or "")[:55]]
                for f in bk_factors[:10]]
        y = P.draw_table(page, y, headers=["Check", "Score", "Max", "Reason"],
                         rows=rows, col_widths=[150, 45, 45, 255],
                         align=["l", "r", "r", "l"])

    y += S.SPACING_SM

    # Entry cadence
    ec = beh.get("entry_cadence", {})
    if ec.get("status") == "verified":
        v = ec.get("value", {})
        y = P.draw_subsection(page, y, title="Entry Cadence")
        cad_metrics = [
            {"label": "Median Gap", "value": f"{v.get('median_gap_days', '—')}d"},
            {"label": "MAD", "value": f"{v.get('mad_gap_days', '—')}d",
             "sublabel": "median absolute deviation"},
            {"label": "Longest Gap", "value": f"{v.get('longest_gap_days', '—')}d",
             "status": "anomalous" if v.get('longest_gap_days', 0) > 14 else "verified"},
        ]
        y = P.draw_metric_row(page, y, metrics=cad_metrics)

    # Source mix donut
    sm = beh.get("source_mix", {})
    if sm.get("status") == "verified":
        mix = (sm.get("value") or {}).get("mix", {})
        if mix:
            y = P.draw_subsection(page, y, title="Entry Source Distribution")
            slices = [(k.replace("_", " ").title(), v,
                       S.CHART_PALETTE[i % len(S.CHART_PALETTE)])
                      for i, (k, v) in enumerate(sorted(mix.items(), key=lambda x: -x[1]))]
            if P.needs_new_page(y, 90):
                page = P.new_page(doc)
                y = S.MARGIN_T
            y = C.draw_donut(page, S.MARGIN_L + S.DONUT_RADIUS + 10, y + S.DONUT_RADIUS + 5,
                             slices=slices)

    # Pointwise analysis for books quality
    books_points = _analysis_points(beh, "books")
    if books_points:
        y += S.SPACING_SM
        if P.needs_new_page(y, len(books_points) * 16 + 20):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_subsection(page, y, title="What This Means")
        for pt in books_points:
            y = P.draw_body_text(page, y, f"• {pt}", indent=10)

    # -----------------------------------------------------------------------
    # Page 6: Benford Analysis & Structural Breaks
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    y = P.draw_section_header(page, y, title="Statistical Analysis")

    # Benford
    bi = beh.get("books_integrity", {})
    if bi.get("status") == "verified":
        v = bi.get("value", {})
        y = P.draw_subsection(page, y, title="Benford's Law — Leading-Digit Analysis")

        bi_metrics = [
            {"label": "Verdict", "value": v.get("verdict", "—").title(),
             "status": v.get("verdict", "ok")},
            {"label": "Chi-square", "value": f"{v.get('chi2', 0):.2f}"},
            {"label": "P-value", "value": f"{v.get('p_value', 1):.4f}"},
            {"label": "Sample Size", "value": str(v.get("n", 0))},
        ]
        y = P.draw_metric_row(page, y, metrics=bi_metrics)

        # Benford chart needs observed and expected from the raw quant output
        # We'll try to reconstruct from the profile; if not available, skip
        # Draw the Benford bar chart if observed/expected data is available
        obs = v.get("observed", {})
        exp = v.get("expected", {})
        if obs and exp:
            y += S.SPACING_SM
            digits = sorted(obs.keys(), key=lambda d: int(d))
            chart_items = [(f"Digit {d}", obs.get(d, 0)) for d in digits]
            exp_items = [(f"Digit {d}", exp.get(d, 0)) for d in digits]
            if P.needs_new_page(y, 100):
                page = P.new_page(doc)
                y = S.MARGIN_T
            max_bar = max(max(obs.values(), default=0.3), max(exp.values(), default=0.3))
            y = P.draw_body_text(page, y, "Observed:", size=S.CAPTION_SIZE, color=S.DARK_GRAY)
            y = C.draw_h_bars(page, S.MARGIN_L, y, items=chart_items,
                              max_val=max_bar, value_fmt="pct", bar_color=S.CHART_PALETTE[0])
            y += S.SPACING_XS
            y = P.draw_body_text(page, y, "Expected (Benford):", size=S.CAPTION_SIZE, color=S.DARK_GRAY)
            y = C.draw_h_bars(page, S.MARGIN_L, y, items=exp_items,
                              max_val=max_bar, value_fmt="pct", bar_color=S.MID_GRAY)

        # Pointwise analysis
        benford_points = _analysis_points(beh, "benford")
        if benford_points:
            y += S.SPACING_SM
            y = P.draw_subsection(page, y, title="What This Means")
            for pt in benford_points:
                y = P.draw_body_text(page, y, f"• {pt}", indent=10)

        y = P.draw_muted_text(page, y,
                              "Benford's Law tests whether the leading digits of transaction amounts "
                              "follow the natural logarithmic distribution. This is a books-quality "
                              "signal, not a fraud detector — honest books with a narrow natural "
                              "amount range can fail this test.")
    else:
        y = P.draw_body_text(page, y, f"Benford analysis: {bi.get('reason', 'insufficient data')}")

    y += S.SPACING_SM

    # Structural breaks
    sb = beh.get("structural_breaks", {})
    if sb.get("status") == "verified":
        y = P.draw_subsection(page, y, title="Structural Break Detection")
        v = sb.get("value", {})
        inflow_breaks = v.get("inflow_breaks", [])
        margin_breaks = v.get("margin_breaks", [])

        if not inflow_breaks and not margin_breaks:
            y = P.draw_body_text(page, y,
                                 "No structural breaks detected. The business appears to be "
                                 "operating in one consistent regime across the analysis period.")
        else:
            if inflow_breaks:
                y = P.draw_body_text(page, y, "Inflow structural breaks detected:")
                for bp in inflow_breaks:
                    y = P.draw_body_text(page, y,
                                         f"  • Month index {bp['at_index']}: "
                                         f"before mean {bp['before_mean']:.0f}, "
                                         f"after mean {bp['after_mean']:.0f}, "
                                         f"p={bp.get('p_value', 'N/A')}",
                                         indent=10)
            if margin_breaks:
                y = P.draw_body_text(page, y, "Margin structural breaks detected:")
                for bp in margin_breaks:
                    y = P.draw_body_text(page, y,
                                         f"  • Month index {bp['at_index']}: "
                                         f"before mean {bp['before_mean']:.1%}, "
                                         f"after mean {bp['after_mean']:.1%}, "
                                         f"p={bp.get('p_value', 'N/A')}",
                                         indent=10)

        # Pointwise analysis for breaks
        break_points = _analysis_points(beh, "breaks")
        if break_points:
            y += S.SPACING_SM
            if P.needs_new_page(y, len(break_points) * 16 + 20):
                page = P.new_page(doc)
                y = S.MARGIN_T
            y = P.draw_subsection(page, y, title="What This Means")
            for pt in break_points:
                y = P.draw_body_text(page, y, f"• {pt}", indent=10)

        y = P.draw_muted_text(page, y,
                              "Changepoint detection uses binary segmentation with a permutation "
                              "test (999 shuffles). A break is kept only if shuffled copies rarely "
                              "produce a split as strong (p <= 0.05).")

    # Seasonality
    ss = beh.get("seasonality", {})
    if ss.get("status") == "verified":
        y += S.SPACING_SM
        if P.needs_new_page(y, 60):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_subsection(page, y, title="Seasonal Pattern")
        y = P.draw_body_text(page, y,
                             "Monthly inflow stratified by month-of-year, with bootstrap "
                             "confidence intervals where enough data exists.")

    # Compliance posture
    comp = p.get("compliance_posture", {})
    if comp.get("status") not in ("insufficient", None):
        y += S.SPACING_SM
        if P.needs_new_page(y, 60):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_subsection(page, y, title="Compliance Findings (Last 3 Months)")
        counts = comp.get("value", {})
        if counts:
            rows = [[sev.title(), str(cnt)] for sev, cnt in sorted(counts.items())]
            y = P.draw_table(page, y, headers=["Severity", "Count"],
                             rows=rows, col_widths=[250, 245])
        else:
            y = P.draw_body_text(page, y, "No compliance findings in the last 3 months.")

    # -----------------------------------------------------------------------
    # Page 7: Market Context
    # -----------------------------------------------------------------------
    if market:
        page = P.new_page(doc)
        y = S.MARGIN_T
        y = P.draw_section_header(page, y, title="Market Context")
        y = P.draw_muted_text(page, y,
                              "Market data sourced from public web pages. Official sources marked; "
                              "unofficial sources should be verified independently.")

        mkt_rows = []
        for m in market[:12]:
            val = f"{m.get('value', '—')}"
            if m.get("value_high") is not None:
                val += f"–{m['value_high']}"
            if m.get("unit"):
                val += f" {m['unit']}"
            label = "Official" if m.get("label") == "official" else "Unverified"
            mkt_rows.append([m.get("metric", "—"), val, label,
                             (m.get("url") or "—")[:40]])
        y = P.draw_table(page, y,
                         headers=["Metric", "Value", "Source", "URL"],
                         rows=mkt_rows,
                         col_widths=[120, 110, 70, 195],
                         align=["l", "r", "l", "l"])

    # -----------------------------------------------------------------------
    # Page 7b: Market Demand Trend (pattern recognition — context only)
    # -----------------------------------------------------------------------
    if demand and demand.get("label") and demand.get("label") != "insufficient":
        page = P.new_page(doc)
        y = S.MARGIN_T
        label = str(demand.get("label", "")).title()
        y = P.draw_section_header(page, y, title=f"Market Demand Trend — {label}")
        internal = demand.get("internal") or {}
        iv = internal.get("value") or {}
        dmetrics = [{"label": "Demand Pattern", "value": label,
                     "status": "verified" if internal.get("status") == "verified" else "indicative"}]
        if iv.get("trend_pct_per_month") is not None:
            dmetrics.append({"label": "Trend", "value": f"{iv['trend_pct_per_month']:+.0f}%/mo",
                             "sublabel": "average slope of monthly sales"})
        if iv.get("momentum_pct") is not None:
            dmetrics.append({"label": "Recent Momentum", "value": f"{iv['momentum_pct']:+.0f}%",
                             "sublabel": "last 3 months vs the 3 before"})
        if iv.get("volatility_cv") is not None:
            dmetrics.append({"label": "Volatility", "value": f"{iv['volatility_cv']:.0%}",
                             "sublabel": "swing as a share of the average"})
        y = P.draw_metric_row(page, y, metrics=dmetrics[:4])
        y += S.SPACING_SM
        y = P.draw_body_text(page, y, demand.get("owner_text", ""))
        mkt = demand.get("market") or []
        if mkt:
            y += S.SPACING_SM
            y = P.draw_subsection(page, y, title="Sector Demand (grounded web sources)")
            rows = []
            for m in mkt[:8]:
                val = f"{m.get('value', '—')}"
                if m.get("value_high") is not None:
                    val += f"–{m['value_high']}"
                if m.get("unit"):
                    val += f" {m['unit']}"
                rows.append([m.get("metric", "—"), val,
                             "Official" if m.get("label") == "official" else "Unverified",
                             (m.get("url") or "—")[:40]])
            y = P.draw_table(page, y, headers=["Metric", "Value", "Source", "URL"],
                             rows=rows, col_widths=[120, 110, 70, 195], align=["l", "r", "l", "l"])
        y += S.SPACING_SM
        y = P.draw_muted_text(page, y, demand.get("note", ""))

    # -----------------------------------------------------------------------
    # Page 8: Recommendations
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T
    y = P.draw_section_header(page, y, title="Recommendations")

    if not recs:
        y = P.draw_body_text(page, y, "No recommendations generated for this business at this time.")
    else:
        # sort by severity: critical > warn > info
        sev_order = {"critical": 0, "warn": 1, "warning": 1, "info": 2}
        sorted_recs = sorted(recs, key=lambda r: sev_order.get(r.severity, 3))
        for r in sorted_recs:
            if P.needs_new_page(y, 80):
                page = P.new_page(doc)
                y = S.MARGIN_T
            y = P.draw_recommendation_card(page, y,
                                           title=r.title, reason=r.reason,
                                           action=r.action, severity=r.severity,
                                           gain=r.gain)

    # -----------------------------------------------------------------------
    # Last page: Methodology & Disclaimer
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T
    y = P.draw_section_header(page, y, title="Methodology & Disclaimer", exhibit=False)

    methodology = [
        "This report is generated entirely from the business owner's uploaded books, "
        "documents and prior interactions with SaralcreditAI. No external credit bureau "
        "data is used.",
        "",
        "Statistical methods employed:",
        "• Information theory: Shannon entropy, Herfindahl-Hirschman Index (HHI), Gini "
        "coefficient for concentration analysis",
        "• Bayesian inference: Beta-Binomial posterior for rate estimates with credible "
        "intervals",
        "• Bootstrap: Non-parametric 95% confidence intervals (2,000 resamples, seeded "
        "for reproducibility)",
        "• Changepoint detection: Binary segmentation with a permutation test (999 shuffles, "
        "p <= 0.05) for structural break identification",
        "• Benford's Law: Chi-square goodness-of-fit test against the expected leading-digit "
        "distribution",
        "• Simpson's paradox check: Aggregate vs stratified ratio comparison to detect "
        "mix-shift reversals",
        "",
        "All techniques chosen specifically for validity on small-N business data "
        "(12-24 months, 30-100 entries/month). Techniques requiring larger datasets "
        "(GARCH, Kalman, options Greeks) are excluded by design.",
        "",
        "DISCLAIMER",
        "This report is for informational purposes only. It does not constitute a credit "
        "decision, legal advice, tax advice, or any form of regulatory filing. The business "
        "owner should verify all figures against original documents before sharing this "
        "report with any third party. SaralcreditAI does not guarantee the accuracy of OCR-"
        "extracted data or model-interpreted signals. The credit assessment, if included, "
        "has not been calibrated against actual default rates and should not be used as the "
        "sole basis for a lending decision.",
    ]
    for line in methodology:
        if P.needs_new_page(y, 16):
            page = P.new_page(doc)
            y = S.MARGIN_T
        if line.startswith("DISCLAIMER"):
            y = P.draw_subsection(page, y, title=line, color=S.DANGER)
        elif line.startswith("•"):
            y = P.draw_body_text(page, y, line, size=S.CAPTION_SIZE, indent=10)
        elif line == "":
            y += S.SPACING_SM
        else:
            y = P.draw_body_text(page, y, line, size=S.CAPTION_SIZE)

    # -----------------------------------------------------------------------
    # Stamp footers on all pages
    # -----------------------------------------------------------------------
    P.stamp_all_footers(doc, left_text="SaralcreditAI Intelligence Report",
                        right_text="Confidential")

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
