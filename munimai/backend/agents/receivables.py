"""
Receivables aging: how much money is owed to the owner, how old it is, who is late, and how fast
customers actually pay (days to collect, "DSO").

It never asks a model anything: every figure is arithmetic over ledger rows, so a number in the reply
can always be traced to the rows behind it.

The ledger did not originally say whether a sale had been paid, or when it was due. Three nullable
columns are added by `ensure` (payment_status, due_date, settled_on). A NULL payment_status means the
owner has not said, and is treated as UNKNOWN, never as overdue, so existing rows cannot raise a false
alert. Only `direction='in' AND payment_status='pending'` rows are receivables.

Rules that matter:
  * Age = as_of - entry_date, in days. A row is overdue when its due_date is before as_of; with no
    due_date the documented assumption DEFAULT_TERMS_DAYS (30) is used and the view says so.
  * Days to collect come ONLY from rows marked paid that carry both entry_date and settled_on. The
    median and its 95% bootstrap interval come from analytics/quant.py; below its floor the answer is
    `insufficient` and nothing is guessed.
  * Nothing here reads a protected attribute. Only ledger_entries columns are touched (date, direction,
    amount, counterparty, payment fields), so identical ledgers give identical output.
  * Money is integer paise everywhere. Rows still waiting for review (needs_review) are left out, as
    in behaviour.py, because their amounts are not yet confirmed.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Optional, Union

import numpy as np
import psycopg

from ..analytics import quant as Q
from ..pdfdoc import inr

DEFAULT_TERMS_DAYS = 30                      # assumed credit period when a sale has no due date
BUCKETS = ("0-30", "31-60", "61-90", "90+")
UNNAMED = "Unnamed customer"
_STATUSES = ("pending", "paid")
_TOP_N = 5


def ensure(conn: psycopg.Connection) -> None:
    """Idempotent DDL. NULLable on purpose: existing rows stay 'unknown'."""
    conn.execute("ALTER TABLE ledger_entries ADD COLUMN IF NOT EXISTS payment_status TEXT "
                 "CHECK (payment_status IN ('pending','paid'))")
    conn.execute("ALTER TABLE ledger_entries ADD COLUMN IF NOT EXISTS due_date DATE")
    conn.execute("ALTER TABLE ledger_entries ADD COLUMN IF NOT EXISTS settled_on DATE")
    conn.commit()


@dataclass
class ReceivablesView:
    total_pending_paise: int
    overdue_paise: int
    aging_buckets: dict            # '0-30','31-60','61-90','90+' -> {'paise': int, 'count': int}
    top_overdue: list              # [{'counterparty', 'paise', 'oldest_days'}], max 5, paise desc
    concentration: dict            # quant.herfindahl of pending by counterparty (+ status)
    dso: dict                      # {value, uncertainty, status, n, assumptions}
    status: str                    # verified | indicative | insufficient
    reason: str
    assumptions: list = field(default_factory=list)
    as_of: str = ""


def _bucket(age_days: int) -> str:
    if age_days <= 30:
        return "0-30"
    if age_days <= 60:
        return "31-60"
    if age_days <= 90:
        return "61-90"
    return "90+"


def _name(raw: Optional[str]) -> str:
    return (raw or "").strip() or UNNAMED


def _empty_buckets() -> dict:
    return {b: {"paise": 0, "count": 0} for b in BUCKETS}


def _dso(paid: list[tuple]) -> dict:
    """Days to collect from sales marked paid with a settled_on date. Median + bootstrap 95% CI."""
    days = [(settled - entry).days for entry, settled in paid if settled is not None and settled >= entry]
    n = len(days)
    if n < Q.MIN_FOR_BOOTSTRAP:
        return {"value": None, "uncertainty": None, "status": "insufficient", "n": n,
                "assumptions": (f"needs at least {Q.MIN_FOR_BOOTSTRAP} paid sales with a payment date; "
                                f"have {n}")}
    ci = Q.bootstrap_ci(days, stat=np.median)
    if ci.get("status") != "verified":
        return {"value": None, "uncertainty": None, "status": "insufficient", "n": n,
                "assumptions": ci.get("assumptions", "")}
    return {"value": round(ci["point"], 1),
            "uncertainty": {"lo": round(ci["lo"], 1), "hi": round(ci["hi"], 1), "ci_level": ci["ci_level"]},
            "status": ci["status"], "n": n,
            "assumptions": f"{ci['assumptions']}; days = settled_on minus sale date, median of {n} paid sales"}


class ReceivablesAgent:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def _load(self, bid: int) -> list[tuple]:
        return self.conn.execute(
            """SELECT id, entry_date, amount_paise, counterparty, payment_status, due_date, settled_on
                 FROM ledger_entries
                WHERE business_id = %s AND direction = 'in' AND needs_review = FALSE
                ORDER BY entry_date, id""",
            (bid,),
        ).fetchall()

    def assess(self, business_id: int, as_of: Optional[date] = None) -> ReceivablesView:
        as_of = as_of or date.today()
        rows = self._load(business_id)
        pending = [r for r in rows if r[4] == "pending" and r[2] > 0]
        paid = [(r[1], r[6]) for r in rows if r[4] == "paid"]
        dso = _dso(paid)

        if not pending:
            return ReceivablesView(
                total_pending_paise=0, overdue_paise=0, aging_buckets=_empty_buckets(), top_overdue=[],
                concentration={"status": "insufficient", "assumptions": "no unpaid sales to measure"},
                dso=dso, status="insufficient",
                reason=("No sales are marked as unpaid yet. Tell me which sales are still waiting for "
                        "payment (for example, reply with the customer name and amount) and I will show "
                        "who owes you and for how long."),
                assumptions=[], as_of=as_of.isoformat())

        buckets = _empty_buckets()
        by_party: dict[str, int] = defaultdict(int)
        overdue_by_party: dict[str, list[int]] = defaultdict(lambda: [0, 0])    # [paise, oldest_days]
        total = overdue = 0
        used_default = 0
        for _id, entry_date, paise, party, _st, due, _settled in pending:
            age = max((as_of - entry_date).days, 0)
            b = buckets[_bucket(age)]
            b["paise"] += paise
            b["count"] += 1
            total += paise
            name = _name(party)
            by_party[name] += paise
            if due is None:
                used_default += 1
                due_eff = entry_date + timedelta(days=DEFAULT_TERMS_DAYS)
            else:
                due_eff = due
            if due_eff < as_of:
                overdue += paise
                slot = overdue_by_party[name]
                slot[0] += paise
                slot[1] = max(slot[1], age)

        top = sorted(overdue_by_party.items(), key=lambda kv: (-kv[1][0], kv[0]))[:_TOP_N]
        top_overdue = [{"counterparty": n, "paise": v[0], "oldest_days": v[1]} for n, v in top]

        conc = Q.herfindahl(list(by_party.values()))
        if conc.get("status") == "verified":
            conc = {**conc, "value": round(conc["value"], 3), "n_counterparties": len(by_party)}

        assumptions: list[str] = []
        if used_default:
            assumptions.append(
                f"{used_default} unpaid sale(s) have no due date, so a {DEFAULT_TERMS_DAYS}-day credit "
                f"period is assumed (an assumption, not something you told me)")
        unmarked = sum(1 for r in rows if r[4] is None)
        if unmarked:
            assumptions.append(f"{unmarked} sale(s) not marked paid or unpaid are left out, not counted as owed")

        status = "indicative" if used_default else "verified"
        reason = (f"Overdue figures use an assumed {DEFAULT_TERMS_DAYS}-day credit period for sales without "
                  f"a due date." if used_default else "All unpaid sales have a due date.")
        return ReceivablesView(
            total_pending_paise=total, overdue_paise=overdue, aging_buckets=buckets, top_overdue=top_overdue,
            concentration=conc, dso=dso, status=status, reason=reason,
            assumptions=assumptions, as_of=as_of.isoformat())


def _jsonable(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, date):
        return o.isoformat()
    return o


def to_dict(view: ReceivablesView) -> dict:
    return _jsonable(asdict(view))


def reply_text(view: ReceivablesView) -> str:
    """Plain-language chat message. Every number is read from the view; none is computed here."""
    lines: list[str] = []
    if view.status == "insufficient":
        lines.append(view.reason)
    else:
        count = sum(b["count"] for b in view.aging_buckets.values())
        lines.append(f"You are owed {inr(view.total_pending_paise)} across {count} unpaid sale(s). "
                     f"{inr(view.overdue_paise)} of that is overdue.")
        for label in BUCKETS:
            b = view.aging_buckets[label]
            if b["count"]:
                lines.append(f"- {label} days old: {inr(b['paise'])} ({b['count']} sale(s))")
        if view.top_overdue:
            lines.append("Most overdue:")
            for t in view.top_overdue:
                lines.append(f"- {t['counterparty']}: {inr(t['paise'])}, oldest {t['oldest_days']} days")
        if view.concentration.get("level") == "highly_concentrated":
            lines.append("Most of the money owed sits with only a few customers.")
    d = view.dso
    if d["status"] == "verified":
        u = d["uncertainty"]
        lines.append(f"Customers who have paid took a median of {d['value']:g} days "
                     f"(95% range {u['lo']:g} to {u['hi']:g} days, from {d['n']} paid sales).")
    else:
        lines.append("There are not enough paid sales with a payment date to say how fast your customers "
                     f"pay ({d['n']} so far; {Q.MIN_FOR_BOOTSTRAP} needed).")
    if view.assumptions:
        lines.append("Assumptions: " + "; ".join(view.assumptions) + ".")
    return "\n".join(lines)


def _as_date(v: Union[date, str, None]) -> Optional[date]:
    if v is None or isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except ValueError as e:
        raise ValueError(f"not a valid date: {v!r}") from e


def mark_payment(conn: psycopg.Connection, business_id: int, entry_id: int, status: str, *,
                 due_date: Union[date, str, None] = None,
                 settled_on: Union[date, str, None] = None) -> dict:
    """Mark one sale pending or paid. Raises ValueError for a bad status, a missing entry, another
    business's entry, or an entry that is not money in. Commits on success."""
    if status not in _STATUSES:
        raise ValueError(f"status must be one of {_STATUSES}, got {status!r}")
    due, settled = _as_date(due_date), _as_date(settled_on)
    row = conn.execute("SELECT direction, entry_date FROM ledger_entries WHERE id = %s AND business_id = %s",
                       (entry_id, business_id)).fetchone()
    if row is None:
        raise ValueError("no such entry for this business")
    if row[0] != "in":
        raise ValueError("only money-in entries (sales) can be marked paid or pending")
    if status == "pending":
        settled = None                                   # a pending sale has not been settled
    elif settled is not None and settled < row[1]:
        raise ValueError("settled_on cannot be before the sale date")
    out = conn.execute(
        """UPDATE ledger_entries
              SET payment_status = %s, due_date = COALESCE(%s, due_date), settled_on = %s
            WHERE id = %s AND business_id = %s
        RETURNING id, payment_status, due_date, settled_on""",
        (status, due, settled, entry_id, business_id)).fetchone()
    conn.commit()
    return {"entry_id": out[0], "payment_status": out[1],
            "due_date": out[2].isoformat() if out[2] else None,
            "settled_on": out[3].isoformat() if out[3] else None}
