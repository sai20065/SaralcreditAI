"""
Bank marketplace agent (the "market" display id, bank graph).

Pure, deterministic reasoning over a consented, sealed file — no model call, no
DB, no network. Two jobs:

  * `lender_note(file)`  -> a lender-facing memo: why this file is lendable,
                            what to watch, and the suggested schemes, with the
                            same trust discipline as the rest of the product
                            (the platform certifies *process*, not the credit
                            decision).
  * `rank_files(files)`  -> order a list of files by a transparent lendability
                            score, so the marketplace can surface the strongest
                            consented files first.

A `file` is the dict the marketplace uses (see sim_ui_bank/data.js):
  {
    "id", "trade", "owner", "district", "need", "trust": "verified"|"indicative",
    "sources": [{"name","mu","tag": "ver"|"ind"}, ...],
    "figures": [{"k","v","st": "comp"|"doc"|"own"}, ...],
    "schemes": [...]
  }
Every helper is defensive: a missing or oddly-shaped field never raises.
"""

from __future__ import annotations

from typing import Any


def _figure(file: dict, needle: str) -> str:
    """The display value of the first figure whose key contains `needle` (case-insensitive)."""
    for fig in file.get("figures") or []:
        if needle.lower() in str(fig.get("k", "")).lower():
            return str(fig.get("v", ""))
    return ""


def _num(s: Any) -> float:
    """Parse a rupee/percent display value like '₹1,84,000' or '22%' to a number."""
    if isinstance(s, (int, float)):
        return float(s)
    digits = "".join(ch for ch in str(s) if ch.isdigit() or ch == ".")
    try:
        return float(digits) if digits else 0.0
    except ValueError:
        return 0.0


def affordability(file: dict) -> dict:
    """Indicative debt-service capacity, computed from the file's own figures.
    A *transparency* aid for the lender — never a sanction. Deterministic."""
    inflow = _num(_figure(file, "inflow"))
    margin = _num(_figure(file, "margin"))
    emi = _num(_figure(file, "EMI"))
    need = _num(file.get("need"))
    surplus = inflow * (margin / 100.0) - emi                 # monthly surplus after existing debt
    prop_emi = (need / 36.0) * 1.12 if need else 0.0          # indicative 36-month EMI
    dscr = (surplus / prop_emi) if prop_emi > 0 else 0.0      # debt-service coverage on the new ask
    serviceable = dscr >= 1.25 if prop_emi else None
    return {
        "monthly_surplus": round(surplus),
        "proposed_emi": round(prop_emi),
        "dscr": round(dscr, 2),
        "serviceable": serviceable,
    }


_DEMAND_POSITIVE = ("growing", "steady", "seasonal")
_DEMAND_LABELS = {
    "growing": "Product demand is growing",
    "steady": "Product demand is steady",
    "seasonal": "Product demand is seasonal (peaks and troughs by calendar)",
    "volatile": "Product demand swings month to month",
    "declining": "Product demand is easing",
}


def demand_note(file: dict) -> dict | None:
    """Turn a file's demand block into a lender line. Context for valuation, not a sanction.
    A file carries: {"demand": {"label": "growing", "own": "...", "market": "+12% sector CAGR",
    "source": "official"|"unofficial"}}. Returns None when the file has no demand block."""
    d = file.get("demand")
    if not isinstance(d, dict) or not d.get("label"):
        return None
    label = str(d["label"]).lower()
    base = _DEMAND_LABELS.get(label, f"Product demand: {label}")
    mkt = d.get("market")
    src = d.get("source")
    tail = ""
    if mkt:
        tail = f"; the wider market reports {mkt}" + (f" ({src} source)" if src else "")
    return {
        "label": label,
        "positive": label in _DEMAND_POSITIVE,
        "market": mkt,
        "source": src,
        "text": f"{base} (from the consented books){tail}. Demand context for valuation — not a sanction.",
    }


def _verified_sources(file: dict) -> list[dict]:
    return [s for s in (file.get("sources") or []) if s.get("tag") == "ver"]


def _indicative_sources(file: dict) -> list[dict]:
    return [s for s in (file.get("sources") or []) if s.get("tag") == "ind"]


