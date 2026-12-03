"""
The DPR agent: drafts a Detailed Project Report the owner can review and take to a bank.

It is a DRAFT for the owner, never a submission and never a bank-accepted form. Every
number is computed in code from the owner's request and the ledger; the model writes only
two short paragraphs (project description, market opportunity) from facts the code supplies,
and a guard rejects any paragraph that contains a number not in those facts, or a claim
about subsidy or approval, falling back to a fixed template. Facts we do not have stay as
visible blanks and are listed under "still needed from you". Money is integer paise.

Deliberately absent: subsidy amounts, eligibility claims, growth forecasts. The projection
is the owner's own trailing average held flat (plus an explicit growth_pct assumption, 0 by
default).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Callable, Optional

import psycopg

from . import memory
from ..llm import LLM
from ..pdfdoc import html_to_pdf, inr, stamp_footer, t
from ..trace import Trace
from .dossier import monthly_rows

FOOTER = ("DRAFT prepared by SaralcreditAI from owner-supplied facts, for the owner's review. The bank decides. "
          "Nothing here has been submitted.")
BLANK = "<span class='blank'>________________</span>"
MIN_MONTHS = 3
ACTIVITIES = {"manufacturing": "manufacturing", "service": "service", "services": "service", "trading": "trading"}
# Words the model must not introduce: they would be claims we cannot back from the supplied facts.
_BANNED = re.compile(r"subsid|eligib|guarante|approv|sanction|margin money|collateral|lakh|crore|per ?cent|%", re.I)


@dataclass
class DprRequest:
    scheme: str = "PMEGP"
    activity: str = ""                      # 'manufacturing' | 'service' | 'trading', owner-stated, never guessed
    project_cost_rupees: Optional[int] = None
    own_contribution_rupees: Optional[int] = None
    loan_amount_rupees: Optional[int] = None  # derived as cost - own contribution when both known
    employees: Optional[int] = None
    tenure_months: int = 60
    interest_rate_pct: Optional[float] = None  # never defaulted
    product_or_service: str = ""
    growth_pct: float = 0.0                 # explicit assumption for the illustrative scenario; 0 = held flat


# ---------------------------------------------------------------- money helpers (integer paise)
def emi_paise(principal_paise: int, annual_pct: float, months: int) -> int:
    """Standard reducing-balance EMI, rounded to the nearest paisa."""
    if months <= 0:
        raise ValueError("tenure must be positive")
    with localcontext() as ctx:
        ctx.prec = 50
        if annual_pct <= 0:
            return int((Decimal(principal_paise) / months).quantize(Decimal(1), ROUND_HALF_UP))
        r = Decimal(str(annual_pct)) / 1200
        f = (1 + r) ** months
        return int((Decimal(principal_paise) * r * f / (f - 1)).quantize(Decimal(1), ROUND_HALF_UP))


def yearly_schedule(principal_paise: int, annual_pct: float, months: int) -> list[dict]:
    """Month-by-month amortisation in integer paise, summarised per year of the loan."""
    emi = emi_paise(principal_paise, annual_pct, months)
    r = Decimal(str(max(annual_pct, 0))) / 1200
    bal, years = principal_paise, {}
    for m in range(1, months + 1):
        interest = int((Decimal(bal) * r).quantize(Decimal(1), ROUND_HALF_UP))
        princ = bal if m == months else emi - interest
        y = years.setdefault((m - 1) // 12 + 1, {"year": (m - 1) // 12 + 1, "paid": 0, "principal": 0, "interest": 0})
        y["paid"] += princ + interest
        y["principal"] += princ
        y["interest"] += interest
        bal -= princ
        y["closing"] = bal
    return list(years.values())


def _paise(rupees: Optional[int]) -> Optional[int]:
    return None if rupees is None else int(rupees) * 100


def _scaled(paise: int, factor: Decimal) -> int:
    return int((Decimal(paise) * factor).quantize(Decimal(1), ROUND_HALF_UP))


# ---------------------------------------------------------------- LLM number guard
def _digit_runs(text: str) -> set[str]:
    return set(re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", text)))


def guard_paragraph(text: str, facts: str) -> Optional[str]:
    """Return the cleaned paragraph, or None if it adds any digit run not in the facts, or a banned claim."""
    s = re.sub(r"\s+", " ", (text or "").replace("*", "").replace("#", "")).strip()
    if not s or len(s) > 700:
        return None
    if not _digit_runs(s) <= _digit_runs(facts):
        return None
    if _BANNED.search(s) and not _BANNED.search(facts):
        return None
    return s


@dataclass
class _Ctx:
    name: str
    gstin: Optional[str]
    udyam: Optional[str]
    state: str
    sector: str
    months: list
    n_months: int
    avg_in: Optional[int]       # paise, None when fewer than MIN_MONTHS
    avg_out: Optional[int]
    activity: str               # '' when blank or unrecognised
    activity_raw: str
    cost: Optional[int]         # paise
    own: Optional[int]
    loan: Optional[int]
    employees: Optional[int]
    rate: Optional[float]
    product: str


class DprAgent:
    def __init__(self, conn: psycopg.Connection, llm: LLM,
                 translate: Optional[Callable[[str], str]] = None) -> None:
        self.conn, self.llm, self.translate = conn, llm, translate
        self.fallbacks: list[str] = []  # which paragraphs used the template on the last build

    # ------------------------------------------------------------ gather facts
    def _ctx(self, business_id: int, req: DprRequest) -> _Ctx:
        c = self.conn
        name, gstin, udyam = c.execute(
            "SELECT display_name, gstin, udyam_number FROM businesses WHERE id=%s", (business_id,)).fetchone()
        try:
            profile = memory.view(c, business_id)["profile"] or {}
        except Exception:
            c.rollback()
            profile = {}
        months = monthly_rows(c, business_id)
        n = len(months)
        enough = n >= MIN_MONTHS
        cost, own = _paise(req.project_cost_rupees), _paise(req.own_contribution_rupees)
        loan = _paise(req.loan_amount_rupees)
        if loan is None and cost is not None and own is not None and cost >= own:
            loan = cost - own
        emp = req.employees if req.employees is not None else profile.get("employees")
        act_raw = (req.activity or "").strip()
        return _Ctx(
            name=name, gstin=gstin, udyam=udyam, state=str(profile.get("state") or ""),
            sector=str(profile.get("sector") or ""), months=months, n_months=n,
            avg_in=sum(m[1] for m in months) // n if enough else None,
            avg_out=sum(m[2] for m in months) // n if enough else None,
            activity=ACTIVITIES.get(act_raw.lower(), ""), activity_raw=act_raw,
            cost=cost, own=own, loan=loan, employees=emp,
            rate=req.interest_rate_pct if (req.interest_rate_pct is not None and req.interest_rate_pct >= 0) else None,
            product=(req.product_or_service or "").strip())

    @staticmethod
    def _needed(x: _Ctx) -> list[str]:
        need = []
        if not x.activity:
            need.append("Activity type: manufacturing, service or trading (please confirm; do not guess)")
        if not x.product:
            need.append("What you make or sell")
        if x.cost is None:
            need.append("Total project cost")
        if x.own is None:
            need.append("Your own contribution")
        if x.loan is None:
            need.append("Loan amount sought")
        if x.employees is None:
            need.append("Number of employees")
        if x.rate is None:
            need.append("Interest rate (ask the bank; no instalment is computed without it)")
        if not x.gstin:
            need.append("GSTIN (if registered)")
        if not x.udyam:
            need.append("Udyam registration number")
        if x.n_months < MIN_MONTHS:
            need.append(f"At least {MIN_MONTHS} months of books for actuals")
        need += ["Business address and promoter details", "Quotations for machinery, stock or work"]
        return need

    def missing(self, business_id: int, req: DprRequest) -> list[str]:
        return self._needed(self._ctx(business_id, req))

    # ------------------------------------------------------------ the two paragraphs
    def _paragraph(self, system: str, facts: str, fallback: str, trace: Optional[Trace], label: str) -> str:
        try:
            r = self.llm.chat([{"role": "system", "content": system}, {"role": "user", "content": facts}],
                              max_tokens=160)
            ok = guard_paragraph(r.text, facts)
            if ok:
                return ok
            self.fallbacks.append(f"{label}: guard rejected")
        except Exception:
            self.fallbacks.append(f"{label}: model error")
        return fallback

    def _facts(self, x: _Ctx) -> str:
        bits = [f"Business: {x.name}."]
        if x.product:
            bits.append(f"Product or service: {x.product}.")
        if x.activity:
            bits.append(f"Activity type: {x.activity}.")
        if x.state:
            bits.append(f"State: {x.state}.")
        if x.sector:
            bits.append(f"Sector: {x.sector}.")
        if x.avg_in is not None:
            bits.append(f"Months of books: {x.n_months}. Average monthly sales in the books: "
                        f"Rs {x.avg_in // 100:,}.")
        return " ".join(bits)

    def _paragraphs(self, x: _Ctx, scheme: str, trace: Optional[Trace]) -> tuple[str, str]:
        facts = self._facts(x)
        what = x.product or "its products or services"
        where = f" in {x.state}" if x.state else ""
        kind = f"{x.activity} " if x.activity else ""
        fb1 = (f"{x.name} is a {kind}business{where}. It is applying for finance under {scheme} for the "
               f"following activity: {what}. The owner will add any further description of the project here: "
               f"________________.")
        if x.avg_in is not None:
            fb2 = (f"The owner's own books for {x.n_months} months show average monthly sales of "
                   f"{inr(x.avg_in)}. This is the owner's record of demand so far. The owner will describe the "
                   f"local customers and competition here: ________________.")
        else:
            fb2 = ("There are not enough books yet to show sales so far. The owner will describe the local "
                   "customers, demand and competition here: ________________.")
        sys_base = ("Write 2 or 3 plain, respectful sentences for a bank project report. Use ONLY the facts "
                    "given. Do not add any number, percentage, scheme, subsidy, approval, guarantee or any "
                    "claim that is not in the input. ")
        p1 = self._paragraph(sys_base + "Describe the project: what the business does.", facts, fb1, trace, "project")
        p2 = self._paragraph(sys_base + "Describe the market opportunity only in general terms from the facts; "
                             "no market-size figures.", facts, fb2, trace, "market")
        return p1, p2

    # ------------------------------------------------------------ build
    def build(self, business_id: int, req: DprRequest, *, trace: Optional[Trace] = None) -> bytes:
        if trace:
            trace.emit("dpr", "agent_start", {"scheme": req.scheme, "activity": req.activity})
        self.fallbacks = []
        x = self._ctx(business_id, req)
        needed = self._needed(x)
        scheme = req.scheme or "the chosen scheme"
        p1, p2 = self._paragraphs(x, scheme, trace)

        def money(v: Optional[int]) -> str:
            return inr(v) if v is not None else BLANK

        # cover
        cover = (f"<h1>Detailed Project Report (DRAFT)</h1>"
                 f"<p class='muted'>{t(x.name)} &middot; {t(scheme)} &middot; prepared {date.today():%d %B %Y}</p>"
                 "<div class='note'>This is a draft prepared by SaralcreditAI from facts supplied by the owner and "
                 "from the owner's own books. It is for the owner to review and correct. It is not an application, "
                 "has not been submitted, and is not a bank-accepted form. The bank decides.</div>"
                 "<div class='note'><b>Still needed from you:</b> " + "; ".join(t(n) for n in needed) + ".</div>")

        # activity
        if x.activity:
            act = f"<tr><td>Activity type</td><td>{t(x.activity.capitalize())} (as stated by the owner)</td></tr>"
        else:
            act = (f"<tr><td>Activity type</td><td>{BLANK}</td></tr>")
        act_note = ("" if x.activity else
                    "<div class='note'>Please confirm whether your activity is manufacturing, service or trading. "
                    "We have not guessed it: treating a trading business as manufacturing is a known reason "
                    "for rejection.</div>")

        profile = ("<h2>1. Applicant and business profile</h2><table>"
                   f"<tr><td>Business name</td><td>{t(x.name)}</td></tr>"
                   f"<tr><td>GSTIN</td><td>{t(x.gstin) if x.gstin else BLANK}</td></tr>"
                   f"<tr><td>Udyam number</td><td>{t(x.udyam) if x.udyam else BLANK}</td></tr>"
                   f"{act}"
                   f"<tr><td>Product or service</td><td>{t(x.product) if x.product else BLANK}</td></tr>"
                   f"<tr><td>State</td><td>{t(x.state) if x.state else BLANK}</td></tr>"
                   f"<tr><td>Sector</td><td>{t(x.sector) if x.sector else BLANK}</td></tr>"
                   f"<tr><td>Address and promoter details</td><td>{BLANK}</td></tr>"
                   f"<tr><td>Months of books</td><td>{x.n_months}</td></tr></table>{act_note}")

        desc = f"<h2>2. Project description</h2><p>{t(p1)}</p>"
        market = f"<h2>3. Market opportunity</h2><p>{t(p2)}</p>"

        # cost and finance
        pct = (f"{x.own * 100 / x.cost:.1f}% of project cost" if x.own is not None and x.cost else "")
        lpct = (f"{x.loan * 100 / x.cost:.1f}% of project cost" if x.loan is not None and x.cost else "")
        parts = "".join(f"<tr><td>{lbl}</td><td class='r'>{BLANK}</td></tr>" for lbl in
                        ("Land and building", "Machinery and equipment", "Working capital", "Other"))
        finance = ("<h2>4. Cost of project and means of finance</h2>"
                   "<table><tr><th>Cost of project</th><th class='r'>Amount</th></tr>"
                   f"{parts}<tr><th>Total project cost</th><th class='r'>{money(x.cost)}</th></tr></table>"
                   "<p class='muted'>The owner to split the total across the lines above from supplier quotations.</p>"
                   "<table><tr><th>Means of finance</th><th class='r'>Amount</th><th>Share</th></tr>"
                   f"<tr><td>Own contribution</td><td class='r'>{money(x.own)}</td><td>{pct}</td></tr>"
                   f"<tr><td>Loan sought from the bank</td><td class='r'>{money(x.loan)}</td><td>{lpct}</td></tr>"
                   f"<tr><th>Total</th><th class='r'>{money(x.cost)}</th><th></th></tr></table>")
        if x.cost is not None and x.own is not None and x.loan is not None and x.own + x.loan != x.cost:
            finance += ("<div class='note'>Own contribution and loan do not add up to the project cost. "
                        "Please check the figures.</div>")
        finance += ("<p class='note'>Subsidy and margin-money terms: confirm on the scheme's official page "
                    "(for example the PMEGP e-portal run by KVIC, the CGTMSE website, the Udyam Registration "
                    "portal). No subsidy amount is stated in this draft.</p>")

        # actuals
        if x.avg_in is None:
            actuals = ("<h2>5. Last 12 months actuals</h2><p class='blank'>Not enough books yet for actuals "
                       f"(at least {MIN_MONTHS} months are needed; there are {x.n_months}). Keep recording sales "
                       "and expenses, then draft this report again.</p>")
        else:
            tin, tout = sum(m[1] for m in x.months), sum(m[2] for m in x.months)
            rows = "".join(f"<tr><td>{m[0]}</td><td class='r'>{inr(m[1])}</td><td class='r'>{inr(m[2])}</td>"
                           f"<td class='r'>{inr(m[1] - m[2])}</td></tr>" for m in x.months)
            actuals = ("<h2>5. Last 12 months actuals (from the owner's books)</h2><table><tr><th>Month</th>"
                       "<th class='r'>Money in</th><th class='r'>Money out</th><th class='r'>Net</th></tr>"
                       f"{rows}<tr><th>Total</th><th class='r'>{inr(tin)}</th><th class='r'>{inr(tout)}</th>"
                       f"<th class='r'>{inr(tin - tout)}</th></tr></table>"
                       f"<p class='muted'>Average over {x.n_months} months: money in {inr(x.avg_in)}, "
                       f"money out {inr(x.avg_out)}. Entries awaiting the owner's review are left out.</p>")

        # projection
        if x.avg_in is None:
            proj = ("<h2>6. Projected revenue</h2><p class='blank'>Not enough books yet to show even an "
                    "illustrative scenario.</p>")
        else:
            annual = x.avg_in * 12
            g = Decimal(str(req.growth_pct))
            yrs = [annual]
            if req.growth_pct:
                for _ in range(2):
                    yrs.append(_scaled(yrs[-1], 1 + g / 100))
            rows = "".join(f"<tr><td>Year {i}</td><td class='r'>{inr(v)}</td></tr>" for i, v in enumerate(yrs, 1))
            assume = (f"The owner's average monthly money in over the last {x.n_months} months "
                      f"({inr(x.avg_in)}) is held flat for twelve months. No growth is assumed."
                      if not req.growth_pct else
                      f"Assumption stated by the owner: yearly growth of {req.growth_pct:g}% applied to the "
                      f"owner's own trailing average ({inr(x.avg_in)} a month). This is an assumption, not a forecast.")
            proj = ("<h2>6. Projected revenue: illustrative scenario, not a forecast</h2>"
                    f"<table><tr><th>Period</th><th class='r'>Money in</th></tr>{rows}</table>"
                    f"<p class='muted'>{t(assume)}</p>")

        # break-even and repayment
        be = ["<h2>7. Break-even and repayment</h2>"]
        emi = None
        if x.rate is not None and x.loan and req.tenure_months > 0:
            emi = emi_paise(x.loan, x.rate, req.tenure_months)
            sched = yearly_schedule(x.loan, x.rate, req.tenure_months)
            total = sum(y["paid"] for y in sched)
            be.append("<table>"
                      f"<tr><td>Loan amount</td><td class='r'>{inr(x.loan)}</td></tr>"
                      f"<tr><td>Tenure</td><td class='r'>{req.tenure_months} months</td></tr>"
                      f"<tr><td>Yearly interest rate (the owner's assumption, to be confirmed with the bank)</td>"
                      f"<td class='r'>{req.interest_rate_pct:g}%</td></tr>"
                      f"<tr><td>Monthly instalment</td><td class='r'>{inr(emi)}</td></tr>"
                      f"<tr><td>Total repaid over the tenure</td><td class='r'>{inr(total)}</td></tr>"
                      f"<tr><td>Total interest</td><td class='r'>{inr(total - x.loan)}</td></tr></table>")
            rows = "".join(f"<tr><td>Year {y['year']}</td><td class='r'>{inr(y['paid'])}</td>"
                           f"<td class='r'>{inr(y['principal'])}</td><td class='r'>{inr(y['interest'])}</td>"
                           f"<td class='r'>{inr(y['closing'])}</td></tr>" for y in sched)
            be.append("<table><tr><th>Repayment by year</th><th class='r'>Paid</th><th class='r'>Principal</th>"
                      f"<th class='r'>Interest</th><th class='r'>Balance at year end</th></tr>{rows}</table>")
        else:
            if x.rate is None:
                msg = "Rate to be confirmed with bank. No instalment is computed until a rate is given."
            else:
                msg = "Loan amount not known yet. No instalment is computed until it is given."
            be.append(f"<p><b>Repayment schedule:</b> {msg} Interest rate: {BLANK}</p>")
        if x.avg_in is not None:
            need_sales = x.avg_out + (emi or 0)
            lines = (f"<tr><td>Average monthly money out in the books</td><td class='r'>{inr(x.avg_out)}</td></tr>"
                     + (f"<tr><td>Monthly instalment</td><td class='r'>{inr(emi)}</td></tr>" if emi else "")
                     + f"<tr><th>Monthly money in needed to cover these</th><th class='r'>{inr(need_sales)}</th></tr>"
                     f"<tr><td>Average monthly money in, from the books</td><td class='r'>{inr(x.avg_in)}</td></tr>")
            be.append("<table>" + lines + "</table><p class='muted'>A simple break-even from the owner's books: "
                      "it does not separate fixed and variable costs, and the new project's own costs and sales "
                      "are not included.</p>")
        else:
            be.append("<p class='blank'>Not enough books yet for a break-even from actuals.</p>")

        emp = ("<h2>8. Employment</h2><table>"
               f"<tr><td>Persons employed now (as stated)</td><td class='r'>{x.employees if x.employees is not None else BLANK}</td></tr>"
               f"<tr><td>Additional jobs expected from the project</td><td class='r'>{BLANK}</td></tr></table>")

        decl = ("<h2>9. Declaration</h2><p>I declare that the information in this report is true and complete to "
                "the best of my knowledge, and I understand this is a draft that the bank will assess on its own terms.</p>"
                f"<div class='sig'>Signature: {BLANK} &nbsp;&nbsp; Date: {BLANK} &nbsp;&nbsp; Place: {BLANK}</div>")

        body = (cover + profile + desc + market + finance + actuals + proj + "".join(be) + emp + decl)
        if self.translate:
            try:
                body += ("<h2>Translation aid (the English pages above are the report)</h2>"
                         f"<p>{t(self.translate(p1))}</p><p>{t(self.translate(p2))}</p>")
            except Exception:
                pass
        if trace:
            trace.emit("dpr", "agent_end", {"blanks": len(needed), "months": x.n_months,
                                            "emi_computed": emi is not None, "template_paragraphs": self.fallbacks})
        return stamp_footer(html_to_pdf(body), FOOTER)
