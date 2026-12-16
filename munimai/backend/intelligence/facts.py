"""
The fact timeline: every observation about a business with its source, so contradictions are visible and nothing is silently overwritten.

Sources, strongest first: a document the owner uploaded, a figure computed from the books, something the owner stated. When two sources
disagree the system asks the owner which is right; it does not pick for them.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from typing import Optional

import psycopg

from ..intake import analyze as _intake
from ..intake import ids

ORDER = {"document": 0, "computed": 1, "stated": 2}
NUMERIC_TOLERANCE = 0.10
QUESTIONS = {"udyam": "Your profile and your Udyam certificate show different Udyam numbers. Which is right?",
             "gstin": "Your profile and your GST certificate show different GSTINs. Which is right?",
             "avg_monthly_inflow": "The monthly sales you told us are different from what your books show. Which should the pack use?"}


def record(conn: psycopg.Connection, bid: int, key: str, value, source: str, confidence: float = 1.0) -> None:
    v = str(value).strip()
    if not v:
        return
    if conn.execute("SELECT 1 FROM owner_fact_blocks WHERE business_id=%s AND key=%s AND value=%s", (bid, key, v)).fetchone():
        return
    conn.execute("INSERT INTO owner_facts (business_id,key,value,source,confidence) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (bid, key, v, source, confidence))


def sync(conn: psycopg.Connection, bid: int, today: Optional[date] = None) -> None:
    """Refresh observations from the profile, the uploaded documents and the books. Safe to run any number of times."""
    today = today or date.today()
    name, udyam, gstin, attrs = conn.execute("SELECT display_name, udyam_number, gstin, attrs FROM businesses WHERE id=%s", (bid,)).fetchone()
    attrs = attrs or {}
    for k, v in (("business_name", name), ("udyam", udyam), ("gstin", gstin), ("sector", attrs.get("sector")), ("state", attrs.get("state")),
                 ("district", attrs.get("district")), ("employees", attrs.get("employees")), ("loan_amount", attrs.get("loan_amount")),
                 ("monthly_sales_stated", attrs.get("monthly_sales"))):
        if v not in (None, ""):
            record(conn, bid, k, v, "stated")
    for d in _intake.analyse(conn, bid, today)["documents"]:
        for i in d["identifiers"]:
            # only the certificate speaks for the owner's number: a bill or statement also carries other parties' GSTINs
            if i["well_formed"] and (i["kind"], d["type"]) in (("Udyam", "udyam"), ("GSTIN", "gst_certificate")):
                record(conn, bid, i["kind"].lower(), i["value"], "document", d["confidence"])
    first = today.replace(day=1)
    row = conn.execute("""SELECT count(*), COALESCE(sum(i),0) FROM (SELECT date_trunc('month',entry_date) m, SUM(amount_paise) FILTER (WHERE direction='in') i
                          FROM ledger_entries WHERE business_id=%s AND needs_review=FALSE AND entry_date < %s GROUP BY 1 ORDER BY 1 DESC LIMIT 12) t""",
                       (bid, first)).fetchone()
    if row[0]:
        record(conn, bid, "months_of_books", row[0], "computed")
        record(conn, bid, "avg_monthly_inflow", round(float(row[1]) / row[0] / 100), "computed")


def _same(key: str, a: str, b: str) -> bool:
    if a == b:
        return True
    if key in ("avg_monthly_inflow", "monthly_sales_stated", "loan_amount", "employees"):
        try:
            x, y = float(a), float(b)
            return abs(x - y) <= NUMERIC_TOLERANCE * max(abs(x), abs(y), 1)
        except ValueError:
            return False
    return re.sub(r"\W", "", a).lower() == re.sub(r"\W", "", b).lower()


def snapshot(conn: psycopg.Connection, bid: int) -> dict:
    rows = conn.execute("SELECT key, value, source, confidence, observed_at, id FROM owner_facts WHERE business_id=%s ORDER BY observed_at DESC", (bid,)).fetchall()
    by_key: dict[str, list[dict]] = {}
    for k, v, s, c, t, _i in rows:
        by_key.setdefault(k, []).append({"value": v, "source": s, "confidence": c, "observed_at": t.isoformat()})
    current, conflicts = {}, []
    for k, obs in by_key.items():
        best = sorted(sorted(obs, key=lambda o: o["observed_at"], reverse=True), key=lambda o: ORDER[o["source"]])   # strongest source, newest first
        current[k] = best[0]
        sources = {o["source"]: o for o in sorted(obs, key=lambda o: o["observed_at"], reverse=True)}      # newest per source
        vals = list(sources.values())
        if len(vals) > 1 and not all(_same(k, vals[0]["value"], o["value"]) for o in vals[1:]):
            if k == "monthly_sales_stated":
                continue
            conflicts.append({"key": k, "values": [{"value": o["value"], "source": s} for s, o in sources.items()], "question": QUESTIONS.get(k, f"Two different values are on record for {k}. Which is right?")})
    # a stated monthly sales figure is compared with the books
    st, comp = current.get("monthly_sales_stated"), current.get("avg_monthly_inflow")
    if st and comp and not _same("avg_monthly_inflow", st["value"], comp["value"]):
        conflicts.append({"key": "avg_monthly_inflow", "values": [{"value": st["value"], "source": "stated"}, {"value": comp["value"], "source": "computed"}], "question": QUESTIONS["avg_monthly_inflow"]})
    timeline = [{"id": i, "key": k, "value": v, "source": s, "observed_at": t.isoformat()} for k, v, s, _c, t, i in rows[:30]]
    return {"current": current, "conflicts": conflicts, "timeline": timeline}


def forget(conn: psycopg.Connection, bid: int, fact_id: int) -> bool:
    """The owner can remove anything remembered about them, and it stays removed. Only the owner's own rows can be reached."""
    row = conn.execute("DELETE FROM owner_facts WHERE id=%s AND business_id=%s RETURNING key, value", (fact_id, bid)).fetchone()
    if not row:
        return False
    conn.execute("INSERT INTO owner_fact_blocks (business_id,key,value) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (bid, row[0], row[1]))
    return True
