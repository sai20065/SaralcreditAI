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


# ===========================================================================
# Extended chart library  (30 additional types)
# ===========================================================================


# ---------------------------------------------------------------------------
# 1. Multi-series line chart
# ---------------------------------------------------------------------------

def draw_line_chart(page: pymupdf.Page, x: float, y: float, *,
                    series: list[tuple[str, list[float], tuple]],
                    x_labels: Optional[list[str]] = None,
                    width: float = S.CONTENT_W,
                    height: float = 100,
                    show_dots: bool = True) -> float:
    """Multi-series line chart with legend. series = [(name, values, color), ...]."""
    if not series or not series[0][1]:
        return y
    all_vals = [v for _, vals, _ in series for v in vals]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    n = max(len(vals) for _, vals, _ in series)
    plot_y = y + 12
    plot_h = height - 30
    step = width / max(n - 1, 1)
    # grid lines
    for gi in range(5):
        gy = plot_y + plot_h - gi * plot_h / 4
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(x, gy), pymupdf.Point(x + width, gy))
        shape.finish(color=S.LIGHT_GRAY, width=0.3)
        shape.commit()
        gv = mn + gi * rng / 4
        page.insert_text((x - 2, gy + 3), _format_num(gv), fontsize=6, color=S.MID_GRAY)
    # series
    for name, vals, col in series:
        pts = []
        for i, v in enumerate(vals):
            px = x + i * step
            py = plot_y + plot_h - ((v - mn) / rng) * plot_h
            pts.append(pymupdf.Point(px, py))
        if len(pts) >= 2:
            shape = page.new_shape()
            shape.draw_polyline(pts)
            shape.finish(color=col, width=1.5, fill=None)
            shape.commit()
        if show_dots:
            for p in pts:
                page.draw_circle(p, 2, color=None, fill=col)
    # x labels
    if x_labels:
        for i, lbl in enumerate(x_labels[:n]):
            page.insert_text((x + i * step - 4, plot_y + plot_h + 10), lbl,
                             fontsize=6, color=S.DARK_GRAY)
    # legend
    lx = x
    ly = y + height - 4
    for name, _, col in series:
        page.draw_rect(pymupdf.Rect(lx, ly - 5, lx + 8, ly + 1), color=None, fill=col)
        page.insert_text((lx + 10, ly), name, fontsize=7, color=S.DARK_GRAY)
        lx += S.text_width(name, 7) + 22
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 2. Area chart (single series, filled)
# ---------------------------------------------------------------------------

def draw_area_chart(page: pymupdf.Page, x: float, y: float, *,
                    values: Sequence[float],
                    width: float = S.CONTENT_W,
                    height: float = 80,
                    color: tuple = S.ACCENT_TEAL,
                    fill_opacity: float = 0.18) -> float:
    """Filled area chart for a single series."""
    if len(values) < 2:
        return y + height
    mn, mx = min(values), max(values)
    rng = mx - mn if mx != mn else 1
    n = len(values)
    step = width / (n - 1)
    pts = []
    for i, v in enumerate(values):
        px = x + i * step
        py = y + height - 14 - ((v - mn) / rng) * (height - 20)
        pts.append(pymupdf.Point(px, py))
    # fill
    shape = page.new_shape()
    shape.draw_polyline(pts)
    base_y = y + height - 14
    shape.draw_line(pts[-1], pymupdf.Point(x + width, base_y))
    shape.draw_line(pymupdf.Point(x + width, base_y), pymupdf.Point(x, base_y))
    shape.draw_line(pymupdf.Point(x, base_y), pts[0])
    shape.finish(fill=color, fill_opacity=fill_opacity, color=None)
    shape.commit()
    # line
    shape = page.new_shape()
    shape.draw_polyline(pts)
    shape.finish(color=color, width=1.5, fill=None)
    shape.commit()
    # endpoints
    page.insert_text((pts[0].x, pts[0].y - 4), _format_num(values[0]), fontsize=7, color=S.DARK_GRAY)
    page.insert_text((pts[-1].x - 8, pts[-1].y - 4), _format_num(values[-1]), fontsize=7, color=S.DARK_GRAY)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 3. Grouped vertical bar chart
# ---------------------------------------------------------------------------

def draw_grouped_bars(page: pymupdf.Page, x: float, y: float, *,
                      groups: list[tuple[str, list[float]]],
                      series_names: Optional[list[str]] = None,
                      colors: Optional[list[tuple]] = None,
                      width: float = S.CONTENT_W,
                      height: float = 100) -> float:
    """Grouped vertical bars. groups = [(group_label, [val_per_series]), ...]."""
    if not groups:
        return y
    colors = colors or S.CHART_PALETTE
    n_groups = len(groups)
    n_series = max(len(vals) for _, vals in groups)
    group_w = width / n_groups
    bar_w = max(group_w / (n_series + 1), 6)
    all_vals = [v for _, vals in groups for v in vals]
    mx = max(all_vals) if all_vals else 1
    plot_h = height - 24
    base_y = y + plot_h
    for gi, (label, vals) in enumerate(groups):
        gx = x + gi * group_w
        for si, v in enumerate(vals):
            bh = (v / mx) * plot_h if mx > 0 else 0
            bx = gx + (si + 0.5) * (group_w / (n_series + 1))
            col = colors[si % len(colors)]
            page.draw_rect(pymupdf.Rect(bx, base_y - bh, bx + bar_w, base_y), color=None, fill=col)
            page.insert_text((bx, base_y - bh - 4), _format_num(v), fontsize=6, color=S.DARK_GRAY)
        page.insert_text((gx + group_w / 2 - len(label) * 2, base_y + 10), label,
                         fontsize=7, color=S.DARK_GRAY)
    # legend
    if series_names:
        lx = x
        for si, name in enumerate(series_names):
            col = colors[si % len(colors)]
            page.draw_rect(pymupdf.Rect(lx, y + height - 4, lx + 8, y + height + 2), color=None, fill=col)
            page.insert_text((lx + 10, y + height + 1), name, fontsize=7, color=S.DARK_GRAY)
            lx += S.text_width(name, 7) + 22
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 4. Simple vertical bar chart
# ---------------------------------------------------------------------------

def draw_v_bars(page: pymupdf.Page, x: float, y: float, *,
                items: list[tuple[str, float]],
                bar_color: tuple = S.ACCENT_TEAL,
                width: float = S.CONTENT_W,
                height: float = 100) -> float:
    """Simple vertical bar chart. items = [(label, value), ...]."""
    if not items:
        return y
    n = len(items)
    mx = max(abs(v) for _, v in items) or 1
    bar_w = min(width / n * 0.65, 40)
    gap = (width - n * bar_w) / max(n, 1)
    plot_h = height - 24
    base_y = y + plot_h
    for i, (label, val) in enumerate(items):
        bx = x + i * (bar_w + gap) + gap / 2
        bh = (abs(val) / mx) * plot_h
        page.draw_rect(pymupdf.Rect(bx, base_y - bh, bx + bar_w, base_y), color=None, fill=bar_color)
        page.insert_text((bx + 1, base_y - bh - 4), _format_num(val), fontsize=7, color=S.BODY_TEXT)
        lbl = label[:8] if len(label) > 8 else label
        page.insert_text((bx, base_y + 10), lbl, fontsize=7, color=S.DARK_GRAY)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 5. Scatter plot
