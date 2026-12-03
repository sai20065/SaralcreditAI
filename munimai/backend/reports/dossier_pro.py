"""
Professional Bank Dossier — consulting-grade PDF.

Upgrades the existing DossierAgent.build() with investment-banking-quality
formatting: cover page, waterfall chart for income-to-net bridge, sparkline
trends, metric tiles, styled financial tables, and a professional document
checklist. Same data sources, same safety rules (numbers from code only,
credit gated on consent, no model-written figures).
"""

from __future__ import annotations

import time
from datetime import date
from typing import Optional

import pymupdf
import psycopg

from .. import docstore
from ..llm import LLM
from ..pdfdoc import append_originals, inr
from ..trace import Trace
from ..agents.compliance import ComplianceAgent
from ..agents.credit import CreditAgent
from ..agents.document import DocumentAgent
from ..agents.readiness import ReadinessAgent
from ..agents.scheme import SchemeAgent
from ..agents.verifier import Verifier
from ..agents.dossier import monthly_rows, _REQUIRED, _KIND_LABEL
from ..agents import behaviour as _beh
from ..analytics import quant as Q
from . import charts as C
from . import components as P
from . import styles as S


def _inr_fmt(paise: int) -> str:
    v = paise / 100
    if abs(v) >= 1_00_00_000:
        return f"Rs {v / 1_00_00_000:.2f} Cr"
    if abs(v) >= 1_00_000:
        return f"Rs {v / 1_00_000:.2f} L"
    return inr(paise, paise=True)


