"""
Pure unit tests for backend/docgen/render.py: no database, no network, no model.

Run (from munimai/):  python -m pytest eval/test_docgen_render.py -v
"""

from __future__ import annotations

import io
import json
import unicodedata

import pymupdf
import pytest
from docx import Document
from openpyxl import load_workbook

from backend.docgen import render, validate
from backend.docgen.ir import Cell, Doc, Figure, FigureRow, Note, Para, Provenance, Section, Table

BOOKS = Provenance("books", "ledger_entries 2026-01..2026-11")
DOCP = Provenance("document", "documents#12 p.2", "read")
ASSUMED = Provenance("assumption", "30-day terms assumed", "assumed")
FORMATS = ("pdf", "docx", "xlsx", "json")


def build_doc() -> Doc:
    doc = Doc(
        "receivables_report", "Receivables report", "Mahadev Fabrics & Co.", "2026-12-03", audience="owner",
        disclaimer="Prepared by SaralcreditAI from your books. A draft for your review, not advice.",
        sections=[
            Section("snapshot", "Business snapshot", headline="Sales grew steadily over six months", blocks=[
                FigureRow([Figure("Sales, last 6 months", "Rs 48,25,000", 482500000, "paise", BOOKS),
                           Figure("Customers billed", "42", 42, "count", BOOKS),
                           Figure("Days to get paid", "47 days", 47, "days", BOOKS)]),
                Para("Most of the growth came from repeat customers."),
                Note("Figures cover January to November 2026 only.")]),
            Section("owed", "Money owed to you", status="indicative", reason="Two invoices have no due date.",
                    headline="Two customers owe you most of what is pending", blocks=[
                FigureRow([Figure("Total pending", "Rs 9,60,000", 96000000, "paise", BOOKS),
                           Figure("Expected recovery", "Rs 7,00,000", 70000000, "paise", ASSUMED),
                           Figure("Owner phone", "", None, "text", None),
                           Figure("Bill read from file", "Rs 1,20,000", 12000000, "paise", DOCP)]),
                Table(["Customer", "Invoices", "Pending"],
                      [[Cell("Anand Traders"), Cell("6", 6), Cell("Rs 4,10,000", 41000000)],
                       [Cell("Shree Textiles"), Cell("4", 4), Cell("Rs 2,70,000", 27000000)],
                       [Cell("Others"), Cell("9", 9), Cell("Rs 2,80,000", 28000000)],
                       [Cell("Total"), Cell("19", 19), Cell("Rs 9,60,000", 96000000)]],
                      caption="Pending by customer", sum_col=2, prov=BOOKS),
                Para("Anand Traders and Shree Textiles owe Rs 6,80,000 [F4].", "model", ["F4"])]),
            Section("gst", "GST position", status="insufficient",
                    reason="GST returns for the last 3 months have not been uploaded."),
        ])
    doc.number_figures()
    doc.summary = Para("Sales are Rs 48,25,000 [F1].", "model", ["F1"])
    validate.check(doc, ["snapshot", "owed", "gst", "cashflow"])
    return doc


def multilingual_doc() -> Doc:
    doc = Doc("receivables_report", "ಲೆಕ್ಕ ವರದಿ Report", "ಶ್ರೀ ಗಣೇಶ ಸ್ಟೋರ್ಸ್", "2026-12-03", language="kn",
              disclaimer="ಇದು ಕರಡು. यह एक मसौदा है।",
              sections=[Section("a", "ಸಾರಾಂಶ", headline="ಇದು ಕರಡು ಮಾರಾಟ", blocks=[
                  FigureRow([Figure("ಒಟ್ಟು ಮಾರಾಟ", "Rs 12,34,000", 123400000, "paise", BOOKS)]),
                  Para("यह एक मसौदा है। ಇದು ಕರಡು.")])])
    doc.number_figures()
    return doc


def pdf_text(data: bytes) -> str:
    d = pymupdf.open(stream=data, filetype="pdf")
    # the PDF text layer holds ligature glyphs (fi, ffi); NFKC turns them back into plain letters
    return unicodedata.normalize("NFKC", "\n".join(p.get_text() for p in d))


def docx_text(data: bytes) -> str:
    d = Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                parts.append(c.text)
    for s in d.sections:
        parts.extend(p.text for p in s.footer.paragraphs)
    return "\n".join(parts)


