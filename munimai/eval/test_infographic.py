"""
The infographic enhancer (backend/docgen/infographic.py): charts and statistical callouts added to a generated PDF.

Proves: every chart type the enhancer offers for a piece of data actually draws, the choice falls back to fixed rules with no model,
the Lyzr chart-picker's answer is gated, an enhanced document still passes the security check and gets its QR page, and the charts
change nothing but the added pages. Uses the real Postgres with a throwaway business; no model, no network, no Lyzr.

Run (from munimai/):  python -m pytest eval/test_infographic.py -v
"""

from __future__ import annotations

import os

import psycopg
import pymupdf
import pytest
from dotenv import load_dotenv

from backend.agents import lyzr_chartpicker
from backend.agents.doc_agent import DocAgent
from backend.docgen import infographic as ig
from backend.docgen import store
from backend.docgen.ir import Doc
from test_docgen_sections import make_business

load_dotenv()


@pytest.fixture(scope="module")
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    c._made = []                                                                # type: ignore[attr-defined]
    yield c
    c.rollback()
    for bid in c._made:
        c.execute("DELETE FROM businesses WHERE id=%s", (bid,))
    c.commit()
    c.close()


@pytest.fixture(scope="module")
def biz(conn):
    bid = make_business(conn, name="Infographic Test Unit", months=8, receivables=True)
    conn.commit()
    return bid


@pytest.fixture(autouse=True)
def audit_file(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "AUDIT_PATH", tmp_path / "docgen_audit.jsonl")


def generate(conn, biz, **ctx):
    conn.commit()
    return DocAgent(conn, None, None, summary_llm=None).generate(biz, "business_profile", ctx)


def pages(data: bytes) -> int:
    with pymupdf.open(stream=data, filetype="pdf") as d:
        return d.page_count


def stored_doc(conn, biz, g) -> Doc:
    return Doc.from_dict(store.get(conn, biz, g.doc_id)["ir"])


# ------------------------------------------------------------------------------------------------ the catalogue
L6 = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
V6 = [10.0, 14.0, 9.0, 18.0, 15.0, 21.0]
SAMPLE = {"values": V6, "labels": L6, "series": {"Income": V6, "Expenses": [7, 8, 6, 9, 9, 12]},
          "items": [("A", 50.0), ("B", 30.0), ("C", 20.0)], "slices": [("A", 50.0), ("B", 30.0), ("C", 20.0)],
          "value": 72.0, "max_val": 100.0, "label": "Score", "threshold": 60.0,
          "expected": [30.1, 17.6, 12.5, 9.7, 7.9, 6.7, 5.8, 5.1, 4.6], "observed": [28, 19, 13, 10, 8, 6, 6, 5, 5],
          "metrics": [{"label": "DSO", "text": "41 days", "value": 41}, {"label": "HHI", "text": "0.38", "value": 0.38}],
          "markers": [2, 4], "pairs": [("Jan", 10.0, 7.0), ("Feb", 14.0, 8.0), ("Mar", 9.0, 6.0)],
          "pair_labels": ("Income", "Expenses"), "bubbles": [(1.0, 2.0, 5.0, "a"), (2.0, 3.0, 8.0, "b"), (3.0, 1.0, 3.0, "c")],
          "lo": [8, 12, 7, 16, 13, 19], "hi": [12, 16, 11, 20, 17, 23]}
OVERRIDES = {"waterfall": {"items": [("Income", 100.0, "start"), ("Expenses", 60.0, "subtract"), ("Net", 40.0, "total")]}}


def test_the_registry_has_forty_chart_types_each_with_its_own_drawer():
    assert len(ig.CHART_REGISTRY) == 40
    assert set(ig.CHART_REGISTRY) == set(ig._DRAWERS)
    assert len({m["draw"] for m in ig.CHART_REGISTRY.values()}) == 40, "two chart types must not share one drawer"
    assert {m["family"] for m in ig.CHART_REGISTRY.values()} >= {"trend", "bar", "proportion", "comparison", "stat", "metric", "flow"}


@pytest.mark.parametrize("chart_type", sorted(ig.CHART_REGISTRY))
def test_every_chart_type_draws_from_sample_data(chart_type):
    d = pymupdf.open()
    page = d.new_page(width=595, height=842)
    y = ig._DRAWERS[chart_type](page, 50, 80, {**SAMPLE, **OVERRIDES.get(chart_type, {})}, 495)
    assert y > 80 and page.get_drawings(), f"{chart_type} drew nothing"
    d.close()


