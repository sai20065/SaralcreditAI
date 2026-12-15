"""Gentle prompts the app can show when the books or papers go quiet. Pure reads, no writes."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import psycopg

QUIET_DAYS = 14


def build(conn: psycopg.Connection, bid: int, today: Optional[date] = None) -> list[dict]:
    today = today or date.today()
    out: list[dict] = []
    last = conn.execute("SELECT max(entry_date) FROM ledger_entries WHERE business_id=%s", (bid,)).fetchone()[0]
    if last is None:
        out.append({"code": "no_books", "text": "No sales or costs recorded yet. Add today's first bill to start your books."})
    elif (today - last).days > QUIET_DAYS:
        out.append({"code": "quiet_books", "text": f"Nothing recorded for {(today - last).days} days (last entry {last:%d %b}). Add recent bills so your books stay current."})
    rows = conn.execute("SELECT DISTINCT date_trunc('month', entry_date)::date FROM ledger_entries WHERE business_id=%s AND entry_date < %s ORDER BY 1",
                        (bid, today.replace(day=1))).fetchall()
    have = [r[0] for r in rows]
    if len(have) >= 2:
        m, gaps = have[0], []
        while m < have[-1]:
            m = (m + timedelta(days=32)).replace(day=1)
            if m not in have and m < have[-1]:
                gaps.append(m)
        if gaps:
            out.append({"code": "books_gap", "text": "No entries in " + ", ".join(f"{g:%b %Y}" for g in gaps[:3]) + ". A lender may ask what happened in those months."})
    pending = conn.execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s AND needs_review=TRUE", (bid,)).fetchone()[0]
    if pending:
        out.append({"code": "pending_review", "text": f"{pending} entr{'y is' if pending == 1 else 'ies are'} waiting for your check and not counted yet."})
    return out
