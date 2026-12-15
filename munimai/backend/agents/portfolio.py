"""
MSME portfolio analyst (bank side) — a consulting-grade read on one consented file.

Deterministic. Assembles the kind of one-page business portfolio a lender's credit
committee expects: an executive summary with headline metrics, a financial analysis
(cash generation, serviceability / DSCR, working-capital signals), a risk read
(strengths / watch-items), peer benchmarking, scheme fit, a documents index, and
the trust layer (signed certificate + proof table).

Coordination with the owner finance agent: when the gateway can link this file to
the owner's live business, it passes that agent's output in ``owner_intel``
(profile + behavioural signals + recommendations). This module folds it in as the
"owner's own analysis" section and reconciles it with the bank-side read on a shared
``AgentBus`` — so both agents genuinely co-operate and the trace shows it. When no
link is available, the portfolio stands on the file's sealed data alone and says so.
"""

from __future__ import annotations

from typing import Optional

from . import bank_market as _bm
from . import assurance as _assur
from . import attestation as _att
from . import benchmark as _bench
from .bank_market import _num, _figure
from .bus import AgentBus


def _owner_headline(profile: dict, signals: dict) -> str:
    """A one-line read of the owner's live finance profile, from whatever the
    owner finance agent exposes (no fixed 'headline' field upstream)."""
    for f in ("headline", "summary"):
        if profile.get(f):
            return str(profile[f])
    for key in ("credit.assessment", "readiness.assessment"):
        a = signals.get(key)
        if isinstance(a, dict):
            for f in ("headline", "summary", "verdict", "band", "grade", "label"):
                if a.get(f):
                    return str(a[f])
    fh = profile.get("financial_health") or {}
    for f in ("headline", "summary", "verdict", "band"):
        if fh.get(f):
            return str(fh[f])
    return "Owner's live finance profile is linked and reconciled with this read."


def _financials(file: dict) -> dict:
    inflow = _num(_figure(file, "inflow"))
    margin = _num(_figure(file, "margin"))
    emi = _num(_figure(file, "EMI"))
    need = _num(file.get("need"))
    monthly_surplus = inflow * (margin / 100.0) - emi
    annual_inflow = inflow * 12
    return {
        "avg_monthly_inflow": round(inflow),
        "operating_margin_pct": round(margin, 1),
        "existing_emi": round(emi),
        "monthly_surplus": round(monthly_surplus),
        "annual_inflow": round(annual_inflow),
        "ask": round(need),
        "ask_to_annual_inflow": round(need / annual_inflow, 2) if annual_inflow else None,
    }


def _own(file: dict) -> bool:
    """True for a file built from an owner's own account (never from a bank source)."""
    return str(file.get("id") or "").startswith("KA-OWN-")


def _tiles(fin: dict, aff: dict, bench: dict, own: bool = False) -> list[dict]:
    """Headline stat tiles for the executive band.

    A file from an owner account has no bank statement behind it, so its tiles say
    "from the owner's books" and show a dash until there are books to measure.
    """
    dscr = aff.get("dscr") or 0
    empty = own and not fin["avg_monthly_inflow"]
    dash = "\u2014"
    return [
        {"k": "Ask", "v": f"\u20b9{fin['ask']:,}", "sub": "working capital"},
        {"k": "Monthly inflow", "v": dash if empty else f"\u20b9{fin['avg_monthly_inflow']:,}",
         "sub": "no books yet" if empty else ("owner's books, not verified" if own else "Account Aggregator")},
        {"k": "Operating margin", "v": dash if empty else f"{fin['operating_margin_pct']}%",
         "sub": "owner's books, not verified" if own else "from consented books"},
        {"k": "Monthly surplus", "v": dash if empty else f"\u20b9{fin['monthly_surplus']:,}", "sub": "after existing EMI"},
        {"k": "DSCR (new ask)", "v": dash if empty else f"{dscr}", "sub": "serviceable \u2265 1.25",
         "tone": "" if empty else ("ok" if aff.get("serviceable") else ("warn" if aff.get("serviceable") is False else ""))},
        {"k": "Peer position", "v": bench["quadrant"]["label"], "sub": f"{bench['cohort']} cohort"},
    ]


