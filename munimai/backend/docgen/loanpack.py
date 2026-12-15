"""
Sections of the loan pack: the document a small business hands a lender with a loan request.

Written the way a credit consultant structures a proposal: the answer comes first, each section opens with the conclusion
it supports (the section headline), tables say where their figures come from, and the method is in an appendix.

Rules this module keeps:
  - every figure is computed by code (backend/standards/ratios.py, checked by hand in eval/test_credit_standards.py);
    a model never produces a number;
  - what the books cannot show is shown as such (not assessable, not seen), never filled in;
  - a term the owner did not give (rate, tenure, own contribution) is either asked for or marked as an assumption;
  - thresholds are quoted with their status from standards/rules.json, because lenders set their own.
"""

from __future__ import annotations

import statistics
from datetime import date
from typing import Optional

import psycopg

from ..intake import analyze as intake
from ..standards import ratios as R
from ..standards import requirements as REQ
from . import sections as S
from .ir import Cell, Figure, FigureRow, Note, Para, Provenance, Section, Table

DEFAULT_RATE = 11.0       # indicative annual rate, used only when the owner gave none, and always flagged
DEFAULT_TENURE = 36


def rs(paise: int) -> str:
    """Whole rupees with Indian digit grouping, e.g. Rs 4,50,000. A lender reads rupees, not paise."""
    n = R.round_rupee(paise / 100)
    digits = str(abs(n))
    if len(digits) > 3:
        head, tail, parts = digits[:-3], digits[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        digits = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + "Rs " + digits


def _money(label: str, paise: int, prov: Provenance) -> Figure:
    return Figure(label, rs(int(paise)), int(paise), "paise", prov)


# ------------------------------------------------------------------------------------------- inputs
def _num(x) -> Optional[float]:
    try:
        return None if x in (None, "") else float(x)
    except (TypeError, ValueError):
        return None


def _paise(rupees: float) -> int:
    return int(R.round_rupee(rupees)) * 100


def _months(conn: psycopg.Connection, bid: int, today: date) -> list[tuple[date, int, int]]:
    """Up to 12 complete months before this one, ascending: (month, money in, money out) in paise. Review-pending and future rows excluded."""
    first = today.replace(day=1)
    rows = conn.execute(
        """SELECT date_trunc('month', entry_date)::date,
                  COALESCE(SUM(amount_paise) FILTER (WHERE direction='in'),0)::bigint,
                  COALESCE(SUM(amount_paise) FILTER (WHERE direction='out'),0)::bigint
           FROM ledger_entries WHERE business_id=%s AND needs_review=FALSE AND entry_date < %s
           GROUP BY 1 ORDER BY 1 DESC LIMIT 12""", (bid, first)).fetchall()
    return [(r[0], int(r[1]), int(r[2])) for r in reversed(rows)]


def model(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> dict:
    """Everything the sections share, computed once per document."""
    if "_lp" in ctx.extras:
        return ctx.extras["_lp"]
    e = ctx.extras
    today = ctx.today()
    rows = _months(conn, bid, today)
    n = len(rows)
    m: dict = {"rows": rows, "n": n, "today": today, "missing": [], "assumed": []}
    m["in_avg"] = sum(r[1] for r in rows) / n / 100 if n else 0.0          # rupees per month
    m["out_avg"] = sum(r[2] for r in rows) / n / 100 if n else 0.0
    m["surplus_avg"] = m["in_avg"] - m["out_avg"]
    m["turnover_year"] = m["in_avg"] * 12

    loan = _num(e.get("loan_amount_rupees"))
    own = _num(e.get("own_contribution_rupees"))
    rate = _num(e.get("interest_rate_pct"))
    tenure = int(_num(e.get("tenure_months")) or DEFAULT_TENURE)
    moratorium = int(_num(e.get("moratorium_months")) or 0)
    if loan is None:
        m["missing"].append("loan amount")
    if own is None:
        m["missing"].append("your own contribution to the project")
    if rate is None:
        rate = DEFAULT_RATE
        m["assumed"].append(f"interest rate of {DEFAULT_RATE:g}% a year (your bank will quote its own)")
    if _num(e.get("tenure_months")) is None:
        m["assumed"].append(f"repayment period of {DEFAULT_TENURE} months")
    m.update(loan=loan, own=own, rate=rate, tenure=tenure, moratorium=moratorium, purpose=(ctx.purpose or str(e.get("product_or_service") or "")).strip())

    m["schedule"], m["years"], m["emi"], m["dscr"] = [], [], None, []
    if loan and loan > 0:
        m["schedule"] = R.amortisation(loan, rate, tenure, moratorium)
        m["years"] = R.yearly_debt_service(m["schedule"])
        m["emi"] = R.emi(loan, rate, tenure - moratorium)
        cash = m["surplus_avg"] * 12
        m["cash_year"] = cash
        m["dscr"] = [(y["year"], R.round_rupee(y["debt_service"]), (cash / y["debt_service"]) if y["debt_service"] else None) for y in m["years"]]
        m["dscr_min_year"] = min((d[2] for d in m["dscr"] if d[2] is not None), default=None)
        m["dscr_judge"] = R.judge("dscr", m["dscr_min_year"])
    ctx.extras["_lp"] = m
    return m


def _prov_books(m: dict) -> Provenance:
    rows = m["rows"]
    return Provenance("books", f"ledger_entries {rows[0][0]:%b %Y} to {rows[-1][0]:%b %Y}, {m['n']} complete month(s), confirmed entries only", "computed") if rows else \
        Provenance("books", "no confirmed entries", "computed")


_STATED = Provenance("owner", "terms stated by you for this request", "stated")
_ASSUMED = Provenance("assumption", "indicative terms used because none were given", "assumed")


def _times(x: Optional[float]) -> str:
    return "not assessable" if x is None else f"{x:.2f} times"


# ------------------------------------------------------------------------------------------- sections
def lp_summary(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_summary")
    name = conn.execute("SELECT display_name FROM businesses WHERE id=%s", (bid,)).fetchone()[0]
    if m["loan"] is None:
        sec.status, sec.reason = "insufficient", "The loan amount is not known yet, so there is nothing to size. Tell us the amount you need."
        sec.add_flag("needs_owner_input", "State the loan amount you want to apply for.")
        return sec
    if m["n"] < S.MIN_MONTHS_FOR_AVERAGES:
        sec.status = "insufficient"
        sec.reason = f"Only {m['n']} complete month(s) of books are on file; at least {S.MIN_MONTHS_FOR_AVERAGES} are needed before repayment capacity is shown."
        sec.add_flag("insufficient_data", "Add more months of bills or sales to your books.")
        return sec

    j, dscr = m["dscr_judge"], m["dscr_min_year"]
    own_pct = (m["own"] / (m["own"] + m["loan"])) if m["own"] is not None else None
    prov = _prov_books(m)
    terms = _ASSUMED if m["assumed"] else _STATED
    sec.blocks.append(FigureRow([
        Figure("Loan asked", rs(_paise(m["loan"])), _paise(m["loan"]), "paise", _STATED),
        Figure("Monthly instalment", rs(_paise(m["emi"])), _paise(m["emi"]), "paise", terms),
        _money("Average monthly cash surplus", _paise(m["surplus_avg"]), prov),
        Figure("Lowest year's coverage", _times(dscr), round(dscr, 2) if dscr is not None else None, "text", S._agent("repayment coverage, see Repayment capacity")),
        Figure("Your own contribution", f"{own_pct * 100:.0f}%" if own_pct is not None else "not stated", round(own_pct * 100, 1) if own_pct is not None else None, "percent", _STATED),
    ]))
    if dscr is None:
        sec.headline = "Repayment coverage could not be worked out"
    elif j["verdict"] == "meets":
        sec.headline = f"The business's cash surplus covers the loan instalments {dscr:.2f} times at the lowest point"
    else:
        sec.headline = f"At these terms the cash surplus covers the instalments only {dscr:.2f} times, below the usual {j['threshold']:g}"

    ask = f"{name} is asking for {rs(_paise(m['loan']))} over {m['tenure']} months" + (f" for {m['purpose']}" if m["purpose"] else "") + "."
    if m["own"] is not None:
        ask += f" The owner puts in {rs(_paise(m['own']))} ({own_pct * 100:.0f}% of the project)."
    sec.blocks.append(Para(f"The request. {ask}"))
    if dscr is not None:
        if j["verdict"] == "meets":
            pos = (f"The position. On the books of the last {m['n']} months the business can service this loan: its yearly cash surplus is "
                   f"{rs(_paise(m['cash_year']))} against a heaviest year of debt service of {rs(_paise(max(d[1] for d in m['dscr'])))}, "
                   f"which is {dscr:.2f} times. Lenders commonly look for at least {j['threshold']:g}, and each lender sets its own.")
        else:
            pos = (f"The position. On the books of the last {m['n']} months the cash surplus ({rs(_paise(m['cash_year']))} a year) does not cover "
                   f"this loan comfortably: the lowest coverage is {dscr:.2f} times against the {j['threshold']:g} lenders commonly look for. "
                   "A smaller amount, a longer period or a higher own contribution would improve it.")
        sec.blocks.append(Para(pos))
    sec.blocks.append(Para(f"What supports it. (1) Books: {m['n']} complete months of confirmed entries, average money in "
                           f"{rs(_paise(m['in_avg']))} a month. (2) Stress test: see how coverage holds if cash falls by 10, 20 and 30 percent in "
                           "Repayment capacity. (3) Documents: see Documents for the lender for what is on file and what to add."))
    needs = list(m["missing"])
    if needs:
        sec.add_flag("needs_owner_input", "Please give: " + ", ".join(needs) + ".")
    sec.blocks.append(Para("What we need from you. " + (("Please give " + ", ".join(needs) + ". ") if needs else "") +
                           "Check the documents list and add anything shown as not seen. Your bank will take the final decision."))
    if m["assumed"]:
        sec.add_flag("assumption_used", "Terms assumed: " + "; ".join(m["assumed"]) + ".")
        sec.blocks.append(Note("Terms assumed because none were given: " + "; ".join(m["assumed"]) + ". Replace them with your bank's quote.", "warning"))
    sec.blocks.append(Note("This is a draft prepared from your own books. It is not a credit decision and does not promise any approval.", "info"))
    return sec


def lp_business(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    sec = S.identity(conn, bid, ctx)
    sec.key, sec.title = "lp_business", S.SECTION_TITLES["lp_business"]
    facts = S._profile_facts(conn, bid)
    udyam = conn.execute("SELECT udyam_number FROM businesses WHERE id=%s", (bid,)).fetchone()[0]
    kind = f"{facts['sector']} business" if facts["sector"] else "Business"
    where = f" in {facts['state']}" if facts["state"] else ""
    sec.headline = f"{kind.capitalize()}{where}, " + ("registered under Udyam" if udyam else "Udyam registration not yet on file")
    return sec


def lp_financials(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_financials")
    if m["n"] < S.MIN_MONTHS_FOR_AVERAGES:
        sec.status = "insufficient"
        sec.reason = f"Only {m['n']} complete month(s) of books are on file; at least {S.MIN_MONTHS_FOR_AVERAGES} are needed before averages are shown."
        return sec
    prov = _prov_books(m)
    body, tin, tout = [], 0, 0
    for mo, i, o in m["rows"]:
        body.append([Cell(f"{mo:%b %Y}"), Cell(rs(i), i), Cell(rs(o), o), Cell(rs(i - o), i - o)])
        tin, tout = tin + i, tout + o
    body.append([Cell("Total"), Cell(rs(tin), tin), Cell(rs(tout), tout), Cell(rs(tin - tout), tin - tout)])
    sec.blocks.append(FigureRow([
        _money(f"Average monthly money in ({m['n']} months)", _paise(m["in_avg"]), prov),
        _money("Average monthly surplus", _paise(m["surplus_avg"]), prov)]))
    margin = m["surplus_avg"] / m["in_avg"] if m["in_avg"] else None
    sec.blocks.append(Table(["Month", "Money in", "Money out", "Surplus"], body, sum_col=1, prov=prov,
                            caption="Money in, money out and surplus by month"))
    ins = [r[1] for r in m["rows"]]
    cv = (statistics.pstdev(ins) / statistics.mean(ins)) if len(ins) > 1 and statistics.mean(ins) else None
    best, worst = max(m["rows"], key=lambda r: r[1]), min(m["rows"], key=lambda r: r[1])
    lines = []
    if margin is not None:
        lines.append(f"On average {margin * 100:.0f}% of money in is left after money out. This is a cash view from the books, not a profit statement.")
    if cv is not None:
        lines.append(f"Monthly sales vary {'a lot' if cv > 0.35 else 'moderately' if cv > 0.15 else 'little'} (spread {cv * 100:.0f}% of the average). "
                     f"The strongest month was {best[0]:%b %Y} ({rs(best[1])}) and the weakest {worst[0]:%b %Y} ({rs(worst[1])}).")
        m["cv"] = cv
    for ln in lines:
        sec.blocks.append(Para(ln))
    sec.headline = (f"About {margin * 100:.0f}% of every rupee that comes in is left as surplus" if margin is not None and margin > 0 else
                    "Money out is at least as large as money in over this period" if margin is not None else "Financial figures from the books")
    sec.blocks.append(Note("Entries waiting for your review and the current month are not counted.", "info"))
    return sec


def lp_project(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_project")
    if m["loan"] is None:
        sec.status, sec.reason = "insufficient", "The loan amount is not known yet."
        return sec
    cost = m["loan"] + (m["own"] or 0)
    items = ctx.extras.get("cost_items") or []
    prov = _STATED
    rows = []
    if items:
        for it in items:
            amt = _paise(float(it["amount"]))
            rows.append([Cell(str(it["item"])), Cell(rs(amt), amt)])
        total = sum(c[1].value for c in rows)
        rows.append([Cell("Project cost"), Cell(rs(total), total)])
        sec.blocks.append(Table(["Cost item (uses of funds)", "Amount"], rows, sum_col=1, prov=prov, caption="Uses of funds"))
        if abs(total - _paise(cost)) > 100:
            sec.add_flag("arithmetic_mismatch", "The cost items do not add up to loan plus own contribution; check the amounts.")
    else:
        sec.add_flag("needs_owner_input", "List what the money will be spent on (machines, raw material, working capital) so the lender can see the uses of funds.")
    src = [[Cell("Bank loan"), Cell(rs(_paise(m["loan"])), _paise(m["loan"]))]]
    if m["own"] is not None:
        src.append([Cell("Your own contribution"), Cell(rs(_paise(m["own"])), _paise(m["own"]))])
        tot = sum(r[1].value for r in src)
        src.append([Cell("Total sources"), Cell(rs(tot), tot)])
        sec.blocks.append(Table(["Source of funds", "Amount"], src, sum_col=1, prov=prov, caption="Means of finance"))
        pct = m["own"] / (m["own"] + m["loan"]) * 100
        sec.headline = f"The owner funds {pct:.0f}% of the project and asks the bank for {100 - pct:.0f}%"
    else:
        sec.blocks.append(Table(["Source of funds", "Amount"], src, prov=prov, caption="Means of finance (own contribution not stated)"))
        sec.headline = f"The bank is asked for {rs(_paise(m['loan']))}; the owner's own contribution is not stated"
        sec.add_flag("needs_owner_input", "State how much you will put in yourself. Lenders expect an own contribution, and each sets its own level.")
    sched = [[Cell(f"Year {y['year']}"), Cell(rs(_paise(y["interest"])), _paise(y["interest"])), Cell(rs(_paise(y["principal"])), _paise(y["principal"]))] for y in m["years"]]
    ti, tp = sum(r[1].value for r in sched), sum(r[2].value for r in sched)
    sched.append([Cell("Total"), Cell(rs(ti), ti), Cell(rs(tp), tp)])
    sec.blocks.append(Table(["Loan year", "Interest", "Principal repaid"], sched, prov=_ASSUMED if m["assumed"] else _STATED,
                            caption=f"Repayment plan: {m['tenure']} months at {m['rate']:g}% a year" + (f", with {m['moratorium']} months paying interest only" if m["moratorium"] else "")))
    sec.blocks.append(Para(f"Monthly instalment is about {rs(_paise(m['emi']))} on a reducing balance, the standard way banks work it out."))
    return sec


def lp_capacity(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_capacity")
    if m["loan"] is None or m["n"] < S.MIN_MONTHS_FOR_AVERAGES:
        sec.status, sec.reason = "insufficient", "Needs a loan amount and at least " f"{S.MIN_MONTHS_FOR_AVERAGES} complete months of books."
        return sec
    prov = S._agent(f"coverage = yearly cash surplus from the books / yearly debt service. {_prov_books(m).ref}")
    cash = m["cash_year"]
    body = [[Cell(f"Year {y}"), Cell(rs(_paise(cash)), _paise(cash)), Cell(rs(_paise(ds)), _paise(ds)), Cell(_times(c))] for y, ds, c in m["dscr"]]
    sec.blocks.append(Table(["Loan year", "Yearly cash surplus", "Loan payments", "Coverage"], body, prov=prov,
                            caption="Does the cash surplus cover the loan payments? (debt service coverage)"))
    shocks = R.dscr_sensitivity(cash, m["years"])

    def lowest(sh: dict) -> Optional[float]:
        vals = [sh.get(f"year{y['year']}") for y in m["years"]]
        vals = [v for v in vals if v is not None]
        return min(vals) if vals else None

    srows = [[Cell("Today's cash" if sh["shock"] == 0 else f"Cash {abs(sh['shock']) * 100:.0f}% lower"), Cell(_times(lowest(sh)))] for sh in shocks]
    sec.blocks.append(Table(["If cash changes", "Coverage in the weakest loan year"], srows, prov=prov, caption="Stress test: coverage if cash falls"))
    j = m["dscr_judge"]
    thr = f"Lenders commonly look for at least {j['threshold']:g}; this is a {j['threshold_status']} norm and each bank sets its own ({j['source']})."
    sec.blocks.append(Para(thr))
    holds = [s for s in shocks if s["shock"] < 0 and (lowest(s) or 0) >= j["threshold"]]
    if holds:
        sec.headline = f"Coverage stays at or above {j['threshold']:g} even if cash falls {abs(min(s['shock'] for s in holds)) * 100:.0f}%"
    elif j["verdict"] == "meets":
        sec.headline = f"Coverage meets {j['threshold']:g} today but does not hold if cash falls"
    else:
        sec.headline = f"Coverage is below {j['threshold']:g} at these terms"
    low = min(m["rows"], key=lambda r: r[1] - r[2])
    sec.blocks.append(Para(f"Weakest month test. The weakest month for cash was {low[0]:%b %Y}, with a surplus of {rs(low[1] - low[2])} "
                           f"against a monthly instalment of {rs(_paise(m['emi']))}."
                           + (" That month would not cover the instalment, so the owner should keep a small cash buffer." if (low[1] - low[2]) < _paise(m["emi"]) else "")))
    sec.blocks.append(Note("Coverage here uses the cash surplus from the books before this loan's interest, because the books do not show depreciation or profit after tax. "
                           "A lender working from audited statements may compute it slightly differently.", "info"))
    return sec


def lp_reasonable(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_reasonable")
    if m["loan"] is None or m["n"] < S.MIN_MONTHS_FOR_AVERAGES:
        sec.status, sec.reason = "insufficient", "Needs a loan amount and enough months of books."
        return sec
    t = R.turnover_method(m["turnover_year"])
    rule = R.rule("turnover_method_pct")
    prov = Provenance("official_web", "RBI FAQ on MSMEs, rbi.org.in", "computed")
    ratio = m["loan"] / t["bank_limit"] if t["bank_limit"] else None
    sec.blocks.append(FigureRow([
        _money("Projected yearly sales (last months x 12)", _paise(t["projected_turnover"]), _prov_books(m)),
        _money("Working capital need (25% of sales)", _paise(t["need"]), prov),
        _money("Usual bank share (20% of sales)", _paise(t["bank_limit"]), prov),
        _money("Your share (5% of sales)", _paise(t["borrower_margin"]), prov)]))
    if ratio is not None:
        sec.headline = (f"The loan asked is {ratio * 100:.0f}% of the usual working-capital limit for this sales level")
        sec.blocks.append(Para(f"If this loan is for working capital, a common yardstick for small borrowers is 20% of yearly sales as the bank's share. "
                               f"On the sales above that is {rs(_paise(t['bank_limit']))}, so the request is {ratio * 100:.0f}% of it. "
                               "For a machine or other asset the yardstick is the project cost, not sales."))
    if not t["applicable"]:
        sec.blocks.append(Note("Sales are above the Rs 5 crore ceiling for this method, so it is not shown as a norm.", "warning"))
    sec.blocks.append(Note("Banks may follow a higher percentage under an industry advisory, or assess working capital another way. This is a reasonableness check, not a limit.", "info"))
    return sec


def _top_buyer_share(conn: psycopg.Connection, bid: int, today: date) -> Optional[tuple[str, float]]:
    rows = conn.execute(
        """SELECT COALESCE(NULLIF(trim(counterparty),''),'(no name)'), SUM(amount_paise)::bigint FROM ledger_entries
           WHERE business_id=%s AND direction='in' AND needs_review=FALSE AND entry_date >= %s AND entry_date < %s
           GROUP BY 1 ORDER BY 2 DESC""", (bid, today.replace(day=1).replace(year=today.year - 1), today.replace(day=1))).fetchall()
    total = sum(r[1] for r in rows)
    named = [r for r in rows if r[0] != "(no name)"]
    return (named[0][0], named[0][1] / total) if named and total else None


def lp_risks(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_risks")
    risks: list[tuple[str, str, str, str]] = []   # (risk, evidence, level, how it is covered)
    if m["n"] < 12:
        risks.append(("Short record", f"{m['n']} complete months of books", "medium", "Keep adding bills every week; lenders trust a longer unbroken record."))
    cv = None
    if m["n"] >= S.MIN_MONTHS_FOR_AVERAGES:
        ins = [r[1] for r in m["rows"]]
        cv = (statistics.pstdev(ins) / statistics.mean(ins)) if statistics.mean(ins) else None
    if cv is not None and cv > 0.35:
        risks.append(("Uneven sales", f"monthly sales spread is {cv * 100:.0f}% of the average", "medium", "Keep a cash buffer for weak months; ask for a repayment plan that matches the season."))
    top = _top_buyer_share(conn, bid, m["today"])
    if top and top[1] >= 0.4:
        risks.append(("Dependence on one buyer", f"{top[0]} is {top[1] * 100:.0f}% of named sales", "high" if top[1] >= 0.6 else "medium", "Show the order history with this buyer and add a second buyer."))
    j = m.get("dscr_judge")
    if j and j["verdict"] == "below":
        risks.append(("Thin repayment cover", f"coverage {m['dscr_min_year']:.2f} times against {j['threshold']:g}", "high", "Ask for a smaller amount, a longer period or put in more of your own money."))
    if m.get("own") is not None and m["loan"] and m["own"] / (m["own"] + m["loan"]) < 0.10:
        risks.append(("Low own contribution", f"{m['own'] / (m['own'] + m['loan']) * 100:.0f}% of the project", "medium", "Lenders look for the owner to share the risk; add what you can."))
    gstin, udyam = conn.execute("SELECT gstin, udyam_number FROM businesses WHERE id=%s", (bid,)).fetchone()
    if not udyam:
        risks.append(("No Udyam registration on file", "Udyam number not provided", "medium", "Register on the Udyam portal (free) and add the certificate."))
    if not risks:
        sec.headline = "No major risks stand out from the books"
        sec.blocks.append(Para("Nothing in the books crosses the checks used here. This does not mean there are no risks, only that none show up in this data."))
        return sec
    order = {"high": 0, "medium": 1, "low": 2}
    risks.sort(key=lambda r: order[r[2]])
    sec.headline = f"{len(risks)} risk(s) to address, the first being {risks[0][0].lower()}"
    sec.blocks.append(Table(["Risk", "What the books show", "Level", "How it is covered"],
                            [[Cell(a), Cell(b), Cell(c.title()), Cell(d)] for a, b, c, d in risks],
                            caption="Risk register", prov=S._agent("rules over the books and documents; see Method")))
    return sec


def lp_documents(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    sec = S._section("lp_documents")
    docs = [(S._mask(r[0] or ""), r[1] or "") for r in conn.execute("SELECT filename, text FROM documents WHERE business_id=%s", (bid,)).fetchall()]
    udyam = conn.execute("SELECT udyam_number FROM businesses WHERE id=%s", (bid,)).fetchone()[0]
    items = REQ.check(docs)
    scan = intake.analyse(conn, bid, ctx.today())
    # what each recognised document type satisfies; recognition is by content, so a badly named file still counts
    COVERS = {"pan_card": "pan", "aadhaar": "id_proof", "voter_id": "id_proof", "passport": "id_proof", "driving_licence": "id_proof",
              "utility_bill": "address", "rent_agreement": "address", "udyam": "udyam", "bank_statement": "bank_statement",
              "gst_certificate": "gst", "trade_licence": "trade_licence", "quotation": "quotation", "partnership_deed": "partnership",
              "incorporation": "partnership", "financial_statements": "financials"}
    for d in scan["documents"]:
        rid = COVERS.get(d["type"])
        for it in items:
            if it["id"] == rid and not it["seen"]:
                it["seen"], it["where"] = True, f'{d["file"]} (read as {d["label"].lower()})'
    for it in items:
        if it["id"] == "udyam" and udyam and not it["seen"]:
            it["seen"], it["where"] = True, "Udyam number on your profile (certificate not uploaded)"
    rows = [[Cell(i["label"]), Cell(i["level"].title()), Cell("Seen" if i["seen"] else "Not seen")] for i in items]
    sec.blocks.append(Table(["Document", "Usually", "Status"], rows, caption="Documents a lender usually asks for", prov=Provenance("agent", REQ.GENERAL, "computed")))
    found = [i["where"] for i in items if i["seen"] and i["where"]]
    if found:
        sec.blocks.append(Para("Files matched: " + "; ".join(dict.fromkeys(found)) + "."))
    if scan["findings"]:
        frows = [[Cell(f["severity"].title()), Cell(f["message"]), Cell(f["fix"])] for f in scan["findings"]]
        sec.blocks.append(Table(["Level", "What was found", "What to do"], frows, caption="Consistency checks across your documents",
                                prov=Provenance("agent", "mechanical checks on numbers and names read from your documents", "computed")))
        for f in scan["findings"]:
            if f["severity"] in ("high", "medium"):
                sec.add_flag("needs_owner_input", f["message"])
    if scan["unrecognised"]:
        sec.blocks.append(Note("Could not tell what these files are: " + "; ".join(scan["unrecognised"][:5]) + ". Upload a clearer copy or rename them.", "info"))
    need = [i for i in items if i["level"] == "required" and not i["seen"]]
    sec.headline = (f"{len(need)} required document(s) still to add" if need else "All the usual required documents are on file")
    if need:
        sec.add_flag("missing_field", "Add: " + "; ".join(i["label"] for i in need) + ".")
    sec.blocks.append(Note("This list is general practice, not any one bank's form. Confirm the exact list with your lender. "
                           "A document shown as not seen may still exist: upload it here so the pack can show it.", "info"))
    return sec


def lp_method(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
    m = model(conn, bid, ctx)
    sec = S._section("lp_method")
    book = R.rulebook()
    used = ["dscr_formula", "dscr_min", "turnover_method_pct", "turnover_method_margin_pct"]
    rows = [[Cell(book["rules"][r]["name"]), Cell(str(book["rules"][r]["value"])), Cell(book["rules"][r]["status"].title()), Cell(book["rules"][r]["source"])] for r in used]
    sec.blocks.append(Table(["Rule used", "Value", "Status", "Source"], rows, caption=f"Standards used (rulebook version {book['version']})", prov=Provenance("official_web", "backend/standards/rules.json", "read")))
    for term, text in (
        ("Coverage (DSCR).", "How many times the yearly cash available covers the yearly loan payments. 1.25 means Rs 1.25 of cash for every Rs 1 due."),
        ("Instalment (EMI).", "Equal monthly payment on a reducing balance: interest is charged on what is still owed."),
        ("Turnover method.", "A simple yardstick for small borrowers' working capital: about 25% of yearly sales is needed, the bank usually lends 20% and the owner brings 5%."),
        ("Own contribution.", "The part of the project the owner funds. Lenders set their own expectation; none is assumed here."),
    ):
        sec.blocks.append(Para(f"{term} {text}"))
    sec.blocks.append(Para(f"How the figures were made. Money in and out come from confirmed entries in the owner's books for {m['n']} complete month(s); "
                           "everything else is arithmetic done in code and checked against worked examples. No figure was written by a model."))
    sec.blocks.append(Note("Thresholds marked Typical or Reported differ between lenders and change over time. Confirm with your lender before relying on them.", "info"))
    sec.headline = "Every figure follows a stated rule, and every rule names its source"
    return sec


BUILDERS = {"lp_summary": lp_summary, "lp_business": lp_business, "lp_financials": lp_financials, "lp_project": lp_project,
            "lp_capacity": lp_capacity, "lp_reasonable": lp_reasonable, "lp_risks": lp_risks, "lp_documents": lp_documents,
            "lp_method": lp_method}

GATED = {"lp_summary": "The executive summary", "lp_financials": "The financial analysis", "lp_capacity": "The repayment capacity view",
         "lp_reasonable": "The reasonableness check", "lp_risks": "The risk register"}


def _gated(key: str, fn):
    """These sections read the owner's books, so they need the same consent as the affordability view."""
    def build(conn: psycopg.Connection, bid: int, ctx: S.Ctx) -> Section:
        if not S._has_consent(conn, bid):
            return S._no_consent(key, GATED[key])
        return fn(conn, bid, ctx)
    return build


S.SECTIONS.update({k: (_gated(k, f) if k in GATED else f) for k, f in BUILDERS.items()})
S.NEEDS_CONSENT = frozenset(S.NEEDS_CONSENT | set(GATED))