def xlsx_text(data: bytes) -> str:
    wb = load_workbook(io.BytesIO(data))
    parts = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            parts.extend(str(v) for v in row if v is not None)
    return "\n".join(parts)


def all_text(doc: Doc, fmt: str) -> str:
    data, _, _ = render.render(doc, fmt)
    return {"pdf": pdf_text, "docx": docx_text, "xlsx": xlsx_text, "json": lambda b: b.decode("utf-8")}[fmt](data)


# ---- basics ---------------------------------------------------------------------------------

def test_unknown_format_raises():
    with pytest.raises(ValueError):
        render.render(build_doc(), "rtf")
    with pytest.raises(ValueError):
        render.filename(build_doc(), "rtf")


@pytest.mark.parametrize("fmt,mime", [("pdf", "application/pdf"),
                                      ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                                      ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                                      ("json", "application/json")])
def test_render_returns_bytes_mime_and_extension(fmt, mime):
    data, m, ext = render.render(build_doc(), fmt)
    assert isinstance(data, bytes) and len(data) > 200
    assert (m, ext) == (mime, fmt)


def test_filename_is_ascii_dated_and_has_no_business_name():
    doc = build_doc()
    name = render.filename(doc, "pdf")
    assert name == "saralcredit_receivables_report_2026-12-03.pdf"
    assert render.filename(doc, "xlsx").endswith(".xlsx")
    assert name.isascii()
    assert "mahadev" not in name.lower() and "fabrics" not in name.lower()
    odd = Doc("Bank File / v2", "T", "ಶ್ರೀ Store", "2026-12-03")
    assert render.filename(odd, "json") == "saralcredit_bank_file_v2_2026-12-03.json"


# ---- PDF ------------------------------------------------------------------------------------

def test_pdf_reopens_and_shows_title_figures_headlines_and_footer():
    data, _, _ = render.render(build_doc(), "pdf")
    d = pymupdf.open(stream=data, filetype="pdf")
    assert d.page_count >= 1
    text = pdf_text(data)
    for needle in ["Mahadev Fabrics & Co.", "03 December 2026", "For the business owner", "Rs 48,25,000",
                   "Sales grew steadily over six months", "Two customers owe you most of what is pending",
                   "Prepared by SaralcreditAI - draft for your review", "Page 1 of"]:
        assert needle in text, needle
    assert "A draft for your review, not advice." in text.replace("\n", " ")


def test_pdf_labels_model_summary_and_code_summary_differently():
    doc = build_doc()
    flat = lambda: " ".join(pdf_text(render.render(doc, "pdf")[0]).split()).lower()
    assert "ai-written summary, checked against the figures above" in flat()
    doc.summary = validate.template_summary(doc)
    text = flat()
    assert "ai-written summary" not in text
    assert "summary" in text


def test_pdf_shows_provenance_review_appendix_and_source_appendix():
    text = pdf_text(render.render(build_doc(), "pdf")[0])
    assert "from your books" in text and "assumption" in text and "read from an uploaded document" in text
    assert "Needs your review" in text and "Where each figure comes from" in text
    assert "What to do:" in text
    assert "documents#12 p.2" in text                      # source ref in the appendix
    assert "F1" in text and "F7" in text


def test_pdf_omits_review_appendix_when_nothing_to_review():
    doc = Doc("k", "Clean report", "Biz", "2026-12-03", sections=[
        Section("a", "A", headline="All good", blocks=[FigureRow([Figure("Sales", "Rs 5", 500, "paise", BOOKS)])])])
    text = pdf_text(render.render(doc, "pdf")[0])
    assert "Needs your review" not in text and "Where each figure comes from" in text
    assert "APPENDIX A" in text


def test_insufficient_section_shows_its_reason_in_every_format():
    doc = build_doc()
    for fmt in FORMATS:
        text = all_text(doc, fmt)
        assert "GST returns for the last 3 months have not been uploaded." in text.replace("\n", " "), fmt
    assert "NOT ENOUGH DATA" in pdf_text(render.render(doc, "pdf")[0])


def test_blank_owner_value_is_a_visible_blank_in_every_format():
    doc = build_doc()
    for fmt in FORMATS:
        text = all_text(doc, fmt)
        if fmt == "json":
            continue                                       # json keeps the raw empty string
        assert "________" in text, fmt