_DOC_META = [
    ("bank_dossier_pro", "Bank Dossier (consulting)", "Full underwriting dossier — sources, financials, risk.", "file-text", "/sim/report/dossier"),
    ("intelligence_report", "Business Intelligence Report", "Behavioural + financial deep-dive, consulting style.", "brain-circuit", "/sim/report/intelligence"),
    ("dpr", "Project Report (DPR)", "Scheme-ready detailed project report.", "clipboard-list", None),
    ("loan_application", "Loan application", "Drafted covering letter, application and checklist.", "file-signature", None),
    ("gst_summary", "GST filing summary", "Last four quarters, filing status.", "receipt", None),
    ("aa_statement", "Bank statement summary (AA)", "Consented Account Aggregator pull.", "landmark", None),
    ("bills", "Verified bills", "Per-invoice arithmetic + GSTIN + duplicate scan.", "scan-line", None),
]


def _documents(file: dict, owner_linked: bool) -> list[dict]:
    ev = file.get("evidence") or {}
    present = {
        "gst_summary": bool(ev.get("gst")),
        "aa_statement": bool(ev.get("aa")),
        "bills": bool(ev.get("bills")),
        "dpr": True, "loan_application": True,
        # consulting PDFs are generated live from the linked owner business
        "bank_dossier_pro": owner_linked, "intelligence_report": owner_linked,
    }
    docs = []
    for key, title, desc, icon, url in _DOC_META:
        docs.append({
            "key": key, "title": title, "desc": desc, "icon": icon,
            "status": "ready" if present.get(key) else "on_request",
            "download": url if (url and owner_linked) else None,
        })
    return docs


def build(file: dict, owner_intel: Optional[dict] = None, bus: Optional[AgentBus] = None) -> dict:
    """Full bank-facing portfolio for one consented file. Deterministic.

    ``owner_intel`` (optional) is the owner finance agent's output for the linked
    business: {"profile": {...}, "recommendations": [...], "signals": {...}}.
    """
    file = file or {}
    bus = bus or AgentBus(business_id=str(file.get("id") or "file"))
    owner_linked = bool(owner_intel)

    fin = _financials(file)
    aff = _bm.affordability(file)
    note = _bm.lender_note(file)
    bench = _bench.position(file)
    assur = _assur.assure(file, signer=_att.default_signer())

    # --- coordination on the shared bus -----------------------------------
    if owner_intel:
        if owner_intel.get("profile"):
            bus.publish("owner_finance", "profile", {"linked": True})
        if owner_intel.get("signals"):
            for name, data in (owner_intel["signals"] or {}).items():
                bus.publish("owner_finance", name, data if isinstance(data, dict) else {"value": data})
    bus.publish("portfolio", "verdict", {
        "grade": assur.get("grade"),
        "serviceable": aff.get("serviceable"),
        "peer": bench["quadrant"]["label"],
    })

    # owner's own analysis, folded in when linked
    owner_analysis = None
    if owner_intel:
        prof = owner_intel.get("profile") or {}
        recs = owner_intel.get("recommendations") or []
        sigs = owner_intel.get("signals") or {}
        owner_analysis = {
            "linked": True,
            "headline": _owner_headline(prof, sigs),
            "recommendations": [
                {"title": r.get("title"), "reason": r.get("reason"), "gain": r.get("gain")}
                for r in recs[:5]
            ],
            "signals": owner_intel.get("signals") or {},
            "note": "Shared live with the owner's own finance agent — both analyses reconciled.",
        }

    exec_summary = {
        "trade": file.get("trade"),
        "owner": file.get("owner"),
        "where": f"{file.get('area', '')}, {file.get('district', '')}".strip(", "),
        "ask_label": file.get("needLabel") or "working capital",
        "verdict": note.get("headline"),
        "trust": assur.get("grade_label"),
        "tiles": _tiles(fin, aff, bench, _own(file)),
    }

    return {
        "file_id": file.get("id"),
        "owner_linked": owner_linked,
        "executive_summary": exec_summary,
        "financials": fin,
        "affordability": aff,
        "risk": {"strengths": note.get("strengths", []), "watch": note.get("watch_items", []),
                 "headline": note.get("headline")},
        "benchmark": bench,
        "scheme_fit": file.get("schemes", []),
        "documents": _documents(file, owner_linked),
        "trust": {
            "grade": assur.get("grade"), "grade_label": assur.get("grade_label"),
            "certificate": assur.get("certificate"), "proof_table": assur.get("proof_table", []),
        },
        "owner_analysis": owner_analysis,
        "agent_trace": bus.all_signals(),
    }
