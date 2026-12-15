"""
Render one Doc to PDF, DOCX, XLSX or JSON. All four are produced from the same Doc and show the same figures.

- PDF  : PyMuPDF Story (HTML subset) via backend/pdfdoc.py helpers (t(), stamp_footer(), fonts).
- DOCX : python-docx. Real Heading styles, editable tables. Kannada / Devanagari runs are tagged with the
         "Noto Sans Kannada" / "Noto Sans Devanagari" complex-script font by name. LIMITATION: Word does not
         embed these fonts here, so the reader's machine needs them installed; otherwise Word falls back to
         whatever font it has for that script.
- XLSX : openpyxl. Money is written as rupees (paise / 100), as a number with an Indian grouping format.
- JSON : doc.to_dict() plus a top-level "schema" tag.

Rendering never changes the document's content. It does assign figure ids (Doc.number_figures()).
"""

from __future__ import annotations

import io
import json
import re
import zlib
from datetime import date

import pymupdf

from ..pdfdoc import CSS as _PDF_BASE_CSS
from ..pdfdoc import FONT_DIR, stamp_footer, t
from .ir import Doc, Figure, FigureRow, Note, Para, Section, Table

SCHEMA = "saralcredit.doc/1"
FOOTER = "Prepared by SaralcreditAI - draft for your review"
BLANK = "________"

_MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
}

AI_LABEL = "AI-written summary, checked against the figures above"

ACTIONS = {
    "missing_field": "Fill in the blank, or give us the missing detail.",
    "insufficient_data": "Add more records so this section can be completed. Nothing here has been guessed.",
    "arithmetic_mismatch": "Check this table: its total does not match its rows. Do not share it until it is corrected.",
    "ungrounded_number": "A number in the AI-written text does not match your figures. Ignore that sentence or ask for it to be rewritten.",
    "uncited_claim": "The AI-written text does not point to the figures behind it. Treat it as unchecked.",
    "no_consent": "This section needs your consent. Give consent if you want it included.",
    "assumption_used": "This rests on an assumption, not on your data. Confirm it or replace it with a real figure.",
    "needs_owner_input": "Please supply or confirm the details marked for you.",
}
CODE_LABEL = {
    "missing_field": "Missing detail",
    "insufficient_data": "Not enough data",
    "arithmetic_mismatch": "Total does not add up",
    "ungrounded_number": "Unchecked number",
    "uncited_claim": "Unchecked claim",
    "no_consent": "Consent needed",
    "assumption_used": "Assumption",
    "needs_owner_input": "Your input needed",
}
AUDIENCE_LABEL = {"owner": "For the business owner", "bank": "For the bank officer", "advisor": "For the advisor"}
STATUS_LABEL = {"verified": "VERIFIED", "indicative": "INDICATIVE", "insufficient": "NOT ENOUGH DATA"}


# ---------------------------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------------------------

_OWNER_ACCENTS = ["#E8590C", "#2563EB", "#15803D", "#7C3AED"]
_INK = "#16183A"


def _mix(hex_a: str, hex_b: str, w: float) -> str:
    """w of hex_a over hex_b."""
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a[i] * w + b[i] * (1 - w)):02X}" for i in range(3))


def _palette(doc: Doc) -> dict:
    if doc.audience == "bank":
        accent = "#4338CA"
    elif doc.audience == "advisor":
        accent = "#BE185D"
    else:
        accent = _OWNER_ACCENTS[zlib.crc32(doc.kind.encode("utf-8")) % len(_OWNER_ACCENTS)]
    return {"ink": _INK, "accent": accent, "tint": _mix(accent, "#FFFFFF", 0.09), "line": _mix(accent, "#FFFFFF", 0.22),
            "muted": "#5A5F7A"}


def _blank(text) -> str:
    s = "" if text is None else str(text)
    return s if s.strip() else BLANK


def _nice_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d %B %Y")
    except (ValueError, TypeError):
        return iso or BLANK


def _is_money(c) -> bool:
    return c.value is not None and bool(re.match(r"^\s*-?\s*(Rs\b|₹|INR\b)", c.text or "", re.I))


def _is_total_row(tb: Table, i: int) -> bool:
    return tb.sum_col is not None and i == len(tb.rows) - 1


def _review_items(doc: Doc) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """[(section title, [(code label, message, action)])]; insufficient sections appear even if never flagged."""
    out = []
    summ = doc.metrics.get("summary_problems") or []
    if summ:
        out.append(("Executive summary", [(CODE_LABEL["uncited_claim"], m, ACTIONS["uncited_claim"]) for m in summ]))
    for s in doc.sections:
        items = [(CODE_LABEL.get(f.code, f.code), f.message, ACTIONS.get(f.code, "Please review this item."))
                 for f in s.flags]
        if s.status == "insufficient" and not any(f.code == "insufficient_data" for f in s.flags):
            items.insert(0, (CODE_LABEL["insufficient_data"], s.reason or "Not enough data for this section.",
                             ACTIONS["insufficient_data"]))
        if items:
            out.append((s.title, items))
    return out