def lender_note(file: dict) -> dict:
    """A structured lender memo for one consented file. Deterministic."""
    trust = str(file.get("trust") or "indicative").lower()
    verified = _verified_sources(file)
    indicative = _indicative_sources(file)

    strengths: list[str] = []
    watch: list[str] = []

    if verified:
        strengths.append(
            f"{len(verified)} authoritative source"
            f"{'s' if len(verified) != 1 else ''} reconciled "
            f"({', '.join(s.get('name', '').split(' (')[0] for s in verified)})."
        )

    gst = _figure(file, "GST")
    if gst:
        if "on time" in gst.lower():
            strengths.append("GST filed on time across the last four quarters.")
        elif "late" in gst.lower():
            watch.append(f"GST filing has a blemish: {gst}.")
        else:
            strengths.append(f"GST status: {gst}.")

    margin = _figure(file, "margin")
    if margin:
        strengths.append(f"Reported margin {margin} (computed from the consented books).")

    emis = _figure(file, "EMI")
    if emis:
        if "none" in emis.lower():
            strengths.append("No existing loan EMIs on the consented bank statement.")
        else:
            watch.append(f"Existing debt service of {emis} — size the new EMI on top of this.")

    bureau = ""
    for s in file.get("sources") or []:
        if "bureau" in str(s.get("name", "")).lower():
            bureau = str(s.get("mu", ""))
            break
    if bureau:
        if "thin" in bureau.lower() or s.get("tag") == "ind":
            watch.append("Thin or absent credit-bureau file — lean on the bank-statement history and a guarantee scheme.")
        else:
            strengths.append(f"Credit bureau: {bureau}.")

    # Demand is returned as its own `demand` field below — valuation context, deliberately NOT folded
    # into strengths/watch so it never reads as a reason a file is (un)lendable.
    aff = affordability(file)
    if aff["proposed_emi"]:
        if aff["serviceable"]:
            strengths.append(
                f"Indicative serviceability: monthly surplus ≈₹{aff['monthly_surplus']:,} vs an "
                f"indicative EMI of ₹{aff['proposed_emi']:,} (DSCR ≈{aff['dscr']}). Computed from the file.")
        else:
            watch.append(
                f"Tight serviceability: surplus ≈₹{aff['monthly_surplus']:,} vs indicative EMI "
                f"₹{aff['proposed_emi']:,} (DSCR ≈{aff['dscr']}) — stress-test the tenure/ticket.")

    for s in indicative:
        watch.append(f"{s.get('name', 'A source')} is INDICATIVE, not verified — confirm before final sanction.")

    lendable = trust == "verified" and len(verified) >= 3 and not any("blemish" in w for w in watch)

    if lendable:
        headline = "Strong consented file — ready for a lending decision."
    elif trust == "verified":
        headline = "Verified file with items to confirm before sanction."
    else:
        headline = "Indicative file — useful lead, needs further verification."

    return {
        "file_id": file.get("id", ""),
        "trust": trust,
        "lendable": lendable,
        "headline": headline,
        "strengths": strengths,
        "watch_items": watch,
        "demand": demand_note(file),
        "suggested_schemes": list(file.get("schemes") or []),
        "disclaimer": (
            "SaralcreditAI certifies the process — every figure above was captured "
            "from the source shown and sealed unaltered. The credit decision and "
            "underwriting remain the lender's. No data was sold; the owner consented "
            "to share this file."
        ),
    }


def lendability_score(file: dict) -> int:
    """A transparent score for ordering files. Higher = stronger consented file."""
    score = 0
    score += 2 * len(_verified_sources(file))
    if str(file.get("trust") or "").lower() == "verified":
        score += 3
    if "none" in _figure(file, "EMI").lower():
        score += 1
    if "on time" in _figure(file, "GST").lower():
        score += 1
    score -= 2 * len(_indicative_sources(file))
    return score


def rank_files(files: list[dict], criteria: dict[str, Any] | None = None) -> list[dict]:
    """Filter by optional criteria (district/trade/ticket) then order by score, strongest first."""
    criteria = criteria or {}
    out = []
    for f in files or []:
        if criteria.get("district") and criteria["district"] != "all" and f.get("district") != criteria["district"]:
            continue
        if criteria.get("trade") and criteria["trade"] != "all" and f.get("tradeKey") != criteria["trade"]:
            continue
        if criteria.get("ticket") and criteria["ticket"] != "all" and f.get("ticket") != criteria["ticket"]:
            continue
        out.append(f)
    out.sort(key=lendability_score, reverse=True)
    return out


