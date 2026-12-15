"""
The section registry: reusable blocks every document kind is assembled from.

A builder is `fn(conn, business_id, ctx) -> Section`. It reads ONLY what the existing agents already compute
(it never re-implements their logic), turns each number into a Figure with a Provenance, states a headline
in code, and returns a section with status "insufficient" and a plain reason when there is too little data.
Nothing here calls a model, and nothing reads a protected attribute: a section depends only on the same
inputs as the agent behind it, so identical ledgers give identical figures whatever the name or language.

Consent: `credit` and `readiness` are consent-gated exactly as the Verifier gates them. Without an active
consent the section is "insufficient", carries the `no_consent` flag and contains no score at all.

Add a section: write one function with this signature, register it in SECTIONS, give it a title and keywords
in plan.py (SECTION_TITLES / SECTION_KEYWORDS). Nothing else changes.
"""

from __future__ import annotations

import calendar
import dataclasses
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Optional

import psycopg

from .. import docstore
from ..agents import behaviour as _behaviour
from ..agents import dossier as _dossier
from ..agents import profile as _profile
from ..agents import receivables as _receivables
from ..agents import recommendations as _recommendations
from ..agents.compliance import ComplianceAgent
from ..agents.credit import CONSENT_PURPOSE, CreditAgent
from ..agents.dpr import MIN_MONTHS
from ..agents.fit import FitAgent
from ..agents.readiness import ReadinessAgent
from ..agents import memory as _memory
from ..pdfdoc import inr
from .ir import Cell, Figure, FigureRow, Note, Para, Provenance, Section, Table
from .plan import SECTION_TITLES

MIN_MONTHS_FOR_AVERAGES = MIN_MONTHS      # same threshold the DPR agent uses before it will average
_TOP_DOCS_TEXT = 140


# ------------------------------------------------------------------------- context
@dataclass
class Ctx:
    language: str = "en"
    audience: str = "owner"
    bank: str = ""
    scheme: str = ""
    purpose: str = ""
    as_of: Optional[date] = None
    month: str = ""                      # "YYYY-MM"
    extras: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "Ctx":
        d = dict(d or {})
        as_of = d.pop("as_of", None)
        if isinstance(as_of, str) and as_of:
            try:
                as_of = date.fromisoformat(as_of)
            except ValueError as e:
                raise ValueError(f"as_of must be an ISO date (YYYY-MM-DD), got {as_of!r}") from e
        elif not isinstance(as_of, date):
            as_of = None
        month = str(d.pop("month", "") or "")
        if month:
            try:
                y, m = month.split("-")
                date(int(y), int(m), 1)
            except (ValueError, TypeError) as e:
                raise ValueError(f"month must be YYYY-MM, got {month!r}") from e
        known = {f.name for f in dataclasses.fields(cls)} - {"extras", "as_of", "month"}
        kw = {k: (str(d.pop(k)) if d.get(k) is not None else "") for k in list(d) if k in known}
        for k in ("language", "audience"):
            if not kw.get(k):
                kw.pop(k, None)
        return cls(as_of=as_of, month=month, extras=d, **kw)

    def today(self) -> date:
        return self.as_of or date.today()

    def to_dict(self) -> dict:
        """JSON-safe, empty values dropped, internal keys (leading underscore) never included."""
        out = {k: v for k, v in (("language", self.language), ("audience", self.audience), ("bank", self.bank),
                                 ("scheme", self.scheme), ("purpose", self.purpose), ("month", self.month)) if v}
        if self.as_of:
            out["as_of"] = self.as_of.isoformat()
        out.update({k: v for k, v in self.extras.items() if not str(k).startswith("_")})
        return out


SectionBuilder = Callable[[psycopg.Connection, int, Ctx], Section]


# ------------------------------------------------------------------------- small helpers
def _section(key: str, status: str = "verified", reason: str = "", headline: str = "") -> Section:
    return Section(key=key, title=SECTION_TITLES[key], status=status, reason=reason, headline=headline)


def _insufficient(key: str, reason: str) -> Section:
    return _section(key, "insufficient", reason)


def _money(label: str, paise: int, prov: Provenance) -> Figure:
    return Figure(label, inr(int(paise)), int(paise), "paise", prov)


def _count(label: str, n: int, prov: Provenance, text: Optional[str] = None) -> Figure:
    return Figure(label, text if text is not None else str(int(n)), int(n), "count", prov)


def _text(label: str, text: str, prov: Provenance, value=None) -> Figure:
    return Figure(label, text, value if value is not None else text, "text", prov)


def _pct(label: str, share: float, prov: Provenance) -> Figure:
    return Figure(label, f"{share * 100:.0f}%", round(share * 100, 1), "percent", prov)


def _days(label: str, days: float, prov: Provenance, text: Optional[str] = None) -> Figure:
    return Figure(label, text if text is not None else f"{days:g} days", float(days), "days", prov)


def _books(ref: str) -> Provenance:
    return Provenance("books", ref, "computed")


