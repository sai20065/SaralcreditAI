"""
Questions about the owner's own records, answered by code without a model:
their saved GSTIN or Udyam number, and money in and out from their books.
Each function returns None when the question is not one of these.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

import psycopg

from .pdfdoc import inr

_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december")
_OWN = re.compile(r"\b(my|our)\b|\bdid (i|we)\b|\b(i|we) (sold|spent|bought|earned)\b", re.I)
_MONEY = re.compile(r"\b(sales?|sold|sell|purchases?|bought|spen[dt]|expenses?|profit|income|earn(ed|ings)?|"
                    r"money (came )?(in|out)|net cash|turnover)\b", re.I)
_NOT_ABOUT_BOOKS = re.compile(r"\bhow (can|do|should|to)\b|\b(increase|improve|grow|should|rate|register|loan|"
                              r"scheme|subsidy|eligib\w*|apply|limit)\b", re.I)
_DETAIL = re.compile(r"\b(what('?s| is)|show|tell me)\b.*\bmy\b.*\b(gstin|gst (number|no)|udyam)\b", re.I)


def detail(conn: psycopg.Connection, bid: int, question: str) -> Optional[str]:
    found = _DETAIL.search(question)
    if not found:
        return None
    udyam = "udyam" in found.group(0).lower()
    label = "Udyam registration number" if udyam else "GSTIN"
    value = conn.execute(f"SELECT {'udyam_number' if udyam else 'gstin'} FROM businesses WHERE id=%s",
                         (bid,)).fetchone()[0]
    if value:
        return f"Your {label} is {value}. This is what is saved in your profile; it is not checked with the registry."
    return f"I don't have your {label} saved. Upload the certificate with the paperclip and I will read it."


def _period(question: str, today: date) -> tuple[Optional[date], Optional[date], str]:
    """(first day, first day after, wording). (None, None, ...) means every entry."""
    q = question.lower()
    first = today.replace(day=1)
    if "last month" in q:
        start = (first - timedelta(days=1)).replace(day=1)
        return start, first, f"{start:%B %Y}"
    if "this month" in q:
        return first, (first + timedelta(days=32)).replace(day=1), f"{first:%B %Y}"
    for number, name in enumerate(_MONTHS, start=1):
        pattern = rf"\b(in|for|of|during) {name}\b|\b{name} 20\d\d\b" if name == "may" else rf"\b({name}|{name[:3]})\b"
        if re.search(pattern, q):
            year = re.search(r"\b(20\d\d)\b", q)
            year = int(year.group(1)) if year else (today.year if number <= today.month else today.year - 1)
            start = date(year, number, 1)
            return start, (start + timedelta(days=32)).replace(day=1), f"{start:%B %Y}"
    if "this year" in q:
        start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
        return start, date(start.year + 1, 4, 1), f"the financial year from April {start.year}"
    return None, None, "all the entries in your books"


def books(conn: psycopg.Connection, bid: int, question: str, today: Optional[date] = None) -> Optional[str]:
    if not (_OWN.search(question) and _MONEY.search(question)) or _NOT_ABOUT_BOOKS.search(question):
        return None
    start, end, when = _period(question, today or date.today())
    where, args = "business_id=%s", [bid]
    if start:
        where += " AND entry_date >= %s AND entry_date < %s"
        args += [start, end]
    totals = {"in": (0, 0), "out": (0, 0)}
    for direction, total, count in conn.execute(
            f"SELECT direction, sum(amount_paise), count(*) FROM ledger_entries WHERE {where} AND NOT needs_review "
            "GROUP BY direction", args).fetchall():
        totals[direction] = (int(total), count)
    waiting = conn.execute(f"SELECT count(*) FROM ledger_entries WHERE {where} AND needs_review", args).fetchone()[0]
    (money_in, n_in), (money_out, n_out) = totals["in"], totals["out"]
    tail = f"\n\n{waiting} entries waiting for your check are not counted." if waiting else ""
    if not n_in and not n_out:
        return f"I have no checked entries for {when}." + tail
    return (f"From your books, for {when}:\n"
            f"- Money in (sales): {inr(money_in)} from {n_in} entries\n"
            f"- Money out (purchases and expenses): {inr(money_out)} from {n_out} entries\n"
            f"- Difference: {inr(money_in - money_out)} (not an accounting profit)" + tail)