# ---------------------------------------------------------------------------

def draw_scatter(page: pymupdf.Page, x: float, y: float, *,
                 points: list[tuple[float, float]],
                 color: tuple = S.ACCENT_TEAL,
                 width: float = S.CONTENT_W,
                 height: float = 100,
                 x_label: str = "", y_label: str = "",
                 dot_r: float = 3) -> float:
    """Scatter plot. points = [(x_val, y_val), ...]."""
    if not points:
        return y
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    xmn, xmx = min(xs), max(xs)
    ymn, ymx = min(ys), max(ys)
    xrng = xmx - xmn if xmx != xmn else 1
    yrng = ymx - ymn if ymx != ymn else 1
    plot_l, plot_t = x + 30, y + 6
    plot_w, plot_h = width - 36, height - 26
    # axes
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(plot_l, plot_t + plot_h), pymupdf.Point(plot_l + plot_w, plot_t + plot_h))
    shape.draw_line(pymupdf.Point(plot_l, plot_t), pymupdf.Point(plot_l, plot_t + plot_h))
    shape.finish(color=S.MID_GRAY, width=0.5)
    shape.commit()
    for px_val, py_val in points:
        cx_pt = plot_l + ((px_val - xmn) / xrng) * plot_w
        cy_pt = plot_t + plot_h - ((py_val - ymn) / yrng) * plot_h
        page.draw_circle(pymupdf.Point(cx_pt, cy_pt), dot_r, color=None, fill=color)
    if x_label:
        page.insert_text((plot_l + plot_w / 2 - 10, plot_t + plot_h + 14), x_label,
                         fontsize=7, color=S.DARK_GRAY)
    if y_label:
        page.insert_text((x, plot_t + plot_h / 2), y_label, fontsize=7, color=S.DARK_GRAY)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 6. Bubble chart
# ---------------------------------------------------------------------------

def draw_bubble(page: pymupdf.Page, x: float, y: float, *,
                bubbles: list[tuple[float, float, float, str]],
                width: float = S.CONTENT_W,
                height: float = 100,
                color: tuple = S.ACCENT_TEAL) -> float:
    """Bubble chart. bubbles = [(x_val, y_val, size_val, label), ...]."""
    if not bubbles:
        return y
    xs = [b[0] for b in bubbles]
    ys = [b[1] for b in bubbles]
    sizes = [b[2] for b in bubbles]
    xmn, xmx = min(xs), max(xs)
    ymn, ymx = min(ys), max(ys)
    xrng = xmx - xmn if xmx != xmn else 1
    yrng = ymx - ymn if ymx != ymn else 1
    max_sz = max(sizes) if sizes else 1
    plot_l, plot_t = x + 20, y + 6
    plot_w, plot_h = width - 26, height - 20
    for bx, by, bsz, lbl in bubbles:
        cx_pt = plot_l + ((bx - xmn) / xrng) * plot_w
        cy_pt = plot_t + plot_h - ((by - ymn) / yrng) * plot_h
        r = max(3, min(18, (bsz / max_sz) * 16))
        page.draw_circle(pymupdf.Point(cx_pt, cy_pt), r, color=color, fill=color, fill_opacity=0.35)
        page.insert_text((cx_pt + r + 2, cy_pt + 3), lbl[:10], fontsize=6, color=S.DARK_GRAY)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 7. Radar / spider chart
# ---------------------------------------------------------------------------

def draw_radar(page: pymupdf.Page, cx: float, cy: float, *,
               axes: list[str], values: list[float],
               max_val: float = 100,
               color: tuple = S.ACCENT_TEAL,
               radius: float = 50) -> float:
    """Radar/spider chart. len(axes) == len(values)."""
    n = len(axes)
    if n < 3 or len(values) != n:
        return cy + radius + S.SPACING_SM
    angles = [2 * math.pi * i / n - math.pi / 2 for i in range(n)]
    # grid rings
    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = [pymupdf.Point(cx + radius * ring * math.cos(a), cy + radius * ring * math.sin(a)) for a in angles]
        pts.append(pts[0])
        shape = page.new_shape()
        shape.draw_polyline(pts)
        shape.finish(color=S.LIGHT_GRAY, width=0.4, closePath=True, fill=None)
        shape.commit()
    # spokes
    for a in angles:
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(cx, cy), pymupdf.Point(cx + radius * math.cos(a), cy + radius * math.sin(a)))
        shape.finish(color=S.LIGHT_GRAY, width=0.3)
        shape.commit()
    # value polygon
    pts = []
    for i, v in enumerate(values):
        frac = min(v / max_val, 1.0) if max_val > 0 else 0
        pts.append(pymupdf.Point(cx + radius * frac * math.cos(angles[i]),
                                 cy + radius * frac * math.sin(angles[i])))
    shape = page.new_shape()
    shape.draw_polyline(pts)
    shape.finish(color=color, width=1.5, fill=color, fill_opacity=0.15, closePath=True)
    shape.commit()
    for p in pts:
        page.draw_circle(p, 2.5, color=None, fill=color)
    # axis labels
    for i, name in enumerate(axes):
        lx = cx + (radius + 10) * math.cos(angles[i]) - len(name) * 2
        ly = cy + (radius + 10) * math.sin(angles[i]) + 3
        page.insert_text((lx, ly), name, fontsize=7, color=S.DARK_GRAY)
    return cy + radius + S.SPACING_LG


# ---------------------------------------------------------------------------
# 8. Matrix heatmap
# ---------------------------------------------------------------------------

def draw_heatmap(page: pymupdf.Page, x: float, y: float, *,
                 matrix: list[list[float]],
                 row_labels: list[str],
                 col_labels: list[str],
                 width: float = S.CONTENT_W,
                 height: float = 100) -> float:
    """Matrix heatmap with row and column labels."""
    if not matrix or not matrix[0]:
        return y
    n_rows = len(matrix)
    n_cols = len(matrix[0])
    label_w = 60
    label_h = 14
    cell_w = (width - label_w) / n_cols
    cell_h = (height - label_h) / n_rows
    flat = [v for row in matrix for v in row]
    mn, mx = min(flat), max(flat)
    rng = mx - mn if mx != mn else 1
    # column labels
    for ci, cl in enumerate(col_labels[:n_cols]):
        page.insert_text((x + label_w + ci * cell_w + 2, y + 10), cl[:6],
                         fontsize=6, color=S.DARK_GRAY)
    # cells
    for ri, row in enumerate(matrix):
        ry = y + label_h + ri * cell_h
        page.insert_text((x, ry + cell_h - 3), row_labels[ri][:8] if ri < len(row_labels) else "",
                         fontsize=7, color=S.BODY_TEXT)
        for ci, v in enumerate(row):
            t = (v - mn) / rng
            col = S._lerp(S.NEAR_WHITE, S.ACCENT_TEAL, t)
            cx_r = x + label_w + ci * cell_w
            page.draw_rect(pymupdf.Rect(cx_r, ry, cx_r + cell_w - 1, ry + cell_h - 1), color=None, fill=col)
            txt_col = S.WHITE if t > 0.6 else S.BODY_TEXT
            page.insert_text((cx_r + 2, ry + cell_h - 4), _format_num(v), fontsize=6, color=txt_col)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 9. Bullet chart