def build(conn: psycopg.Connection, llm: LLM, business_id: int, *,
          trace: Optional[Trace] = None) -> bytes:
    """Build the professional bank dossier PDF. Returns PDF bytes."""
    from ..agents.bus import AgentBus
    c = conn
    bus = AgentBus(business_id=business_id, trace=trace)
    if trace:
        trace.emit("dossier_pro", "agent_start", {"business_id": business_id})

    biz = c.execute("SELECT display_name, gstin, udyam_number FROM businesses WHERE id=%s",
                    (business_id,)).fetchone()
    name, gstin, udyam = biz
    months = monthly_rows(c, business_id)
    docs = docstore.list_docs(c, business_id)

    # GST
    rng = c.execute("SELECT min(entry_date), max(entry_date) FROM ledger_entries WHERE business_id=%s",
                    (business_id,)).fetchone()
    gst = None
    if rng[0]:
        gst = ComplianceAgent(c, llm).prepare_gstr3b(business_id, rng[0], rng[1],
                                                      trace=trace, explain=False)

    # Scheme eligibility
    verifier = Verifier(c)
    scheme_text, matched, clause_ids = "", None, []
    try:
        ans, claim = SchemeAgent(c, llm).answer(
            business_id, "Which government loan scheme could suit a small business like mine, "
            "and what are the eligibility rules?", trace=trace)
        verdict = verifier.check(claim)
        if verdict.passed:
            scheme_text, matched, clause_ids = ans.text, ans.scheme_code, verdict.valid_clause_ids
    except Exception:
        pass
    clauses = c.execute("SELECT clause_ref, source_url FROM scheme_clauses WHERE id=ANY(%s)",
                        (clause_ids,)).fetchall() if clause_ids else []

    # Pre-populate bus with behaviour signals for cross-enrichment
    try:
        for sig_name, sig_data in _beh.all_signals(c, business_id).items():
            bus.publish("behaviour", sig_name, sig_data)
    except Exception:
        pass

    # Credit (consent-gated, enriched by behaviour signals via bus)
    view, credit_ok = None, False
    try:
        view, credit_claim = CreditAgent(c, bus=bus).assess(business_id, trace=trace)
        credit_ok = verifier.check(credit_claim).passed
    except Exception:
        pass

    # Readiness
    rview, readiness_ok = None, False
    try:
        rview, rclaim = ReadinessAgent(c).assess(business_id, trace=trace)
        readiness_ok = verifier.check(rclaim).passed
    except Exception:
        pass

    # Document completeness
    loan = DocumentAgent(c).assemble(
        business_id,
        gst_net_payable_paise=gst.net_payable_paise if gst else 0,
        gst_issues=len(gst.issues) if gst else 0,
        matched_scheme=matched, scheme_citation_ids=clause_ids,
        credit_band=view.band if (view and credit_ok) else None,
        credit_score=view.score if (view and credit_ok) else None,
        affordable_emi_paise=view.suggested_emi_paise if (view and credit_ok) else 0, trace=trace)

    doc = pymupdf.open()
    P.reset_exhibit_counter()

    # -----------------------------------------------------------------------
    # Cover
    # -----------------------------------------------------------------------
    cover = P.new_page(doc)
    P.draw_cover(cover,
                 title="Business Loan File",
                 subtitle=f"Prepared for bank submission",
                 business_name=name,
                 date_str=time.strftime("%d %B %Y"),
                 report_type="BANK DOSSIER")

    # -----------------------------------------------------------------------
    # Executive Summary (At a Glance)
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    y = P.draw_section_header(page, y, title="At a Glance", exhibit=False)

    tin = sum(m[1] for m in months) if months else 0
    tout = sum(m[2] for m in months) if months else 0
    net = tin - tout

    summary_bullets = [
        f"Business: {name} — {len(months)} months of books on file.",
        f"Total income: {_inr_fmt(tin)}.  Total expenses: {_inr_fmt(tout)}.  Net surplus: {_inr_fmt(net)}.",
    ]
    if credit_ok and view:
        summary_bullets.append(
            f"Credit band: {view.band.upper()}.  Affordable EMI: {inr(view.suggested_emi_paise)}.")
    if readiness_ok and rview:
        summary_bullets.append(
            f"Books quality: {rview.score}/100 ({rview.band.replace('_', ' ')}).")
    if scheme_text:
        summary_bullets.append(f"Matched scheme: {matched or 'multiple'}.")
    summary_bullets.append(f"File completeness: {loan.completeness_pct}%.")

    y = P.draw_takeaways_box(page, y, title="EXECUTIVE SUMMARY", bullets=summary_bullets)
    y += S.SPACING_SM

    # Key metrics row
    at_glance = [
        {"label": "Months on File", "value": str(len(months))},
        {"label": "Total Income", "value": _inr_fmt(tin)},
        {"label": "Total Expenses", "value": _inr_fmt(tout)},
        {"label": "Net Surplus", "value": _inr_fmt(net),
         "status": "verified" if net > 0 else "anomalous"},
    ]
    y = P.draw_metric_row(page, y, metrics=at_glance)

    # Disclaimer
    y = P.draw_muted_text(page, y,
                          "This file was prepared by SaralcreditAI from the owner's own books and documents. "
                          "It is a draft for the owner to review before sharing. It is not an application, "
                          "a bank decision or an approval.")

    # -----------------------------------------------------------------------
    # Business Profile
    # -----------------------------------------------------------------------
    y += S.SPACING_SM
    y = P.draw_section_header(page, y, title="Business Profile")

    prof_rows = [
        ["Business Name", name or "—"],
        ["GSTIN", gstin or "Not provided"],
        ["Udyam Number", udyam or "Not provided"],
        ["Months of Books", str(len(months))],
        ["File Completeness", f"{loan.completeness_pct}%"],
    ]
    y = P.draw_table(page, y, headers=["Field", "Detail"],
                     rows=prof_rows, col_widths=[180, 315])

    # -----------------------------------------------------------------------
    # Income & Expense Statement with waterfall and sparkline
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T

    y = P.draw_section_header(page, y, title="Income & Expense Statement")

    if months:
        # waterfall: income -> expenses -> net
        y = P.draw_subsection(page, y, title="Financial Bridge")
        waterfall_items = [
            ("Income", tin / 100, "start"),
            ("Expenses", tout / 100, "subtract"),
            ("Net", net / 100, "total"),
        ]
        y = C.draw_waterfall(page, S.MARGIN_L, y, items=waterfall_items)

        # monthly sparklines
        in_vals = [m[1] / 100 for m in months]
        out_vals = [m[2] / 100 for m in months]
        net_vals = [(m[1] - m[2]) / 100 for m in months]

        if len(months) >= 2:
            y = P.draw_subsection(page, y, title="Monthly Trends")
            # Income sparkline
            page.insert_text((S.MARGIN_L, y + 10), "Income",
                             fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
            C.draw_sparkline(page, S.MARGIN_L + 60, y, values=in_vals,
                             color=S.SUCCESS, width=160)
            # Expense sparkline
            page.insert_text((S.MARGIN_L + 240, y + 10), "Expense",
                             fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
            C.draw_sparkline(page, S.MARGIN_L + 310, y, values=out_vals,
                             color=S.DANGER, width=140)
            y += S.SPARKLINE_H + S.SPACING_MD

        # Monthly table
        y = P.draw_subsection(page, y, title="Monthly Breakdown")
        tbl_rows = [[m[0], inr(m[1]), inr(m[2]), inr(m[1] - m[2])] for m in months]
        tbl_rows.append(["TOTAL", inr(tin), inr(tout), inr(net)])

        if P.needs_new_page(y, len(tbl_rows) * 18 + 40):
            page = P.new_page(doc)
            y = S.MARGIN_T

        y = P.draw_table(page, y,
                         headers=["Month", "Money In", "Money Out", "Net"],
                         rows=tbl_rows,
                         col_widths=[120, 125, 125, 125],
                         align=["l", "r", "r", "r"])
    else:
        y = P.draw_body_text(page, y, "No entries in the books yet.")

    # -----------------------------------------------------------------------
    # GST Summary
    # -----------------------------------------------------------------------
    if gst:
        if P.needs_new_page(y, 120):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_section_header(page, y, title="GST Summary (Draft, Not Filed)")

        gst_metrics = [
            {"label": "Output Tax", "value": _inr_fmt(gst.output_tax_paise)},
            {"label": "Input Credit", "value": _inr_fmt(gst.input_credit_paise)},
            {"label": "Net Payable", "value": _inr_fmt(gst.net_payable_paise)},
            {"label": "Issues", "value": str(len(gst.issues)),
             "status": "anomalous" if gst.issues else "verified"},
        ]
        y = P.draw_metric_row(page, y, metrics=gst_metrics)

    # -----------------------------------------------------------------------
    # Scheme Eligibility
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T
    y = P.draw_section_header(page, y, title="Scheme Eligibility")

    if scheme_text:
        y = P.draw_body_text(page, y, scheme_text)
        if clauses:
            y += S.SPACING_XS
            y = P.draw_subsection(page, y, title="Official Clauses Relied Upon")
            clause_rows = [[r[0][:30], r[1][:60]] for r in clauses]
            y = P.draw_table(page, y, headers=["Clause Ref", "Source URL"],
                             rows=clause_rows, col_widths=[160, 335])
    else:
        y = P.draw_takeaways_box(page, y, title="NOTE",
                                 bullets=["No scheme answer passed the citation check, "
                                          "so none is stated in this file."],
                                 accent=S.WARNING)

    # -----------------------------------------------------------------------
    # Credit Assessment (consent-gated)
    # -----------------------------------------------------------------------
    y += S.SPACING_LG
    if P.needs_new_page(y, 180):
        page = P.new_page(doc)
        y = S.MARGIN_T
    y = P.draw_section_header(page, y, title="Affordability Assessment")

    if credit_ok and view:
        credit_metrics = [
            {"label": "Avg Monthly In", "value": _inr_fmt(view.avg_monthly_inflow_paise)},
            {"label": "Avg Monthly Net", "value": _inr_fmt(view.avg_monthly_net_paise)},
            {"label": "Trend", "value": view.trend.title()},
            {"label": "Affordable EMI", "value": _inr_fmt(view.suggested_emi_paise)},
        ]
        y = P.draw_metric_row(page, y, metrics=credit_metrics)

        # Gauge for credit band
        band_val = {"strong": 85, "fair": 60, "needs_work": 35, "weak": 15}.get(view.band, 50)
        band_col = S.BAND_COLOR.get(view.band, S.ACCENT_TEAL)
        C.draw_gauge(page, S.MARGIN_L + 80, y + S.GAUGE_RADIUS + 5,
                     value=band_val, label=f"Credit: {view.band.upper()}",
                     color=band_col)
        y += S.GAUGE_RADIUS * 2 + S.SPACING_LG

        y = P.draw_muted_text(page, y, view.limitation)
    else:
        y = P.draw_takeaways_box(page, y, title="NOT INCLUDED",
                                 bullets=["The owner has not given consent for a credit "
                                          "assessment. This section is omitted."],
                                 accent=S.MID_GRAY)

    # -----------------------------------------------------------------------
    # Books Quality Scorecard
    # -----------------------------------------------------------------------
    if readiness_ok and rview:
        if P.needs_new_page(y, 200):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_section_header(page, y, title="Books & GST Discipline")

        bk_metrics = [
            {"label": "Score", "value": f"{rview.score}/100"},
            {"label": "Entries", "value": str(rview.entries)},
            {"label": "Band", "value": rview.band.replace("_", " ").title()},
            {"label": "GST Issues", "value": str(rview.gst_issues)},
        ]
        y = P.draw_metric_row(page, y, metrics=bk_metrics)

        if rview.factors:
            factor_rows = [[f.label, f"{f.points}/{f.max_points}", f.reason[:50]]
                           for f in rview.factors]
            y = P.draw_table(page, y, headers=["Check", "Score", "Reason"],
                             rows=factor_rows, col_widths=[160, 80, 255],
                             align=["l", "r", "l"])

    # -----------------------------------------------------------------------
    # Quantitative Evidence (from behaviour signals — no Benford in bank copy)
    # -----------------------------------------------------------------------
    try:
        beh_signals = _beh.all_signals(c, business_id)
    except Exception:
        beh_signals = {}

    quant_sections = []
    # Income stability (bootstrap CI on monthly net)
    if months and len(months) >= 3:
        nets_rupees = [(m[1] - m[2]) / 100 for m in months]
        ci = Q.bootstrap_ci(nets_rupees, stat=lambda x: sum(x) / len(x))
        if ci.get("status") != "insufficient":
            quant_sections.append(("Income Stability", [
                f"Average monthly surplus: Rs {ci['point']:.0f} "
                f"(95% CI: Rs {ci['lo']:.0f} – Rs {ci['hi']:.0f})",
                "A tight confidence interval indicates stable and predictable cash flow, "
                "which banks look for when assessing repayment ability."
                if (ci['hi'] - ci['lo']) < abs(ci['point']) * 1.5
                else "The wide confidence interval suggests variable cash flow — a bank "
                "may ask for more months of records to confirm stability.",
            ]))

    # Buyer concentration
    cc = beh_signals.get("customer_concentration", {})
    if cc.get("status") == "verified":
        v = cc.get("value", {})
        pts = []
        hhi = v.get("hhi", 0)
        pts.append(f"Buyer concentration (HHI): {hhi:.3f} — "
                   + ("concentrated" if hhi > 0.25 else "moderate" if hhi > 0.15 else "diversified")
                   + ".")
        if v.get("top1_share", 0) > 0.4:
            pts.append(f"Top buyer: {v['top1_share']:.0%} of income. Banks may view this as "
                       "single-customer dependency risk.")
        rcs = beh_signals.get("repeat_customer_share", {})
        if rcs.get("status") == "verified":
            u = rcs.get("uncertainty", {})
            pts.append(f"Repeat buyer rate: {u.get('point', 0):.0%} "
                       f"(95% CI: {u.get('lo', 0):.0%} – {u.get('hi', 0):.0%}). "
                       "Repeat customers indicate a sustainable revenue base.")
        quant_sections.append(("Buyer Concentration", pts))

    # Structural breaks in cash flow
    sb = beh_signals.get("structural_breaks", {})
    if sb.get("status") == "verified":
        v = sb.get("value", {})
        inflow_breaks = v.get("inflow_breaks", [])
        if inflow_breaks:
            pts = []
            for bp in inflow_breaks:
                direction = "upward" if bp.get("after_mean", 0) > bp.get("before_mean", 0) else "downward"
                pts.append(f"Cash inflow shifted {direction} at month {bp['at_index']}: "
                           f"Rs {bp['before_mean']:.0f} -> Rs {bp['after_mean']:.0f} average.")
            pts.append("Structural breaks are not inherently negative — they may indicate "
                       "business growth or seasonal shifts.")
            quant_sections.append(("Cash Flow Regime Changes", pts))

    if quant_sections:
        page = P.new_page(doc)
        y = S.MARGIN_T
        y = P.draw_section_header(page, y, title="Quantitative Evidence")
        y = P.draw_muted_text(page, y,
                              "Statistical signals computed from the books to support "
                              "the loan case. All figures are deterministic — no model writes these numbers.")
        for title, points in quant_sections:
            if P.needs_new_page(y, len(points) * 16 + 40):
                page = P.new_page(doc)
                y = S.MARGIN_T
            y = P.draw_subsection(page, y, title=title)
            for pt in points:
                y = P.draw_body_text(page, y, f"• {pt}", indent=10)
            y += S.SPACING_SM

    # -----------------------------------------------------------------------
    # Document Checklist
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T
    y = P.draw_section_header(page, y, title="Document Checklist")

    have = {d["kind"] for d in docs}
    check_rows = []
    for k, lbl in _REQUIRED:
        status = "Present" if k in have else "Missing"
        check_rows.append([lbl, status])
    table_top = y
    y = P.draw_table(page, y, headers=["Document", "Status"],
                     rows=check_rows, col_widths=[350, 145],
                     header_bg=S.PRIMARY)

    # status dots -- offset from table_top (where this table actually starts),
    # not from the page margin, so they land in their own data row rather
    # than drifting into the header once a section title pushes y down.
    for i, (k, lbl) in enumerate(_REQUIRED):
        dot_y = table_top + 20 + 2 + i * 18 + 9
        col = S.SUCCESS if k in have else S.DANGER
        page.draw_circle(pymupdf.Point(S.PAGE_W - S.MARGIN_R - 20, dot_y), 4,
                         color=None, fill=col)

    if docs:
        y += S.SPACING_MD
        y = P.draw_subsection(page, y, title="Documents on File")
        doc_rows = [[d["filename"][:25],
                      _KIND_LABEL.get(d["kind"], d["kind"]),
                      "Attached" if d["include"] else "Not attached"]
                     for d in docs]
        y = P.draw_table(page, y, headers=["File", "Type", "In This File"],
                         rows=doc_rows, col_widths=[180, 180, 135])
        y = P.draw_muted_text(page, y,
                              "ID numbers are masked. Details read by OCR may contain errors; "
                              "check them against the originals.")

    if loan.gaps:
        y += S.SPACING_SM
        if P.needs_new_page(y, 60):
            page = P.new_page(doc)
            y = S.MARGIN_T
        y = P.draw_subsection(page, y, title="Still Needed from You")
        for g in loan.gaps:
            y = P.draw_body_text(page, y, f"• {g}", indent=10)

    # -----------------------------------------------------------------------
    # Disclaimer page
    # -----------------------------------------------------------------------
    page = P.new_page(doc)
    y = S.MARGIN_T
    y = P.draw_section_header(page, y, title="Important Notices", exhibit=False)

    disclaimers = [
        "This business loan file was prepared by SaralcreditAI from the owner's own "
        "books and uploaded documents.",
        "",
        "It is a draft for the business owner to review before sharing with any bank "
        "or financial institution. It does not constitute:",
        "• A loan application or submission to any bank",
        "• A credit decision or pre-approval",
        "• Legal, tax or regulatory advice",
        "• A guarantee of scheme eligibility",
        "",
        "All financial figures are computed from the owner's ledger entries in code. "
        "No figure is model-generated. OCR-extracted data may contain errors — verify "
        "all details against original documents.",
        "",
        "The credit assessment, if included, has not been calibrated against actual "
        "default rates (calibrated: False). It is an indicative assessment only.",
        "",
        "ID numbers (Aadhaar, PAN) are masked in the summary sections. Original "
        "documents are appended only where the owner explicitly opted in.",
        "",
        f"Generated: {time.strftime('%d %B %Y, %H:%M')}",
        f"Business: {name}",
    ]
    for line in disclaimers:
        if P.needs_new_page(y, 16):
            page = P.new_page(doc)
            y = S.MARGIN_T
        if line.startswith("•"):
            y = P.draw_body_text(page, y, line, size=S.CAPTION_SIZE, indent=14)
        elif line == "":
            y += S.SPACING_SM
        else:
            y = P.draw_body_text(page, y, line, size=S.BODY_SIZE)

    # -----------------------------------------------------------------------
    # Footers, then append originals
    # -----------------------------------------------------------------------
    P.stamp_all_footers(doc, left_text="SaralcreditAI Bank Dossier",
                        right_text="Confidential — Draft")

    pdf_bytes = doc.tobytes()

    # Append ticked original documents
    attach = [(r[0], r[1]) for r in c.execute(
        "SELECT path, filename FROM documents WHERE business_id=%s AND include_in_bank_file ORDER BY id",
        (business_id,)).fetchall()]
    if attach:
        pdf_bytes = append_originals(pdf_bytes, attach)

    doc.close()
    if trace:
        trace.emit("dossier_pro", "agent_end",
                   {"pages_attached": len(attach), "completeness": loan.completeness_pct})
    return pdf_bytes
