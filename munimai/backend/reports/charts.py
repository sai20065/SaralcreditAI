"""
Pure-PyMuPDF chart renderers for consulting-grade PDF reports.

Every chart is drawn directly on a pymupdf.Page using the drawing API
(draw_rect, draw_circle, draw_line, insert_text). No matplotlib, no plotly,
no external chart library. This keeps PDFs sharp, small and dependency-free.

All draw_* functions take (page, x, y, ...) and return the y-coordinate
after the chart so the caller knows where to continue.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

import pymupdf

from . import styles as S


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _color(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    return rgb


def _label_text(page: pymupdf.Page, x: float, y: float, text: str, *,
                size: float = S.CAPTION_SIZE, color: tuple = S.DARK_GRAY,
                font: str = S.FONT_FAMILY, bold: bool = False) -> None:
    page.insert_text((x, y), str(text), fontsize=size, color=color,
                     fontname=font)


def _format_num(v: float, *, unit: str = "") -> str:
    if abs(v) >= 1_00_00_000:
        return f"{v / 1_00_00_000:.1f} Cr{unit}"
    if abs(v) >= 1_00_000:
        return f"{v / 1_00_000:.1f} L{unit}"
    if abs(v) >= 1000:
        return f"{v / 1000:.1f}K{unit}"
    if isinstance(v, float) and v != int(v):
        return f"{v:.1f}{unit}"
    return f"{int(v)}{unit}"


def _inr(paise: float) -> str:
    v = paise / 100
    return f"Rs {_format_num(v)}"


def _pct(v: float) -> str:
    return f"{v * 100:.1f}%"


# ---------------------------------------------------------------------------
# Horizontal bar chart  (McKinsey exhibit style)
# ---------------------------------------------------------------------------

def draw_h_bars(page: pymupdf.Page, x: float, y: float, *,
                items: list[tuple[str, float]],
                max_val: Optional[float] = None,
                bar_color: tuple = S.ACCENT_TEAL,
                width: float = S.CONTENT_W,
                label_w: float = 120,
                show_values: bool = True,
                value_fmt: str = "num",
                bar_h: float = S.CHART_H_BAR,
                gap: float = S.CHART_BAR_GAP) -> float:
    """Draw horizontal bars. items = [(label, value), ...]. Returns y after chart."""
    if not items:
        return y
    mx = max_val or max(abs(v) for _, v in items) or 1
    bar_area = width - label_w - 10
    for label, val in items:
        _label_text(page, x, y + bar_h - 3, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bw = abs(val) / mx * bar_area
        bx = x + label_w
        rect = pymupdf.Rect(bx, y, bx + bw, y + bar_h)
        page.draw_rect(rect, color=None, fill=bar_color)
        if show_values:
            fmt_v = _pct(val) if value_fmt == "pct" else _format_num(val)
            page.insert_text((bx + bw + 4, y + bar_h - 3), fmt_v,
                             fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
        y += bar_h + gap
    return y


# ---------------------------------------------------------------------------
# Stacked horizontal bar  (income vs expense comparison)
# ---------------------------------------------------------------------------

def draw_stacked_bar(page: pymupdf.Page, x: float, y: float, *,
                     label: str, values: list[tuple[str, float, tuple]],
                     total: float, width: float = S.CONTENT_W,
                     label_w: float = 80, bar_h: float = 20) -> float:
    """One stacked bar. values = [(segment_label, value, color), ...]."""
    _label_text(page, x, y + bar_h - 4, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
    bar_area = width - label_w - 10
    bx = x + label_w
    for seg_label, val, col in values:
        bw = (val / total * bar_area) if total > 0 else 0
        if bw < 1:
            continue
        rect = pymupdf.Rect(bx, y, bx + bw, y + bar_h)
        page.draw_rect(rect, color=None, fill=col)
        if bw > 30:
            page.insert_text((bx + 3, y + bar_h - 6), _format_num(val),
                             fontsize=7, color=S.WHITE)
        bx += bw
    return y + bar_h + S.SPACING_SM


# ---------------------------------------------------------------------------
# Sparkline  (Morgan Stanley inline trend)
# ---------------------------------------------------------------------------

def draw_sparkline(page: pymupdf.Page, x: float, y: float, *,
                   values: Sequence[float],
                   width: float = S.SPARKLINE_W,
                   height: float = S.SPARKLINE_H,
                   color: tuple = S.ACCENT_TEAL,
                   fill: bool = True,
                   show_endpoints: bool = True) -> float:
    """Mini line chart. Returns y after chart."""
    if len(values) < 2:
        return y + height
    mn, mx = min(values), max(values)
    rng = mx - mn if mx != mn else 1
    n = len(values)
    step = width / (n - 1)

    points = []
    for i, v in enumerate(values):
        px = x + i * step
        py = y + height - ((v - mn) / rng) * (height - 4) - 2
        points.append(pymupdf.Point(px, py))

    # fill area under the line
    if fill:
        shape = page.new_shape()
        shape.draw_polyline(points)
        shape.draw_line(points[-1], pymupdf.Point(x + width, y + height))
        shape.draw_line(pymupdf.Point(x + width, y + height), pymupdf.Point(x, y + height))
        shape.draw_line(pymupdf.Point(x, y + height), points[0])
        fill_color = (color[0], color[1], color[2])
        shape.finish(fill=fill_color, fill_opacity=0.12, color=None)
        shape.commit()

    # draw the line
    shape = page.new_shape()
    shape.draw_polyline(points)
    shape.finish(color=color, width=1.5, fill=None)
    shape.commit()

    # endpoints
    if show_endpoints and len(points) >= 2:
        page.draw_circle(points[0], 2.5, color=None, fill=color)
        page.draw_circle(points[-1], 2.5, color=None, fill=color)
        page.insert_text((points[0].x - 2, points[0].y - 5), _format_num(values[0]),
                         fontsize=7, color=S.DARK_GRAY)
        page.insert_text((points[-1].x - 2, points[-1].y - 5), _format_num(values[-1]),
                         fontsize=7, color=S.DARK_GRAY)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# Gauge / Ring chart  (EY-style metric visualization)
# ---------------------------------------------------------------------------

def draw_gauge(page: pymupdf.Page, cx: float, cy: float, *,
               value: float, max_val: float = 100,
               label: str = "", unit: str = "",
               radius: float = S.GAUGE_RADIUS,
               color: tuple = S.ACCENT_TEAL,
               bg_color: tuple = S.LIGHT_GRAY,
               line_w: float = 8) -> float:
    """Semi-circle gauge. Returns y after gauge."""
    frac = min(value / max_val, 1.0) if max_val > 0 else 0
    # background arc (full semicircle)
    start_angle = 180
    end_angle = 0
    _draw_arc(page, cx, cy, radius, start_angle, end_angle, color=bg_color, width=line_w)
    # value arc
    value_end = 180 - frac * 180
    if frac > 0.01:
        _draw_arc(page, cx, cy, radius, start_angle, value_end, color=color, width=line_w)
    # center value text
    val_str = f"{int(value)}{unit}" if value == int(value) else f"{value:.1f}{unit}"
    page.insert_text((cx - len(val_str) * 4, cy - 2), val_str,
                     fontsize=S.SUBSECTION_TITLE, color=S.BODY_TEXT)
    if label:
        page.insert_text((cx - len(label) * 2.5, cy + 12), label,
                         fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
    return cy + radius + S.SPACING_MD


def _draw_arc(page: pymupdf.Page, cx: float, cy: float, r: float,
              start_deg: float, end_deg: float, *,
              color: tuple, width: float = 6, segments: int = 40) -> None:
    """Draw an arc as a polyline (PyMuPDF has no native arc)."""
    if abs(start_deg - end_deg) < 0.5:
        return
    shape = page.new_shape()
    points = []
    s = math.radians(start_deg)
    e = math.radians(end_deg)
    if s > e:
        s, e = e, s
    step = (e - s) / segments
    for i in range(segments + 1):
        a = s + i * step
        px = cx + r * math.cos(a)
        py = cy - r * math.sin(a)
        points.append(pymupdf.Point(px, py))
    if len(points) >= 2:
        shape.draw_polyline(points)
        shape.finish(color=color, width=width, fill=None,
                     lineCap=1, lineJoin=1)
        shape.commit()


# ---------------------------------------------------------------------------
# Donut chart  (source mix, category mix)
# ---------------------------------------------------------------------------

def draw_donut(page: pymupdf.Page, cx: float, cy: float, *,
               slices: list[tuple[str, float, tuple]],
               radius: float = S.DONUT_RADIUS,
               inner_r: float = S.DONUT_INNER_R,
               show_legend: bool = True,
               legend_x: Optional[float] = None) -> float:
    """Donut chart. slices = [(label, value, color), ...]. Returns y after chart."""
    total = sum(v for _, v, _ in slices)
    if total <= 0:
        return cy + radius + S.SPACING_SM

    angle = -90.0  # start at top
    for label, val, col in slices:
        sweep = (val / total) * 360
        _draw_donut_segment(page, cx, cy, radius, inner_r, angle, angle + sweep, col)
        angle += sweep

    # center circle (white fill to create donut hole)
    page.draw_circle(pymupdf.Point(cx, cy), inner_r, color=None, fill=S.WHITE)

    # legend
    if show_legend:
        lx = legend_x or (cx + radius + 14)
        ly = cy - radius + 4
        for label, val, col in slices:
            page.draw_rect(pymupdf.Rect(lx, ly, lx + 8, ly + 8), color=None, fill=col)
            pct = f" ({val / total * 100:.0f}%)" if total > 0 else ""
            page.insert_text((lx + 12, ly + 7), f"{label}{pct}",
                             fontsize=S.CAPTION_SIZE, color=S.BODY_TEXT)
            ly += 14

    return cy + radius + S.SPACING_MD


def _draw_donut_segment(page: pymupdf.Page, cx: float, cy: float,
                        outer_r: float, inner_r: float,
                        start_deg: float, end_deg: float,
                        color: tuple, segments: int = 30) -> None:
    """Draw one filled donut segment as a closed polygon."""
    shape = page.new_shape()
    points = []
    s = math.radians(start_deg)
    e = math.radians(end_deg)
    step = (e - s) / segments
    # outer arc
    for i in range(segments + 1):
        a = s + i * step
        points.append(pymupdf.Point(cx + outer_r * math.cos(a), cy + outer_r * math.sin(a)))
    # inner arc (reversed)
    for i in range(segments, -1, -1):
        a = s + i * step
        points.append(pymupdf.Point(cx + inner_r * math.cos(a), cy + inner_r * math.sin(a)))
    if len(points) >= 3:
        shape.draw_polyline(points)
        shape.finish(color=None, fill=color, closePath=True)
        shape.commit()


# ---------------------------------------------------------------------------
# Waterfall chart  (Bain-style financial bridge)
# ---------------------------------------------------------------------------

def draw_waterfall(page: pymupdf.Page, x: float, y: float, *,
                   items: list[tuple[str, float, str]],
                   height: float = S.WATERFALL_H,
                   width: float = S.CONTENT_W,
                   bar_w: float = S.WATERFALL_BAR_W) -> float:
    """Waterfall chart. items = [(label, value, type)].
    type: 'start', 'add', 'subtract', 'total'.
    Returns y after chart."""
    if not items:
        return y
    vals = [abs(v) for _, v, _ in items]
    mx = max(vals) if vals else 1
    n = len(items)
    gap = min((width - n * bar_w) / max(n - 1, 1), 20)
    baseline_y = y + height - 20

    running = 0
    prev_top = baseline_y

    for i, (label, val, typ) in enumerate(items):
        bx = x + i * (bar_w + gap)
        bar_top = prev_top  # the highest (smallest-y) edge of this bar, for its value label
        if typ == "start" or typ == "total":
            bar_h = (val / mx) * (height - 30) if mx > 0 else 0
            top = baseline_y - bar_h
            col = S.PRIMARY if typ == "start" else S.ACCENT_GOLD
            page.draw_rect(pymupdf.Rect(bx, top, bx + bar_w, baseline_y),
                           color=None, fill=col)
            running = val
            prev_top = top
            bar_top = top
        elif typ == "add":
            bar_h = (val / mx) * (height - 30) if mx > 0 else 0
            top = prev_top - bar_h
            page.draw_rect(pymupdf.Rect(bx, top, bx + bar_w, prev_top),
                           color=None, fill=S.SUCCESS)
            # connector line
            if i > 0:
                prev_bx = x + (i - 1) * (bar_w + gap) + bar_w
                shape = page.new_shape()
                shape.draw_line(pymupdf.Point(prev_bx, prev_top), pymupdf.Point(bx, prev_top))
                shape.finish(color=S.MID_GRAY, width=0.5, dashes="[2 2]")
                shape.commit()
            running += val
            prev_top = top
            bar_top = top
        elif typ == "subtract":
            bar_h = (val / mx) * (height - 30) if mx > 0 else 0
            bottom = prev_top + bar_h
            page.draw_rect(pymupdf.Rect(bx, prev_top, bx + bar_w, bottom),
                           color=None, fill=S.DANGER)
            if i > 0:
                prev_bx = x + (i - 1) * (bar_w + gap) + bar_w
                shape = page.new_shape()
                shape.draw_line(pymupdf.Point(prev_bx, prev_top), pymupdf.Point(bx, prev_top))
                shape.finish(color=S.MID_GRAY, width=0.5, dashes="[2 2]")
                shape.commit()
            running -= val
            bar_top = prev_top  # subtract bars grow downward -- label stays above the original top
            prev_top = bottom

        # label below bar
        page.insert_text((bx + 2, baseline_y + 10), label,
                         fontsize=7, color=S.DARK_GRAY)
        # value above bar
        v_str = _format_num(val)
        page.insert_text((bx + 2, min(bar_top, baseline_y) - 3), v_str,
                         fontsize=7, color=S.BODY_TEXT)

    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# Traffic light indicator  (status dots)
# ---------------------------------------------------------------------------

def draw_status_dot(page: pymupdf.Page, x: float, y: float, *,
                    status: str, radius: float = 4) -> None:
    """Draw a colored dot indicating status."""
    col = S.STATUS_COLOR.get(status, S.MID_GRAY)
    page.draw_circle(pymupdf.Point(x, y), radius, color=None, fill=col)


# ---------------------------------------------------------------------------
# Trend arrow
# ---------------------------------------------------------------------------

def draw_trend_arrow(page: pymupdf.Page, x: float, y: float, *,
                     direction: str, size: float = 8,
                     color: Optional[tuple] = None) -> None:
    """Draw an up/down/flat trend arrow."""
    if direction in ("up", "improving", "growing"):
        col = color or S.SUCCESS
        shape = page.new_shape()
        shape.draw_polyline([
            pymupdf.Point(x + size / 2, y),
            pymupdf.Point(x + size, y + size),
            pymupdf.Point(x, y + size),
        ])
        shape.finish(color=None, fill=col, closePath=True)
        shape.commit()
    elif direction in ("down", "declining", "falling"):
        col = color or S.DANGER
        shape = page.new_shape()
        shape.draw_polyline([
            pymupdf.Point(x, y),
            pymupdf.Point(x + size, y),
            pymupdf.Point(x + size / 2, y + size),
        ])
        shape.finish(color=None, fill=col, closePath=True)
        shape.commit()
    else:
        col = color or S.MID_GRAY
        shape = page.new_shape()
        mid_y = y + size / 2
        shape.draw_line(pymupdf.Point(x, mid_y), pymupdf.Point(x + size, mid_y))
        shape.finish(color=col, width=2)
        shape.commit()


# ---------------------------------------------------------------------------
# Mini KPI card (inline metric with label, value and optional sparkline)
# ---------------------------------------------------------------------------

def draw_kpi_card(page: pymupdf.Page, x: float, y: float, *,
                  label: str, value: str, sublabel: str = "",
                  width: float = 110, height: float = 50,
                  accent: tuple = S.ACCENT_TEAL,
                  bg: tuple = S.NEAR_WHITE) -> float:
    """Draw a small KPI tile. Returns y after card."""
    rect = pymupdf.Rect(x, y, x + width, y + height)
    page.draw_rect(rect, color=None, fill=bg)
    # left accent bar
    page.draw_rect(pymupdf.Rect(x, y, x + 3, y + height), color=None, fill=accent)
    # value
    page.insert_text((x + 10, y + 26), value,
                     fontsize=S.METRIC_VALUE_SIZE - 4, color=S.BODY_TEXT)
    # label
    page.insert_text((x + 10, y + 40), label,
                     fontsize=S.METRIC_LABEL_SIZE, color=S.DARK_GRAY)
    if sublabel:
        page.insert_text((x + 10, y + height - 3), sublabel,
                         fontsize=7, color=S.MID_GRAY)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# Benford chart  (observed vs expected leading-digit bars)
# ---------------------------------------------------------------------------

def draw_benford(page: pymupdf.Page, x: float, y: float, *,
                 observed: list[float], expected: list[float],
                 width: float = S.CONTENT_W, height: float = 80) -> float:
    """Side-by-side Benford bars (observed vs expected) for digits 1-9."""
    if len(observed) != 9 or len(expected) != 9:
        return y
    mx = max(max(observed), max(expected)) or 1
    n = 9
    group_w = width / n
    bar_w = group_w * 0.35

    for i in range(n):
        gx = x + i * group_w
        # expected bar
        eh = (expected[i] / mx) * (height - 16)
        page.draw_rect(pymupdf.Rect(gx + 2, y + height - 16 - eh, gx + 2 + bar_w, y + height - 16),
                       color=None, fill=S.LIGHT_GRAY)
        # observed bar
        oh = (observed[i] / mx) * (height - 16)
        page.draw_rect(pymupdf.Rect(gx + 2 + bar_w + 1, y + height - 16 - oh,
                                     gx + 2 + bar_w * 2 + 1, y + height - 16),
                       color=None, fill=S.ACCENT_TEAL)
        # digit label
        page.insert_text((gx + group_w / 2 - 3, y + height - 3), str(i + 1),
                         fontsize=8, color=S.DARK_GRAY)

    # legend
    lx = x + width - 100
    page.draw_rect(pymupdf.Rect(lx, y, lx + 8, y + 8), color=None, fill=S.LIGHT_GRAY)
    page.insert_text((lx + 11, y + 7), "Expected", fontsize=7, color=S.DARK_GRAY)
    page.draw_rect(pymupdf.Rect(lx + 55, y, lx + 63, y + 8), color=None, fill=S.ACCENT_TEAL)
    page.insert_text((lx + 66, y + 7), "Observed", fontsize=7, color=S.DARK_GRAY)

    return y + height + S.SPACING_SM
