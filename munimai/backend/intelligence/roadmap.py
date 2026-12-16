"""
A ranked list of what to do next to be ready for a formal loan, with the reason and the weight of each step visible.

There is no single hidden score. Each step carries its own points and a plain reason; "done" is shown as done/total. Everything
comes from code reading the owner's own records, so the same records always give the same list.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import psycopg

from ..intake import analyze as intake
from ..docgen.loanpack import DEFAULT_RATE
from ..standards import requirements as REQ
from ..agents import doc_checklist as _docs
from . import facts, whatif

# what each recognised document type satisfies (kept in step with the loan pack)
COVERS = {"pan_card": "pan", "aadhaar": "id_proof", "voter_id": "id_proof", "passport": "id_proof", "driving_licence": "id_proof",
          "utility_bill": "address", "rent_agreement": "address", "udyam": "udyam", "bank_statement": "bank_statement",
          "gst_certificate": "gst", "trade_licence": "trade_licence", "quotation": "quotation", "partnership_deed": "partnership",
          "incorporation": "partnership", "financial_statements": "financials"}
DOC_TO_CHECKLIST = {"address": "address_proof"}   # roadmap id -> documents helper id where they differ
MONTHS_WANTED = 12
POINTS = {"required_doc": 10, "books_12": 20, "books_part": 8, "review": 8, "conflict": 12, "udyam": 6, "stated_own": 6, "stated_loan": 6, "dscr": 15, "finding": 6}


def _step(sid: str, title: str, why: str, how: str, points: int, group: str, done: bool = False) -> dict:
    return {"id": sid, "title": title, "why": why, "how": how, "points": points, "group": group, "done": done}


def build(conn: psycopg.Connection, bid: int, today: Optional[date] = None, ask: Optional[float] = None) -> dict:
    """`ask` is a loan amount stated for this request; it wins over the one remembered on the profile."""
    today = today or date.today()
    facts.sync(conn, bid, today)
    snap = facts.snapshot(conn, bid)
    scan = intake.analyse(conn, bid, today)
    steps: list[dict] = []

    # documents
    docs = [(r[0] or "", r[1] or "") for r in conn.execute("SELECT filename, text FROM documents WHERE business_id=%s", (bid,)).fetchall()]
    reqs = REQ.check(docs)
    covered = {COVERS.get(d["type"]) for d in scan["documents"]}
    if "pan" in covered:  # a PAN card is also accepted as identity proof, as the documents helper says
        covered.add("id_proof")
    udyam = conn.execute("SELECT udyam_number FROM businesses WHERE id=%s", (bid,)).fetchone()[0]
    said_no = _docs.declined(conn, bid)   # papers the owner said they do not have: shown once by the documents helper, never nagged here
    for r in reqs:
        if r["level"] != "required" or DOC_TO_CHECKLIST.get(r["id"], r["id"]) in said_no:
            continue
        seen = r["seen"] or r["id"] in covered or (r["id"] == "udyam" and bool(udyam))
        steps.append(_step(f"doc_{r['id']}", (f"On file: {r['label']}" if seen else f"Add: {r['label']}"), "Lenders usually ask for this first.",
                           "Take a clear photo of it in Documents.", POINTS["required_doc"], "documents", seen))
    for f in scan["findings"]:
        if f["severity"] in ("high", "medium"):
            steps.append(_step(f"fix_{f['code']}", f["message"], "Papers that disagree slow a bank's check down.", f["fix"], POINTS["finding"], "documents"))

    # books
    row = conn.execute("""SELECT count(DISTINCT date_trunc('month',entry_date)) FROM ledger_entries
                          WHERE business_id=%s AND needs_review=FALSE AND entry_date < %s AND entry_date >= %s""",
                       (bid, today.replace(day=1), today.replace(day=1) - timedelta(days=366))).fetchone()
    months = int(row[0] or 0)
    pending = int(conn.execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s AND needs_review=TRUE", (bid,)).fetchone()[0])
    if months >= MONTHS_WANTED:
        steps.append(_step("books_12", f"{MONTHS_WANTED} months of books", f"You have {months} complete months, which lets a lender see a full year including slow and busy seasons.", "", POINTS["books_12"], "books", True))
    else:
        left = MONTHS_WANTED - months
        steps.append(_step("books_12", f"Build {left} more month(s) of books", f"You have {months} complete month(s). A lender looks for a year so seasons show.",
                           "Keep adding bills and payments every week.", POINTS["books_12"] if months < 6 else POINTS["books_part"], "books"))
    if pending:
        steps.append(_step("review", f"Confirm {pending} entr{'y' if pending == 1 else 'ies'} waiting for review", "Entries waiting for your check are left out of the numbers the bank sees.", "Open Books and confirm or correct each one.", POINTS["review"], "books"))

    # profile and stated facts
    cur = snap["current"]
    gst = cur.get("gstin")
    if not udyam:
        steps.append(_step("udyam", "Add your Udyam number", "Most small-business loan schemes and guarantees ask for Udyam registration.", "Add it to your profile or upload the certificate.", POINTS["udyam"], "profile"))
    for c in snap["conflicts"]:
        steps.append(_step(f"conflict_{c['key']}", c["question"], "Two of your records disagree. The pack will not choose for you.", "Tell us which is right.", POINTS["conflict"], "consistency"))
    if not cur.get("loan_amount") and not ask:
        steps.append(_step("loan_amount", "Say how much you want to borrow", "The repayment check needs an amount to work on.", "Add it to your profile.", POINTS["stated_loan"], "plan"))

    # affordability, only when an amount is known
    if not ask:
        try:
            ask = float(cur["loan_amount"]["value"]) if cur.get("loan_amount") else None
        except ValueError:
            ask = None
    afford = None
    inflow = cur.get("avg_monthly_inflow")
    if months >= 3 and inflow:
        out = conn.execute("""SELECT COALESCE(SUM(amount_paise) FILTER (WHERE direction='out'),0), COALESCE(SUM(amount_paise) FILTER (WHERE direction='in'),0), count(DISTINCT date_trunc('month',entry_date))
                              FROM ledger_entries WHERE business_id=%s AND needs_review=FALSE AND entry_date < %s AND entry_date >= %s""",
                           (bid, today.replace(day=1), today.replace(day=1) - timedelta(days=366))).fetchone()
        n = max(int(out[2]), 1)
        cash_year = (float(out[1]) - float(out[0])) / n * 12 / 100
        rate = DEFAULT_RATE
        afford = {"cash_year": round(cash_year), "advice": whatif.advice(cash_year, ask, rate, 36)}
        if ask:
            sc = whatif.scenario(cash_year, ask, rate, 36)
            ok = sc["verdict"] == "meets"
            steps.append(_step("dscr", "Loan size the cash can carry", afford["advice"]["text"], "" if ok else "Ask for a smaller amount, add your own money, or choose a longer period.", POINTS["dscr"], "plan", ok))

    steps.sort(key=lambda s: (s["done"], -s["points"], s["id"]))
    todo = [s for s in steps if not s["done"]]
    return {"steps": steps, "next": todo[:5], "done": len(steps) - len(todo), "total": len(steps), "conflicts": snap["conflicts"],
            "afford": afford, "months_of_books": months, "basis": REQ.GENERAL, "note": "Points show how much each step matters in this list. They are not a credit score and no lender uses them."}

