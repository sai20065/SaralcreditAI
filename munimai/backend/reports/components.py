"""
Reusable page components for consulting-grade PDF reports.

Each component draws directly on a pymupdf.Page and returns the y-coordinate
after itself so the caller can stack components vertically. When y would exceed
the page, the caller creates a new page and resets y.

Inspired by:
  - McKinsey: exhibit-numbered sections, left-border callout boxes
  - Morgan Stanley: dark header bands, clean financial tables
  - BCG: Key Takeaways bullet box, metric-driven narrative
  - EY: yellow-accent metric tiles, section tab dividers
  - Bain: bold executive summaries, action-priority cards
"""

from __future__ import annotations

import time
from typing import Optional, Sequence

import pymupdf

from . import styles as S


# ---------------------------------------------------------------------------
# Page management
# ---------------------------------------------------------------------------

def new_page(doc: pymupdf.Document) -> pymupdf.Page:
    return doc.new_page(width=S.PAGE_W, height=S.PAGE_H)


def needs_new_page(y: float, needed: float = 60) -> bool:
    return y + needed > S.PAGE_H - S.MARGIN_B


def stamp_all_footers(doc: pymupdf.Document, *,
                      left_text: str = "SaralcreditAI",
                      right_text: str = "Confidential",
                      skip_first: bool = True) -> None:
    """Add footer with page numbers, branding and confidentiality stamp to every page."""
    n = len(doc)
    for i, page in enumerate(doc):
        if skip_first and i == 0:
            continue
        r = page.rect
        fy = r.height - 22
        # divider line
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(S.MARGIN_L, fy - 8),
                        pymupdf.Point(r.width - S.MARGIN_R, fy - 8))
        shape.finish(color=S.LIGHT_GRAY, width=0.5)
        shape.commit()
        page.insert_text((S.MARGIN_L, fy), left_text,
                         fontsize=S.FOOTER_SIZE, color=S.MID_GRAY)
        page.insert_text((r.width / 2 - 15, fy), f"Page {i + 1} of {n}",
                         fontsize=S.FOOTER_SIZE, color=S.MID_GRAY)
        page.insert_text((r.width - S.MARGIN_R - 55, fy), right_text,
                         fontsize=S.FOOTER_SIZE, color=S.DARK_GRAY)


# ---------------------------------------------------------------------------
# Cover page  (McKinsey + Morgan Stanley inspired)
# ---------------------------------------------------------------------------

