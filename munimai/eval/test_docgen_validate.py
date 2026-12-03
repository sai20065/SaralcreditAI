"""
Pure unit tests for backend/docgen/validate.py: no database, no network, no model.

Run (from munimai/):  python -m pytest eval/test_docgen_validate.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.docgen import validate
from backend.docgen.ir import Cell, Doc, Figure, FigureRow, Note, Para, Provenance, Section, Table

BOOKS = Provenance("books", "ledger_entries 2026-01..2026-11")
ASSUMED = Provenance("assumption", "30-day terms assumed", "assumed")


def money(label: str, paise: int, text: str, prov=BOOKS) -> Figure:
    return Figure(label, text, paise, "paise", prov)


def sales_table(total_paise: int = 100000) -> Table:
    return Table(["Month", "Sales"],
                 [[Cell("Jan"), Cell("Rs 400", 40000)], [Cell("Feb"), Cell("Rs 600", 60000)],
                  [Cell("Total"), Cell(f"Rs {total_paise // 100}", total_paise)]],
                 caption="Sales", sum_col=1, prov=BOOKS)


def base_doc() -> Doc:
    """F1 Rs 12,34,000 (paise), F2 42 customers, F3 47 days, F4 assumed figure."""
    doc = Doc("receivables_report", "Receivables report", "Test Traders", "2026-12-03", sections=[
        Section("snapshot", "Snapshot", headline="Sales are steady", blocks=[
            FigureRow([money("Sales", 123400000, "Rs 12,34,000"),
                       Figure("Customers", "42", 42, "count", BOOKS),
                       Figure("Days to be paid", "47 days", 47, "days", BOOKS)])]),
        Section("owed", "Owed to you", headline="Two customers owe most", blocks=[
            FigureRow([Figure("Expected recovery", "Rs 7,00,000", 70000000, "paise", ASSUMED)])]),
    ])
    doc.number_figures()
    return doc


def para_doc(text: str, cites: list[str]) -> Doc:
    doc = base_doc()
    doc.sections[0].blocks.append(Para(text, "model", cites))
    return doc


def codes(doc: Doc) -> list[str]:
    return [f.code for f in doc.all_flags()]


# ---- thresholds -----------------------------------------------------------------------------

def test_thresholds_file_is_frozen_config_with_comment():
    th = validate.load_thresholds()
    assert "conservative defaults" in th["_comment"] and "not tuned" in th["_comment"].lower()
    assert th["max_ungrounded_model_paras"] == 0
    assert th["min_figures_with_provenance_rate"] == 1.0
    assert th["max_insufficient_share"] == 0.5
    raw = json.loads((Path(validate.__file__).parent / "thresholds.json").read_text(encoding="utf-8"))
    assert raw == th


# ---- arithmetic -----------------------------------------------------------------------------

def test_wrong_table_total_is_flagged():
    doc = base_doc()
    doc.sections[0].blocks.append(sales_table(total_paise=100001))
    validate.check(doc)
    assert "arithmetic_mismatch" in codes(doc)
    assert doc.sections[0].flags[0].section == "snapshot"


def test_correct_table_total_is_not_flagged():
    doc = base_doc()
    doc.sections[0].blocks.append(sales_table(total_paise=100000))
    validate.check(doc)
    assert "arithmetic_mismatch" not in codes(doc)


def test_table_without_sum_col_is_never_checked():
    doc = base_doc()
    tb = sales_table(total_paise=5)
    tb.sum_col = None
    doc.sections[0].blocks.append(tb)
    validate.check(doc)
    assert "arithmetic_mismatch" not in codes(doc)


def test_total_with_missing_raw_values_is_flagged_not_guessed():
    doc = base_doc()
    tb = sales_table()
    tb.rows[0][1] = Cell("Rs 400", None)
    doc.sections[0].blocks.append(tb)
    validate.check(doc)
    assert "arithmetic_mismatch" in codes(doc)


# ---- idempotence and the simple flags -------------------------------------------------------

def test_check_is_idempotent():
    doc = para_doc("Sales were 99999 rupees.", ["F1"])
    doc.sections[0].blocks.append(sales_table(total_paise=1))
    doc.sections[1].status, doc.sections[1].reason = "insufficient", "No recovery data yet."
    validate.check(doc, ["snapshot", "owed", "cashflow"])
    first = [(f.section, f.code, f.message) for f in doc.all_flags()]
    validate.check(doc, ["snapshot", "owed", "cashflow"])
    validate.check(doc, ["snapshot", "owed", "cashflow"])
    second = [(f.section, f.code, f.message) for f in doc.all_flags()]
    assert first == second and len(first) == len(set(first))
    assert {"arithmetic_mismatch", "ungrounded_number", "insufficient_data", "assumption_used", "missing_field"} <= set(c for _, c, _ in first)


def test_insufficient_section_gets_flag_with_its_reason():
    doc = base_doc()
    doc.sections[1].status, doc.sections[1].reason = "insufficient", "GST returns not uploaded."
    validate.check(doc)
    f = [x for x in doc.sections[1].flags if x.code == "insufficient_data"]
    assert len(f) == 1 and f[0].message == "GST returns not uploaded."


def test_assumption_figure_and_table_are_flagged():
    doc = base_doc()
    validate.check(doc)
    assert [f.section for f in doc.all_flags() if f.code == "assumption_used"] == ["owed"]
    doc2 = base_doc()
    tb = sales_table()
    tb.prov = ASSUMED
    doc2.sections[0].blocks.append(tb)
    validate.check(doc2)
    assert any(f.code == "assumption_used" and f.section == "snapshot" for f in doc2.all_flags())


def test_missing_expected_section_recorded_and_flagged_on_first_present_section():
    doc = base_doc()
    validate.check(doc, ["snapshot", "owed", "gst"])
    assert doc.metrics["missing_sections"] == ["gst"]
    miss = [f for f in doc.all_flags() if f.code == "missing_field"]
    assert len(miss) == 1 and miss[0].section == "snapshot" and "gst" in miss[0].message


def test_missing_sections_on_empty_doc_does_not_crash():
    doc = Doc("k", "T", "B", "2026-12-03")
    validate.check(doc, ["a"])
    assert doc.metrics["missing_sections"] == ["a"]
    assert doc.all_flags() == []


# ---- model text grounding -------------------------------------------------------------------

def test_model_paragraph_with_invented_number_is_flagged():
    doc = para_doc("Your sales were Rs 99,999 [F1].", ["F1"])
    validate.check(doc)
    assert "ungrounded_number" in codes(doc)


def test_check_model_text_accepts_number_in_every_written_form():
    doc = base_doc()
    figs = doc.number_figures()
    for text in ["Sales were Rs 12,34,000 [F1].", "Sales were 1234000 rupees [F1].",
                 "Sales were Rs 1234000.00 [F1].", "Sales were 12,34,000.00 [F1].",
                 "Sales were about 12.34 lakh [F1].", "Stored as 123400000 paise [F1].",
                 "Sales were ₹12,34,000 [F1]."]:
        assert validate.check_model_text(text, ["F1"], figs) == [], text


def test_check_model_text_accepts_devanagari_and_kannada_digits():
    figs = base_doc().number_figures()
    assert validate.check_model_text("बिक्री १२,३४,००० [F1]", ["F1"], figs) == []
    assert validate.check_model_text("ಮಾರಾಟ ೧೨,೩೪,೦೦೦ [F1]", ["F1"], figs) == []


def test_check_model_text_rejects_near_miss_numbers():
    figs = base_doc().number_figures()
    for text in ["Sales were 1234001 [F1].", "Sales were 12,34,00 [F1].", "Sales were 12.35 lakh [F1]."]:
        assert validate.check_model_text(text, ["F1"], figs), text


def test_number_must_come_from_a_cited_figure_not_just_any_figure():
    figs = base_doc().number_figures()
    # 42 is F2's number; the text cites only F1
    assert validate.check_model_text("You have 42 customers [F1].", ["F1"], figs)
    assert validate.check_model_text("You have 42 customers [F2].", ["F2"], figs) == []


def test_percent_and_decimal_figures():
    f = Figure("Share", "71.5%", 71.5, "percent", BOOKS, "F1")
    assert validate.check_model_text("Two customers owe 71.5% of it [F1].", ["F1"], {"F1": f}) == []
    assert validate.check_model_text("Two customers owe 72% of it [F1].", ["F1"], {"F1": f})


def test_digits_without_cites_is_a_problem():
    figs = base_doc().number_figures()
    probs = validate.check_model_text("Sales were Rs 12,34,000.", [], figs)
    assert any("cites no figure" in p for p in probs)


def test_unknown_cite_is_a_problem():
    figs = base_doc().number_figures()
    assert any("F9" in p for p in validate.check_model_text("Sales are steady.", ["F9"], figs))
    assert any("F7" in p for p in validate.check_model_text("Sales are steady [F7].", ["F1"], figs))


def test_short_prose_without_digits_or_cites_is_fine_long_is_not():
    figs = base_doc().number_figures()
    assert validate.check_model_text("Your sales have grown steadily.", [], figs) == []
    long_text = "Sales keep growing. " * 30
    assert len(long_text) > 400
    assert validate.check_model_text(long_text, [], figs) == ["uncited long text"]
    assert validate.check_model_text(long_text, ["F1"], figs) == []


def test_ordinals_years_form_names_and_markers_are_not_numbers():
    figs = base_doc().number_figures()
    text = "Your 1st and 2nd quarter in 2026 look fine; file GSTR-3B [F1] and Form 26AS."
    assert validate.check_model_text(text, ["F1"], figs) == []


def test_uncited_claim_flag_is_used_for_missing_cites():
    doc = para_doc("You have 5 customers.", [])
    validate.check(doc)
    assert "uncited_claim" in codes(doc)


def test_grounded_model_paragraph_adds_no_flag():
    doc = para_doc("Sales were Rs 12,34,000 [F1].", ["F1"])
    validate.check(doc)
    assert "ungrounded_number" not in codes(doc) and "uncited_claim" not in codes(doc)


def test_model_summary_problems_recorded_in_metrics():
    doc = base_doc()
    doc.summary = Para("Sales were 555 [F1].", "model", ["F1"])
    validate.check(doc)
    assert doc.metrics["summary_problems"]
    doc.summary = validate.template_summary(doc)
    validate.check(doc)
    assert "summary_problems" not in doc.metrics


# ---- template summary -----------------------------------------------------------------------

def test_template_summary_uses_only_text_present_in_doc():
    doc = base_doc()
    doc.sections[1].status, doc.sections[1].reason = "insufficient", "No recovery data yet."
    p = validate.template_summary(doc)
    assert p.authored_by == "code" and p.cites == []
    assert "Test Traders" in p.text and "Receivables report" in p.text and "2026-12-03" in p.text
    assert "Sales are steady" in p.text                      # the headline, as given
    assert "Two customers owe most" not in p.text            # insufficient sections do not lend headlines
    assert "Owed to you" in p.text                           # named as still needing data
    # every digit run in the summary is in the doc text (date) or is a section count
    import re
    for run in re.findall(r"\d+", p.text):
        assert run in {"2026", "12", "03", "1", "2"}
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", p.text) if s]
    assert 2 <= len(sentences) <= 5


def test_template_summary_without_sections_or_headlines():
    p = validate.template_summary(Doc("k", "Title", "Biz", "2026-12-03"))
    assert "Biz" in p.text and "Title" in p.text
    p2 = validate.template_summary(Doc("k", "Title", "", "2026-12-03", sections=[Section("a", "A")]))
    assert "________" in p2.text and "Its only section has data." in p2.text


# ---- score ----------------------------------------------------------------------------------

def test_score_fields_on_known_doc():
    doc = base_doc()
    doc.sections[0].blocks.append(Para("Sales were Rs 12,34,000 [F1].", "model", ["F1"]))
    doc.sections[0].blocks.append(Para("Sales were Rs 5 [F1].", "model", ["F1"]))
    doc.sections[1].status, doc.sections[1].reason = "insufficient", "No data."
    # blocks[0] is the FigureRow; add one figure with no provenance
    doc.sections[0].blocks[0].figures.append(Figure("Mystery", "9", 9, "count", None))
    validate.check(doc, ["snapshot", "owed", "gst", "cashflow"])
    s = validate.score(doc, ["snapshot", "owed", "gst", "cashflow"])
    assert s["completeness"] == 0.5
    assert s["sections_total"] == 2 and s["sections_insufficient"] == 1
    assert s["figures_total"] == 5 and s["figures_with_provenance_rate"] == pytest.approx(4 / 5)
    assert s["model_paras"] == 2 and s["model_paras_grounded_rate"] == 0.5
    assert s["flags_total"] == len(doc.all_flags())
    assert s["flags_by_code"]["ungrounded_number"] == 1
    assert s["flags_by_code"]["insufficient_data"] == 1
    assert s["needs_review_sections"] == 2
    for k, v in s.items():
        assert doc.metrics[k] == v                           # also stored into doc.metrics


def test_score_defaults_when_nothing_to_measure():
    doc = Doc("k", "T", "B", "2026-12-03", sections=[Section("a", "A", blocks=[Note("hello")])])
    s = validate.score(doc)
    assert s["completeness"] == 1.0 and s["figures_total"] == 0
    assert s["figures_with_provenance_rate"] == 1.0 and s["model_paras_grounded_rate"] == 1.0
    assert s["flags_by_code"] == {} and s["needs_review_sections"] == 0


# ---- review_required ------------------------------------------------------------------------

def clean_doc() -> Doc:
    doc = Doc("k", "T", "B", "2026-12-03", sections=[
        Section("a", "A", headline="h", blocks=[FigureRow([money("Sales", 123400000, "Rs 12,34,000")])]),
        Section("b", "B", headline="h2", blocks=[FigureRow([money("Other", 500, "Rs 5")])]),
    ])
    doc.number_figures()
    return doc


def test_review_not_required_for_clean_doc():
    doc = clean_doc()
    validate.check(doc)
    assert validate.review_required(doc) is False


def test_review_required_for_ungrounded_model_paragraph():
    doc = clean_doc()
    doc.sections[0].blocks.append(Para("Sales were 777 [F1].", "model", ["F1"]))
    validate.check(doc)
    assert validate.review_required(doc) is True


def test_review_required_when_a_figure_has_no_provenance():
    doc = clean_doc()
    doc.sections[0].blocks[0].figures.append(Figure("Mystery", "9", 9, "count", None))
    doc.number_figures()
    assert validate.review_required(doc) is True


def test_review_required_when_most_sections_insufficient_but_not_at_exactly_half():
    doc = clean_doc()
    doc.sections[1].status = "insufficient"
    assert validate.review_required(doc) is False            # 0.5 is not over the 0.5 limit
    doc.sections[0].status = "insufficient"
    assert validate.review_required(doc) is True


def test_review_required_for_table_mismatch_and_missing_expected_sections():
    doc = clean_doc()
    doc.sections[0].blocks.append(sales_table(total_paise=3))
    validate.check(doc)
    assert validate.review_required(doc) is True
    doc2 = clean_doc()
    validate.check(doc2, ["a", "b", "c"])
    assert validate.review_required(doc2) is True


def test_review_required_does_not_overwrite_stored_metrics():
    doc = clean_doc()
    validate.check(doc, ["a", "b", "c"])
    validate.score(doc, ["a", "b", "c"])
    before = dict(doc.metrics)
    validate.review_required(doc)
    assert doc.metrics == before