# ---------------------------------------------------------------------------

def draw_bullet(page: pymupdf.Page, x: float, y: float, *,
                actual: float, target: float,
                ranges: Optional[list[float]] = None,
                label: str = "",
                width: float = S.CONTENT_W,
                height: float = 28) -> float:
    """Bullet chart: actual bar vs target marker over qualitative ranges."""
    label_w = 80
    bar_x = x + label_w
    bar_w = width - label_w - 10
    if label:
        _label_text(page, x, y + height / 2 + 3, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
    rng_vals = ranges or [target * 0.5, target * 0.75, target * 1.2]
    mx = max(max(rng_vals), actual, target) or 1
    rng_colors = [S.LIGHT_GRAY, S._lerp(S.LIGHT_GRAY, S.MID_GRAY, 0.3), S._lerp(S.LIGHT_GRAY, S.MID_GRAY, 0.6)]
    for i, rv in enumerate(reversed(rng_vals)):
        rw = (rv / mx) * bar_w
        page.draw_rect(pymupdf.Rect(bar_x, y + 2, bar_x + rw, y + height - 2),
                       color=None, fill=rng_colors[i] if i < len(rng_colors) else S.LIGHT_GRAY)
    # actual bar
    aw = (actual / mx) * bar_w
    bh = height * 0.35
    page.draw_rect(pymupdf.Rect(bar_x, y + height / 2 - bh / 2, bar_x + aw, y + height / 2 + bh / 2),
                   color=None, fill=S.PRIMARY)
    # target marker
    tx = bar_x + (target / mx) * bar_w
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(tx, y + 3), pymupdf.Point(tx, y + height - 3))
    shape.finish(color=S.DANGER, width=2)
    shape.commit()
    page.insert_text((bar_x + aw + 4, y + height / 2 + 3), _format_num(actual), fontsize=7, color=S.BODY_TEXT)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 10. Lollipop chart
# ---------------------------------------------------------------------------

def draw_lollipop(page: pymupdf.Page, x: float, y: float, *,
                  items: list[tuple[str, float]],
                  color: tuple = S.ACCENT_TEAL,
                  width: float = S.CONTENT_W,
                  label_w: float = 120,
                  row_h: float = 18) -> float:
    """Lollipop chart (dot on a stick). items = [(label, value), ...]."""
    if not items:
        return y
    mx = max(abs(v) for _, v in items) or 1
    bar_area = width - label_w - 20
    for label, val in items:
        _label_text(page, x, y + row_h - 4, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bx = x + label_w
        bw = abs(val) / mx * bar_area
        mid_y = y + row_h / 2
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(bx, mid_y), pymupdf.Point(bx + bw, mid_y))
        shape.finish(color=color, width=1.5)
        shape.commit()
        page.draw_circle(pymupdf.Point(bx + bw, mid_y), 4, color=None, fill=color)
        page.insert_text((bx + bw + 8, mid_y + 3), _format_num(val), fontsize=7, color=S.DARK_GRAY)
        y += row_h
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 11. Funnel chart
# ---------------------------------------------------------------------------

def draw_funnel(page: pymupdf.Page, x: float, y: float, *,
                stages: list[tuple[str, float]],
                width: float = S.CONTENT_W,
                height: float = 100,
                colors: Optional[list[tuple]] = None) -> float:
    """Funnel chart. stages = [(label, value), ...] in order from widest."""
    if not stages:
        return y
    colors = colors or S.CHART_PALETTE
    mx = max(v for _, v in stages) or 1
    n = len(stages)
    row_h = height / n
    cx = x + width / 2
    for i, (label, val) in enumerate(stages):
        frac = val / mx
        half_w = frac * width / 2
        ry = y + i * row_h
        col = colors[i % len(colors)]
        if i < n - 1:
            next_frac = stages[i + 1][1] / mx
            next_half = next_frac * width / 2
        else:
            next_half = half_w * 0.6
        shape = page.new_shape()
        shape.draw_polyline([
            pymupdf.Point(cx - half_w, ry),
            pymupdf.Point(cx + half_w, ry),
            pymupdf.Point(cx + next_half, ry + row_h),
            pymupdf.Point(cx - next_half, ry + row_h),
        ])
        shape.finish(color=None, fill=col, fill_opacity=0.85, closePath=True)
        shape.commit()
        page.insert_text((cx - len(label) * 2.5, ry + row_h / 2 + 3), label, fontsize=8, color=S.WHITE)
        page.insert_text((cx + half_w + 6, ry + row_h / 2 + 3), _format_num(val), fontsize=7, color=S.DARK_GRAY)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 12. Progress bar
# ---------------------------------------------------------------------------

