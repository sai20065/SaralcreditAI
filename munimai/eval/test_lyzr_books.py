"""
Stage 7: the books view and the model-written SQL path. No Lyzr calls.
Needs the live database and the demo business.
Run (from munimai/):  python -m pytest eval/test_lyzr_books.py -v
"""

from __future__ import annotations

import psycopg
import pytest

from backend.agents import lyzr_books as books
from backend.agents.lyzr_team import DEMO_PHONE
from backend.agents.lyzr_tools import readonly_connection
from backend.analytics import series

from eval.test_verifier import business, conn  # noqa: F401  (fixtures)

COLUMNS = {  # view column -> series name
    "sales_before_gst": "sales", "purchases_before_gst": "purchases", "gross_profit": "gross_profit",
    "gst_on_sales": "output_tax", "gst_on_purchases": "input_tax", "net_cash": "net_cash",
    "sales_count": "sales_count", "purchase_count": "purchase_count",
}
ALL = f"SELECT * FROM {books.VIEW} ORDER BY month_start"


@pytest.fixture()
def demo(conn):
    return conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (DEMO_PHONE,)).fetchone()[0]


def test_view_equals_the_apps_own_monthly_figures(conn, demo):
    rows = books.make_books_tool(demo, [])(ALL)["rows"]
    year, month = int(rows[-1]["month_start"][:4]), int(rows[-1]["month_start"][5:7])
    months, values = series.load(conn, demo, (year, month), len(rows))
    assert [r["month_start"][:7] for r in rows] == [f"{y}-{m:02d}" for y, m in months]
    for column, name in COLUMNS.items():
        assert [float(r[column]) for r in rows] == pytest.approx([float(v) for v in values[name]], abs=0.01), column


@pytest.mark.parametrize("statement", [
    "SELECT * FROM ledger_entries LIMIT 1",
    f"UPDATE {books.VIEW} SET sales_count = 0",
    f"DELETE FROM {books.VIEW}",
])
def test_the_database_itself_refuses(statement):
    with readonly_connection() as c:
        c.execute("SET default_transaction_read_only = off")
        c.commit()
        with pytest.raises(psycopg.Error):
            c.execute(statement)
        c.rollback()


@pytest.mark.parametrize("sql", [
    "DELETE FROM v_lyzr_demo_monthly",
    f"SELECT 1 FROM {books.VIEW}; SELECT 2",
    "SELECT * FROM ledger_entries",
    f"SELECT * FROM {books.VIEW}, pg_roles",
    f"SELECT set_config('default_transaction_read_only','off',false) FROM {books.VIEW}",
])
def test_tool_refuses_bad_sql(demo, sql):
    seen: list[dict] = []
    assert "error" in books.make_books_tool(demo, seen)(sql)
    assert seen == []


def test_normal_queries_work_including_month_extraction(demo):
    tool = books.make_books_tool(demo, [])
    sql = f"SELECT sum(sales_before_gst) AS total FROM {books.VIEW} WHERE extract(month FROM month_start) = 10;"
    assert tool(sql)["rows"] == [{"total": 48000.0}]


def test_the_model_is_told_what_last_month_means(demo):
    from datetime import date, timedelta
    previous = date.today().replace(day=1) - timedelta(days=1)
    assert f"'last month' means {previous:%B %Y}" in books.make_books_tool(demo, []).__doc__


def test_sql_mistake_is_returned_for_the_model_to_fix(demo):
    assert "error" in books.make_books_tool(demo, [])(f"SELECT no_such_column FROM {books.VIEW}")


def test_other_businesses_get_nothing(business):
    seen: list[dict] = []
    assert "error" in books.make_books_tool(business, seen)(ALL)
    assert seen == []


@pytest.mark.parametrize("question, sent", [
    ("How much did I sell in October?", True),
    ("How much GST did I pay on purchases?", True),
    ("What is the weather today?", False),
])
def test_only_books_questions_from_the_demo_business_reach_lyzr(conn, demo, business, question, sent):
    from backend import gateway
    from backend.router import classify
    assert gateway._lyzr_books(classify(question), question, conn, demo) is sent
    assert gateway._lyzr_books(classify(question), question, conn, business) is False


def test_figure_written_after_rs_dot_is_still_checked():
    from backend.agents.lyzr_chat import _plain
    from backend.analytics.grounding import ungrounded_numbers
    assert ungrounded_numbers(_plain("You sold Rs.99999 in October."), [48000.0]) == ["99999"]