def _agent(ref: str) -> Provenance:
    return Provenance("agent", ref, "computed")


def _has_consent(conn: psycopg.Connection, bid: int) -> bool:
    return bool(conn.execute("SELECT has_active_consent(%s,%s)", (bid, CONSENT_PURPOSE)).fetchone()[0])


def _no_consent(key: str, what: str) -> Section:
    s = _insufficient(key, f"{what} is left out because your consent for this check is not on record. "
                           "Switch on consent to let SaralcreditAI read your books and this section will fill in.")
    s.add_flag("no_consent", f"{SECTION_TITLES[key]} needs your consent ({CONSENT_PURPOSE}); none is on record, "
                             "so nothing is shown.")
    return s


def _mask(text: str) -> str:
    return docstore.mask_ids(text or "")


def _profile_facts(conn: psycopg.Connection, bid: int) -> dict:
    """Owner-stated facts: memory profile first, then the profile answers on the business row."""
    attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()
    attrs = (attrs[0] if attrs else None) or {}
    try:
        prof = _memory.view(conn, bid).get("profile") or {}
    except Exception:
        conn.rollback()
        prof = {}
    return {"sector": prof.get("sector") or attrs.get("sector") or attrs.get("activity"),
            "state": prof.get("state") or attrs.get("state"), "employees": prof.get("employees"), "attrs": attrs}