def draw_progress_bar(page: pymupdf.Page, x: float, y: float, *,
                      value: float, max_val: float = 100,
                      label: str = "",
                      width: float = S.CONTENT_W,
                      height: float = 16,
                      color: tuple = S.ACCENT_TEAL) -> float:
    """Progress bar with label and percentage."""
    frac = min(value / max_val, 1.0) if max_val > 0 else 0
    label_w = 80 if label else 0
    bar_x = x + label_w
    bar_w = width - label_w - 40
    if label:
        _label_text(page, x, y + height - 3, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
    page.draw_rect(pymupdf.Rect(bar_x, y, bar_x + bar_w, y + height), color=None, fill=S.LIGHT_GRAY)
    page.draw_rect(pymupdf.Rect(bar_x, y, bar_x + bar_w * frac, y + height), color=None, fill=color)
    page.insert_text((bar_x + bar_w + 6, y + height - 3), f"{frac * 100:.0f}%",
                     fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 13. Range bar (floating bar lo-hi)
# ---------------------------------------------------------------------------

def draw_range_bar(page: pymupdf.Page, x: float, y: float, *,
                   items: list[tuple[str, float, float]],
                   width: float = S.CONTENT_W,
                   label_w: float = 100,
                   bar_h: float = 14,
                   color: tuple = S.ACCENT_TEAL) -> float:
    """Floating range bar. items = [(label, lo, hi), ...]."""
    if not items:
        return y
    all_vals = [v for _, lo, hi in items for v in (lo, hi)]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    bar_area = width - label_w - 20
    for label, lo, hi in items:
        _label_text(page, x, y + bar_h - 2, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bx = x + label_w
        x1 = bx + ((lo - mn) / rng) * bar_area
        x2 = bx + ((hi - mn) / rng) * bar_area
        page.draw_rect(pymupdf.Rect(x1, y + 1, x2, y + bar_h - 1), color=None, fill=color)
        page.insert_text((x1 - 2, y - 1), _format_num(lo), fontsize=6, color=S.MID_GRAY)
        page.insert_text((x2 + 3, y - 1), _format_num(hi), fontsize=6, color=S.MID_GRAY)
        y += bar_h + S.CHART_BAR_GAP
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 14. Comparison bars (back-to-back horizontal)
# ---------------------------------------------------------------------------

def draw_comparison_bars(page: pymupdf.Page, x: float, y: float, *,
                         items: list[tuple[str, float, float]],
                         labels: tuple[str, str] = ("A", "B"),
                         width: float = S.CONTENT_W,
                         bar_h: float = 14,
                         colors: Optional[tuple[tuple, tuple]] = None) -> float:
    """Back-to-back bars. items = [(label, left_val, right_val), ...]."""
    if not items:
        return y
    c_left, c_right = colors or (S.PRIMARY, S.ACCENT_TEAL)
    all_vals = [v for _, l, r in items for v in (l, r)]
    mx = max(abs(v) for v in all_vals) or 1
    center = x + width / 2
    half_w = (width / 2) - 50
    # header
    page.insert_text((center - half_w - 20, y + 8), labels[0], fontsize=7, color=c_left)
    page.insert_text((center + 10, y + 8), labels[1], fontsize=7, color=c_right)
    y += 14
    for label, lv, rv in items:
        page.insert_text((center - len(label) * 2.5, y + bar_h - 2), label,
                         fontsize=7, color=S.BODY_TEXT)
        lw = (abs(lv) / mx) * half_w
        page.draw_rect(pymupdf.Rect(center - 30 - lw, y, center - 30, y + bar_h), color=None, fill=c_left)
        page.insert_text((center - 30 - lw - 20, y + bar_h - 2), _format_num(lv), fontsize=6, color=S.DARK_GRAY)
        rw = (abs(rv) / mx) * half_w
        page.draw_rect(pymupdf.Rect(center + 30, y, center + 30 + rw, y + bar_h), color=None, fill=c_right)
        page.insert_text((center + 30 + rw + 4, y + bar_h - 2), _format_num(rv), fontsize=6, color=S.DARK_GRAY)
        y += bar_h + S.CHART_BAR_GAP
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 15. Slope chart (before/after)
# ---------------------------------------------------------------------------

def draw_slope(page: pymupdf.Page, x: float, y: float, *,
               items: list[tuple[str, float, float]],
               width: float = S.CONTENT_W,
               height: float = 100) -> float:
    """Slope chart. items = [(label, before, after), ...]."""
    if not items:
        return y
    all_vals = [v for _, b, a in items for v in (b, a)]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    left_x = x + 70
    right_x = x + width - 70
    plot_h = height - 20
    # axes
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(left_x, y), pymupdf.Point(left_x, y + plot_h))
    shape.draw_line(pymupdf.Point(right_x, y), pymupdf.Point(right_x, y + plot_h))
    shape.finish(color=S.LIGHT_GRAY, width=0.5)
    shape.commit()
    page.insert_text((left_x - 20, y - 4), "Before", fontsize=7, color=S.DARK_GRAY)
    page.insert_text((right_x - 10, y - 4), "After", fontsize=7, color=S.DARK_GRAY)
    for i, (label, bv, av) in enumerate(items):
        col = S.CHART_PALETTE[i % len(S.CHART_PALETTE)]
        by_pt = y + plot_h - ((bv - mn) / rng) * plot_h
        ay_pt = y + plot_h - ((av - mn) / rng) * plot_h
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(left_x, by_pt), pymupdf.Point(right_x, ay_pt))
        shape.finish(color=col, width=1.5)
        shape.commit()
        page.draw_circle(pymupdf.Point(left_x, by_pt), 3, color=None, fill=col)
        page.draw_circle(pymupdf.Point(right_x, ay_pt), 3, color=None, fill=col)
        page.insert_text((x, by_pt + 3), f"{label} {_format_num(bv)}", fontsize=6, color=S.DARK_GRAY)
        page.insert_text((right_x + 8, ay_pt + 3), _format_num(av), fontsize=6, color=S.DARK_GRAY)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 16. Dot / strip plot
# ---------------------------------------------------------------------------

def draw_dot_plot(page: pymupdf.Page, x: float, y: float, *,
                  items: list[tuple[str, list[float]]],
                  color: tuple = S.ACCENT_TEAL,
                  width: float = S.CONTENT_W,
                  label_w: float = 100,
                  row_h: float = 16) -> float:
    """Dot/strip plot. items = [(label, [values]), ...]."""
    if not items:
        return y
    all_vals = [v for _, vals in items for v in vals]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    plot_w = width - label_w - 10
    for label, vals in items:
        _label_text(page, x, y + row_h - 3, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bx = x + label_w
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(bx, y + row_h / 2), pymupdf.Point(bx + plot_w, y + row_h / 2))
        shape.finish(color=S.LIGHT_GRAY, width=0.5)
        shape.commit()
        for v in vals:
            dx = bx + ((v - mn) / rng) * plot_w
            page.draw_circle(pymupdf.Point(dx, y + row_h / 2), 3, color=None, fill=color)
        y += row_h
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 17. Box plot (simplified)
# ---------------------------------------------------------------------------

def draw_box_plot(page: pymupdf.Page, x: float, y: float, *,
                  items: list[tuple[str, tuple[float, float, float, float, float]]],
                  width: float = S.CONTENT_W,
                  height: float = 60) -> float:
    """Simplified box plot. items = [(label, (min, q1, median, q3, max)), ...]."""
    if not items:
        return y
    all_vals = [v for _, stats in items for v in stats]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    label_w = 80
    plot_w = width - label_w - 10
    n = len(items)
    row_h = min(height / n, 22)
    for label, (vmin, q1, med, q3, vmax) in items:
        _label_text(page, x, y + row_h - 3, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bx = x + label_w
        mid_y = y + row_h / 2
        x_min = bx + ((vmin - mn) / rng) * plot_w
        x_max = bx + ((vmax - mn) / rng) * plot_w
        x_q1 = bx + ((q1 - mn) / rng) * plot_w
        x_q3 = bx + ((q3 - mn) / rng) * plot_w
        x_med = bx + ((med - mn) / rng) * plot_w
        # whiskers
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(x_min, mid_y), pymupdf.Point(x_q1, mid_y))
        shape.draw_line(pymupdf.Point(x_q3, mid_y), pymupdf.Point(x_max, mid_y))
        shape.finish(color=S.MID_GRAY, width=1)
        shape.commit()
        # box
        bh = row_h * 0.6
        page.draw_rect(pymupdf.Rect(x_q1, mid_y - bh / 2, x_q3, mid_y + bh / 2),
                       color=S.PRIMARY, fill=S.ACCENT_TEAL, fill_opacity=0.3)
        # median
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(x_med, mid_y - bh / 2), pymupdf.Point(x_med, mid_y + bh / 2))
        shape.finish(color=S.PRIMARY, width=2)
        shape.commit()
        # whisker caps
        for wx in (x_min, x_max):
            shape = page.new_shape()
            shape.draw_line(pymupdf.Point(wx, mid_y - 3), pymupdf.Point(wx, mid_y + 3))
            shape.finish(color=S.MID_GRAY, width=1)
            shape.commit()
        y += row_h
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 18. Histogram
# ---------------------------------------------------------------------------