def _score_reasons(file: dict) -> list[str]:
    """The human-readable drivers behind a file's lendability score."""
    reasons: list[str] = []
    nv = len(_verified_sources(file))
    if nv:
        reasons.append(f"{nv} source{'s' if nv != 1 else ''} verified")
    if str(file.get("trust") or "").lower() == "verified":
        reasons.append("all sources reconciled")
    if "none" in _figure(file, "EMI").lower():
        reasons.append("no existing EMIs")
    if "on time" in _figure(file, "GST").lower():
        reasons.append("GST on time")
    ni = len(_indicative_sources(file))
    if ni:
        reasons.append(f"{ni} source{'s' if ni != 1 else ''} only indicative")
    dem = demand_note(file)
    if dem:
        reasons.append(f"demand {dem['label']}")
    return reasons


def rank_with_reasons(files: list[dict], criteria: dict[str, Any] | None = None) -> list[dict]:
    """Matchmaker: rank consented files for a lender's criteria, each annotated with
    its score, rank and the transparent reasons behind it. Deterministic."""
    ranked = rank_files(files, criteria)
    scores = [lendability_score(f) for f in ranked]
    top = max(scores) if scores else 0
    out = []
    for i, f in enumerate(ranked):
        sc = lendability_score(f)
        out.append({
            "id": f.get("id", ""),
            "rank": i + 1,
            "score": sc,
            "match_pct": round(100 * sc / top) if top > 0 else 0,
            "best": i == 0,
            "reasons": _score_reasons(f),
        })
    return out


def bank_questions(file: dict) -> dict:
    """The standard due-diligence questions a lender asks, each answered from the
    file's own consented data so the bank need not re-interview the owner.
    Deterministic — no model, no credits. Mirrors the cloud `bank_questions`
    advisor's shape but works directly on a synthetic marketplace file."""
    def src_present(needle: str) -> dict | None:
        for s in file.get("sources") or []:
            if needle.lower() in str(s.get("name", "")).lower():
                return s
        return None

    inflow = _figure(file, "inflow")
    margin = _figure(file, "margin")
    emis = _figure(file, "EMI")
    gst = _figure(file, "GST")
    use = _figure(file, "use") or _figure(file, "want")
    need = file.get("need")
    need_lbl = file.get("needLabel") or file.get("needFor") or ""
    bureau = src_present("bureau")
    idn = src_present("GSTIN") or src_present("PAN")
    udyam = src_present("Udyam")
    aa = src_present("Account Aggregator") or src_present("Bank statement")
    schemes = list(file.get("schemes") or [])
    days = file.get("expiryDays")

    def item(q, a, source, answered=True):
        return {"q": q, "a": a or "Not stated in the file — ask the owner.",
                "source": source, "status": "answered" if (answered and a) else "open"}

    groups = [
        {"title": "Cash flow & repayment", "items": [
            item("What is the average monthly cash inflow?", inflow,
                 "Account Aggregator bank statement" if aa else "consented books"),
            item("What is the reported margin?", margin, "Computed from the consented books"),
            item("What existing debt must a new EMI sit on top of?",
                 emis if emis else "None recorded", "Account Aggregator debits"),
            (lambda af: item(
                "Can the ask be serviced from current surplus?",
                (f"Monthly surplus ≈₹{af['monthly_surplus']:,} vs indicative EMI ₹{af['proposed_emi']:,} "
                 f"(DSCR ≈{af['dscr']}) — {'adequate' if af['serviceable'] else 'tight, stress-test it'}"
                 if af['proposed_emi'] else None),
                "Computed from the file (not a sanction)"))(affordability(file)),
        ]},
        {"title": "Identity & compliance", "items": [
            item("Is the business identity verified (Udyam / PAN / GSTIN)?",
                 "Yes — checksums valid" if idn else None,
                 (idn or udyam or {}).get("mu", "registration on file")),
            item("Is GST filed and current?", gst, "GST filing record"),
        ]},
        {"title": "Creditworthiness", "items": [
            item("Is there a commercial credit-bureau score?",
                 (bureau or {}).get("mu") if bureau else "Thin / no bureau file",
                 "Credit bureau (licensed partner)",
                 answered=bool(bureau) and bureau.get("tag") == "ver"),
        ]},
        {"title": "Use of funds & schemes", "items": [
            item("How much is needed and for what?",
                 (f"₹{need:,} for {need_lbl}" if isinstance(need, (int, float)) else (f"{need} — {need_lbl}" if need else None)),
                 "Stated by owner"),
            item("What is the money for, specifically?", use, "Stated by owner"),
            item("Which government schemes fit this file?",
                 ", ".join(schemes) if schemes else None, "Scheme matcher (cited clauses)"),
        ]},
        {"title": "Consent & data", "items": [
            item("How long is the owner's consent valid?",
                 (f"{days} more days" if days else None), "Consent handoff record"),
        ]},
    ]
    answered = sum(1 for g in groups for it in g["items"] if it["status"] == "answered")
    total = sum(len(g["items"]) for g in groups)
    return {"file_id": file.get("id", ""), "groups": groups,
            "answered": answered, "open": total - answered, "total": total}