def test_pdf_blank_business_name_and_empty_cells_render_as_blanks():
    doc = Doc("k", "Report", "", "2026-12-03", sections=[
        Section("a", "A", blocks=[Table(["x", "y"], [[Cell(""), Cell("1", 1)]])])])
    text = pdf_text(render.render(doc, "pdf")[0])
    assert text.count("________") >= 2


def test_pdf_long_document_paginates_without_losing_rows_or_ghost_text():
    rows = [[Cell(f"Customer {i}"), Cell(f"Rs {i + 1},000", (i + 1) * 100000)] for i in range(120)]
    doc = Doc("k", "Long", "Biz", "2026-12-03", sections=[
        Section("a", "A", headline="Long table", blocks=[Table(["Customer", "Amount"], rows, caption="All")])])
    data, _, _ = render.render(doc, "pdf")
    d = pymupdf.open(stream=data, filetype="pdf")
    assert d.page_count >= 3
    text = "\n".join(p.get_text() for p in d)
    assert "Customer 0" in text and "Customer 119" in text
    for page in d:
        assert all(blk[3] <= page.rect.height for blk in page.get_text("blocks"))


def test_kannada_and_hindi_survive_in_pdf_with_their_fonts():
    data, _, _ = render.render(multilingual_doc(), "pdf")
    d = pymupdf.open(stream=data, filetype="pdf")
    text = pdf_text(data)
    # simple words extract exactly; conjunct-heavy words come back as glyph pieces, so also check the script
    assert "ಕರಡು" in text and "मसौदा" in text
    assert any("ಀ" <= ch <= "೿" for ch in text)
    assert any("ऀ" <= ch <= "ॿ" for ch in text)
    fonts = " ".join(f[3] for p in d for f in p.get_fonts())
    assert "Noto Sans Kannada" in fonts and "Noto Sans Devanagari" in fonts
    assert "Rs 12,34,000" in text


# ---- DOCX -----------------------------------------------------------------------------------

def test_docx_reopens_with_real_headings_and_figure_text():
    data, _, _ = render.render(build_doc(), "docx")
    d = Document(io.BytesIO(data))
    heads = [(p.style.name, p.text) for p in d.paragraphs if p.style.name.startswith(("Heading", "Title"))]
    names = {s for s, _ in heads}
    assert "Title" in names and "Heading 1" in names
    texts = [t for _, t in heads]
    assert "Mahadev Fabrics & Co." in texts and "Business snapshot" in texts
    assert "Needs your review" in texts and "Where each figure comes from" in texts
    text = docx_text(data)
    assert "Rs 48,25,000" in text and "Sales grew steadily over six months" in text
    assert "AI-written summary, checked against the figures above" in text
    assert "Prepared by SaralcreditAI - draft for your review" in text
    assert "from your books" in text and "F1" in text


def test_docx_tables_have_shaded_headers_and_tiles_are_two_columns():
    d = Document(io.BytesIO(render.render(build_doc(), "docx")[0]))
    tile_tables = [t for t in d.tables if len(t.columns) == 2]
    assert tile_tables, "figure tiles are a 2-column table"
    data_table = next(t for t in d.tables if t.rows[0].cells[0].text == "Customer")
    assert len(data_table.rows) == 5
    assert 'w:fill=' in data_table.rows[0].cells[0]._tc.xml
    assert data_table.rows[4].cells[2].text == "Rs 9,60,000"


def test_docx_complex_script_runs_name_noto_fonts():
    data, _, _ = render.render(multilingual_doc(), "docx")
    d = Document(io.BytesIO(data))
    xml = d.element.xml
    assert 'w:cs="Noto Sans Kannada"' in xml and 'w:cs="Noto Sans Devanagari"' in xml
    text = docx_text(data)
    assert "ಇದು ಕರಡು" in text and "मसौदा" in text


# ---- XLSX -----------------------------------------------------------------------------------

