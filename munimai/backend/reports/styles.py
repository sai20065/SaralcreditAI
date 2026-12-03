"""
Design system for consulting-grade PDF reports.

Modern palette: slate-navy for authority, a single warm coral accent for
energy, and a generous neutral scale. Flat fills with subtle tints instead
of gradient bands — inspired by the clean authority of McKinsey and Bain
annual-review decks, with none of the dated teal-gold look.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
FONT_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts"

# ---------------------------------------------------------------------------
# Color palette  (R, G, B floats 0-1 for PyMuPDF drawing API)
# ---------------------------------------------------------------------------

def _hex(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255


def _lerp(c1: tuple[float, ...], c2: tuple[float, ...], t: float) -> tuple[float, float, float]:
    """Linear interpolation between two RGB tuples at fraction t in [0,1]."""
    return (c1[0] + (c2[0] - c1[0]) * t,
            c1[1] + (c2[1] - c1[1]) * t,
            c1[2] + (c2[2] - c1[2]) * t)

# Brand
PRIMARY       = _hex("#1B2A4A")   # slate-navy — authority
SECONDARY     = _hex("#2C3E6B")   # lighter navy — section headers
ACCENT_WARM   = _hex("#E8734A")   # coral — warm accent (replaces gold)
ACCENT_TEAL   = _hex("#3AAFA9")   # fresh teal — chart secondary
ACCENT_GOLD   = _hex("#E8734A")   # alias for backward compat

# Neutrals
WHITE         = (1.0, 1.0, 1.0)
NEAR_WHITE    = _hex("#F5F6F8")   # page background tint
LIGHT_GRAY    = _hex("#E9ECF0")   # table alt-row, dividers
MID_GRAY      = _hex("#9CA3AF")   # muted borders
DARK_GRAY     = _hex("#4B5563")   # body text secondary
BODY_TEXT     = _hex("#111827")   # near-black body text

# Semantic
SUCCESS       = _hex("#059669")
WARNING       = _hex("#D97706")
DANGER        = _hex("#DC2626")
INFO_BLUE     = _hex("#2563EB")

# Chart palette (6 distinct, modern flat colors)
CHART_PALETTE = [
    _hex("#1B2A4A"),  # primary navy
    _hex("#E8734A"),  # coral
    _hex("#3AAFA9"),  # teal
    _hex("#6366F1"),  # indigo
    _hex("#F59E0B"),  # amber
    _hex("#8B5CF6"),  # violet
]

# Severity colors
SEVERITY = {
    "critical": DANGER,
    "warn":     WARNING,
    "warning":  WARNING,
    "info":     INFO_BLUE,
}

# Status colors
STATUS_COLOR = {
    "verified":     SUCCESS,
    "indicative":   WARNING,
    "insufficient": MID_GRAY,
    "ok":           SUCCESS,
    "anomalous":    DANGER,
    "suspicious":   WARNING,
}

# Band colors (credit / readiness)
BAND_COLOR = {
    "strong":        SUCCESS,
    "fair":          _hex("#10B981"),
    "needs_work":    WARNING,
    "weak":          DANGER,
    "thin":          _hex("#9CA3AF"),
    "ready":         SUCCESS,
    "getting_there": _hex("#10B981"),
    "not_ready":     DANGER,
}

# ---------------------------------------------------------------------------
# Typography (point sizes)
# ---------------------------------------------------------------------------
FONT_FAMILY       = "NS"    # NotoSans — loaded from FONT_DIR
FONT_FAMILY_KN    = "NK"    # NotoSansKannada
FONT_FAMILY_HI    = "ND"    # NotoSansDevanagari

# ---------------------------------------------------------------------------
# Font wiring: PyMuPDF's default ("helv" = base-14 Helvetica) only covers
# WinAnsi/Latin-1, so any typographic punctuation the report text actually
# uses -- em/en dash, bullet, <=, arrows -- silently renders as a stray "."
# glyph. Every call site in this package draws via page.insert_text() with
# no fontname, so the fix is applied once here instead of at every call:
# default insert_text() to the embedded Noto Sans font, which covers these
# characters, unless a caller explicitly asks for a different font.
_NOTOSANS_REGULAR = str(FONT_DIR / "NotoSans-Regular.ttf")
_orig_insert_text = pymupdf.Page.insert_text


def _insert_text_with_default_font(self, point, text, **kwargs):
    kwargs.setdefault("fontname", FONT_FAMILY)
    if "fontfile" not in kwargs and kwargs.get("fontname") == FONT_FAMILY:
        kwargs["fontfile"] = _NOTOSANS_REGULAR
    return _orig_insert_text(self, point, text, **kwargs)


pymupdf.Page.insert_text = _insert_text_with_default_font

# pymupdf.get_text_length() only knows the base-14 fonts by name, so callers
# that right-align text (e.g. draw_table's numeric columns) need the real
# glyph widths of the embedded Noto Sans font, not a guess, to avoid
# positioning text so it overflows a colored background (invisible white
# on white past the edge of a header bar).
_NOTOSANS_FONT = pymupdf.Font(fontfile=_NOTOSANS_REGULAR)


def text_width(text: str, fontsize: float) -> float:
    return _NOTOSANS_FONT.text_length(text, fontsize=fontsize)

COVER_TITLE_SIZE  = 28
COVER_SUBTITLE    = 14
SECTION_TITLE     = 16
SUBSECTION_TITLE  = 13
BODY_SIZE         = 10.5
CAPTION_SIZE      = 8.5
FOOTER_SIZE       = 7.5
METRIC_VALUE_SIZE = 22
METRIC_LABEL_SIZE = 9
TABLE_HEADER_SIZE = 9.5
TABLE_BODY_SIZE   = 9.5

# ---------------------------------------------------------------------------
# Page layout (A4 = 595 x 842 pt)
# ---------------------------------------------------------------------------
PAGE_W, PAGE_H = 595, 842
MARGIN_L  = 50
MARGIN_R  = 50
MARGIN_T  = 55
MARGIN_B  = 65
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R   # 495 pt

# Column widths for 2-column layout
COL_GAP    = 20
COL_W      = (CONTENT_W - COL_GAP) / 2     # ~237.5 pt

# Standard spacings
SPACING_XS = 4
SPACING_SM = 8
SPACING_MD = 14
SPACING_LG = 22
SPACING_XL = 32
SPACING_XXL = 44

# ---------------------------------------------------------------------------
# Chart dimensions
# ---------------------------------------------------------------------------
CHART_H_BAR       = 16    # height of one horizontal bar
CHART_BAR_GAP     = 6
SPARKLINE_H       = 28
SPARKLINE_W       = 120
GAUGE_RADIUS      = 38
DONUT_RADIUS      = 36
DONUT_INNER_R     = 20
WATERFALL_BAR_W   = 30
WATERFALL_H       = 100