def test_a_chart_type_that_cannot_draw_from_the_data_is_never_offered():
    assert ig._drawable("sparkline", {"values": V6}) and not ig._drawable("sparkline", {}) and not ig._drawable("no_such_chart", SAMPLE)
    assert not ig._drawable("comparison_bars", {"values": V6})


def test_every_chart_type_offered_for_real_data_draws_without_error(conn, biz):
    g = generate(conn, biz)
    opps = ig.analyse(stored_doc(conn, biz, g), conn, biz)
    assert opps, "a business with eight months of books must give at least one chart opportunity"
    drawn = set()
    for o in opps:
        assert o.chart_types_possible and set(o.chart_types_possible) <= set(ig.CHART_REGISTRY)
        for ct in o.chart_types_possible:
            d = pymupdf.open()
            page = d.new_page(width=595, height=842)
            y = ig._DRAWERS[ct](page, 50, 80, o.data, 495)
            assert y > 80, (o.section_key, ct)
            d.close()
            drawn.add(ct)
    assert len(drawn) >= 8, drawn


def test_opportunities_come_back_most_useful_first(conn, biz):
    opps = ig.analyse(stored_doc(conn, biz, generate(conn, biz)), conn, biz)
    assert [o.priority for o in opps] == sorted((o.priority for o in opps), reverse=True)


# ------------------------------------------------------------------------------------------------ choosing
def test_with_no_model_the_fixed_rules_pick_valid_charts(conn, biz):
    doc = stored_doc(conn, biz, generate(conn, biz))
    opps = ig.analyse(doc, conn, biz)
    sels = ig.select_charts(opps, doc, llm=None)
    assert 0 < len(sels) <= 8
    assert all(s.chart_type in opps[s.opportunity_idx].chart_types_possible for s in sels)


def test_a_local_model_that_picks_an_unoffered_chart_gets_the_fixed_rules_instead(conn, biz):
    doc = stored_doc(conn, biz, generate(conn, biz))
    opps = ig.analyse(doc, conn, biz)

    class Wrong:
        def json_call(self, system, user, **kw):
            return {"selections": [{"idx": 0, "chart_type": "not_a_chart", "caption": "x"}, {"idx": 999, "chart_type": "radar"}]}

    sels = ig.select_charts(opps, doc, llm=Wrong())
    assert sels and all(s.chart_type in opps[s.opportunity_idx].chart_types_possible for s in sels)


def test_a_good_pick_is_used_and_a_caption_with_a_number_is_replaced_by_the_code_written_reason(conn, biz):
    doc = stored_doc(conn, biz, generate(conn, biz))
    opps = ig.analyse(doc, conn, biz)
    ct = opps[0].chart_types_possible[-1]

    class Good:
        def json_call(self, system, user, **kw):
            return {"selections": [{"idx": 0, "chart_type": ct, "caption": "Sales rose 99 percent"}]}

    sels = ig.select_charts(opps, doc, llm=Good())
    assert [(s.opportunity_idx, s.chart_type) for s in sels] == [(0, ct)] and sels[0].caption == opps[0].reason


def test_the_lyzr_picker_is_never_used_for_a_real_business(conn, biz, monkeypatch):
    doc = stored_doc(conn, biz, generate(conn, biz))
    opps = ig.analyse(doc, conn, biz)
    monkeypatch.setenv("LYZR_CHARTS", "1")
    monkeypatch.setattr(lyzr_chartpicker, "_call_lyzr", lambda p: pytest.fail("a real business reached Lyzr"))
    assert ig.select_charts(opps, doc, conn=conn, business_id=biz)


# ------------------------------------------------------------------------------------------------ the whole document
def test_an_enhanced_pdf_gains_chart_pages_keeps_its_content_and_still_passes_the_security_check(conn, biz):
    plain = generate(conn, biz)
    rich = generate(conn, biz, enhance=True)
    assert rich.metrics.get("enhanced") is True and "enhanced" not in plain.metrics
    assert pages(rich.data) > pages(plain.data)
    assert rich.security and rich.security["path"].startswith("/verify/d/")
    with pymupdf.open(stream=plain.data, filetype="pdf") as a, pymupdf.open(stream=rich.data, filetype="pdf") as b:
        assert a[0].get_text().split("Doc ")[0] == b[0].get_text().split("Doc ")[0]
        assert "Visual Summary" in "\n".join(p.get_text() for p in b)
        assert b[-1].get_images(), "the verification page with its QR stays last"


def test_a_document_is_not_enhanced_unless_asked(conn, biz):
    g = generate(conn, biz)
    assert "enhanced" not in g.metrics
    assert "Visual Summary" not in "\n".join(p.get_text() for p in pymupdf.open(stream=g.data, filetype="pdf"))