def test_xlsx_sheets_numbers_and_names():
    data, _, _ = render.render(build_doc(), "xlsx")
    wb = load_workbook(io.BytesIO(data))
    names = wb.sheetnames
    assert names[0] == "Summary" and "Needs review" in names and "Sources" in names
    assert len(names) == len(set(n.lower() for n in names))
    assert all(len(n) <= 31 for n in names)
    assert len(names) == 4                                  # Summary + one table + Needs review + Sources
    summ = wb["Summary"]
    rows = list(summ.iter_rows(values_only=True))
    hdr = next(i for i, r in enumerate(rows) if r and r[0] == "Ref")
    first = rows[hdr + 1]
    assert first[0] == "F1" and first[3] == 4825000 and isinstance(first[3], (int, float))   # paise -> rupees
    assert first[5] == "Rs 48,25,000" and first[6] == "from your books"
    cust = next(r for r in rows[hdr + 1:] if r[2] == "Customers billed")
    assert cust[3] == 42 and cust[4] == "count"
    assert summ.freeze_panes == "A7"
    tws = wb[names[1]]
    trows = list(tws.iter_rows(values_only=True))
    assert trows[2][:3] == ("Customer", "Invoices", "Pending")
    assert trows[3][2] == 410000 and trows[3][1] == 6        # numbers, not strings
    assert trows[6][2] == 960000
    assert "0.00" in tws["C4"].number_format and "##" in tws["C4"].number_format
    assert tws.freeze_panes == "A4"
    assert wb["Needs review"].freeze_panes == "A2" and wb["Sources"].freeze_panes == "A2"
    assert any("assumption" in str(r) for r in wb["Needs review"].iter_rows(values_only=True))


def test_xlsx_sheet_names_are_sanitised_truncated_and_unique():
    tb = lambda: Table(["a", "b"], [[Cell("x"), Cell("1", 1)]])
    doc = Doc("k", "T", "B", "2026-12-03", sections=[
        Section("s1", "A very long section title that goes well past thirty one characters: /?*[]", blocks=[tb(), tb()]),
        Section("s2", "A very long section title that goes well past thirty one characters: /?*[]", blocks=[tb()]),
        Section("s3", "Summary", blocks=[tb()])])
    wb = load_workbook(io.BytesIO(render.render(doc, "xlsx")[0]))
    names = wb.sheetnames
    assert len(names) == len(set(n.lower() for n in names))
    assert all(len(n) <= 31 for n in names)
    assert not any(c in n for n in names for c in "[]:*?/\\")
    assert len(names) == 7                                   # Summary, 4 table sheets, Needs review, Sources


def test_xlsx_money_and_blank_cells():
    doc = build_doc()
    wb = load_workbook(io.BytesIO(render.render(doc, "xlsx")[0]))
    rows = list(wb["Summary"].iter_rows(values_only=True))
    blank = next(r for r in rows if r[2] == "Owner phone")
    assert blank[3] is None and blank[5] == "________"
    assert next(r for r in rows if r[2] == "Total pending")[3] == 960000
    assert next(r for r in rows if r[2] == "Days to get paid")[3] == 47


# ---- JSON -----------------------------------------------------------------------------------

def test_json_has_schema_and_round_trips_through_from_dict():
    doc = build_doc()
    data, mime, ext = render.render(doc, "json")
    payload = json.loads(data.decode("utf-8"))
    assert payload["schema"] == "saralcredit.doc/1" and list(payload)[0] == "schema"
    payload.pop("schema")
    back = Doc.from_dict(payload)
    assert back.to_dict() == doc.to_dict()
    assert "ಕ" in render.render(multilingual_doc(), "json")[0].decode("utf-8")   # ensure_ascii=False


# ---- consistency across formats -------------------------------------------------------------

@pytest.mark.parametrize("fmt", FORMATS)
def test_same_figure_text_appears_in_every_format(fmt):
    doc = build_doc()
    text = all_text(doc, fmt).replace("\n", " ")
    for f in doc.figures():
        if f.text:
            assert f.text in text, (fmt, f.fid, f.text)
        assert f.label in text, (fmt, f.label)


def test_rendering_does_not_change_the_document_content():
    doc = build_doc()
    before = doc.to_dict()
    for fmt in FORMATS:
        render.render(doc, fmt)
    assert doc.to_dict() == before


def test_every_format_works_for_bank_audience_and_empty_doc():
    doc = build_doc()
    doc.audience = "bank"
    assert "For the bank officer" in pdf_text(render.render(doc, "pdf")[0])
    empty = Doc("k", "Empty", "Biz", "2026-12-03")
    for fmt in FORMATS:
        data, _, _ = render.render(empty, fmt)
        assert len(data) > 100