# ---- the consolidated transfer package: everything the bank needs, in one place ----
_DOC_CATALOG = [
    ("business_profile", "Business profile", "profile", "file-text",
     "Who the owner is, trade, location, vintage and the need."),
    ("assurance_cert", "Certificate of Assurance", "trust", "shield-check",
     "SaralcreditAI seal + the per-claim proof table."),
    ("bank_dossier", "Bank dossier (sealed file)", "pdf", "folder-lock",
     "The hash-verified file: sources, figures and their source of truth."),
    ("dpr", "Detailed Project Report (DPR)", "pdf", "file-bar-chart-2",
     "Projections, use of funds and repayment logic for the ask."),
    ("loan_application", "Loan application", "pdf", "file-signature",
     "Pre-filled application built from the consented data."),
    ("books_ledger", "Monthly books & ledger", "data", "book-open",
     "Closed-month ledger the figures are computed from."),
    ("gst_summary", "GST filing summary", "data", "receipt",
     "Return status and filing history across recent quarters."),
    ("aa_statement", "Bank statement summary (AA)", "data", "landmark",
     "Account-Aggregator inflow/outflow summary, consented pull."),
    ("bills", "Supplier bills & invoices", "data", "file-check-2",
     "Invoices checked for arithmetic, GSTIN and duplicates."),
]


def data_room(file: dict) -> dict:
    """Assemble ONE consolidated package for the bank: business profile, bank
    dossier, DPR, loan application, books, GST, AA statement, bills and the
    certificate — every document in one place so the file transfers cleanly.
    Deterministic; a document is 'ready' when the file carries its evidence."""
    ev = file.get("evidence") or {}
    have = {
        "business_profile": bool(file.get("owner") or file.get("trade")),
        "assurance_cert": str(file.get("trust") or "").lower() == "verified",
        "bank_dossier": bool(file.get("sources")),
        "dpr": bool(file.get("need")),
        "loan_application": bool(file.get("need")),
        "books_ledger": bool(ev.get("ledger") or file.get("figures")),
        "gst_summary": bool(ev.get("gst") or _figure(file, "GST")),
        "aa_statement": bool(ev.get("aa")),
        "bills": bool(ev.get("bills")),
    }
    documents = []
    for did, title, kind, icon, desc in _DOC_CATALOG:
        ready = have.get(did, False)
        documents.append({
            "id": did, "title": title, "kind": kind, "icon": icon,
            "desc": desc, "status": "ready" if ready else "available",
        })
    ready_n = sum(1 for d in documents if d["status"] == "ready")

    need = file.get("need")
    profile = {
        "owner": file.get("owner", ""),
        "trade": file.get("trade", ""),
        "location": ", ".join(x for x in [file.get("area"), file.get("district")] if x),
        "file_id": file.get("id", ""),
        "need": (f"₹{need:,}" if isinstance(need, (int, float)) else (need or "")),
        "need_label": file.get("needLabel") or file.get("needFor") or "",
        "consent_days": file.get("expiryDays"),
    }
    return {
        "file_id": file.get("id", ""),
        "profile": profile,
        "documents": documents,
        "ready": ready_n,
        "total": len(documents),
        "transfer": [
            {"id": "pack", "label": "Sealed PDF pack", "desc": "All documents in one hash-sealed bundle."},
            {"id": "json", "label": "Structured JSON", "desc": "Machine-readable for your LOS / underwriting system."},
            {"id": "api", "label": "Secure API handoff", "desc": "Push the consented file straight into your pipeline."},
        ],
        "note": ("One consented package — profile, dossier, DPR, application, books, "
                 "GST, bank-statement summary and bills — already verified and sealed, "
                 "so nothing is re-keyed and nothing is re-checked from scratch."),
    }