def _fig_sections(doc: Doc) -> list[tuple[Section, Figure]]:
    return [(s, f) for s in doc.sections for b in s.blocks if isinstance(b, FigureRow) for f in b.figures]


def _cites_text(p: Para) -> str:
    return ", ".join(p.cites)


def filename(doc: Doc, fmt: str) -> str:
    """ASCII, no business name, no PII: saralcredit_<kind>_<date>.<ext>."""
    if fmt not in _MIME:
        raise ValueError(f"unsupported format {fmt!r}")
    kind = re.sub(r"[^a-z0-9]+", "_", (doc.kind or "document").lower()).strip("_") or "document"
    day = re.sub(r"[^0-9-]", "", doc.generated_on or "") or "undated"
    return f"saralcredit_{kind}_{day}.{fmt}"


def render(doc: Doc, fmt: str) -> tuple[bytes, str, str]:
    """(bytes, mime, extension). fmt is one of pdf, docx, xlsx, json."""
    fmt = (fmt or "").lower()
    if fmt not in _MIME:
        raise ValueError(f"unsupported format {fmt!r}; use one of {sorted(_MIME)}")
    doc.number_figures()
    data = {"pdf": _pdf, "docx": _docx, "xlsx": _xlsx, "json": _json}[fmt](doc)
    return data, _MIME[fmt], fmt


# ---------------------------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------------------------

def _json(doc: Doc) -> bytes:
    payload = {"schema": SCHEMA, **doc.to_dict()}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


# ---------------------------------------------------------------------------------------------
# PDF
#
# PyMuPDF's Story repeats a block's background colour on the following page when a story spans pages
# (a ghost rectangle). So the document is flowed block by block: each block is its own small Story placed
# into the space left on the page, and a block that does not fit moves whole to the next page. Only blocks
# taller than a page (long tables, long paragraphs) span pages, and those carry no background colour.
# ---------------------------------------------------------------------------------------------

_FACES = _PDF_BASE_CSS.split("body{", 1)[0]
_LEFT, _RIGHT, _TOP, _BOTTOM = 46.0, 549.0, 48.0, 784.0
_PAGE_W = _RIGHT - _LEFT


def _css(p: dict) -> str:
    return _FACES + f"""
body{{font-family:NS;font-size:10pt;color:{p['ink']};line-height:1.5;margin:0;padding:0;}}
.kn{{font-family:NK;}} .hi{{font-family:ND;}}
p{{margin:0 0 5pt 0;}}
"""


def _band_png(c1: str, c2: str, w: int = 600, h: int = 4) -> bytes:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    row = bytearray()
    for x in range(w):
        f = x / (w - 1)
        row += bytes(round(a[i] + (b[i] - a[i]) * f) for i in range(3))
    return pymupdf.Pixmap(pymupdf.csRGB, w, h, bytes(row) * h, False).tobytes("png")


def _chip(text: str, bg: str, fg: str) -> str:
    return (f"<span style='background-color:{bg};color:{fg};font-size:7.5pt;font-weight:bold;'>"
            f"&nbsp;&nbsp;{t(text)}&nbsp;&nbsp;</span>")


_STATUS_CHIP = {
    "verified": ("#DCFCE7", "#14532D"),
    "indicative": ("#FEF3C7", "#78350F"),
    "insufficient": ("#FFE4E6", "#9F1239"),
}


def _tile(f: Figure, p: dict, pct: int) -> str:
    val = _blank(f.text)
    size = 16 if len(val) <= 14 else (12.5 if len(val) <= 26 else 10.5)
    src = t(f.prov.label()) if f.prov else "<span style='color:#9F1239;'>no source recorded</span>"
    if f.prov and f.prov.kind in ("assumption", "unofficial_web"):
        src = f"<span style='color:#B45309;font-weight:bold;'>{src}</span>"
    vcol = "#B45309" if not (f.text or "").strip() else p["ink"]
    return (f"<td style='width:{pct}%;background-color:{p['tint']};padding:9pt 10pt 8pt 10pt;"
            f"border:4pt solid #FFFFFF;vertical-align:top;'>"
            f"<div style='font-size:7.5pt;color:{p['muted']};'>{t(f.label.upper())}</div>"
            f"<div style='font-size:{size}pt;font-weight:bold;color:{vcol};margin:2pt 0 3pt 0;'>{t(val)}</div>"
            f"<div style='font-size:7.5pt;color:{p['muted']};'>{t(f.fid)} &middot; {src}</div></td>")


