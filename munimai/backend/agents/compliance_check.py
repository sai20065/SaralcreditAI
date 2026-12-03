"""
Registrations and licences checklist: what a bank or inspector may ask this business for.

Deterministic, no model. It reads only sector, state, headcount, what the business does, and (with consent) the
last 12 months of recorded sales. It never reads a name, language, gender or caste, so two businesses with the same
facts always get the same list.

Honesty rules:
  - This is a checklist, never legal advice and never an eligibility claim. The status is `indicative` at best
    (never `verified`), because the rules here are general and states differ.
  - A fact that is not known is never guessed. The rule comes back `needs_info` with the question to ask.
  - Whether a licence is held can be seen only for Udyam and GST (from the Udyam/GSTIN on file or an uploaded
    certificate). Everything else is `unknown`, not "missing".
  - Numbers in the text are general guidance and are labelled so. Every rule's `source` is either the literal
    GENERAL string or "SCHEME_CODE:clause_ref" of a clause that really exists in backend/kb/*.json.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

import psycopg

from . import memory as _mem
from .fit import CONSENT_PURPOSE

GENERAL = "general requirement, verify with your CA or the official portal"
NOTE = "thresholds change; verify on the official portal or with a CA"
DISCLAIMER = ("This is a general checklist, not legal advice and not an eligibility or approval decision. "
              "Rules and thresholds change and differ by state; verify on the official portal or with a CA.")

LAKH = 100_000
GST_GOODS_LIMIT = 40 * LAKH      # general guidance only
GST_SERVICE_LIMIT = 20 * LAKH    # general guidance only

# Clauses that really exist in backend/kb/*.json (checked by eval/test_compliance_check.py).
UDYAM_KB = "PMEGP:faq.trading_activities.7"
ACTS_KB = "STARTUP_INDIA:startup_scheme_html.discover_the_journey_of_startup_indi.11"
KA_GST_KB = "KARNATAKA_INDUSTRIAL_POLICY_2025_30:karnataka_pdf.page_105.40"
KA_FSSAI_KB = "KARNATAKA_INDUSTRIAL_POLICY_2025_30:karnataka_pdf.page_105.41"   # also lists "CFO from KSPCB"

KB_NOTES = {
    UDYAM_KB: "The PMEGP scheme text makes Udyam registration mandatory for the units it finances.",
    ACTS_KB: "The Startup India scheme text names this Act among the central labour and environment laws.",
    KA_GST_KB: "Karnataka's industrial policy application checklist asks for the GST certificate, if applicable.",
    KA_FSSAI_KB: "Karnataka's industrial policy application checklist asks for the FSSAI licence and the KSPCB "
                 "consent (CFO), if applicable.",
}

# What we need to know, as a question to ask the owner.
QUESTIONS = {
    "sector": "What does the business make or sell?",
    "activity": "Does the business make things, provide a service, or buy and sell?",
    "state": "Which state is the business in?",
    "employees": "How many people work in the business, including family members who are paid?",
    "turnover": "Roughly how much does the business sell in a year?",
    "food": "Does the business make or sell food, drink or anything you eat or drink?",
}

# sector label (as memory.extract_facts writes it) -> (what it does, food?). Activity: manufacturing | service |
# trading | agri | mixed (could be making and selling, so the owner has to say).
SECTOR_PROFILE: dict[str, tuple[str, object]] = {
    "tailoring": ("service", False), "garments": ("mixed", False), "grocery retail": ("trading", True),
    "bakery": ("mixed", True), "auto repair": ("service", False), "tea stall": ("service", True),
    "street vending": ("trading", "maybe"), "dairy": ("mixed", True), "poultry": ("agri", "maybe"),
    "furniture": ("manufacturing", False), "printing": ("manufacturing", False), "stationery": ("trading", False),
    "jewellery": ("mixed", False), "agarbatti": ("manufacturing", False), "mobile repair": ("service", False),
    "flour milling": ("manufacturing", True), "carpentry": ("mixed", False), "plumbing": ("service", False),
    "electrical work": ("service", False), "food service": ("service", True), "salon": ("service", False),
    "education": ("service", False), "farming": ("agri", False), "handloom weaving": ("manufacturing", False),
}
ACTIVITIES = ("manufacturing", "service", "trading", "agri")   # the options of the eligibility form (fit.FIELDS)

_UDYAM = re.compile(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", re.I)
_GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


# ------------------------------------------------------------------ facts

def make_facts(sector: Optional[str] = None, state: Optional[str] = None, employees: Optional[int] = None,
               activity: Optional[str] = None, turnover_rupees: Optional[float] = None,
               has_udyam: bool = False, has_gst: bool = False) -> dict:
    """Normalise raw facts. An explicit `activity` (the owner's form answer) wins over one implied by the sector."""
    sec = (sector or "").strip().lower() or None
    prof = None
    if sec:
        prof = SECTOR_PROFILE.get(sec) or next((v for k, v in SECTOR_PROFILE.items() if k in sec), None)
    act = activity if activity in ACTIVITIES else (prof[0] if prof else None)
    if prof:
        food = prof[1]
    else:
        food = None   # unknown sector: not guessed
    return {"sector": sec, "state": (state or "").strip().title() or None,
            "employees": int(employees) if employees is not None else None, "activity": act, "food": food,
            "turnover_rupees": turnover_rupees, "has_udyam": bool(has_udyam), "has_gst": bool(has_gst)}


def _is_karnataka(f: dict) -> bool:
    return (f.get("state") or "").lower() == "karnataka"


# ------------------------------------------------------------------ rules

@dataclass
class ComplianceRule:
    key: str
    title: str
    why: str
    applies: Callable[[dict], str]          # facts -> 'yes' | 'maybe' | 'no' | 'needs_info'
    who_to_ask_or_where: str
    source: str                             # GENERAL or a real "SCHEME:clause_ref"
    severity: str                           # high | medium | low
    needs: tuple = ()                       # fact keys whose absence makes this needs_info, in the order to ask
    state_dependent: bool = False
    state_sources: dict = field(default_factory=dict)   # lower-case state -> clause id, overrides `source`
    detail: Optional[Callable[[dict], str]] = None       # extra, fact-specific sentence

    def source_for(self, f: dict) -> str:
        return self.state_sources.get((f.get("state") or "").lower(), self.source)


def _udyam(f):
    return "yes"


def _gst(f):
    if f.get("has_gst"):
        return "yes"
    t = f.get("turnover_rupees")
    if t is None:
        return "needs_info"
    act = f.get("activity")
    if act == "agri":
        return "maybe"
    lim = GST_SERVICE_LIMIT if act == "service" else GST_GOODS_LIMIT if act in ("manufacturing", "trading") else None
    if lim is None:   # what the business does is unclear: goods limit to be sure, services limit to be careful
        return "yes" if t >= GST_GOODS_LIMIT else "maybe" if t >= 0.8 * GST_SERVICE_LIMIT else "no"
    return "yes" if t >= lim else "maybe" if t >= 0.8 * lim else "no"


def _gst_detail(f):
    t = f.get("turnover_rupees")
    if f.get("has_gst"):
        return "A GSTIN is on file."
    if t is None:
        return "I can compare against the usual limit only if your recorded sales are available (needs your consent to read the books)."
    return (f"Your recorded sales over the last 12 months are about Rs {t:,.0f}. The limit is usually around "
            f"Rs 40 lakh for goods and Rs 20 lakh for services, lower in some states ({NOTE}). Selling to other states "
            "or through online marketplaces can need registration below the limit, so a low figure alone does not settle it.")


def _shops(f):
    act = f.get("activity")
    if act is None:
        return "needs_info"
    return "maybe" if act in ("trading", "service", "mixed") else "no"


def _shops_detail(f):
    act = f.get("activity")
    if act == "manufacturing":
        return "A factory is usually covered by the Factories Act instead; if you also run a shop or showroom, ask."
    if act == "agri":
        return "Farming is generally outside this law."
    if _is_karnataka(f):
        return "In Karnataka this is the Karnataka Shops and Commercial Establishments Act."
    return ""


def _food(f):
    food = f.get("food")
    if food is True:
        return "yes"
    if food == "maybe":
        return "maybe"
    if food is False:
        return "no"
    return "needs_info"


def _factories(f):
    act = f.get("activity")
    if act is None:
        return "needs_info"
    if act in ("service", "trading", "agri"):
        return "no"
    n = f.get("employees")
    if n is None:
        return "needs_info"
    if n < 10:
        return "no"
    return "yes" if (act == "manufacturing" and n >= 40) else "maybe"


def _factories_detail(f):
    return ("The Act is generally about premises making goods with roughly 10 or more workers using power, or "
            f"roughly 20 or more without power; states can change the numbers ({NOTE}). Whether you use machines "
            "on power decides which line applies.")


def _epf(f):
    n = f.get("employees")
    if n is None:
        return "needs_info"
    return "yes" if n >= 20 else "maybe" if n >= 15 else "no"


def _esi(f):
    n = f.get("employees")
    if n is None:
        return "needs_info"
    return "yes" if n >= 20 else "maybe" if n >= 8 else "no"


def _pollution(f):
    act = f.get("activity")
    if act is None:
        return "needs_info"
    return "maybe" if act in ("manufacturing", "mixed") else "no"


def _pollution_detail(f):
    act = f.get("activity")
    if act in ("service", "trading", "agri"):
        return ("Most trading, service and farming units are outside the listed categories, but a few kinds "
                "(for example workshops or larger eateries) can be listed, so ask the board if unsure.")
    if _is_karnataka(f):
        return "In Karnataka the board is the Karnataka State Pollution Control Board (KSPCB)."
    return ""


def _prof_tax(f):
    return "needs_info" if not f.get("state") else "maybe"


def _prof_tax_detail(f):
    if _is_karnataka(f):
        return "Karnataka levies professional tax; the amount depends on salary slabs."
    if f.get("state"):
        return f"Not every state levies it; check whether {f['state']} does and what the slabs are."
    return ""


def _trade(f):
    act = f.get("activity")
    if act is None:
        return "needs_info"
    return "no" if act == "agri" else "maybe"


RULES: list[ComplianceRule] = [
    ComplianceRule(
        "udyam", "Udyam registration",
        "Banks and most MSME schemes ask for an Udyam registration to treat you as a micro, small or medium enterprise.",
        _udyam, "Udyam registration portal of the Ministry of MSME", UDYAM_KB, "high", needs=()),
    ComplianceRule(
        "gst", "GST registration",
        "GST registration is generally needed once yearly sales cross a limit that differs for goods and services "
        "and by state, or earlier for some kinds of sales.",
        _gst, "the GST portal (GSTN) or your CA", GENERAL, "high", needs=("turnover",), detail=_gst_detail,
        state_sources={"karnataka": KA_GST_KB}),
    ComplianceRule(
        "shops_establishments", "Shops and Establishments registration",
        "Shops, offices, eateries and service units are generally covered by their state's Shops and Establishments law.",
        _shops, "the state Labour Department or the local Inspector of Shops (name differs by state)", GENERAL, "medium",
        needs=("activity",), state_dependent=True, detail=_shops_detail),
    ComplianceRule(
        "fssai", "FSSAI registration or licence",
        "Anyone who makes, stores or sells food needs an FSSAI registration or licence. Which one depends on the "
        f"kind of food activity and the yearly sales ({NOTE}).",
        _food, "Food Safety and Standards Authority of India (FSSAI), through the state food safety office", GENERAL,
        "high", needs=("sector",), state_sources={"karnataka": KA_FSSAI_KB}),
    ComplianceRule(
        "factories_act", "Factory licence under the Factories Act",
        "A manufacturing unit above a worker-count line is generally covered by the Factories Act and needs a factory "
        "licence and registration with the state.",
        _factories, "the state Factories department (name differs by state)", GENERAL, "high",
        needs=("activity", "employees"), state_dependent=True, detail=_factories_detail),
    ComplianceRule(
        "epf", "EPF (Employees' Provident Fund) registration",
        f"Establishments above an employee-count line generally register with EPFO ({NOTE}); smaller ones may be able "
        "to join voluntarily.",
        _epf, "Employees' Provident Fund Organisation (EPFO)", ACTS_KB, "medium", needs=("employees",)),
    ComplianceRule(
        "esi", "ESI (Employees' State Insurance) registration",
        f"Establishments above an employee-count line, for staff under a monthly wage ceiling, generally register "
        f"with ESIC ({NOTE}).",
        _esi, "Employees' State Insurance Corporation (ESIC)", ACTS_KB, "medium", needs=("employees",)),
    ComplianceRule(
        "pollution_consent", "Pollution control consent (consent to establish and to operate)",
        "Manufacturing units in categories listed by the state pollution control board generally need consent to "
        "establish before setting up and consent to operate before running. Many small, low-pollution units are exempt.",
        _pollution, "the state Pollution Control Board", ACTS_KB, "medium", needs=("activity",), state_dependent=True,
        state_sources={"karnataka": KA_FSSAI_KB}, detail=_pollution_detail),
    ComplianceRule(
        "professional_tax", "Professional tax registration",
        "Professional tax is a state levy that some states charge on salaries and some trades; employers deduct and "
        "pay it where it applies.",
        _prof_tax, "the state commercial taxes department", GENERAL, "low", needs=("state",), state_dependent=True,
        detail=_prof_tax_detail),
    ComplianceRule(
        "trade_licence", "Trade licence from the local body",
        "Many shops, workshops and eateries need a trade licence from the municipal corporation, council or "
        "panchayat of the place where the business operates.",
        _trade, "your city or town municipal body, or the gram panchayat", GENERAL, "medium", needs=("activity",),
        state_dependent=True),
]

_STATUS = {"yes": "applies", "maybe": "maybe", "no": "not_applicable", "needs_info": "needs_info"}
_ORDER = {"applies": 0, "maybe": 1, "needs_info": 2, "not_applicable": 3}
_SEV = {"high": 0, "medium": 1, "low": 2}


# ------------------------------------------------------------------ views

@dataclass
class ComplianceItem:
    key: str
    title: str
    why: str
    status: str                 # applies | maybe | not_applicable | needs_info
    held: str                   # yes | unknown
    where: str
    source: str
    severity: str
    question: Optional[str] = None


@dataclass
class ComplianceCheckView:
    items: list[ComplianceItem]
    applicable: int             # items with status applies or maybe
    needs_info: int
    facts_used: dict
    status: str                 # indicative | insufficient (never verified: the rules are general)
    reason: str
    disclaimer: str = DISCLAIMER


def evaluate(facts: dict) -> list[ComplianceItem]:
    """Pure: facts -> items. No database, no name, no language."""
    items: list[ComplianceItem] = []
    for r in RULES:
        raw = r.applies(facts)
        status = _STATUS[raw]
        question = None
        if status == "needs_info":
            missing = next((k for k in r.needs if facts.get(k) is None), r.needs[0] if r.needs else None)
            question = QUESTIONS.get(missing or "", QUESTIONS["sector"])
        src = r.source_for(facts)
        why = [r.why]
        if r.detail and (d := r.detail(facts)):
            why.append(d)
        if r.state_dependent and facts.get("state") and not _is_karnataka(facts):
            why.append(f"This is governed by {facts['state']} law and rules; I only have general guidance, so check locally.")
        if src in KB_NOTES:
            why.append(KB_NOTES[src])
        held = "yes" if (r.key == "udyam" and facts.get("has_udyam")) or (r.key == "gst" and facts.get("has_gst")) else "unknown"
        items.append(ComplianceItem(r.key, r.title, " ".join(why), status, held, r.who_to_ask_or_where, src,
                                    r.severity, question))
    items.sort(key=lambda i: (_ORDER[i.status], _SEV[i.severity]))
    return items


def view_from_facts(facts: dict) -> ComplianceCheckView:
    items = evaluate(facts)
    known = any(facts.get(k) is not None for k in ("sector", "state", "employees", "activity"))
    applicable = sum(1 for i in items if i.status in ("applies", "maybe"))
    need = sum(1 for i in items if i.status == "needs_info")
    if not known:
        status, reason = "insufficient", "I do not yet know the business's sector, state or number of employees."
    else:
        status, reason = "indicative", "Based on general rules and the facts you gave; states differ and thresholds change."
    shown = {k: v for k, v in facts.items() if v is not None and v is not False}
    return ComplianceCheckView(items, applicable, need, shown, status, reason)


# ------------------------------------------------------------------ database facts

def _documents_show(conn, bid: int, kind: str, key: str, pattern: re.Pattern) -> bool:
    try:
        rows = conn.execute("SELECT facts FROM documents WHERE business_id=%s AND kind=%s", (bid, kind)).fetchall()
    except Exception:
        conn.rollback()
        return False
    return any(pattern.fullmatch(str((r[0] or {}).get(key) or "")) for r in rows)


def load_facts(conn: psycopg.Connection, bid: int) -> dict:
    row = conn.execute("SELECT attrs, udyam_number, gstin FROM businesses WHERE id=%s", (bid,)).fetchone()
    attrs, udyam, gstin = ((row[0] or {}), row[1], row[2]) if row else ({}, None, None)
    try:
        prof = _mem.view(conn, bid).get("profile") or {}
    except Exception:
        conn.rollback()
        prof = {}
    sector = prof.get("sector") or attrs.get("sector") or attrs.get("activity")
    state = prof.get("state") or attrs.get("state")
    employees = prof.get("employees")
    turnover = None
    try:
        if conn.execute("SELECT has_active_consent(%s,%s)", (bid, CONSENT_PURPOSE)).fetchone()[0]:
            t = conn.execute(
                "SELECT COALESCE(SUM(amount_paise),0) FROM ledger_entries WHERE business_id=%s AND direction='in'"
                " AND needs_review=FALSE AND entry_date > CURRENT_DATE - INTERVAL '12 months'", (bid,)).fetchone()[0]
            turnover = int(t) / 100 if t else None
    except Exception:
        conn.rollback()
    has_udyam = bool(udyam and _UDYAM.fullmatch(str(udyam).strip())) or _documents_show(conn, bid, "udyam_certificate", "udyam", _UDYAM)
    has_gst = bool(gstin and _GSTIN.fullmatch(str(gstin).strip().upper())) or _documents_show(conn, bid, "gst_certificate", "gstin", _GSTIN)
    return make_facts(sector=sector, state=state, employees=employees, activity=attrs.get("activity"),
                      turnover_rupees=turnover, has_udyam=has_udyam, has_gst=has_gst)


class ComplianceCheckAgent:
    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn

    def assess(self, business_id: int) -> ComplianceCheckView:
        return view_from_facts(load_facts(self.conn, business_id))


# ------------------------------------------------------------------ output

def to_dict(view: ComplianceCheckView) -> dict:
    return asdict(view)


def reply_text(view: ComplianceCheckView) -> str:
    """Plain chat message. Says what generally applies, then what to tell me; never a bare 'you must'."""
    lines = ["Registrations and licences a bank or inspector may ask about:"]
    if view.status == "insufficient":
        lines.append("I do not know enough about your business yet, so below is only what generally applies to any business.")
    yes = [i for i in view.items if i.status == "applies"]
    maybe = [i for i in view.items if i.status == "maybe"]
    nope = [i for i in view.items if i.status == "not_applicable"]

    def line(i: ComplianceItem) -> str:
        held = " (on file)" if i.held == "yes" else ""
        return f"- {i.title}{held}: {i.why} Ask: {i.where}."

    if yes:
        lines.append("\nLikely to apply:")
        lines += [line(i) for i in yes]
    if maybe:
        lines.append("\nMay apply, please confirm:")
        lines += [line(i) for i in maybe]
    asks: dict[str, list[str]] = {}
    for i in view.items:
        if i.status == "needs_info" and i.question:
            asks.setdefault(i.question, []).append(i.title)
    if asks:
        lines.append("\nTell me these so I can check the rest:")
        lines += [f"- {q} (so I can check: {', '.join(t)})" for q, t in asks.items()]
    if nope:
        lines.append("\nGenerally not applicable on what I know: " + ", ".join(i.title for i in nope) + ".")
    lines.append("\nI cannot see whether you already hold these, except Udyam and GST. " + view.disclaimer)
    return "\n".join(lines)
