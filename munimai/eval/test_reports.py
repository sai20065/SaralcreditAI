"""Smoke tests for the consulting-grade report generators."""

import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))

import pymupdf
import pytest

from backend.reports import styles as S
from backend.reports import charts as C
from backend.reports import components as P


class TestStyles:
    def test_colors_are_rgb_tuples(self):
        for name in ("PRIMARY", "SECONDARY", "ACCENT_GOLD", "WHITE", "BODY_TEXT",
                      "SUCCESS", "WARNING", "DANGER"):
            c = getattr(S, name)
            assert isinstance(c, tuple) and len(c) == 3
            assert all(0 <= v <= 1 for v in c)

    def test_chart_palette_has_colors(self):
        assert len(S.CHART_PALETTE) >= 5

    def test_page_dimensions(self):
        assert S.PAGE_W == 595
        assert S.PAGE_H == 842
        assert S.CONTENT_W == S.PAGE_W - S.MARGIN_L - S.MARGIN_R


class TestCharts:
    @pytest.fixture
    def page(self):
        doc = pymupdf.open()
        p = doc.new_page(width=595, height=842)
        yield p
        doc.close()

    def test_h_bars(self, page):
        y = C.draw_h_bars(page, 50, 100,
                          items=[("Alpha", 42), ("Beta", 28), ("Gamma", 15)])
        assert y > 100

    def test_sparkline(self, page):
        y = C.draw_sparkline(page, 50, 100,
                             values=[10, 20, 15, 30, 25, 35])
        assert y > 100

    def test_gauge(self, page):
        y = C.draw_gauge(page, 100, 200, value=72, label="Score")
        assert y > 200

    def test_donut(self, page):
        y = C.draw_donut(page, 100, 200,
                         slices=[("A", 40, S.PRIMARY), ("B", 30, S.ACCENT_GOLD), ("C", 30, S.ACCENT_TEAL)])
        assert y > 200

    def test_waterfall(self, page):
        y = C.draw_waterfall(page, 50, 100,
                             items=[("Income", 1000, "start"), ("Cost", 600, "subtract"), ("Net", 400, "total")])
        assert y > 100

    def test_kpi_card(self, page):
        y = C.draw_kpi_card(page, 50, 100, label="Revenue", value="Rs 42L")
        assert y > 100

    def test_benford(self, page):
        obs = [30, 17, 12, 10, 8, 7, 6, 5, 5]
        exp = [30.1, 17.6, 12.5, 9.7, 7.9, 6.7, 5.8, 5.1, 4.6]
        y = C.draw_benford(page, 50, 100, observed=obs, expected=exp)
        assert y > 100


class TestComponents:
    @pytest.fixture
    def doc_and_page(self):
        doc = pymupdf.open()
        p = doc.new_page(width=595, height=842)
        yield doc, p
        doc.close()

    def test_cover(self, doc_and_page):
        _, page = doc_and_page
        P.draw_cover(page, title="Test Report", business_name="Acme", date_str="29 Nov 2026")

    def test_section_header(self, doc_and_page):
        _, page = doc_and_page
        P.reset_exhibit_counter()
        y = P.draw_section_header(page, 100, title="Test Section")
        assert y > 100

    def test_takeaways_box(self, doc_and_page):
        _, page = doc_and_page
        y = P.draw_takeaways_box(page, 100, bullets=["Point one", "Point two", "Point three"])
        assert y > 100

    def test_table(self, doc_and_page):
        _, page = doc_and_page
        y = P.draw_table(page, 100,
                         headers=["Name", "Value"],
                         rows=[["Foo", "42"], ["Bar", "99"]])
        assert y > 100

    def test_metric_row(self, doc_and_page):
        _, page = doc_and_page
        y = P.draw_metric_row(page, 100, metrics=[
            {"label": "Score", "value": "85"},
            {"label": "Band", "value": "Strong"},
        ])
        assert y > 100

    def test_recommendation_card(self, doc_and_page):
        _, page = doc_and_page
        y = P.draw_recommendation_card(page, 100,
                                       title="Test recommendation",
                                       reason="Because reasons that are quite detailed and long enough to wrap",
                                       action="Do the thing", severity="warn", gain=15)
        assert y > 100

    def test_footer_stamping(self, doc_and_page):
        doc, _ = doc_and_page
        P.stamp_all_footers(doc)

    def test_needs_new_page(self):
        assert P.needs_new_page(800, 60) is True
        assert P.needs_new_page(100, 60) is False

    def test_body_text(self, doc_and_page):
        _, page = doc_and_page
        y = P.draw_body_text(page, 100, "This is a test paragraph that should wrap nicely.")
        assert y > 100

    def test_divider(self, doc_and_page):
        _, page = doc_and_page
        y = P.draw_divider(page, 100)
        assert y > 100