def _tile_rows(row: FigureRow, p: dict) -> list[str]:
    figs = row.figures
    n = len(figs)
    if not n:
        return []
    cols = n if n <= 3 else (2 if n == 4 else 3)
    pct = int(100 / cols)
    out = []
    for i in range(0, n, cols):
        chunk = figs[i:i + cols]
        cells = "".join(_tile(f, p, pct) for f in chunk)
        cells += "".join(f"<td style='width:{pct}%;border:4pt solid #FFFFFF;'></td>" for _ in range(cols - len(chunk)))
        out.append(f"<table style='width:{_PAGE_W + 8:.0f}pt;margin-left:-4pt;border-collapse:collapse;'><tr>{cells}</tr></table>")
    return out


def _pdf_table(tb: Table, p: dict) -> str:
    ths = ""
    for j, h in enumerate(tb.headers):
        right = any(r[j].value is not None for r in tb.rows if j < len(r))
        ths += (f"<td style='padding:4pt 6pt 4pt 6pt;border-bottom:1.5pt solid {p['accent']};font-size:7.5pt;"
                f"font-weight:bold;color:{p['accent']};text-align:{'right' if right else 'left'};'>{t(h.upper())}</td>")
    rows = ""
    for i, r in enumerate(tb.rows):
        total = _is_total_row(tb, i)
        cells = ""
        for c in r:
            right = c.value is not None
            style = (f"padding:{'2.5pt' if len(tb.rows) > 10 else '5pt'} 6pt;border-bottom:0.5pt solid {p['line']};font-size:{'8.8pt' if len(tb.rows) > 10 else '9.5pt'};vertical-align:top;"
                     f"text-align:{'right' if right else 'left'};")
            if total:
                style += f"font-weight:bold;border-top:1pt solid {p['accent']};"
                if len(tb.rows) <= 14:
                    style += f"background-color:{p['tint']};"
            cells += f"<td style='{style}'>{t(_blank(c.text))}</td>"
        rows += f"<tr>{cells}</tr>"
    cap = f"<div style='font-size:9pt;font-weight:bold;margin:0 0 2pt 0;'>{t(tb.caption)}</div>" if tb.caption else ""
    src = ""
    if tb.prov:
        src = (f"<div style='font-size:7.5pt;color:{p['muted']};margin:2pt 0 0 0;'>Source: {t(tb.prov.label())}"
               f" &mdash; {t(tb.prov.ref)}</div>")
    return f"{cap}<table style='width:100%;border-collapse:collapse;'><tr>{ths}</tr>{rows}</table>{src}"


