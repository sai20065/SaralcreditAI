"""
Loan readiness roadmap: a take-home document for the owner. What to do next and why, what loan size the cash supports, and what is on record.

Everything is computed by backend.intelligence from the owner's own records. The points beside each step show its weight in this list;
they are not a credit score.
"""

from __future__ import annotations

import psycopg

from ..intelligence import roadmap as RM
from ..intelligence import whatif
from . import sections as S
from .ir import Cell, Note, Para, Provenance, Section, Table

_PROV = Provenance("agent", "computed from your documents, books and profile", "computed")


def _plan(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> dict:
    if "_rr" not in ctx.extras:
        try:
            ask = float(ctx.extras.get("loan_amount_rupees")) if ctx.extras.get("loan_amount_rupees") else None
        except (TypeError, ValueError):
            ask = None
        ctx.extras["_rr"] = RM.build(conn, bid, ctx.today(), ask=ask)
    return ctx.extras["_rr"]


def rr_next(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    sec = S._section("rr_next")
    p = _plan(conn, bid, ctx)
    todo = [s for s in p["steps"] if not s["done"]]
    if not todo:
        sec.headline = "Nothing is left on the list"
        sec.blocks.append(Para(f"All {p['total']} steps are done. Confirm the exact document list with your lender before applying."))
        return sec
    sec.headline = f"{p['done']} of {p['total']} steps done; {len(todo)} to go, starting with: {todo[0]['title'].replace('Add: ', 'add ').rstrip('.')}"
    rows = [[Cell(str(i + 1)), Cell(s["title"]), Cell(s["why"] + (" " + s["how"] if s["how"] else "")), Cell(str(s["points"]))] for i, s in enumerate(todo)]
    sec.blocks.append(Table(["#", "Step", "Why and how", "Points"], rows, caption="Do these in this order", prov=_PROV))
    done = [s["title"].replace("On file: ", "") for s in p["steps"] if s["done"]]
    if done:
        sec.blocks.append(Para("Already in place: " + "; ".join(done) + "."))
    sec.blocks.append(Note(p["basis"].capitalize() + ". " + p["note"], "info"))
    return sec


def rr_loansize(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    sec = S._section("rr_loansize")
    p = _plan(conn, bid, ctx)
    a = p["afford"]
    if not a:
        sec.status = "insufficient"
        sec.reason = f"Only {p['months_of_books']} complete month(s) of confirmed books; at least 3 are needed before a loan size can be tested."
        sec.add_flag("insufficient_data", "Add more months of bills or sales to your books.")
        return sec
    sec.headline = a["advice"]["text"]
    ask = None
    for key in ("loan_amount_rupees",):
        try:
            ask = float(ctx.extras.get(key)) if ctx.extras.get(key) else None
        except (TypeError, ValueError):
            ask = None
    if ask is None:
        row = conn.execute("SELECT attrs->>'loan_amount' FROM businesses WHERE id=%s", (bid,)).fetchone()
        try:
            ask = float(row[0]) if row and row[0] else None
        except ValueError:
            ask = None
    base = ask or a["advice"]["max"]
    rows = []
    for c in whatif.compare(a["cash_year"], base, 11.0):
        ok = c["verdict"] == "meets"
        rows.append([Cell(f"{c['tenure']} months"), Cell("Rs " + whatif._inr(c["emi"])), Cell("Enough cash" if ok else "Not enough cash"), Cell("Rs " + whatif._inr(c["max_affordable"]))])
    cap = f"A loan of Rs {whatif._inr(base)} at an indicative 11% a year" if ask else f"A loan of Rs {whatif._inr(base)} (the largest the cash supports over 36 months) at an indicative 11% a year"
    sec.blocks.append(Table(["Period", "Monthly payment", "Cash covers it?", "Largest comfortable loan"], rows, caption=cap, prov=_PROV))
    sec.add_flag("assumption_used", "An indicative rate of 11% a year is used; your bank will quote its own.")
    sec.blocks.append(Note("Comfortable means the yearly cash surplus is at least the lender's usual minimum multiple of the yearly payments. Lenders set their own thresholds.", "info"))
    return sec


def rr_known(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    sec = S._section("rr_known")
    p = _plan(conn, bid, ctx)
    if p["conflicts"]:
        sec.headline = f"{len(p['conflicts'])} item(s) where your records disagree"
        rows = [[Cell(c["key"].replace("_", " ")), Cell(" vs ".join(f"{v['value']} ({v['source']})" for v in c["values"])), Cell(c["question"])] for c in p["conflicts"]]
        sec.blocks.append(Table(["Item", "Values on record", "Question"], rows, caption="Please tell us which is right", prov=_PROV))
    else:
        sec.headline = "Your records agree with each other"
        sec.blocks.append(Para("No two of your records disagree on any item we compare."))
    sec.blocks.append(Note("You can see everything remembered about you in the app and ask us to forget any of it.", "info"))
    return sec


GATED = {"rr_loansize": "The loan-size view"}
S.SECTIONS.update({"rr_next": rr_next, "rr_known": rr_known,
                   "rr_loansize": lambda conn, bid, ctx: rr_loansize(conn, bid, ctx) if S._has_consent(conn, bid) else S._no_consent("rr_loansize", GATED["rr_loansize"])})
S.NEEDS_CONSENT = frozenset(S.NEEDS_CONSENT | set(GATED))
