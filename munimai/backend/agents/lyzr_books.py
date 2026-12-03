"""
Stage 7: plain-language questions about the books, for the made-up demo
business only. The model writes the SQL; it runs here, as a read-only login that
can see one monthly summary view of that business and no ledger table.

Lyzr's hosted Semantic Model is not used: it would need the database reachable
from Lyzr's cloud, and the database stays on the private network. The column
descriptions in the tool's docstring are the semantic model.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

import psycopg

from backend.config import DBSettings

from .lyzr_tools import readonly_connection
from .readiness import CONSENT_PURPOSE

VIEW = "v_lyzr_demo_monthly"
MAX_ROWS = 36

# Same definitions as backend/analytics/series.py: sales and purchases exclude GST,
# entries waiting for review are not counted. eval/test_lyzr_books.py holds them equal.
VIEW_SQL = f"""
CREATE OR REPLACE VIEW {VIEW} WITH (security_barrier = true) AS
WITH e AS (
    SELECT date_trunc('month', l.entry_date)::date AS m, l.direction, l.needs_review,
           l.amount_paise::numeric AS gross,
           CASE WHEN coalesce(l.gst_rate_bp, 0) <= 0 THEN 0
                ELSE round(l.amount_paise::numeric * l.gst_rate_bp / (10000 + l.gst_rate_bp)) END AS tax
    FROM ledger_entries l
    JOIN businesses b ON b.id = l.business_id
    WHERE b.whatsapp_phone = 'web:lyzr-demo' AND b.is_synthetic
), months AS (
    SELECT generate_series((SELECT min(m) FROM e WHERE NOT needs_review),
                           (SELECT max(m) FROM e), interval '1 month')::date AS m
), t AS (
    SELECT months.m,
        coalesce(sum(gross - tax) FILTER (WHERE direction = 'in'  AND NOT needs_review), 0) AS sales,
        coalesce(sum(gross - tax) FILTER (WHERE direction = 'out' AND NOT needs_review), 0) AS purchases,
        coalesce(sum(tax)   FILTER (WHERE direction = 'in'  AND NOT needs_review), 0) AS out_tax,
        coalesce(sum(tax)   FILTER (WHERE direction = 'out' AND NOT needs_review), 0) AS in_tax,
        coalesce(sum(gross) FILTER (WHERE direction = 'in'  AND NOT needs_review), 0) AS money_in,
        coalesce(sum(gross) FILTER (WHERE direction = 'out' AND NOT needs_review), 0) AS money_out,
        count(*) FILTER (WHERE direction = 'in'  AND NOT needs_review) AS n_in,
        count(*) FILTER (WHERE direction = 'out' AND NOT needs_review) AS n_out,
        count(*) FILTER (WHERE needs_review) AS waiting
    FROM months LEFT JOIN e ON e.m = months.m
    GROUP BY months.m
)
SELECT m AS month_start, to_char(m, 'FMMonth YYYY') AS month_name,
       round(sales / 100, 2) AS sales_before_gst,
       round(purchases / 100, 2) AS purchases_before_gst,
       round((sales - purchases) / 100, 2) AS gross_profit,
       round(out_tax / 100, 2) AS gst_on_sales,
       round(in_tax / 100, 2) AS gst_on_purchases,
       round(money_in / 100, 2) AS money_in,
       round(money_out / 100, 2) AS money_out,
       round((money_in - money_out) / 100, 2) AS net_cash,
       n_in AS sales_count, n_out AS purchase_count, waiting AS entries_waiting_review
FROM t
"""

_FORBIDDEN = re.compile(r"pg_|information_schema|scheme_clauses|current_setting|set_config", re.I)


def create_view() -> None:
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        conn.execute(VIEW_SQL)
        conn.execute(f"GRANT SELECT ON {VIEW} TO lyzr_readonly")


def check_sql(sql: str) -> str | None:
    """Why this query is refused, or None. The database grants are the real wall; this is the fence."""
    text = sql.strip().rstrip(";").strip()
    if not re.match(r"(select|with)\b", text, re.I):
        return "only a SELECT is allowed"
    if ";" in text:
        return "only one statement is allowed"
    if VIEW not in text.lower():
        return f"query the view {VIEW}"
    if _FORBIDDEN.search(text):
        return "only the books view may be queried"
    return None


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    return value.isoformat() if isinstance(value, date) else value


def allowed_to_read(business_id: int) -> str | None:
    """Why this business's figures may not go to Lyzr, or None."""
    from .lyzr_team import is_demo
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        conn.read_only = True
        if not is_demo(conn, business_id):
            return "business data is not available for this account"
        if not conn.execute("SELECT has_active_consent(%s,%s)", (business_id, CONSENT_PURPOSE)).fetchone()[0]:
            return "the owner has not given consent to read the books"
    return None


def make_books_tool(business_id: int, rows_seen: list[dict]):
    def query_books(sql: str) -> dict:
        """Run one PostgreSQL SELECT on the view v_lyzr_demo_monthly: one row per month of this business's books.
        Columns: month_start (date, first day of month), month_name (text, e.g. 'October 2026'),
        sales_before_gst, purchases_before_gst, gross_profit (sales minus purchases), gst_on_sales,
        gst_on_purchases, money_in, money_out (both include GST), net_cash (money_in minus money_out),
        sales_count, purchase_count, entries_waiting_review (not counted in the amounts). Amounts are rupees.
        The newest month_start is the latest recorded month. Do any totals or comparisons in SQL."""
        refused = allowed_to_read(business_id) or check_sql(sql)
        if refused:
            return {"error": refused}
        try:
            with readonly_connection() as conn:
                cur = conn.execute(sql.strip().rstrip(";"), prepare=True)
                names = [c.name for c in cur.description]
                rows = [{n: _plain(v) for n, v in zip(names, r)} for r in cur.fetchmany(MAX_ROWS)]
        except psycopg.Error as exc:  # let the model correct its own SQL
            return {"error": str(exc).splitlines()[0][:200]}
        rows_seen.extend(rows)
        return {"rows": rows}

    # The model does not know the date; without it "last month" is a guess.
    today = date.today()
    previous = today.replace(day=1) - timedelta(days=1)
    query_books.__doc__ += (f" Today is {today:%d %B %Y}, so 'last month' means {previous:%B %Y}. "
                            "Always select month_name with an amount and name that month in the answer.")
    return query_books