def _table_height(html: str) -> float:
    """Rough height in points of a rendered table: a one-line row is about 16pt, and each ~55 characters of the longest wrapped cell adds a line."""
    h = 0.0
    for row in html.split("<tr>")[1:]:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S)
        longest = max((len(re.sub(r"<[^>]+>", "", c)) for c in cells), default=0)
        h += 16 + 11 * max(0, (longest - 1) // 45)
    return h + 20      # caption and source line


def _pdf_block(b, p: dict) -> list[tuple[str, dict]]:
    if isinstance(b, FigureRow):
        return [(h, {"gap": 0}) for h in _tile_rows(b, p)]
    if isinstance(b, Table):
        return [(_pdf_table(b, p), {"gap": 8, "keep": len(b.rows) <= 14})]
    if isinstance(b, Note):
        warn = b.kind == "warning"
        bar, bg = ("#D97706", "#FEF3C7") if warn else (p["accent"], p["tint"])
        lead = "<b>Please check: </b>" if warn else ""
        return [(f"<div style='border-left:3pt solid {bar};background-color:{bg};padding:6pt 10pt;"
                 f"font-size:9.5pt;'>{lead}{t(b.text)}</div>", {"gap": 6})]
    if isinstance(b, Para):
        tag = ""
        if b.authored_by == "model":
            c = f" ({t(_cites_text(b))})" if b.cites else ""
            tag = f"<div style='font-size:7.5pt;color:{p['muted']};'>AI-written, checked against the figures{c}</div>"
        return [(f"<p style='margin:0;'>{t(b.text)}</p>{tag}", {"gap": 6, "keep": len(b.text) < 700})]
    return []


def _pdf_section(s: Section, p: dict) -> list[tuple[str, dict]]:
    head = ""
    if s.headline:
        head += f"<div style='font-size:8pt;font-weight:bold;color:{p['accent']};'>{t(s.title.upper())}</div>"
    head += (f"<div style='font-size:17pt;font-weight:bold;line-height:1.2;color:{p['ink']};'>"
             f"{t(s.headline or s.title)}</div>")
    head = f"<div style='border-left:4pt solid {p['accent']};padding:1pt 0 1pt 10pt;'>{head}</div>"

    needs = bool(s.flags) and s.status != "insufficient"
    status = ""
    if s.status == "insufficient":
        status = (f"<div style='border-left:3pt solid #E11D48;background-color:#FFF1F2;padding:7pt 10pt;'>"
                  f"{_chip(STATUS_LABEL['insufficient'], '#FFE4E6', '#9F1239')} "
                  f"<span style='font-size:9.5pt;'>{t(s.reason or 'There is not enough data for this section yet.')}</span>"
                  f"<div style='font-size:8pt;color:{p['muted']};margin-top:3pt;'>Nothing here has been guessed.</div></div>")
    elif s.status != "verified" or needs:
        bg, fg = _STATUS_CHIP.get(s.status, ("#FEF3C7", "#78350F"))
        chip = _chip(STATUS_LABEL.get(s.status, s.status.upper()), bg, fg) if s.status != "verified" else ""
        extra = _chip("NEEDS REVIEW - SEE APPENDIX", "#FEF3C7", "#78350F") if needs else ""
        reason = f"<span style='font-size:9pt;color:{p['muted']};'> {t(s.reason)}</span>" if s.reason else ""
        status = f"<div>{chip} {extra}{reason}</div>"

    blocks = [x for b in s.blocks for x in _pdf_block(b, p)]
    first = head + (f"<div style='height:5pt;'></div>{status}" if status else "")
    # a heading must never be left alone at the foot of a page: when the first block is a table that is kept whole,
    # require room for the whole table (about 21pt a row plus its header) before the section starts on this page
    need = 150
    if blocks and blocks[0][1].get("keep") and "<table" in blocks[0][0]:
        need = max(150, min(520, 60 + _table_height(blocks[0][0])))
    chunks = [(first, {"gap": 24, "min_space": need if blocks else 60})]
    if blocks:
        chunks.extend(blocks)
        # the first block follows the head with a small gap
        chunks[1] = (chunks[1][0], {**chunks[1][1], "gap": 8})
    return chunks


def _pdf_title(doc: Doc, p: dict) -> list[tuple[str, dict]]:
    h = (f"<img src='band.png' width='{int(_PAGE_W)}' height='7'>"
         f"<div style='font-size:8pt;font-weight:bold;color:{p['accent']};margin-top:12pt;'>{t(doc.title.upper())}</div>"
         f"<div style='font-size:27pt;font-weight:bold;line-height:1.15;margin:2pt 0 4pt 0;'>{t(_blank(doc.business_name))}</div>"
         f"<div style='font-size:9.5pt;color:{p['muted']};'>{t(_nice_date(doc.generated_on))} &nbsp;&middot;&nbsp; "
         f"{t(AUDIENCE_LABEL.get(doc.audience, doc.audience))}</div>")
    out = [(h, {"gap": 0})]
    if doc.disclaimer.strip():
        out.append((f"<div style='border-left:2pt solid {p['line']};padding:2pt 0 2pt 9pt;font-size:8.5pt;"
                    f"color:{p['muted']};'>{t(doc.disclaimer)}</div>", {"gap": 12}))
    if doc.summary is not None and doc.summary.text.strip():
        model = doc.summary.authored_by == "model"
        label = AI_LABEL if model else "Summary"
        out.append((f"<div style='background-color:{p['tint']};border-top:2pt solid {p['accent']};padding:10pt 12pt 8pt 12pt;'>"
                    f"<div style='font-size:7.5pt;font-weight:bold;color:{p['accent']};'>{t(label.upper())}</div>"
                    f"<div style='font-size:11pt;line-height:1.55;margin-top:3pt;'>{t(doc.summary.text)}</div></div>",
                    {"gap": 14}))
    return out


def _pdf_appendices(doc: Doc, p: dict) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []

    def title(letter, text, gap=30):
        return (f"<div style='font-size:8pt;font-weight:bold;color:{p['accent']};'>APPENDIX {letter}</div>"
                f"<div style='font-size:16pt;font-weight:bold;'>{t(text)}</div>", {"gap": gap, "min_space": 120})

    items = _review_items(doc)
    if items:
        out.append(title("A", "Needs your review"))
        for ttl, its in items:
            rows = "".join(
                f"<tr><td style='width:110pt;padding:5pt 8pt 5pt 0;border-bottom:0.5pt solid {p['line']};font-size:7.5pt;"
                f"font-weight:bold;color:#9A3412;vertical-align:top;'>{t(lbl.upper())}</td>"
                f"<td style='padding:5pt 0;border-bottom:0.5pt solid {p['line']};font-size:9pt;vertical-align:top;'>"
                f"{t(msg)}<div style='color:{p['muted']};font-size:8.5pt;'>What to do: {t(act)}</div></td></tr>"
                for lbl, msg, act in its)
            out.append((f"<div style='font-size:10.5pt;font-weight:bold;margin-bottom:2pt;'>{t(ttl)}</div>"
                        f"<table style='width:100%;border-collapse:collapse;'>{rows}</table>", {"gap": 12, "min_space": 90}))
    figs = _fig_sections(doc)
    out.append(title("B" if items else "A", "Where each figure comes from"))
    if not figs:
        out.append((f"<p style='margin:0;color:{p['muted']};'>This document has no figures.</p>", {"gap": 6}))
    else:
        hd = "".join(f"<td style='{'width:%dpt;' % w if w else ''}padding:4pt 5pt;border-bottom:1.5pt solid {p['accent']};font-size:7.5pt;"
                     f"font-weight:bold;color:{p['accent']};'>{h}</td>"
                     for h, w in (("REF", 22), ("FIGURE", 110), ("VALUE", 78), ("SOURCE", 92), ("WHERE FROM", 0)))
        body = ""
        for _, f in figs:
            src = f.prov.label() if f.prov else "no source recorded"
            ref = f"{f.prov.ref} ({f.prov.method})" if f.prov else ""
            cs = f"padding:4pt 5pt;border-bottom:0.5pt solid {p['line']};font-size:8.5pt;vertical-align:top;"
            body += (f"<tr><td style='{cs}font-weight:bold;'>{t(f.fid)}</td><td style='{cs}'>{t(f.label)}</td>"
                     f"<td style='{cs}'>{t(_blank(f.text))}</td><td style='{cs}'>{t(src)}</td>"
                     f"<td style='{cs}color:{p['muted']};'>{t(ref)}</td></tr>")
        out.append((f"<table style='width:100%;border-collapse:collapse;'><tr>{hd}</tr>{body}</table>",
                    {"gap": 8, "keep": len(figs) <= 12}))
    return out


class _Flow:
    """Places HTML blocks onto A4 pages one after another."""

    def __init__(self, css: str, archive) -> None:
        self.css, self.archive = css, archive
        self.buf = io.BytesIO()
        self.writer = pymupdf.DocumentWriter(self.buf)
        self.media = pymupdf.paper_rect("a4")
        self.dev = None
        self.y = _TOP

    def _story(self, html: str):
        return pymupdf.Story(html=f"<html><body>{html}</body></html>", user_css=self.css, archive=self.archive)

    def _new_page(self) -> None:
        if self.dev is not None:
            self.writer.end_page()
        self.dev = self.writer.begin_page(self.media)
        self.y = _TOP

    def add(self, html: str, gap: float = 0, keep: bool = True, min_space: float = 0) -> None:
        if self.dev is None:
            self._new_page()
        at_top = self.y <= _TOP + 0.5
        if not at_top and _BOTTOM - (self.y + gap) < min_space:
            self._new_page()
            at_top = True
        y = self.y + (0 if at_top else gap)
        story = self._story(html)
        more, filled = story.place(pymupdf.Rect(_LEFT, y, _RIGHT, _BOTTOM))
        if more and keep and not at_top:
            self._new_page()                       # does not fit in what is left: start on a fresh page
            story = self._story(html)
            more, filled = story.place(pymupdf.Rect(_LEFT, _TOP, _RIGHT, _BOTTOM))
        story.draw(self.dev)
        self.y = max(self.y, filled[3])
        while more:                                # taller than a page: continue on following pages
            self._new_page()
            more, filled = story.place(pymupdf.Rect(_LEFT, _TOP, _RIGHT, _BOTTOM))
            story.draw(self.dev)
            self.y = filled[3]

    def close(self) -> bytes:
        if self.dev is not None:
            self.writer.end_page()
        self.writer.close()
        return self.buf.getvalue()


def _decorate(pdf: bytes, p: dict) -> bytes:
    """A thin accent line at the top of every page after the first (the first has the gradient band)."""
    d = pymupdf.open(stream=pdf, filetype="pdf")
    rgb = tuple(int(p["accent"][i:i + 2], 16) / 255 for i in (1, 3, 5))
    for i, page in enumerate(d):
        if i > 0:
            page.draw_rect(pymupdf.Rect(_LEFT, 30, _RIGHT, 32), color=None, fill=rgb)
    out = d.tobytes()
    d.close()
    return out


def _pdf(doc: Doc) -> bytes:
    p = _palette(doc)
    arch = pymupdf.Archive()
    arch.add(pymupdf.Archive(str(FONT_DIR)))
    arch.add(_band_png(p["accent"], _mix(p["accent"], "#FFFFFF", 0.35)), "band.png")
    flow = _Flow(_css(p), arch)
    chunks = _pdf_title(doc, p)
    for s in doc.sections:
        chunks.extend(_pdf_section(s, p))
    chunks.extend(_pdf_appendices(doc, p))
    for html, opt in chunks:
        flow.add(html, **opt)
    return stamp_footer(_decorate(flow.close(), p), FOOTER)


# ---------------------------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------------------------

_RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow",
              "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern",
              "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs",
              "em", "lang", "eastAsianLayout", "specVanish", "oMath"]