def draw_cover(page: pymupdf.Page, *,
               title: str, subtitle: str = "",
               business_name: str = "", date_str: str = "",
               report_type: str = "INTELLIGENCE REPORT") -> None:
    """Full-page cover with dark header band, gold accent stripe, and metadata."""
    r = page.rect
    # dark header band (top 45% of page)
    band_h = r.height * 0.42
    page.draw_rect(pymupdf.Rect(0, 0, r.width, band_h), color=None, fill=S.PRIMARY)
    # gold accent stripe
    page.draw_rect(pymupdf.Rect(0, band_h, r.width, band_h + 4), color=None, fill=S.ACCENT_GOLD)

    # report type label
    page.insert_text((S.MARGIN_L, 60), report_type,
                     fontsize=10, color=S.ACCENT_GOLD)

    # title
    y = 110
    words = title.split()
    line = ""
    for w in words:
        test = f"{line} {w}".strip()
        if len(test) > 32:
            page.insert_text((S.MARGIN_L, y), line, fontsize=S.COVER_TITLE_SIZE, color=S.WHITE)
            y += 36
            line = w
        else:
            line = test
    if line:
        page.insert_text((S.MARGIN_L, y), line, fontsize=S.COVER_TITLE_SIZE, color=S.WHITE)
        y += 36

    # subtitle
    if subtitle:
        page.insert_text((S.MARGIN_L, y + 10), subtitle,
                         fontsize=S.COVER_SUBTITLE, color=(*S.ACCENT_GOLD,))

    # business name and date (below the band)
    info_y = band_h + 50
    if business_name:
        page.insert_text((S.MARGIN_L, info_y), "Prepared for",
                         fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
        page.insert_text((S.MARGIN_L, info_y + 18), business_name,
                         fontsize=S.SUBSECTION_TITLE, color=S.BODY_TEXT)
        info_y += 44

    if date_str:
        page.insert_text((S.MARGIN_L, info_y), "Date",
                         fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
        page.insert_text((S.MARGIN_L, info_y + 18), date_str,
                         fontsize=S.SUBSECTION_TITLE, color=S.BODY_TEXT)
        info_y += 44

    # bottom branding
    page.insert_text((S.MARGIN_L, r.height - 80), "SaralCredit AI",
                     fontsize=18, color=S.SECONDARY)
    page.insert_text((S.MARGIN_L, r.height - 60),
                     "Powered by SaralCredit AI  |  Tech4Bharat 2026",
                     fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
    # disclaimer
    page.insert_text((S.MARGIN_L, r.height - 35),
                     "This document is confidential and prepared for the named business only.",
                     fontsize=7, color=S.MID_GRAY)
    page.insert_text((S.MARGIN_L, r.height - 25),
                     "It is not a credit decision, legal advice, or regulatory filing.",
                     fontsize=7, color=S.MID_GRAY)


# ---------------------------------------------------------------------------
# Section header  (McKinsey exhibit-style with numbering)
# ---------------------------------------------------------------------------

_exhibit_counter = 0

def reset_exhibit_counter():
    global _exhibit_counter
    _exhibit_counter = 0


def draw_section_header(page: pymupdf.Page, y: float, *,
                        title: str, exhibit: bool = True,
                        color: tuple = S.SECONDARY) -> float:
    """Draw a section header with optional exhibit number and underline."""
    global _exhibit_counter
    if exhibit:
        _exhibit_counter += 1
        prefix = f"Exhibit {_exhibit_counter}:  "
    else:
        prefix = ""
    # teal left bar
    page.draw_rect(pymupdf.Rect(S.MARGIN_L, y - 2, S.MARGIN_L + 4, y + 16),
                   color=None, fill=color)
    page.insert_text((S.MARGIN_L + 10, y + 13), f"{prefix}{title}",
                     fontsize=S.SECTION_TITLE, color=S.PRIMARY)
    # underline
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(S.MARGIN_L, y + 20),
                    pymupdf.Point(S.PAGE_W - S.MARGIN_R, y + 20))
    shape.finish(color=S.LIGHT_GRAY, width=1)
    shape.commit()
    return y + S.SPACING_XL + 6


def draw_subsection(page: pymupdf.Page, y: float, *,
                    title: str, color: tuple = S.SECONDARY) -> float:
    """Smaller subsection header."""
    page.insert_text((S.MARGIN_L, y + 11), title,
                     fontsize=S.SUBSECTION_TITLE, color=color)
    return y + S.SPACING_LG


# ---------------------------------------------------------------------------
# Key Takeaways box  (BCG-inspired callout)
# ---------------------------------------------------------------------------

def draw_takeaways_box(page: pymupdf.Page, y: float, *,
                       title: str = "KEY TAKEAWAYS",
                       bullets: list[str],
                       accent: tuple = S.ACCENT_GOLD,
                       bg: tuple = S.NEAR_WHITE,
                       width: float = S.CONTENT_W) -> float:
    """BCG-style callout box with bullets. Returns y after box."""
    line_h = 14
    box_h = 30 + len(bullets) * (line_h + 2) + 10
    bx, by = S.MARGIN_L, y
    rect = pymupdf.Rect(bx, by, bx + width, by + box_h)
    page.draw_rect(rect, color=None, fill=bg)
    # left accent bar
    page.draw_rect(pymupdf.Rect(bx, by, bx + 4, by + box_h), color=None, fill=accent)
    # title
    page.insert_text((bx + 14, by + 16), title,
                     fontsize=10, color=S.PRIMARY)
    # bullets
    ty = by + 32
    for b in bullets:
        page.insert_text((bx + 14, ty), "•", fontsize=10, color=accent)
        # wrap long text
        lines = _wrap(b, max_chars=72)
        for i, line in enumerate(lines):
            page.insert_text((bx + 26, ty + i * line_h), line,
                             fontsize=S.BODY_SIZE, color=S.BODY_TEXT)
        ty += len(lines) * line_h + 2
    return ty + S.SPACING_SM


# ---------------------------------------------------------------------------
# Data table  (Morgan Stanley clean financial tables)
# ---------------------------------------------------------------------------

def draw_table(page: pymupdf.Page, y: float, *,
               headers: list[str],
               rows: list[list[str]],
               col_widths: Optional[list[float]] = None,
               align: Optional[list[str]] = None,
               width: float = S.CONTENT_W,
               alt_rows: bool = True,
               header_bg: tuple = S.PRIMARY,
               header_fg: tuple = S.WHITE) -> float:
    """Draw a styled data table. Returns y after table."""
    n_cols = len(headers)
    if col_widths is None:
        col_widths = [width / n_cols] * n_cols
    if align is None:
        align = ["l"] * n_cols
    row_h = 18
    x0 = S.MARGIN_L

    # header
    hx = x0
    page.draw_rect(pymupdf.Rect(x0, y, x0 + width, y + row_h + 2),
                   color=None, fill=header_bg)
    for j, h in enumerate(headers):
        tw = S.text_width(h, S.TABLE_HEADER_SIZE)
        tx = hx + 4 if align[j] == "l" else hx + col_widths[j] - tw - 4
        page.insert_text((tx, y + 13), h,
                         fontsize=S.TABLE_HEADER_SIZE, color=header_fg)
        hx += col_widths[j]
    y += row_h + 2

    # rows
    for i, row in enumerate(rows):
        if alt_rows and i % 2 == 1:
            page.draw_rect(pymupdf.Rect(x0, y, x0 + width, y + row_h),
                           color=None, fill=S.NEAR_WHITE)
        rx = x0
        for j, cell in enumerate(row):
            cell_s = str(cell)
            tw = S.text_width(cell_s, S.TABLE_BODY_SIZE)
            tx = rx + 4 if align[j] == "l" else rx + col_widths[j] - tw - 4
            page.insert_text((tx, y + 12), cell_s,
                             fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
            rx += col_widths[j]
        y += row_h
        # subtle bottom border
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(x0, y), pymupdf.Point(x0 + width, y))
        shape.finish(color=S.LIGHT_GRAY, width=0.3)
        shape.commit()

    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# Metric tile row  (EY-inspired at-a-glance metrics)
# ---------------------------------------------------------------------------

def draw_metric_row(page: pymupdf.Page, y: float, *,
                    metrics: list[dict],
                    width: float = S.CONTENT_W) -> float:
    """Draw a row of metric tiles. metrics = [{label, value, unit?, status?, sublabel?}, ...].
    Returns y after row."""
    n = len(metrics)
    if n == 0:
        return y
    tile_w = min(width / n - 8, 150)
    tile_h = 56
    gap = (width - tile_w * n) / max(n - 1, 1) if n > 1 else 0

    for i, m in enumerate(metrics):
        tx = S.MARGIN_L + i * (tile_w + gap)
        # background
        page.draw_rect(pymupdf.Rect(tx, y, tx + tile_w, y + tile_h),
                       color=None, fill=S.NEAR_WHITE)
        # left accent
        status = m.get("status", "verified")
        accent = S.STATUS_COLOR.get(status, S.ACCENT_TEAL)
        page.draw_rect(pymupdf.Rect(tx, y, tx + 3, y + tile_h),
                       color=None, fill=accent)
        # value
        val_str = str(m.get("value", "—"))
        unit = m.get("unit", "")
        page.insert_text((tx + 10, y + 28), val_str,
                         fontsize=S.METRIC_VALUE_SIZE - 4, color=S.BODY_TEXT)
        if unit:
            page.insert_text((tx + 10 + len(val_str) * 10, y + 28), f" {unit}",
                             fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
        # label
        page.insert_text((tx + 10, y + 42), m.get("label", ""),
                         fontsize=S.METRIC_LABEL_SIZE, color=S.DARK_GRAY)
        # sublabel
        sl = m.get("sublabel", "")
        if sl:
            page.insert_text((tx + 10, y + 52), sl,
                             fontsize=7, color=S.MID_GRAY)
    return y + tile_h + S.SPACING_MD


# ---------------------------------------------------------------------------
# Recommendation card  (Bain action-priority style)
# ---------------------------------------------------------------------------

def draw_recommendation_card(page: pymupdf.Page, y: float, *,
                             title: str, reason: str,
                             action: str = "", severity: str = "info",
                             gain: int = 0,
                             width: float = S.CONTENT_W) -> float:
    """Draw a prioritised recommendation card. Returns y after card."""
    sev_color = S.SEVERITY.get(severity, S.INFO_BLUE)
    reason_lines = _wrap(reason, max_chars=80)
    card_h = 24 + len(reason_lines) * 12 + (14 if action else 0) + 8

    bx = S.MARGIN_L
    # card background
    page.draw_rect(pymupdf.Rect(bx, y, bx + width, y + card_h),
                   color=S.LIGHT_GRAY, fill=S.WHITE)
    # severity bar
    page.draw_rect(pymupdf.Rect(bx, y, bx + 4, y + card_h),
                   color=None, fill=sev_color)
    # severity badge
    badge = severity.upper()
    page.draw_rect(pymupdf.Rect(bx + width - 50, y + 4, bx + width - 6, y + 16),
                   color=None, fill=sev_color)
    page.insert_text((bx + width - 48, y + 13), badge,
                     fontsize=7, color=S.WHITE)
    # gain badge
    if gain > 0:
        page.insert_text((bx + width - 90, y + 13), f"+{gain} pts",
                         fontsize=7, color=S.SUCCESS)
    # title
    page.insert_text((bx + 12, y + 16), title,
                     fontsize=S.BODY_SIZE, color=S.BODY_TEXT)
    # reason
    ry = y + 28
    for line in reason_lines:
        page.insert_text((bx + 12, ry), line,
                         fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
        ry += 12
    # action
    if action:
        page.insert_text((bx + 12, ry + 2), f"-> {action}",
                         fontsize=S.CAPTION_SIZE, color=S.SECONDARY)
    return y + card_h + S.SPACING_SM


# ---------------------------------------------------------------------------
# Body text  (paragraph with word wrapping)
# ---------------------------------------------------------------------------

def draw_body_text(page: pymupdf.Page, y: float, text: str, *,
                   color: tuple = S.BODY_TEXT,
                   size: float = S.BODY_SIZE,
                   max_chars: int = 80,
                   indent: float = 0) -> float:
    """Draw wrapped body text. Returns y after text."""
    lines = _wrap(text, max_chars=max_chars)
    for line in lines:
        page.insert_text((S.MARGIN_L + indent, y), line,
                         fontsize=size, color=color)
        y += size + 3
    return y + S.SPACING_XS


def draw_muted_text(page: pymupdf.Page, y: float, text: str, *,
                    max_chars: int = 85) -> float:
    return draw_body_text(page, y, text, color=S.MID_GRAY, size=S.CAPTION_SIZE,
                          max_chars=max_chars)


# ---------------------------------------------------------------------------
# Divider
# ---------------------------------------------------------------------------

def draw_divider(page: pymupdf.Page, y: float, *,
                 color: tuple = S.LIGHT_GRAY) -> float:
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(S.MARGIN_L, y),
                    pymupdf.Point(S.PAGE_W - S.MARGIN_R, y))
    shape.finish(color=color, width=0.5)
    shape.commit()
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wrap(text: str, max_chars: int = 80) -> list[str]:
    """Simple word-wrap."""
    words = str(text).split()
    lines, line = [], ""
    for w in words:
        test = f"{line} {w}".strip()
        if len(test) > max_chars and line:
            lines.append(line)
            line = w
        else:
            line = test
    if line:
        lines.append(line)
    return lines or [""]