def draw_histogram(page: pymupdf.Page, x: float, y: float, *,
                   values: list[float],
                   bins: int = 10,
                   color: tuple = S.ACCENT_TEAL,
                   width: float = S.CONTENT_W,
                   height: float = 80) -> float:
    """Histogram with automatic binning."""
    if not values:
        return y
    mn, mx = min(values), max(values)
    rng = mx - mn if mx != mn else 1
    bin_w_val = rng / bins
    counts = [0] * bins
    for v in values:
        bi = min(int((v - mn) / bin_w_val), bins - 1)
        counts[bi] += 1
    mc = max(counts) or 1
    bar_w = width / bins
    plot_h = height - 18
    base_y = y + plot_h
    for i, c in enumerate(counts):
        bh = (c / mc) * plot_h
        bx = x + i * bar_w
        page.draw_rect(pymupdf.Rect(bx, base_y - bh, bx + bar_w - 1, base_y), color=None, fill=color)
        if c > 0:
            page.insert_text((bx + 2, base_y - bh - 3), str(c), fontsize=6, color=S.DARK_GRAY)
    for i in range(0, bins + 1, max(1, bins // 5)):
        v = mn + i * bin_w_val
        page.insert_text((x + i * bar_w - 4, base_y + 10), _format_num(v), fontsize=6, color=S.MID_GRAY)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 19. Pie chart (simple)
# ---------------------------------------------------------------------------

def draw_pie(page: pymupdf.Page, cx: float, cy: float, *,
             slices: list[tuple[str, float, tuple]],
             radius: float = S.DONUT_RADIUS,
             show_legend: bool = True,
             legend_x: Optional[float] = None) -> float:
    """Simple filled pie chart. slices = [(label, value, color), ...]."""
    total = sum(v for _, v, _ in slices)
    if total <= 0:
        return cy + radius + S.SPACING_SM
    angle = -90.0
    for label, val, col in slices:
        sweep = (val / total) * 360
        _draw_pie_wedge(page, cx, cy, radius, angle, angle + sweep, col)
        angle += sweep
    if show_legend:
        lx = legend_x or (cx + radius + 14)
        ly = cy - radius + 4
        for label, val, col in slices:
            page.draw_rect(pymupdf.Rect(lx, ly, lx + 8, ly + 8), color=None, fill=col)
            pct = f" ({val / total * 100:.0f}%)" if total > 0 else ""
            page.insert_text((lx + 12, ly + 7), f"{label}{pct}", fontsize=S.CAPTION_SIZE, color=S.BODY_TEXT)
            ly += 14
    return cy + radius + S.SPACING_MD


def _draw_pie_wedge(page: pymupdf.Page, cx: float, cy: float, r: float,
                    start_deg: float, end_deg: float, color: tuple, segments: int = 30) -> None:
    """Draw one filled pie wedge."""
    shape = page.new_shape()
    points = [pymupdf.Point(cx, cy)]
    s = math.radians(start_deg)
    e = math.radians(end_deg)
    step = (e - s) / segments
    for i in range(segments + 1):
        a = s + i * step
        points.append(pymupdf.Point(cx + r * math.cos(a), cy + r * math.sin(a)))
    if len(points) >= 3:
        shape.draw_polyline(points)
        shape.finish(color=None, fill=color, closePath=True)
        shape.commit()


# ---------------------------------------------------------------------------
# 20. Dumbbell chart
# ---------------------------------------------------------------------------

def draw_dumbbell(page: pymupdf.Page, x: float, y: float, *,
                  items: list[tuple[str, float, float]],
                  colors: Optional[tuple[tuple, tuple]] = None,
                  width: float = S.CONTENT_W,
                  label_w: float = 100,
                  row_h: float = 18) -> float:
    """Dumbbell chart (two dots connected). items = [(label, val_a, val_b), ...]."""
    if not items:
        return y
    c1, c2 = colors or (S.PRIMARY, S.ACCENT_TEAL)
    all_vals = [v for _, a, b in items for v in (a, b)]
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    plot_w = width - label_w - 20
    for label, va, vb in items:
        _label_text(page, x, y + row_h - 3, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bx = x + label_w
        mid_y = y + row_h / 2
        xa = bx + ((va - mn) / rng) * plot_w
        xb = bx + ((vb - mn) / rng) * plot_w
        shape = page.new_shape()
        shape.draw_line(pymupdf.Point(xa, mid_y), pymupdf.Point(xb, mid_y))
        shape.finish(color=S.MID_GRAY, width=1.5)
        shape.commit()
        page.draw_circle(pymupdf.Point(xa, mid_y), 4, color=None, fill=c1)
        page.draw_circle(pymupdf.Point(xb, mid_y), 4, color=None, fill=c2)
        y += row_h
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 21. Waffle / unit chart (10x10 grid)
# ---------------------------------------------------------------------------

def draw_waffle(page: pymupdf.Page, x: float, y: float, *,
                value: float, total: float = 100,
                label: str = "",
                color: tuple = S.ACCENT_TEAL,
                size: float = 60) -> float:
    """10x10 waffle/unit chart showing proportion."""
    filled = int(round((value / total) * 100)) if total > 0 else 0
    filled = max(0, min(100, filled))
    cell = size / 10
    gap = 1
    for row in range(10):
        for col in range(10):
            idx = (9 - row) * 10 + col
            cx_r = x + col * (cell + gap)
            cy_r = y + row * (cell + gap)
            fill = color if idx < filled else S.LIGHT_GRAY
            page.draw_rect(pymupdf.Rect(cx_r, cy_r, cx_r + cell, cy_r + cell), color=None, fill=fill)
    if label:
        page.insert_text((x + size + 8, y + size / 2), label, fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        page.insert_text((x + size + 8, y + size / 2 + 14), f"{value:.0f}/{total:.0f}",
                         fontsize=S.CAPTION_SIZE, color=S.DARK_GRAY)
    return y + size + S.SPACING_MD


# ---------------------------------------------------------------------------
# 22. Enhanced metric card (with delta and mini sparkline)
# ---------------------------------------------------------------------------

def draw_metric_card(page: pymupdf.Page, x: float, y: float, *,
                     label: str, value: str,
                     delta: Optional[str] = None,
                     trend_values: Optional[Sequence[float]] = None,
                     width: float = 150, height: float = 65,
                     accent: tuple = S.ACCENT_TEAL) -> float:
    """Enhanced KPI card with delta indicator and optional sparkline."""
    rect = pymupdf.Rect(x, y, x + width, y + height)
    page.draw_rect(rect, color=S.LIGHT_GRAY, fill=S.NEAR_WHITE, width=0.5)
    page.draw_rect(pymupdf.Rect(x, y, x + 3, y + height), color=None, fill=accent)
    page.insert_text((x + 10, y + 22), value, fontsize=S.METRIC_VALUE_SIZE - 6, color=S.BODY_TEXT)
    page.insert_text((x + 10, y + 34), label, fontsize=S.METRIC_LABEL_SIZE, color=S.DARK_GRAY)
    if delta:
        is_pos = delta.startswith("+") or (not delta.startswith("-") and not delta.startswith("0"))
        dcol = S.SUCCESS if is_pos else S.DANGER
        page.insert_text((x + 10, y + 48), delta, fontsize=8, color=dcol)
    if trend_values and len(trend_values) >= 2:
        spark_w = width - 20
        spark_h = 14
        spark_y = y + height - spark_h - 4
        draw_sparkline(page, x + 10, spark_y, values=trend_values,
                       width=spark_w, height=spark_h, color=accent,
                       fill=False, show_endpoints=False)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 23. Mini table with conditional coloring
# ---------------------------------------------------------------------------

def draw_mini_table(page: pymupdf.Page, x: float, y: float, *,
                    headers: list[str],
                    rows: list[list[str]],
                    highlights: Optional[dict[tuple[int, int], tuple]] = None,
                    width: float = S.CONTENT_W,
                    row_h: float = 16) -> float:
    """Mini table with optional cell highlights. highlights = {(row, col): color}."""
    if not headers or not rows:
        return y
    n_cols = len(headers)
    col_w = width / n_cols
    highlights = highlights or {}
    # header
    page.draw_rect(pymupdf.Rect(x, y, x + width, y + row_h), color=None, fill=S.PRIMARY)
    for ci, h in enumerate(headers):
        page.insert_text((x + ci * col_w + 4, y + row_h - 4), h,
                         fontsize=S.TABLE_HEADER_SIZE, color=S.WHITE)
    y += row_h
    for ri, row in enumerate(rows):
        bg = S.NEAR_WHITE if ri % 2 == 0 else S.WHITE
        page.draw_rect(pymupdf.Rect(x, y, x + width, y + row_h), color=None, fill=bg)
        for ci, cell in enumerate(row):
            if (ri, ci) in highlights:
                page.draw_rect(pymupdf.Rect(x + ci * col_w, y, x + (ci + 1) * col_w, y + row_h),
                               color=None, fill=highlights[(ri, ci)], fill_opacity=0.2)
            page.insert_text((x + ci * col_w + 4, y + row_h - 4), str(cell)[:20],
                             fontsize=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        y += row_h
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 24. Diverging bar chart (pos/neg from center)
# ---------------------------------------------------------------------------

def draw_diverging_bars(page: pymupdf.Page, x: float, y: float, *,
                        items: list[tuple[str, float]],
                        width: float = S.CONTENT_W,
                        label_w: float = 80,
                        bar_h: float = 14) -> float:
    """Diverging bars growing left/right from center. items = [(label, value), ...]."""
    if not items:
        return y
    mx = max(abs(v) for _, v in items) or 1
    bar_area = (width - label_w) / 2
    center_x = x + label_w + bar_area
    # center line
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(center_x, y), pymupdf.Point(center_x, y + len(items) * (bar_h + S.CHART_BAR_GAP)))
    shape.finish(color=S.MID_GRAY, width=0.5)
    shape.commit()
    for label, val in items:
        _label_text(page, x, y + bar_h - 2, label, size=S.TABLE_BODY_SIZE, color=S.BODY_TEXT)
        bw = (abs(val) / mx) * bar_area
        col = S.SUCCESS if val >= 0 else S.DANGER
        if val >= 0:
            page.draw_rect(pymupdf.Rect(center_x, y, center_x + bw, y + bar_h), color=None, fill=col)
            page.insert_text((center_x + bw + 4, y + bar_h - 2), _format_num(val), fontsize=7, color=S.DARK_GRAY)
        else:
            page.draw_rect(pymupdf.Rect(center_x - bw, y, center_x, y + bar_h), color=None, fill=col)
            page.insert_text((center_x - bw - 20, y + bar_h - 2), _format_num(val), fontsize=7, color=S.DARK_GRAY)
        y += bar_h + S.CHART_BAR_GAP
    return y + S.SPACING_SM


# ---------------------------------------------------------------------------
# 25. Stacked area chart
# ---------------------------------------------------------------------------

def draw_stacked_area(page: pymupdf.Page, x: float, y: float, *,
                      series: list[tuple[str, list[float], tuple]],
                      width: float = S.CONTENT_W,
                      height: float = 100) -> float:
    """Stacked area chart. series = [(name, values, color), ...] bottom to top."""
    if not series or not series[0][1]:
        return y
    n = len(series[0][1])
    step = width / max(n - 1, 1)
    plot_h = height - 20
    base_y = y + plot_h
    # cumulative sums
    cumulative = [[0.0] * n]
    for _, vals, _ in series:
        prev = cumulative[-1]
        cumulative.append([prev[i] + vals[i] for i in range(n)])
    mx = max(cumulative[-1]) or 1
    for si in range(len(series) - 1, -1, -1):
        name, _, col = series[si]
        top = cumulative[si + 1]
        bot = cumulative[si]
        pts_top = [pymupdf.Point(x + i * step, base_y - (top[i] / mx) * plot_h) for i in range(n)]
        pts_bot = [pymupdf.Point(x + i * step, base_y - (bot[i] / mx) * plot_h) for i in range(n - 1, -1, -1)]
        shape = page.new_shape()
        shape.draw_polyline(pts_top + pts_bot)
        shape.finish(color=None, fill=col, fill_opacity=0.65, closePath=True)
        shape.commit()
    # legend
    lx = x
    ly = y + height - 4
    for name, _, col in series:
        page.draw_rect(pymupdf.Rect(lx, ly - 5, lx + 8, ly + 1), color=None, fill=col)
        page.insert_text((lx + 10, ly), name, fontsize=7, color=S.DARK_GRAY)
        lx += S.text_width(name, 7) + 22
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 26. Step chart
# ---------------------------------------------------------------------------

def draw_step_chart(page: pymupdf.Page, x: float, y: float, *,
                    values: Sequence[float],
                    width: float = S.CONTENT_W,
                    height: float = 60,
                    color: tuple = S.ACCENT_TEAL) -> float:
    """Step/staircase chart."""
    if len(values) < 2:
        return y + height
    mn, mx = min(values), max(values)
    rng = mx - mn if mx != mn else 1
    n = len(values)
    step = width / n
    plot_h = height - 14
    pts = []
    for i, v in enumerate(values):
        py = y + plot_h - ((v - mn) / rng) * (plot_h - 4)
        pts.append(pymupdf.Point(x + i * step, py))
        pts.append(pymupdf.Point(x + (i + 1) * step, py))
    shape = page.new_shape()
    shape.draw_polyline(pts)
    shape.finish(color=color, width=1.5, fill=None)
    shape.commit()
    page.insert_text((pts[0].x, pts[0].y - 4), _format_num(values[0]), fontsize=7, color=S.DARK_GRAY)
    page.insert_text((pts[-1].x - 10, pts[-1].y - 4), _format_num(values[-1]), fontsize=7, color=S.DARK_GRAY)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 27. Band chart (confidence interval)
# ---------------------------------------------------------------------------

def draw_band_chart(page: pymupdf.Page, x: float, y: float, *,
                    values: Sequence[float],
                    lo: Sequence[float],
                    hi: Sequence[float],
                    width: float = S.CONTENT_W,
                    height: float = 80,
                    color: tuple = S.ACCENT_TEAL) -> float:
    """Line chart with confidence band (lo-hi shading)."""
    n = len(values)
    if n < 2 or len(lo) != n or len(hi) != n:
        return y + height
    all_vals = list(values) + list(lo) + list(hi)
    mn, mx = min(all_vals), max(all_vals)
    rng = mx - mn if mx != mn else 1
    step_x = width / (n - 1)
    plot_h = height - 14
    def _py(v: float) -> float:
        return y + plot_h - ((v - mn) / rng) * (plot_h - 4)
    # band fill
    pts_hi = [pymupdf.Point(x + i * step_x, _py(hi[i])) for i in range(n)]
    pts_lo = [pymupdf.Point(x + i * step_x, _py(lo[i])) for i in range(n - 1, -1, -1)]
    shape = page.new_shape()
    shape.draw_polyline(pts_hi + pts_lo)
    shape.finish(color=None, fill=color, fill_opacity=0.15, closePath=True)
    shape.commit()
    # center line
    pts = [pymupdf.Point(x + i * step_x, _py(values[i])) for i in range(n)]
    shape = page.new_shape()
    shape.draw_polyline(pts)
    shape.finish(color=color, width=1.5, fill=None)
    shape.commit()
    page.draw_circle(pts[0], 2, color=None, fill=color)
    page.draw_circle(pts[-1], 2, color=None, fill=color)
    return y + height + S.SPACING_SM


# ---------------------------------------------------------------------------
# 28. Tornado / sensitivity chart
# ---------------------------------------------------------------------------

def draw_tornado(page: pymupdf.Page, x: float, y: float, *,
                 items: list[tuple[str, float, float]],
                 width: float = S.CONTENT_W,
                 height: float = 100) -> float:
    """Tornado chart. items = [(label, low_impact, high_impact), ...]."""
    if not items:
        return y
    label_w = 90
    all_vals = [v for _, lo, hi in items for v in (lo, hi)]
    mx = max(abs(v) for v in all_vals) or 1
    bar_area = (width - label_w) / 2
    center_x = x + label_w + bar_area
    n = len(items)
    bar_h = min((height - 10) / n, 16)
    # center line
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(center_x, y), pymupdf.Point(center_x, y + n * bar_h))
    shape.finish(color=S.MID_GRAY, width=0.5)
    shape.commit()
    for i, (label, lo, hi) in enumerate(items):
        ry = y + i * bar_h
        _label_text(page, x, ry + bar_h - 2, label, size=7, color=S.BODY_TEXT)
        lw = (abs(lo) / mx) * bar_area
        page.draw_rect(pymupdf.Rect(center_x - lw, ry + 1, center_x, ry + bar_h - 1),
                       color=None, fill=S.INFO_BLUE)
        hw = (abs(hi) / mx) * bar_area
        page.draw_rect(pymupdf.Rect(center_x, ry + 1, center_x + hw, ry + bar_h - 1),
                       color=None, fill=S.ACCENT_WARM)
    return y + n * bar_h + S.SPACING_MD


# ---------------------------------------------------------------------------
# 29. Pareto chart (bars + cumulative line)
# ---------------------------------------------------------------------------

def draw_pareto(page: pymupdf.Page, x: float, y: float, *,
                items: list[tuple[str, float]],
                width: float = S.CONTENT_W,
                height: float = 100) -> float:
    """Pareto chart: bars sorted descending + cumulative percentage line."""
    if not items:
        return y
    sorted_items = sorted(items, key=lambda t: -t[1])
    total = sum(v for _, v in sorted_items) or 1
    mx = sorted_items[0][1] if sorted_items else 1
    n = len(sorted_items)
    bar_w = min(width / n * 0.75, 40)
    gap = (width - n * bar_w) / max(n, 1)
    plot_h = height - 24
    base_y = y + plot_h
    cum = 0.0
    cum_pts = []
    for i, (label, val) in enumerate(sorted_items):
        bx = x + i * (bar_w + gap) + gap / 2
        bh = (val / mx) * plot_h
        page.draw_rect(pymupdf.Rect(bx, base_y - bh, bx + bar_w, base_y),
                       color=None, fill=S.PRIMARY)
        page.insert_text((bx, base_y + 10), label[:6], fontsize=6, color=S.DARK_GRAY)
        cum += val
        cum_pct = cum / total
        cum_y = base_y - cum_pct * plot_h
        cum_pts.append(pymupdf.Point(bx + bar_w / 2, cum_y))
    if len(cum_pts) >= 2:
        shape = page.new_shape()
        shape.draw_polyline(cum_pts)
        shape.finish(color=S.ACCENT_WARM, width=1.5, fill=None)
        shape.commit()
        for p in cum_pts:
            page.draw_circle(p, 2, color=None, fill=S.ACCENT_WARM)
    # 80% line
    pct80_y = base_y - 0.8 * plot_h
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(x, pct80_y), pymupdf.Point(x + width, pct80_y))
    shape.finish(color=S.DANGER, width=0.5, dashes="[3 3]")
    shape.commit()
    page.insert_text((x + width - 20, pct80_y - 3), "80%", fontsize=6, color=S.DANGER)
    return y + height + S.SPACING_MD


# ---------------------------------------------------------------------------
# 30. Timeline
# ---------------------------------------------------------------------------

def draw_timeline(page: pymupdf.Page, x: float, y: float, *,
                  events: list[tuple[str, str]],
                  width: float = S.CONTENT_W,
                  height: float = 60) -> float:
    """Horizontal timeline. events = [(date_label, description), ...]."""
    if not events:
        return y
    n = len(events)
    mid_y = y + height / 2
    shape = page.new_shape()
    shape.draw_line(pymupdf.Point(x + 10, mid_y), pymupdf.Point(x + width - 10, mid_y))
    shape.finish(color=S.MID_GRAY, width=1.5)
    shape.commit()
    step = (width - 20) / max(n - 1, 1)
    for i, (dt, desc) in enumerate(events):
        ex = x + 10 + i * step
        col = S.CHART_PALETTE[i % len(S.CHART_PALETTE)]
        page.draw_circle(pymupdf.Point(ex, mid_y), 4, color=None, fill=col)
        if i % 2 == 0:
            page.insert_text((ex - 8, mid_y - 12), dt, fontsize=7, color=S.BODY_TEXT)
            page.insert_text((ex - 8, mid_y - 22), desc[:18], fontsize=6, color=S.DARK_GRAY)
        else:
            page.insert_text((ex - 8, mid_y + 18), dt, fontsize=7, color=S.BODY_TEXT)
            page.insert_text((ex - 8, mid_y + 28), desc[:18], fontsize=6, color=S.DARK_GRAY)
    return y + height + S.SPACING_MD


# ===========================================================================
# Chart registry — metadata for intelligent chart selection
# ===========================================================================

CHART_REGISTRY: dict[str, dict] = {
    # --- Original 10 ---
    "h_bars": {
        "name": "Horizontal Bar Chart", "best_for": "ranked comparisons, top-N lists",
        "data_needs": "categorical + numeric", "min_items": 2,
    },
    "stacked_bar": {
        "name": "Stacked Horizontal Bar", "best_for": "part-of-whole for one category row",
        "data_needs": "segments with values and colors", "min_items": 2,
    },
    "sparkline": {
        "name": "Sparkline", "best_for": "inline trend preview",
        "data_needs": "time-series numeric", "min_items": 2,
    },
    "gauge": {
        "name": "Gauge / Ring", "best_for": "single metric vs maximum",
        "data_needs": "one value + max", "min_items": 1,
    },
    "donut": {
        "name": "Donut Chart", "best_for": "proportional composition with center space",
        "data_needs": "categorical + numeric slices", "min_items": 2,
    },
    "waterfall": {
        "name": "Waterfall Chart", "best_for": "build-up or breakdown (income to profit)",
        "data_needs": "sequential add/subtract items", "min_items": 3,
    },
    "benford": {
        "name": "Benford Chart", "best_for": "leading-digit distribution (books integrity)",
        "data_needs": "observed + expected arrays of 9", "min_items": 9,
    },
    "kpi_card": {
        "name": "KPI Card", "best_for": "single headline metric",
        "data_needs": "label + value string", "min_items": 1,
    },
    "status_dot": {
        "name": "Status Dot", "best_for": "traffic-light status indicator",
        "data_needs": "status string", "min_items": 1,
    },
    "trend_arrow": {
        "name": "Trend Arrow", "best_for": "directional indicator (up/down/flat)",
        "data_needs": "direction string", "min_items": 1,
    },
    # --- Extended 30 ---
    "line_chart": {
        "name": "Multi-Series Line Chart", "best_for": "comparing trends across categories over time",
        "data_needs": "multiple time-series", "min_items": 2,
    },
    "area_chart": {
        "name": "Area Chart", "best_for": "showing volume/magnitude of a single trend",
        "data_needs": "single time-series", "min_items": 2,
    },
    "grouped_bars": {
        "name": "Grouped Vertical Bars", "best_for": "comparing multiple metrics per category",
        "data_needs": "groups with per-series values", "min_items": 2,
    },
    "v_bars": {
        "name": "Vertical Bar Chart", "best_for": "simple category comparison",
        "data_needs": "categorical + numeric", "min_items": 2,
    },
    "scatter": {
        "name": "Scatter Plot", "best_for": "correlation between two variables",
        "data_needs": "x-y numeric pairs", "min_items": 3,
    },
    "bubble": {
        "name": "Bubble Chart", "best_for": "three-variable comparison (x, y, size)",
        "data_needs": "x-y-size-label tuples", "min_items": 2,
    },
    "radar": {
        "name": "Radar / Spider Chart", "best_for": "multi-dimensional profile comparison",
        "data_needs": "axis names + values (3+ axes)", "min_items": 3,
    },
    "heatmap": {
        "name": "Heatmap", "best_for": "matrix patterns, monthly-weekly views",
        "data_needs": "2D numeric matrix + row/col labels", "min_items": 4,
    },
    "bullet": {
        "name": "Bullet Chart", "best_for": "actual vs target with qualitative ranges",
        "data_needs": "actual + target + ranges", "min_items": 1,
    },
    "lollipop": {
        "name": "Lollipop Chart", "best_for": "clean ranked comparison (less ink than bars)",
        "data_needs": "categorical + numeric", "min_items": 2,
    },
    "funnel": {
        "name": "Funnel Chart", "best_for": "sequential stage drop-off (pipeline, conversion)",
        "data_needs": "stages with values, ordered", "min_items": 2,
    },
    "progress_bar": {
        "name": "Progress Bar", "best_for": "completion towards a goal",
        "data_needs": "value + max", "min_items": 1,
    },
    "range_bar": {
        "name": "Range Bar", "best_for": "showing lo-hi ranges per category",
        "data_needs": "categorical + lo + hi", "min_items": 2,
    },
    "comparison_bars": {
        "name": "Back-to-Back Bars", "best_for": "comparing two series side-by-side",
        "data_needs": "categorical + two numeric columns", "min_items": 2,
    },
    "slope": {
        "name": "Slope Chart", "best_for": "before-after or period-to-period change",
        "data_needs": "categorical + before + after", "min_items": 2,
    },
    "dot_plot": {
        "name": "Dot Plot", "best_for": "distribution spread per category",
        "data_needs": "categorical + list of values", "min_items": 2,
    },
    "box_plot": {
        "name": "Box Plot", "best_for": "distribution summary (min/q1/med/q3/max)",
        "data_needs": "categorical + 5-number summary", "min_items": 1,
    },
    "histogram": {
        "name": "Histogram", "best_for": "frequency distribution of a numeric variable",
        "data_needs": "list of numeric values", "min_items": 5,
    },
    "pie": {
        "name": "Pie Chart", "best_for": "simple proportional composition (2-6 slices)",
        "data_needs": "categorical + numeric slices", "min_items": 2,
    },
    "dumbbell": {
        "name": "Dumbbell Chart", "best_for": "gap between two values per category",
        "data_needs": "categorical + two values", "min_items": 2,
    },
    "waffle": {
        "name": "Waffle Chart", "best_for": "proportion out of 100 (accessible pie alternative)",
        "data_needs": "value + total", "min_items": 1,
    },
    "metric_card": {
        "name": "Enhanced Metric Card", "best_for": "headline metric with delta and trend",
        "data_needs": "label + value + optional delta + trend", "min_items": 1,
    },
    "mini_table": {
        "name": "Mini Table", "best_for": "small data table with conditional highlights",
        "data_needs": "headers + rows + optional highlights", "min_items": 1,
    },
    "diverging_bars": {
        "name": "Diverging Bar Chart", "best_for": "positive vs negative values from center",
        "data_needs": "categorical + signed numeric", "min_items": 2,
    },
    "stacked_area": {
        "name": "Stacked Area Chart", "best_for": "cumulative composition over time",
        "data_needs": "multiple same-length series", "min_items": 2,
    },
    "step_chart": {
        "name": "Step Chart", "best_for": "discrete state changes over time",
        "data_needs": "time-series numeric", "min_items": 2,
    },
    "band_chart": {
        "name": "Confidence Band Chart", "best_for": "trend with uncertainty range (CI)",
        "data_needs": "values + lo + hi arrays", "min_items": 2,
    },
    "tornado": {
        "name": "Tornado Chart", "best_for": "sensitivity analysis (two-sided impact)",
        "data_needs": "categorical + low + high impact", "min_items": 2,
    },
    "pareto": {
        "name": "Pareto Chart", "best_for": "80/20 analysis (bars + cumulative line)",
        "data_needs": "categorical + numeric (sorted by value)", "min_items": 2,
    },
    "timeline": {
        "name": "Timeline", "best_for": "chronological events or milestones",
        "data_needs": "date-label + description pairs", "min_items": 2,
    },
}