_SCRIPT_RE = re.compile("([ಀ-೿]+|[ऀ-ॿ]+)")


def _docx(doc: Doc) -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    p = _palette(doc)

    def rgb(h: str) -> RGBColor:
        return RGBColor(int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))

    d = Document()
    d.core_properties.title = f"{doc.title}"
    d.core_properties.author = "SaralcreditAI"
    sec0 = d.sections[0]
    sec0.left_margin = sec0.right_margin = Pt(54)

    normal = d.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    for name, size, col in (("Title", 26, p["ink"]), ("Heading 1", 17, p["ink"]), ("Heading 2", 13, p["accent"]),
                            ("Heading 3", 11, p["ink"])):
        st = d.styles[name]
        st.font.name = "Calibri"
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = rgb(col)

    def style_run(run, text_kind, size=None, bold=False, italic=False, color=None):
        run.bold = bold
        run.italic = italic
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = rgb(color)
        rPr = run._r.get_or_add_rPr()
        rf = rPr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rPr.insert(0, rf)
        if text_kind in ("kn", "hi"):
            name = "Noto Sans Kannada" if text_kind == "kn" else "Noto Sans Devanagari"
            for a in ("w:ascii", "w:hAnsi", "w:cs"):
                rf.set(qn(a), name)
            if bold:
                rPr.append(OxmlElement("w:bCs"))
            if size:
                szcs = OxmlElement("w:szCs")
                szcs.set(qn("w:val"), str(int(size * 2)))
                rPr.append(szcs)
            lang = OxmlElement("w:lang")
            lang.set(qn("w:bidi"), "kn-IN" if text_kind == "kn" else "hi-IN")
            rPr.append(lang)
        else:
            for a in ("w:ascii", "w:hAnsi"):
                rf.set(qn(a), "Calibri")
        # Word is strict about the order of run properties
        kids = sorted(list(rPr), key=lambda e: _RPR_ORDER.index(e.tag.split("}")[1]) if e.tag.split("}")[1] in _RPR_ORDER else 99)
        for k in kids:
            rPr.remove(k)
        for k in kids:
            rPr.append(k)

    def add_text(par, text, **kw):
        for piece in _SCRIPT_RE.split(text or ""):
            if not piece:
                continue
            kind = "kn" if "ಀ" <= piece[0] <= "೿" else ("hi" if "ऀ" <= piece[0] <= "ॿ" else "en")
            style_run(par.add_run(piece), kind, **kw)
        return par

    def shade(cell, hexcolor: str):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexcolor.lstrip("#"))
        tcPr.append(shd)

    def para_shade(par, hexcolor: str):
        pPr = par._p.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexcolor.lstrip("#"))
        pPr.append(shd)

    def heading(text, level):
        h = d.add_heading(level=level)
        add_text(h, text, bold=True, color={0: p["ink"], 1: p["ink"], 2: p["accent"], 3: p["ink"]}[level],
                 size={0: 26, 1: 17, 2: 13, 3: 11}[level])
        return h

    def cell_text(cell, text, **kw):
        par = cell.paragraphs[0]
        align = kw.pop("align", None)
        add_text(par, text, **kw)
        if align == "right":
            par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        return par

    # title block
    heading(_blank(doc.business_name), 0)
    mp = d.add_paragraph()
    add_text(mp, doc.title, bold=True, size=12, color=p["accent"])
    mp2 = d.add_paragraph()
    add_text(mp2, f"{_nice_date(doc.generated_on)}  |  {AUDIENCE_LABEL.get(doc.audience, doc.audience)}", size=9.5, color=p["muted"])
    if doc.disclaimer.strip():
        dp = d.add_paragraph()
        add_text(dp, doc.disclaimer, italic=True, size=9, color=p["muted"])
    if doc.summary is not None and doc.summary.text.strip():
        heading("Executive summary", 2)
        if doc.summary.authored_by == "model":
            lp = d.add_paragraph()
            add_text(lp, AI_LABEL, italic=True, size=8.5, color=p["muted"])
        sp = d.add_paragraph()
        add_text(sp, doc.summary.text, size=11)
        para_shade(sp, p["tint"])

    for s in doc.sections:
        heading(s.title, 1)
        if s.headline:
            hp = d.add_paragraph()
            add_text(hp, s.headline, bold=True, size=14, color=p["accent"])
        if s.status != "verified" or s.flags:
            lp = d.add_paragraph()
            label = STATUS_LABEL.get(s.status, s.status.upper()) if s.status != "verified" else "NEEDS REVIEW"
            add_text(lp, label + ("  " if s.reason else ""), bold=True, size=9,
                     color="#9F1239" if s.status == "insufficient" else "#92400E")
            if s.reason:
                add_text(lp, s.reason, size=10)
            if s.status == "insufficient":
                add_text(lp, "  Nothing here has been guessed.", italic=True, size=9, color=p["muted"])
        for b in s.blocks:
            if isinstance(b, FigureRow):
                figs = b.figures
                if not figs:
                    continue
                rows = (len(figs) + 1) // 2
                tbl = d.add_table(rows=rows, cols=2)
                tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                tbl.style = "Table Grid"
                for i, f in enumerate(figs):
                    c = tbl.cell(i // 2, i % 2)
                    shade(c, p["tint"])
                    cell_text(c, f.label, size=8.5, color=p["muted"])
                    vp = c.add_paragraph()
                    add_text(vp, _blank(f.text), bold=True, size=15, color=p["ink"])
                    pp = c.add_paragraph()
                    src = f.prov.label() if f.prov else "no source recorded"
                    add_text(pp, f"{f.fid} - {src}", size=8, color="#6B7280")
                d.add_paragraph()
            elif isinstance(b, Table):
                if b.caption:
                    cp = d.add_paragraph()
                    add_text(cp, b.caption, bold=True, size=10)
                tbl = d.add_table(rows=1 + len(b.rows), cols=max(1, len(b.headers)))
                tbl.style = "Table Grid"
                for j, hd in enumerate(b.headers):
                    c = tbl.cell(0, j)
                    shade(c, p["accent"])
                    cell_text(c, hd, bold=True, size=9.5, color="#FFFFFF")
                for i, r in enumerate(b.rows, 1):
                    total = _is_total_row(b, i - 1)
                    for j, cobj in enumerate(r[: len(b.headers)]):
                        c = tbl.cell(i, j)
                        if total:
                            shade(c, p["tint"])
                        cell_text(c, _blank(cobj.text), bold=total, size=9.5,
                                  align="right" if cobj.value is not None else None)
                tbl.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
                if b.prov:
                    pp = d.add_paragraph()
                    add_text(pp, f"Source: {b.prov.label()} - {b.prov.ref}", size=8, color="#6B7280")
                else:
                    d.add_paragraph()
            elif isinstance(b, Note):
                np_ = d.add_paragraph()
                warn = b.kind == "warning"
                add_text(np_, "Please check: " if warn else "Note: ", bold=True, size=10, color="#92400E" if warn else p["accent"])
                add_text(np_, b.text, size=10)
                para_shade(np_, "#FEF3C7" if warn else p["tint"])
            elif isinstance(b, Para):
                pp = d.add_paragraph()
                add_text(pp, b.text)
                if b.authored_by == "model":
                    cp = d.add_paragraph()
                    c = f" ({_cites_text(b)})" if b.cites else ""
                    add_text(cp, f"AI-written, checked against the figures{c}", italic=True, size=8, color="#6B7280")

    items = _review_items(doc)
    if items:
        heading("Needs your review", 1)
        for title, its in items:
            heading(title, 3)
            for lbl, msg, act in its:
                bp = d.add_paragraph(style="List Bullet")
                add_text(bp, lbl + ": ", bold=True, size=10)
                add_text(bp, msg + " ", size=10)
                add_text(bp, "What to do: " + act, italic=True, size=9.5, color=p["muted"])

    heading("Where each figure comes from", 1)
    figs = _fig_sections(doc)
    if not figs:
        add_text(d.add_paragraph(), "This document has no figures.", color=p["muted"])
    else:
        tbl = d.add_table(rows=1 + len(figs), cols=5)
        tbl.style = "Table Grid"
        for j, hd in enumerate(("Ref", "Figure", "Value", "Source", "Where from")):
            c = tbl.cell(0, j)
            shade(c, p["accent"])
            cell_text(c, hd, bold=True, size=9, color="#FFFFFF")
        for i, (_, f) in enumerate(figs, 1):
            vals = (f.fid, f.label, _blank(f.text), f.prov.label() if f.prov else "no source recorded",
                    f"{f.prov.ref} ({f.prov.method})" if f.prov else "")
            for j, v in enumerate(vals):
                cell_text(tbl.cell(i, j), v, size=9)
        tbl.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))

    # footer: text and page number field
    fp = sec0.footer.paragraphs[0]
    add_text(fp, FOOTER + "  |  Page ", size=8, color="#6B7280")
    run = fp.add_run()
    run.font.size = Pt(8)
    for kind, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = txt
        run._r.append(el)

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------------------------