def _month_range(ym: str) -> tuple[date, date]:
    y, m = (int(x) for x in ym.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def _month_label(d: date) -> str:
    return d.strftime("%B %Y")


# ------------------------------------------------------------------------- identity
def identity(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    name, gstin, udyam, synthetic = conn.execute(
        "SELECT display_name, gstin, udyam_number, is_synthetic FROM businesses WHERE id=%s", (bid,)).fetchone()
    facts = _profile_facts(conn, bid)
    sec = _section("identity")

    def where_found(value: str) -> Provenance:
        row = conn.execute("SELECT filename FROM documents WHERE business_id=%s AND position(upper(%s) in upper(text)) > 0 "
                           "ORDER BY id LIMIT 1", (bid, value)).fetchone()
        if row:
            return Provenance("document", f"matches the uploaded document {_mask(row[0])}", "read")
        return Provenance("owner", "businesses table, stated by you", "stated")

    stated = Provenance("owner", "businesses table, stated by you", "stated")
    figs = [_text("Business name", name, stated)]
    for label, value, key in (("GSTIN", gstin, "GSTIN"), ("Udyam number", udyam, "Udyam number")):
        if value:
            figs.append(_text(label, value, where_found(value)))
        else:
            figs.append(Figure(label, "not provided", None, "text", Provenance("owner", "not on file", "stated")))
            sec.add_flag("missing_field", f"{key} is not on file. Add it in your profile.")
    memory_prov = Provenance("owner", "stated by you in chat or in your profile answers", "stated")
    for label, value in (("Sector", facts["sector"]), ("State", facts["state"])):
        if value:
            figs.append(_text(label, str(value), memory_prov))
    if facts["employees"] not in (None, ""):
        figs.append(_count("Employees", int(facts["employees"]), memory_prov))
    sec.blocks.append(FigureRow(figs))
    if not (facts["sector"] and facts["state"]):
        sec.blocks.append(Note("Sector or state has not been stated yet. Some checks (licences, schemes) need them.", "info"))
    if synthetic:
        sec.blocks.append(Note("This is a demonstration business with sample data, not a real one.", "warning"))
    have = [x for x in (gstin, udyam) if x]
    sec.headline = ("GSTIN and Udyam number are both on file" if len(have) == 2 else
                    "Only one of GSTIN and Udyam number is on file" if have else
                    "Neither GSTIN nor Udyam number is on file yet")
    return sec


# ------------------------------------------------------------------------- financials
def financials_12m(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    rows = _dossier.monthly_rows(conn, bid)
    if not rows:
        return _insufficient("financials_12m", "There are no confirmed entries in your books yet, so there is nothing to total.")
    n = len(rows)
    ref = f"ledger_entries {rows[0][0]} to {rows[-1][0]}, {n} month(s) with confirmed entries"
    prov = _books(ref)
    tin = sum(r[1] for r in rows)
    tout = sum(r[2] for r in rows)
    body = [[Cell(m), Cell(inr(i), i), Cell(inr(o), o), Cell(inr(i - o), i - o)] for m, i, o in rows]
    body.append([Cell("Total"), Cell(inr(tin), tin), Cell(inr(tout), tout), Cell(inr(tin - tout), tin - tout)])
    table = Table(["Month", "Money in", "Money out", "Net"], body,
                  caption="Money in, money out and net by month (confirmed entries only)", sum_col=1, prov=prov)
    sec = _section("financials_12m")
    sec.blocks.append(table)
    if n < MIN_MONTHS_FOR_AVERAGES:
        sec.status = "insufficient"
        sec.reason = (f"Only {n} month(s) of books are on file; at least {MIN_MONTHS_FOR_AVERAGES} are needed before "
                      "averages are shown. The months you have are listed above and nothing is averaged.")
        return sec
    ai, ao, an = tin // n, tout // n, (tin - tout) // n
    sec.blocks.insert(0, FigureRow([
        _count("Months of books", n, prov),
        _money("Total money in", tin, prov), _money("Total money out", tout, prov),
        _money("Net over the period", tin - tout, prov),
        _money("Average monthly money in", ai, prov), _money("Average monthly money out", ao, prov),
        _money("Average monthly net", an, prov)]))
    sec.headline = f"Average monthly money in is {inr(ai)} over {n} months"
    sec.blocks.append(Note("Entries still waiting for your review are not counted.", "info"))
    try:
        first, last = (datetime.strptime(rows[i][0], "%b %Y") for i in (0, -1))
        span = (last.year - first.year) * 12 + last.month - first.month + 1
        if span > n:
            sec.blocks.append(Note(f"{span - n} month(s) between {rows[0][0]} and {rows[-1][0]} have no entries and are not "
                                   "listed. Averages are over the months that have entries.", "warning"))
    except ValueError:
        pass
    return sec


# ------------------------------------------------------------------------- credit (consent-gated)
def credit(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    if not _has_consent(conn, bid):
        return _no_consent("credit", "The affordability view")
    view, _claim = CreditAgent(conn).assess(bid, as_of=ctx.as_of)
    if view.months_active == 0:
        return _insufficient("credit", view.limitation or "There is no cash-flow data to assess yet.")
    prov = _agent(f"CreditAgent scorecard over {view.months_active} month(s) of ledger_entries (backend/agents/credit.py)")
    sec = _section("credit", "indicative", view.limitation)
    sec.blocks.append(FigureRow([
        Figure("Affordability score", f"{view.score} out of 100", view.score, "points", prov),
        _text("Affordability band", view.band, prov), _text("Income trend", view.trend, prov),
        _count("Months of activity", view.months_active, prov),
        _money("Average monthly money in", view.avg_monthly_inflow_paise, prov),
        _money("Average monthly net", view.avg_monthly_net_paise, prov),
        _money("Cautious monthly instalment the cash flow could support", view.suggested_emi_paise, prov)]))
    sec.blocks.append(Table(["Factor", "Points", "Why"],
                            [[Cell(f.name.replace("_", " ")), Cell(str(f.points), f.points), Cell(f.reason)] for f in view.factors],
                            caption="Every point in the score and the reason behind it", prov=prov))
    sec.blocks.append(Note(view.limitation, "warning"))
    sec.blocks.append(Note("Computed only from ledger dates, amounts and direction. No personal attribute is used, "
                           "so two businesses with the same cash flow get the same result.", "info"))
    sec.headline = f"Cash-flow affordability band is {view.band}, score {view.score} out of 100"
    return sec


# ------------------------------------------------------------------------- readiness (consent-gated)
def readiness(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    if not _has_consent(conn, bid):
        return _no_consent("readiness", "The books and GST discipline check")
    view, _claim = ReadinessAgent(conn).assess(bid)
    if view.entries == 0:
        return _insufficient("readiness", "There are no entries in your books yet, so completeness cannot be measured.")
    prov = _agent(f"ReadinessAgent over {view.entries} ledger entries (backend/agents/readiness.py)")
    sec = _section("readiness", "verified")
    sec.blocks.append(FigureRow([
        Figure("Books and GST discipline score", f"{view.score} out of 100", view.score, "points", prov),
        _text("Band", view.band.replace("_", " "), prov), _count("Entries counted", view.entries, prov),
        _count("Entries holding up the GST draft", view.gst_issues, prov)]))
    rows = [[Cell(f.label), Cell(str(f.points), f.points), Cell(str(f.max_points), f.max_points), Cell(f.reason)]
            for f in view.factors]
    tp, tm = sum(f.points for f in view.factors), sum(f.max_points for f in view.factors)
    rows.append([Cell("Total"), Cell(str(tp), tp), Cell(str(tm), tm), Cell("")])
    sec.blocks.append(Table(["Check", "Points", "Out of", "Why"], rows, caption="How the score is made up",
                            sum_col=1, prov=prov))
    for f in view.top_actions(3):
        sec.blocks.append(Para(f"+{f.gain} points: {f.action} ({f.reason})."))
    sec.blocks.append(Note(view.limitation, "info"))
    sec.headline = f"Books and GST discipline score is {view.score} out of 100 ({view.band.replace('_', ' ')})"
    return sec


# ------------------------------------------------------------------------- behaviour
def behaviour(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    sig = _behaviour.all_signals(conn, bid)
    cc, rc = sig["customer_concentration"], sig["repeat_customer_share"]
    ec, bi = sig["entry_cadence"], sig["books_integrity"]

    def prov(name: str, s: dict) -> Provenance:
        extra = f"; {s['assumptions']}" if s.get("assumptions") else ""
        return _agent(f"behaviour.{name} over confirmed ledger entries, status {s.get('status')}{extra}")

    figs: list[Figure] = []
    blocks: list = []
    missing: list[str] = []
    headline = ""
    if cc.get("status") == "verified":
        v, p = cc["value"], prov("customer_concentration", cc)
        figs += [_pct("Top customer's share of sales", v["top1_share"], p),
                 _count("Named customers", v["distinct_buyers"], p),
                 _text("Concentration (HHI)", f"{v['hhi']:.2f} ({str(v['hhi_level']).replace('_', ' ')})", p, v["hhi"])]
        blocks.append(Table(["Customer", "Sales", "Share"],
                            [[Cell(b["buyer"]), Cell(inr(b["rupees"], paise=False), int(b["rupees"])),
                              Cell(f"{b['share'] * 100:.0f}%", round(b["share"] * 100, 1))] for b in v["top_5"]],
                            caption="Largest customers by sales", prov=p))
        blocks.append(Note(cc["reason"].capitalize() + ".", "warning" if cc.get("flag_concentrated") else "info"))
        headline = f"Top customer accounts for {v['top1_share'] * 100:.0f}% of sales"
    else:
        missing.append(f"Customer concentration: {cc.get('reason', 'not enough data')}")
    if rc.get("status") == "verified":
        v, u, p = rc["value"], rc["uncertainty"], prov("repeat_customer_share", rc)
        figs.append(Figure("Customers seen in 3 or more months",
                           f"{v['repeat_buyers']} of {v['total_buyers']} ({u['point'] * 100:.0f}%, 95% range "
                           f"{u['lo'] * 100:.0f}% to {u['hi'] * 100:.0f}%)", v["repeat_buyers"], "count", p))
    else:
        missing.append(f"Repeat customers: {rc.get('reason', 'not enough data')}")
    if ec.get("status") == "verified":
        v, p = ec["value"], prov("entry_cadence", ec)
        figs += [_days("Typical gap between entries", v["median_gap_days"], p),
                 _days("Longest quiet stretch", v["longest_gap_days"], p)]
        blocks.append(Note(ec["reason"].capitalize() + ".", "warning" if ec.get("flag_books_gap") else "info"))
        headline = headline or f"Longest stretch with no entries was {v['longest_gap_days']:g} days"
    else:
        missing.append(f"Record keeping: {ec.get('reason', 'not enough data')}")
    if bi.get("status") == "verified":
        v, p = bi["value"], prov("books_integrity", bi)
        figs += [_text("Leading-digit check of sales amounts", v["verdict"], p),
                 _count("Sales amounts tested", v["n"], p)]
        blocks.append(Note(f"{bi['reason']} This is a quality check on the books, not a test for fraud.", "info"))
    else:
        missing.append(f"Leading-digit check: {bi.get('reason', 'not enough data')}")

    if not figs:
        return _insufficient("behaviour", "Not enough entries to measure customer mix or record keeping. " + "; ".join(missing) + ".")
    verified_all = not missing
    sec = _section("behaviour", "verified" if verified_all else "indicative",
                   "" if verified_all else "Some measures need more data: " + "; ".join(missing) + ".", headline)
    sec.blocks = [FigureRow(figs)] + blocks
    for m in missing:
        sec.blocks.append(Note(f"{m}.", "info"))
    return sec


# ------------------------------------------------------------------------- recommendations
_SEV_ORDER = {"critical": 0, "warn": 1, "info": 2}


def recommendations(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    prof = _profile.assemble(conn, bid)
    recs = _recommendations.suggest(conn, bid, prof)
    consent = _has_consent(conn, bid)
    held_back = 0
    if not consent:   # these quote the credit band or the readiness gain, which need consent
        kept = [r for r in recs if r.key != "dossier_ready" and not r.key.startswith("readiness_")]
        held_back, recs = len(recs) - len(kept), kept
    if not recs and not held_back:
        return _insufficient("recommendations", "Nothing to suggest yet: no rule fired on the data in your books.")
    recs = sorted(recs, key=lambda r: (_SEV_ORDER.get(r.severity, 3), -r.gain))
    prov = _agent("recommendations.suggest, fixed rules over the business profile (backend/agents/recommendations.py)")
    sec = _section("recommendations", "verified")
    if recs:
        sec.blocks.append(FigureRow([_count("Suggestions", len(recs), prov)]))
        sec.blocks.append(Table(["Suggestion", "Why", "What to do", "Readiness points"],
                                [[Cell(r.title), Cell(r.reason), Cell(r.action), Cell(f"+{r.gain}" if r.gain else "", r.gain or None)]
                                 for r in recs], caption="Suggestions from fixed rules, most important first", prov=prov))
        sec.headline = f"{len(recs)} suggestion(s); first: {recs[0].title}"
    if held_back:
        sec.blocks.append(Note("Some suggestions depend on your consent to read your books and are not shown.", "warning"))
        sec.add_flag("no_consent", f"{held_back} suggestion(s) need consent ({CONSENT_PURPOSE}) and were left out.")
        if not recs:
            sec.status, sec.reason = "insufficient", "All suggestions depend on consent that is not on record."
    return sec


# ------------------------------------------------------------------------- schemes
_FIT_PHRASE = {"eligible": "meets the published conditions checked",
               "almost": "no condition failed, some facts are still needed",
               "not_eligible": "does not meet the conditions checked",
               "unverified": "could not be confirmed against a current official clause"}


def _fit_codes(scheme: str) -> Optional[list[str]]:
    from ..agents.fit import SCHEMES as FIT_SCHEMES
    key = re.sub(r"[^A-Z]", "", scheme.upper())
    hits = [c for c in FIT_SCHEMES if re.sub(r"[^A-Z]", "", c) in key]
    return hits or None


def schemes_fit(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    from ..agents import fit as _fit
    attrs = _profile_facts(conn, bid)["attrs"]
    answered = {k: v for k, v in attrs.items() if v not in (None, "")}
    if not answered:
        s = _insufficient("schemes_fit", "No profile answers are on file yet (what the business does, the loan amount, "
                                         "age, category and so on), so no scheme can be checked.")
        s.add_flag("needs_owner_input", "Fill in the scheme profile questions, then ask again.")
        return s
    only = _fit_codes(ctx.scheme) if ctx.scheme else None
    fits = FitAgent(conn).evaluate(bid, attrs, only=only)
    ds = [_fit.to_dict(f) for f in fits]
    if not ds:
        return _insufficient("schemes_fit", "No scheme matched the request.")
    refs = sorted({c["clause_ref"] for d in ds for c in d["criteria"] if c["clause_id"]})
    prov = _agent("FitAgent against current official clauses " + (", ".join(refs[:8]) or "(none cited)")
                  + " (backend/agents/fit.py)")
    eligible = [d for d in ds if d["status"] == "eligible"]
    sec = _section("schemes_fit", "indicative" if any(d["status"] == "unverified" for d in ds) else "verified")
    sec.blocks.append(FigureRow([_count("Schemes checked", len(ds), prov), _count("Schemes whose conditions are met", len(eligible), prov)]
                                + [_text(d["name"], _FIT_PHRASE[d["status"]], prov, d["status"]) for d in ds]))
    rows = []
    for d in ds:
        for c in d["criteria"]:
            clause = c["clause_ref"] + (f" ({c['source_url']})" if c["source_url"] else "") if c["clause_id"] else "no current clause found"
            rows.append([Cell(d["name"]), Cell(c["label"]), Cell(c["state"]), Cell(c["why"]), Cell(c["need"] if c["status"] in ("fail", "todo") else ""),
                         Cell(clause)])
    sec.blocks.append(Table(["Scheme", "Condition", "Result", "Why", "What would change it", "Official clause"], rows,
                            caption="Each published condition checked against your facts", prov=prov))
    for d in ds:
        if d["status"] == "unverified":
            sec.blocks.append(Note(f"{d['name']}: {d['summary']}", "warning"))
    unknown = sorted({c["label"] for d in ds for c in d["criteria"] if c["status"] == "unknown"})
    if unknown:
        sec.add_flag("needs_owner_input", "Facts still needed to finish the check: " + "; ".join(unknown[:6]) + ".")
    sec.blocks.append(Note("This checks the published conditions only. The bank or the official portal decides the application.", "info"))
    sec.headline = (f"{len(eligible)} of {len(ds)} schemes checked meet the published conditions" if ds else "")
    return sec


# ------------------------------------------------------------------------- compliance checklist
_COMPLIANCE_LABEL = {"applies": "Likely applies", "maybe": "May apply, please confirm",
                     "needs_info": "Need more information", "not_applicable": "Generally not applicable"}


def compliance_checklist(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    from ..agents import compliance_check as _cc          # lazy: the agent is maintained separately
    view = _cc.ComplianceCheckAgent(conn).assess(bid)
    d = _cc.to_dict(view)
    prov = _agent("ComplianceCheckAgent: general rules applied to the facts you gave (backend/agents/compliance_check.py)")
    sec = _section("compliance_checklist", d["status"], d["reason"])
    sec.blocks.append(FigureRow([_count("Likely or possible requirements", d["applicable"], prov),
                                 _count("Requirements that need more information", d["needs_info"], prov)]))
    sec.blocks.append(Table(["Requirement", "Status", "Why", "Ask here"],
                            [[Cell(i["title"] + (" (on file)" if i["held"] == "yes" else "")), Cell(_COMPLIANCE_LABEL.get(i["status"], i["status"])),
                              Cell(i["why"]), Cell(i["where"])] for i in d["items"]],
                            caption="Registrations and licences, most important first", prov=prov))
    asks: dict[str, list[str]] = {}
    for i in d["items"]:
        if i["status"] == "needs_info" and i.get("question"):
            asks.setdefault(i["question"], []).append(i["title"])
    for q, titles in asks.items():                              # one short flag per question, not one wall of text
        sec.add_flag("needs_owner_input", f"{q} (for {', '.join(titles)})")
    sec.blocks.append(Note(d["disclaimer"], "warning"))
    sec.headline = f"{d['applicable']} registration(s) or licence(s) likely or possibly apply; {d['needs_info']} need more information"
    return sec


# ------------------------------------------------------------------------- receivables
def receivables(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    view = _receivables.ReceivablesAgent(conn).assess(bid, as_of=ctx.as_of)
    if view.status == "insufficient":
        return _insufficient("receivables", "No sales are marked as unpaid yet, so there is nothing to age. Mark which sales "
                                            "are still waiting for payment and this section will fill in.")
    default_used = view.status == "indicative"
    ref = f"ledger_entries, money-in rows marked unpaid, as of {view.as_of}"
    prov = _books(ref)
    over_prov = _books(ref + (f"; due dates missing on some sales, so a {_receivables.DEFAULT_TERMS_DAYS}-day credit period is assumed"
                              if default_used else ""))
    count = sum(b["count"] for b in view.aging_buckets.values())
    figs = [_money("Total owed to you", view.total_pending_paise, prov), _count("Unpaid sales", count, prov),
            _money("Overdue", view.overdue_paise, over_prov)]
    d = view.dso
    if d["status"] == "verified":
        u = d["uncertainty"]
        figs.append(_days("Days customers took to pay (median)", d["value"], _agent("ReceivablesAgent, median of paid sales with a payment date, 95% bootstrap range"),
                          f"{d['value']:g} days (95% range {u['lo']:g} to {u['hi']:g}, from {d['n']} paid sales)"))
    if view.concentration.get("status") == "verified":
        c = view.concentration
        figs.append(_text("Concentration of what is owed (HHI)", f"{c['value']:.2f} ({str(c.get('level', '')).replace('_', ' ')})",
                          _agent("ReceivablesAgent, Herfindahl index of unpaid amounts by customer"), c["value"]))
    if default_used:
        figs.append(Figure("Assumed credit period", f"{_receivables.DEFAULT_TERMS_DAYS} days", _receivables.DEFAULT_TERMS_DAYS, "days",
                           Provenance("assumption", f"Some unpaid sales have no due date; {_receivables.DEFAULT_TERMS_DAYS} days is assumed, "
                                                    "not something you told us", "assumed")))
    sec = _section("receivables", view.status, view.reason if default_used else "")
    sec.blocks.append(FigureRow(figs))
    rows = [[Cell(f"{b} days old"), Cell(inr(view.aging_buckets[b]["paise"]), view.aging_buckets[b]["paise"]),
             Cell(str(view.aging_buckets[b]["count"]), view.aging_buckets[b]["count"])] for b in _receivables.BUCKETS]
    rows.append([Cell("Total"), Cell(inr(view.total_pending_paise), view.total_pending_paise), Cell(str(count), count)])
    sec.blocks.append(Table(["Age of sale", "Amount owed", "Sales"], rows, caption="What is owed, by age", sum_col=1, prov=prov))
    if view.top_overdue:
        sec.blocks.append(Table(["Customer", "Overdue amount", "Oldest (days)"],
                                [[Cell(t["counterparty"]), Cell(inr(t["paise"]), t["paise"]), Cell(str(t["oldest_days"]), t["oldest_days"])]
                                 for t in view.top_overdue], caption="Who is most overdue", prov=over_prov))
    if view.concentration.get("level") == "highly_concentrated":
        sec.blocks.append(Note("Most of the money owed sits with only a few customers.", "warning"))
    if d["status"] != "verified":
        sec.blocks.append(Note(f"Not enough paid sales with a payment date to say how fast customers pay ({d['n']} so far).", "info"))
    for a in view.assumptions:
        sec.blocks.append(Note(a + ".", "info"))
    sec.headline = f"{inr(view.overdue_paise)} of the {inr(view.total_pending_paise)} owed is overdue"
    return sec


# ------------------------------------------------------------------------- GST
def gst_summary(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    if ctx.month:
        start, end = _month_range(ctx.month)
    else:
        latest = conn.execute("SELECT max(entry_date) FROM ledger_entries WHERE business_id=%s", (bid,)).fetchone()[0]
        if latest is None:
            return _insufficient("gst_summary", "There are no entries in your books yet, so no GST draft can be prepared.")
        start, end = _month_range(f"{latest.year}-{latest.month:02d}")
    label = _month_label(start)
    d = ComplianceAgent(conn, None).prepare_gstr3b(bid, start, end, explain=False)
    if d.sales_count + d.purchase_count + len(d.issues) == 0:
        return _insufficient("gst_summary", f"There are no entries in your books for {label}, so no GST draft can be prepared.")
    prov = _agent(f"ComplianceAgent GSTR-3B-style draft for {label} (backend/agents/compliance.py)")
    sec = _section("gst_summary", "indicative" if d.issues else "verified",
                   f"{len(d.issues)} entr{'y is' if len(d.issues) == 1 else 'ies are'} left out until you resolve "
                   f"{'it' if len(d.issues) == 1 else 'them'}, so these figures are incomplete." if d.issues else "")
    sec.blocks.append(FigureRow([
        _money("Taxable value of sales", d.outward_taxable_paise, prov), _money("GST collected on sales", d.output_tax_paise, prov),
        _money("Taxable value of purchases", d.inward_taxable_paise, prov), _money("Input tax credit on purchases", d.input_credit_paise, prov),
        _money("Net GST payable", d.net_payable_paise, prov), _money("Credit carried forward", d.credit_carry_forward_paise, prov),
        _count("Sales counted", d.sales_count, prov), _count("Purchases counted", d.purchase_count, prov),
        _count("Entries left out", len(d.issues), prov)]))
    if d.issues:
        shown = d.issues[:15]
        sec.blocks.append(Table(["Entry", "Why it is left out"], [[Cell(f"#{i.entry_id}", i.entry_id), Cell(i.reason)] for i in shown],
                                caption=f"Entries to fix first ({len(shown)} of {len(d.issues)} shown)", prov=prov))
        sec.add_flag("needs_owner_input", f"{len(d.issues)} entries must be confirmed or given a GST rate before this draft is complete.")
    sec.blocks.append(Note("This is a draft prepared from your books. Nothing has been filed. Please have your accountant confirm it before filing.", "warning"))
    sec.headline = f"Net GST payable for {label} is {inr(d.net_payable_paise)}"
    return sec


# ------------------------------------------------------------------------- findings
_SEV_LABEL = {"critical": "Critical", "warn": "Warning", "info": "For information"}


def findings(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    total = conn.execute("SELECT count(*) FROM findings WHERE business_id=%s", (bid,)).fetchone()[0]
    if not total:
        return _insufficient("findings", "The books check has not been run yet, so there is nothing to report. "
                                         "Run the month-close review to check for duplicates, GST mismatches and similar problems.")
    counts = dict(conn.execute("SELECT severity, count(*) FROM findings WHERE business_id=%s AND status='open' GROUP BY severity",
                               (bid,)).fetchall())
    rows = conn.execute(
        """SELECT severity, message, COALESCE(rule_ref, rule) FROM findings WHERE business_id=%s AND status='open'
           ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, id LIMIT 25""", (bid,)).fetchall()
    prov = _agent("Auditor rule engine, open rows of the findings table (backend/agents/auditor.py)")
    n_open = sum(counts.values())
    sec = _section("findings", "verified")
    sec.blocks.append(FigureRow([_count("Open findings", n_open, prov), _count("Critical", counts.get("critical", 0), prov),
                                 _count("Warnings", counts.get("warn", 0), prov), _count("For information", counts.get("info", 0), prov)]))
    if rows:
        sec.blocks.append(Table(["Severity", "What was found", "Reference"],
                                [[Cell(_SEV_LABEL.get(r[0], r[0])), Cell(r[1]), Cell(r[2] or "")] for r in rows],
                                caption=f"Open findings, most serious first ({len(rows)} of {n_open} shown)", prov=prov))
        if counts.get("critical"):
            sec.add_flag("needs_owner_input", f"{counts['critical']} critical finding(s) must be resolved before a GST return is approved.")
        sec.headline = f"{n_open} open finding(s), {counts.get('critical', 0)} critical"
    else:
        sec.blocks.append(Note("No open findings.", "info"))
        sec.headline = "No open findings"
    return sec


# ------------------------------------------------------------------------- documents
def documents_on_file(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    docs = docstore.list_docs(conn, bid)
    if not docs:
        return _insufficient("documents_on_file", "No documents have been uploaded yet.")
    prov = Provenance("document", f"documents table, {len(docs)} uploaded file(s); ID numbers masked", "read")
    kinds = {d["kind"] for d in docs}
    have = [k for k, _ in _dossier._REQUIRED if k in kinds]
    labels = _dossier._KIND_LABEL
    rows = []
    for d in docs:
        detail = d["summary"] or ", ".join(f"{k}: {v}" for k, v in (d["facts"] or {}).items())
        rows.append([Cell(_mask(d["filename"])), Cell(labels.get(d["kind"], d["kind"])), Cell(_mask(detail)[:_TOP_DOCS_TEXT])])
    sec = _section("documents_on_file")
    sec.blocks.append(FigureRow([_count("Documents on file", len(docs), prov),
                                 Figure("Required documents present", f"{len(have)} of {len(_dossier._REQUIRED)}", len(have), "count", prov)]))
    sec.blocks.append(Table(["File", "Type", "What was read"], rows, caption="Uploaded documents (ID numbers masked)", prov=prov))
    sec.blocks.append(Table(["Document", "Status"],
                            [[Cell(lbl), Cell("Present" if k in kinds else "Missing")] for k, lbl in _dossier._REQUIRED],
                            caption="Proof checklist", prov=prov))
    gone = [lbl for k, lbl in _dossier._REQUIRED if k not in kinds]
    if gone:
        sec.add_flag("missing_field", "Still missing: " + "; ".join(gone) + ".")
    sec.blocks.append(Note("Details read from documents by OCR can contain errors. Check them against the originals.", "info"))
    sec.headline = f"{len(have)} of {len(_dossier._REQUIRED)} required documents are on file"
    return sec


# ------------------------------------------------------------------------- market context
def _range(v: float, hi: Optional[float], unit: str) -> str:
    core = f"{v:g}" if hi is None else f"{v:g} to {hi:g}"
    return f"{core} {unit}".strip()


def market_context(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    sector = _profile_facts(conn, bid)["sector"]
    if not sector:
        return _insufficient("market_context", "The sector of the business has not been stated, so no market benchmark can be chosen.")
    rows = conn.execute(
        """SELECT DISTINCT ON (metric) metric, value, value_high, unit, quote, url, official
             FROM market_facts WHERE sector=%s ORDER BY metric, fetched_at DESC LIMIT 20""", (sector,)).fetchall()
    if not rows:
        return _insufficient("market_context", f"No market benchmark has been collected for {sector} yet.")
    figs = []
    for metric, v, hi, unit, quote, url, official in rows:
        kind = "official_web" if official else "unofficial_web"
        figs.append(Figure(metric, _range(float(v), None if hi is None else float(hi), unit or ""), float(v), "text",
                           Provenance(kind, f"{url}: \"{quote[:160]}\"", "read")))
    sec = _section("market_context", "indicative", "Background from public web pages; not used in any tax or loan figure.")
    sec.blocks.append(FigureRow(figs))
    if any(not o for *_x, o in rows):
        sec.blocks.append(Note("Figures marked \"not an official source\" come from a page that is not on the government list.", "warning"))
    sec.blocks.append(Note("Market context is background only. It never feeds a tax or loan figure.", "info"))
    n_off = sum(1 for r in rows if r[6])
    sec.headline = f"{len(rows)} benchmark(s) for {sector}, {n_off} from official sources"
    return sec


# ------------------------------------------------------------------------- assumptions (built last)
def assumptions(conn: psycopg.Connection, bid: int, ctx: Ctx) -> Section:
    built: list[Section] = ctx.extras.get("_sections", [])
    found: list[tuple[str, Figure]] = []
    tables: list[str] = []
    for s in built:
        if s.key == "assumptions":
            continue
        for b in s.blocks:
            if isinstance(b, FigureRow):
                found += [(s.title, f) for f in b.figures if f.prov is not None and f.prov.kind == "assumption"]
            elif isinstance(b, Table) and b.prov is not None and b.prov.kind == "assumption":
                tables.append(f"{s.title}: {b.caption or 'table'}")
    sec = _section("assumptions")
    if not found and not tables:
        sec.blocks.append(Para("No figure in this document rests on an assumption. Every figure comes from your books, "
                               "your documents, what you told us, or an agent's computation on those."))
        sec.headline = "No assumptions were needed"
        return sec
    prov = Provenance("agent", "DocAgent assembler, counted from the figures in this document", "computed")
    copies = [dataclasses.replace(f, label=f"{title}: {f.label}", fid="") for title, f in found]
    sec.blocks.append(FigureRow([_count("Assumptions used", len(found) + len(tables), prov)] + copies))
    for t in tables:
        sec.blocks.append(Note(f"A table rests on an assumption ({t}).", "warning"))
    sec.blocks.append(Note("An assumption is a stand-in used where a fact was missing. Replace it with the real fact to remove it.", "info"))
    sec.headline = f"{len(found) + len(tables)} assumption(s) are used in this document"
    return sec


# ------------------------------------------------------------------------- registry
SECTIONS: dict[str, SectionBuilder] = {
    "identity": identity,
    "financials_12m": financials_12m,
    "credit": credit,
    "readiness": readiness,
    "behaviour": behaviour,
    "recommendations": recommendations,
    "schemes_fit": schemes_fit,
    "compliance_checklist": compliance_checklist,
    "receivables": receivables,
    "gst_summary": gst_summary,
    "findings": findings,
    "documents_on_file": documents_on_file,
    "market_context": market_context,
    "assumptions": assumptions,
}

NEEDS_CONSENT = frozenset({"credit", "readiness", "recommendations"})


def build_section(conn: psycopg.Connection, bid: int, key: str, ctx: Ctx) -> Section:
    """Run one builder. A builder that fails yields an insufficient section naming the error class, never an
    exception: one bad section must not kill the document. The failed transaction is rolled back first."""
    if key not in SECTIONS:
        raise ValueError(f"unknown section {key!r}; known sections: {', '.join(SECTIONS)}")
    try:
        return SECTIONS[key](conn, bid, ctx)
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        return _insufficient(key, f"This section could not be prepared ({type(e).__name__}). Nothing has been guessed; "
                                  "please try again or ask for it separately.")


from . import loanpack  # noqa
from . import roadmapdoc  # noqa: E402,F401  (registers the roadmap sections)