_INR_DEC = r"[>=10000000]##\,##\,##\,##0.00;[>=100000]##\,##\,##0.00;##,##0.00"
_INR_INT = r"[>=10000000]##\,##\,##\,##0;[>=100000]##\,##\,##0;##,##0"
_BAD_SHEET = re.compile(r"[\[\]:*?/\\']")


def _sheet_name(raw: str, used: set[str]) -> str:
    base = _BAD_SHEET.sub(" ", raw or "").strip() or "Table"
    base = re.sub(r"\s+", " ", base)[:31]
    name, n = base, 1
    while name.lower() in {u.lower() for u in used}:
        n += 1
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
    used.add(name)
    return name


def _xlsx(doc: Doc) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    p = _palette(doc)
    hexa = p["accent"].lstrip("#")
    head_fill = PatternFill("solid", fgColor=hexa)
    tint_fill = PatternFill("solid", fgColor=p["tint"].lstrip("#"))
    head_font = Font(bold=True, color="FFFFFF")
    wrap = Alignment(wrap_text=True, vertical="top")

    wb = Workbook()
    used: set[str] = set()

    def widths(ws, ws_widths):
        for i, w in enumerate(ws_widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def header(ws, row, labels):
        for j, lb in enumerate(labels, 1):
            c = ws.cell(row=row, column=j, value=lb)
            c.fill, c.font = head_fill, head_font
            c.alignment = Alignment(wrap_text=True, vertical="center")

    def put_figure_value(c, f: Figure):
        v = f.value
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            c.value = None
            return
        if f.unit == "paise":
            c.value = v / 100
            c.number_format = _INR_DEC
        elif f.unit in ("count", "days"):
            c.value = v
            c.number_format = _INR_INT
        else:
            c.value = v

    # Summary
    ws = wb.active
    ws.title = _sheet_name("Summary", used)
    ws["A1"] = _blank(doc.business_name)
    ws["A1"].font = Font(bold=True, size=16)
    ws["A2"] = f"{doc.title}  |  {_nice_date(doc.generated_on)}  |  {AUDIENCE_LABEL.get(doc.audience, doc.audience)}"
    ws["A2"].font = Font(color=hexa, bold=True)
    ws["A3"] = doc.disclaimer
    ws["A3"].font = Font(italic=True, color="5A5F7A", size=9)
    ws["A4"] = (doc.summary.text if doc.summary else "")
    if doc.summary and doc.summary.authored_by == "model":
        ws["A5"] = AI_LABEL
        ws["A5"].font = Font(italic=True, size=8, color="5A5F7A")
    for r in (3, 4):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
        ws.cell(row=r, column=1).alignment = wrap
    ws.row_dimensions[3].height = 42
    ws.row_dimensions[4].height = 64
    header(ws, 6, ["Ref", "Section", "Figure", "Value", "Unit", "As shown", "Source", "Where from"])
    r = 7
    for s, f in _fig_sections(doc):
        ws.cell(row=r, column=1, value=f.fid)
        ws.cell(row=r, column=2, value=s.title)
        ws.cell(row=r, column=3, value=f.label)
        put_figure_value(ws.cell(row=r, column=4), f)
        ws.cell(row=r, column=5, value=f.unit)
        ws.cell(row=r, column=6, value=_blank(f.text))
        ws.cell(row=r, column=7, value=f.prov.label() if f.prov else "no source recorded")
        ws.cell(row=r, column=8, value=f.prov.ref if f.prov else "")
        r += 1
    ws.freeze_panes = "A7"
    widths(ws, [7, 24, 30, 18, 9, 22, 28, 40])

    # one sheet per table
    for s in doc.sections:
        for k, b in enumerate([x for x in s.blocks if isinstance(x, Table)], 1):
            tws = wb.create_sheet(_sheet_name(f"{s.title} {k}" if k > 1 else s.title, used))
            tws["A1"] = f"{s.title}" + (f" - {b.caption}" if b.caption else "")
            tws["A1"].font = Font(bold=True, size=12)
            tws["A2"] = f"Source: {b.prov.label()} - {b.prov.ref}" if b.prov else ""
            tws["A2"].font = Font(italic=True, size=9, color="5A5F7A")
            header(tws, 3, b.headers)
            for i, row in enumerate(b.rows):
                total = _is_total_row(b, i)
                for j, cobj in enumerate(row, 1):
                    c = tws.cell(row=4 + i, column=j)
                    if cobj.value is not None and not isinstance(cobj.value, bool):
                        if _is_money(cobj):
                            c.value = cobj.value / 100
                            c.number_format = _INR_DEC
                        else:
                            c.value = cobj.value
                            c.number_format = _INR_INT if isinstance(cobj.value, int) else "#,##0.00"
                    else:
                        c.value = _blank(cobj.text)
                    if total:
                        c.font = Font(bold=True)
                        c.fill = tint_fill
            tws.freeze_panes = "A4"
            widths(tws, [max(14, min(40, len(h) + 6)) for h in b.headers])

    # needs review
    nws = wb.create_sheet(_sheet_name("Needs review", used))
    header(nws, 1, ["Section", "Kind", "What to do", "Detail"])
    items = _review_items(doc)
    r = 2
    for title, its in items:
        for lbl, msg, act in its:
            for j, v in enumerate((title, lbl, act, msg), 1):
                nws.cell(row=r, column=j, value=v).alignment = wrap
            r += 1
    if not items:
        nws.cell(row=2, column=1, value="Nothing flagged.")
    nws.freeze_panes = "A2"
    widths(nws, [26, 22, 50, 70])

    # sources
    sws = wb.create_sheet(_sheet_name("Sources", used))
    header(sws, 1, ["Ref", "Figure", "As shown", "Source", "Where from", "Method"])
    for i, (_, f) in enumerate(_fig_sections(doc), 2):
        vals = (f.fid, f.label, _blank(f.text), f.prov.label() if f.prov else "no source recorded",
                f.prov.ref if f.prov else "", f.prov.method if f.prov else "")
        for j, v in enumerate(vals, 1):
            sws.cell(row=i, column=j, value=v)
    sws.freeze_panes = "A2"
    widths(sws, [7, 30, 24, 28, 44, 12])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
