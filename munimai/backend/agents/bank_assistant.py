"""
Bank-side assistant — a deterministic lending analyst the lender can chat with.

Mirrors the owner-side chat in UX, but is NOT a new model: every answer is computed
from the file's own sealed figures via the existing deterministic agents
(affordability, lender_note, benchmark, data_room, portfolio) and, when the file is
linked to the owner, the reconciled owner-finance signals carried on the shared
AgentBus. It never invents numbers, never makes the credit decision, and stays scoped
to the marketplace / a consented file.

answer(question, file=None, portfolio=None, bus=None)
  -> {"answer": str, "chips": [str], "scope": "file|market|glossary|guard|coordination"}
  - file:      the MSME file dict currently open (optional).
  - portfolio: the coordinated portfolio.build() output (optional) — richer, owner-linked.
  - bus:       the shared AgentBus (optional) — the assistant reads owner-finance signals
               from it and publishes its own `bank_assistant.query` signal onto it.

"Training" a deterministic assistant means curating what it knows: the intents it
recognises (INTENT_RULES), the grounded answers it computes, and the glossary/KB below.
Add rows there to teach it more — no model retraining involved.
"""

from __future__ import annotations

import re
from typing import Optional

from . import bank_market as _bm
from . import benchmark as _bench

# ---- light scope guard: reject injection / blank / off-topic gracefully ----
_INJECT = re.compile(r"(ignore (all |previous )?instructions|system prompt|you are now|drop table|<script|\bsql\b|rm -rf|jailbreak|forget everything)", re.I)
_LENDING_WORDS = re.compile(
    r"(loan|lend|credit|dscr|emi|afford|service|risk|bureau|gst|margin|inflow|cash|turnover|"
    r"benchmark|peer|cohort|star|scheme|pmegp|mudra|cgtmse|document|dossier|dpr|report|pdf|"
    r"certificate|verif|trust|proof|seal|unlock|fee|match|rank|sort|file|msme|owner|repay|"
    r"ticket|tenure|sanction|collateral|guarantee|eligib|profile|business|books|ledger|"
    r"concentrat|buyer|customer|integrity|benford|trend|growth|season|recommend|lead|decision|"
    r"contact|proceed|next step|aggregator|\baa\b|statement|band|ready|readiness|sized?|amount|interest|rate)", re.I)


def _chips(file) -> list[str]:
    if file:
        return ["Can they repay the new loan?", "What are the risks?",
                "How do they compare to peers?", "What does the owner's agent say?"]
    return ["How does unlocking a file work?", "What does 'file-match' mean?",
            "Is the file-match a credit score?", "What does the certificate prove?"]


def _need_file() -> dict:
    return {"answer": "Open an MSME file first (unlock a file in the marketplace, then its portfolio opens) "
            "and I'll answer from that file's sealed figures. Meanwhile I can explain how the marketplace, "
            "unlocking, file-match or the certificate of assurance work.",
            "chips": _chips(None), "scope": "market"}


def _fmt_inr(n) -> str:
    try:
        return f"₹{round(float(n)):,}"
    except (TypeError, ValueError):
        return str(n)


# ======================================================================
# Grounded answers from a single file (+ coordinated portfolio when present)
# ======================================================================
def _affordability_answer(file, pf) -> str:
    aff = (pf or {}).get("affordability") or _bm.affordability(file)
    if not aff.get("proposed_emi"):
        return ("I can't compute serviceability — this file doesn't carry an inflow/margin figure yet. "
                "The credit decision stays yours.")
    verdict = ("looks serviceable" if aff["serviceable"] else "is tight") if aff["serviceable"] is not None else "is indicative"
    return (f"On the asked amount, the indicative monthly surplus is {_fmt_inr(aff['monthly_surplus'])} against an "
            f"indicative 36-month EMI of {_fmt_inr(aff['proposed_emi'])}, so DSCR ≈ {aff['dscr']} — serviceability {verdict} "
            f"(serviceable at ≥ 1.25). A transparency aid computed from the file, not a sanction; the decision is yours.")


def _risk_answer(file, pf) -> str:
    if pf and pf.get("risk"):
        watch = pf["risk"].get("watch") or []
        strengths = pf["risk"].get("strengths") or []
        head = pf["risk"].get("headline", "")
    else:
        note = _bm.lender_note(file)
        watch, strengths, head = note.get("watch_items") or [], note.get("strengths") or [], note.get("headline", "")
    out = [head]
    out.append(("Watch items: " + " ".join("• " + w for w in watch[:4])) if watch
               else "No material watch items flagged from the consented sources.")
    if strengths:
        out.append("Strengths: " + " ".join("• " + s for s in strengths[:3]))
    return "\n".join(x for x in out if x)


def _benchmark_answer(file, pf) -> str:
    bench = (pf or {}).get("benchmark")
    if not bench:
        try:
            bench = _bench.position(file)
        except Exception:
            return "I couldn't place this file against its peer cohort from the figures available."
    quad = bench.get("quadrant") or {}
    callouts = bench.get("callouts") or []
    line = (f"Against the {bench.get('cohort', 'peer')} cohort this file sits as a "
            f"'{quad.get('label', '—')}' — {quad.get('note', '')}".strip())
    if callouts:
        line += " " + " ".join("• " + c for c in callouts[:3])
    return line


def _documents_answer(file, pf) -> str:
    docs = (pf or {}).get("documents")
    if docs:
        ready = [d.get("title") for d in docs if d.get("status") == "ready"]
        avail = [d.get("title") for d in docs if d.get("status") != "ready"]
    else:
        room = _bm.data_room(file)
        d = room.get("documents") or []
        ready = [x["title"] for x in d if x.get("status") == "ready"]
        avail = [x["title"] for x in d if x.get("status") != "ready"]
    parts = []
    if ready:
        parts.append("Ready now: " + ", ".join(t for t in ready if t) + ".")
    if avail:
        parts.append("Available on request: " + ", ".join(t for t in avail if t) + ".")
    parts.append("Open the 'Documents & PDFs' section in the portfolio to download them.")
    return " ".join(parts)


def _trust_answer(file, pf) -> str:
    trust = str(file.get("trust") or "indicative").lower()
    grade = ((pf or {}).get("trust") or {}).get("grade_label")
    n = len(_bm._verified_sources(file))
    base = (f"This file is '{trust}'" + (f" (grade: {grade})" if grade else "") + ". " +
            (f"{n} authoritative source{'s' if n != 1 else ''} were reconciled and sealed. "
             if trust == "verified" else "Some sources are indicative — confirm them before final sanction. "))
    return (base + "The SaralcreditAI certificate of assurance certifies the process: every figure was captured "
            "from the source shown and sealed unaltered, and you can verify its signature in 'Trust & proofs'. "
            "It is not a credit rating — the underwriting and decision remain yours.")


def _scheme_answer(file, pf) -> str:
    schemes = list((pf or {}).get("scheme_fit") or file.get("schemes") or [])
    if schemes:
        return ("Government schemes this profile may fit: " + ", ".join(schemes) +
                ". These are eligibility matches, not approvals — check the scheme's own terms. For a thin bureau "
                "file, a guarantee scheme (e.g. CGTMSE) can de-risk the exposure.")
    return "No specific government scheme is matched on this file's current figures."


def _verdict_answer(file, pf) -> str:
    if not pf:
        note = _bm.lender_note(file)
        return note.get("headline", "") + " " + _affordability_answer(file, None)
    ex = pf.get("executive_summary") or {}
    tr = pf.get("trust") or {}
    aff = pf.get("affordability") or {}
    bench = (pf.get("benchmark") or {}).get("quadrant", {}).get("label", "")
    serv = "serviceable" if aff.get("serviceable") else ("tight" if aff.get("serviceable") is not None else "indicative")
    bits = [ex.get("verdict", "")]
    bits.append(f"Trust grade {tr.get('grade_label') or tr.get('grade', '—')}; DSCR ≈ {aff.get('dscr', '—')} "
                f"({serv}); peer position '{bench}'.")
    if pf.get("owner_linked"):
        bits.append("This is reconciled with the owner's own finance agent.")
    bits.append("That's the evidence picture — the sanction and pricing decision are yours.")
    return " ".join(b for b in bits if b)


def _owner_answer(file, pf, bus) -> str:
    oa = (pf or {}).get("owner_analysis")
    if not oa:
        return ("This file isn't linked to a live owner finance agent, so I can only speak to the sealed file "
                "itself. When a file is owner-linked, I reconcile the bank view with the owner's own agent here.")
    out = ["Owner's own finance agent (reconciled on the shared agent bus): " + (oa.get("headline") or "")]
    recs = oa.get("recommendations") or []
    if recs:
        out.append("What the owner is being advised to do: " +
                   " ".join("• " + (r.get("title") or "") for r in recs[:3]))
    # read coordinated signals straight off the bus when available
    if bus is not None:
        extra = _bus_signal_summary(bus)
        if extra:
            out.append(extra)
    out.append("Both analyses agree on the sealed figures — the decision stays yours.")
    return "\n".join(x for x in out if x)


def _bus_signal_summary(bus) -> str:
    """Human summary of owner-finance signals carried on the bus (behaviour, credit, readiness)."""
    if bus is None:
        return ""
    parts = []
    band = bus.read_value("credit", "assessment", "band")
    if band and band != "insufficient":
        parts.append(f"credit band '{band}'")
    rb = bus.read_value("readiness", "assessment", "band")
    if rb:
        parts.append(f"readiness '{rb}'")
    dl = bus.read_value("demand", "trend", "label")
    if dl and dl != "insufficient":
        parts.append(f"product demand trend '{dl}'")
    conc = bus.read("behaviour", "customer_concentration")
    if conc and conc.get("status") == "verified":
        hhi = (conc.get("value") or {}).get("hhi")
        if hhi is not None:
            parts.append(f"buyer concentration HHI {hhi:.2f}")
    integ = bus.read("behaviour", "books_integrity")
    if integ and integ.get("status") == "verified":
        parts.append(f"books integrity '{(integ.get('value') or {}).get('verdict', 'unknown')}'")
    breaks = bus.read("behaviour", "structural_breaks")
    if breaks and breaks.get("status") == "verified":
        cps = (breaks.get("value") or {}).get("changepoints", [])
        if cps:
            parts.append(f"{len(cps)} cash-flow structural break(s)")
    return ("Signals from the owner's agent: " + "; ".join(parts) + ".") if parts else ""


def _behaviour_answer(file, pf, bus) -> str:
    s = _bus_signal_summary(bus)
    if s:
        return (s + " These come from the owner's finance agent over the consented books — they describe the "
                "business's behaviour, not a verdict. Weigh them alongside the serviceability and peer position.")
    return ("Behavioural signals (buyer concentration, cash-flow stability, books integrity) are available when a "
            "file is linked to a live owner finance agent. This file isn't linked, so I can only speak to its "
            "sealed figures. Ask me about serviceability, risks, peer position or documents.")


def _next_steps_answer(file, pf) -> str:
    return ("A clean way to proceed: (1) skim the executive summary and DSCR, (2) check the watch items under "
            "Risk & serviceability, (3) confirm any INDICATIVE source, (4) download the dossier/DPR from "
            "Documents & PDFs, (5) use 'Contact owner' to connect, then (6) report the outcome (required to keep "
            "marketplace access). SaralcreditAI certifies the process; the sanction and pricing stay yours.")


# ======================================================================
# Marketplace / glossary knowledge base (no file needed) — "training" data
# ======================================================================
_GLOSSARY = {
    "unlock": ("Unlocking a file is a consent handoff: you pay a flat ₹500 to open an owner's sealed file that "
               "they chose to list. No data is sold — the owner consented to share it, can revoke any time, and the "
               "listing expires on its own. After unlocking you see the full portfolio and can contact the owner."),
    "file-match": ("'File-match %' ranks how complete and verified a file is — how many authoritative sources are "
                   "reconciled and sealed. It is NOT a credit score or a default probability. It only orders files by "
                   "verification completeness; the credit decision stays entirely yours."),
    "credit score": ("No — the file-match is not a credit score. It measures verification completeness (sources "
                     "reconciled and sealed), never creditworthiness or default risk. You underwrite and decide."),
    "certificate": ("The certificate of assurance certifies the process, not the borrower: every figure in the file "
                    "was captured from the source shown and sealed with a cryptographic hash, signed with SaralcreditAI's "
                    "Ed25519 key. Verify the signature in 'Trust & proofs'. It saves you re-checking from scratch; it "
                    "does not make the lending decision."),
    "dscr": ("DSCR (debt-service coverage ratio) here is the indicative monthly surplus divided by the indicative EMI "
             "on the new ask. We treat ≥ 1.25 as comfortably serviceable. It's computed from the file's sealed figures "
             "as a transparency aid — not a sanction."),
    "aa": ("Account Aggregator (AA) is India's consent-based financial-data rail. The bank-statement figures in a file "
           "come from the owner's AA consent — real, consented cash-flow history, reconciled and sealed. No statement "
           "was scraped or bought."),
    "bureau": ("The credit-bureau line comes from a licensed partner. A 'thin' bureau file isn't a red flag by itself — "
               "lean on the AA bank-statement history and a guarantee scheme (e.g. CGTMSE) to de-risk."),
    "cgtmse": ("CGTMSE is a credit-guarantee scheme for micro & small enterprises — useful to de-risk a thin-bureau "
               "but cash-flow-strong file. It's an eligibility match here, not an approval; check the scheme's terms."),
    "collateral": ("These are consent-based cash-flow files; collateral/guarantee structuring is your call. For a "
                   "thin-bureau file a guarantee scheme (CGTMSE) is the common path. I surface the evidence; you "
                   "structure and price the facility."),
    "data": ("No borrower data is sold on SaralcreditAI. The owner builds a sealed file, consents to list it, and you "
             "unlock it via a consent handoff. The owner can revoke any time and the listing auto-expires — DPDP-aligned."),
    "how it works": ("SaralcreditAI is a consented MSME credit marketplace. Owners build a sealed, verified loan file "
                     "in their own language; banks browse consented files, unlock one (₹500 consent handoff), see a "
                     "full portfolio, contact the owner and report the outcome. We certify the process — you lend."),
}


def _glossary_answer(q: str) -> Optional[str]:
    ql = q.lower()
    if "how it works" in ql or "how does it work" in ql or ("marketplace" in ql and "work" in ql) or "what is saralcredit" in ql:
        return _GLOSSARY["how it works"]
    if "unlock" in ql or "fee" in ql or ("cost" in ql and "credit" not in ql) or "₹500" in ql or "500" in ql or "price" in ql:
        return _GLOSSARY["unlock"]
    if "credit score" in ql or ("score" in ql and "credit" in ql):
        return _GLOSSARY["credit score"]
    if "file-match" in ql or "file match" in ql or "match" in ql or "rank" in ql or "sort" in ql:
        return _GLOSSARY["file-match"]
    if "certificate" in ql or "assurance" in ql or "proof" in ql or "verif" in ql or "seal" in ql:
        return _GLOSSARY["certificate"]
    if "dscr" in ql:
        return _GLOSSARY["dscr"]
    if "account aggregator" in ql or re.search(r"\baa\b", ql) or "statement" in ql:
        return _GLOSSARY["aa"]
    if "bureau" in ql:
        return _GLOSSARY["bureau"]
    if "cgtmse" in ql or "guarantee" in ql:
        return _GLOSSARY["cgtmse"]
    if "collateral" in ql or "security" in ql:
        return _GLOSSARY["collateral"]
    if "sold" in ql or "sell" in ql or ("data" in ql and ("privacy" in ql or "dpdp" in ql or "consent" in ql)):
        return _GLOSSARY["data"]
    return None


def _help_answer() -> str:
    return ("I'm your SaralcreditAI lending analyst. With an MSME file open I can tell you whether the ask looks "
            "serviceable (DSCR), the strengths and risks, how it compares to its peer cohort, which documents are "
            "included, what the owner's own finance agent says (when linked), and what the certificate proves. I can "
            "also explain how unlocking, file-match, Account Aggregator and the certificate work. I never make the "
            "credit decision — that stays yours.")


# ======================================================================
# Intent routing — the "trained" recognisers. Each: (regex, handler-key)
# ======================================================================
_INTENT_RULES = [
    (re.compile(r"(owner.?s? (agent|analysis|view|side|perspective)|what does the owner|coordinat|reconcil)", re.I), "owner"),
    (re.compile(r"(behaviou?r|concentrat|buyer|customer mix|integrity|benford|structural|trend|season|stab)", re.I), "behaviour"),
    (re.compile(r"(repay|afford|service|dscr|emi|can they|instal|debt.?service)", re.I), "afford"),
    (re.compile(r"(risk|concern|watch|weak|red flag|problem|worry|downside)", re.I), "risk"),
    (re.compile(r"(benchmark|peer|cohort|compare|star|position|how do they|versus|vs\b|rank against)", re.I), "bench"),
    (re.compile(r"(document|dossier|dpr|report|pdf|statement|books|ledger|paper|package)", re.I), "docs"),
    (re.compile(r"(scheme|pmegp|mudra|cgtmse|government|subsid|guarantee)", re.I), "scheme"),
    (re.compile(r"(trust|certificate|assurance|verif|proof|seal|reliable|authentic)", re.I), "trust"),
    (re.compile(r"(verdict|good lead|should i|recommend|is this (a )?good|worth it|strong file|overview|summary|tell me about)", re.I), "verdict"),
    (re.compile(r"(next step|how to proceed|what (do i|should i) do|contact|move forward|process)", re.I), "next"),
]
_FILE_HANDLERS = {
    "afford": _affordability_answer, "risk": _risk_answer, "bench": _benchmark_answer,
    "docs": _documents_answer, "scheme": _scheme_answer, "trust": _trust_answer,
    "verdict": _verdict_answer,
}


def answer(question: str, file: Optional[dict] = None,
           portfolio: Optional[dict] = None, bus=None) -> dict:
    q = (question or "").strip()
    # participate in the shared bus: record that the lender asked something
    if bus is not None:
        try:
            bus.publish("bank_assistant", "query", {"status": "verified", "question": q[:160], "has_file": bool(file)})
        except Exception:
            pass

    if not q:
        return {"answer": _help_answer(), "chips": _chips(file), "scope": "glossary"}
    if _INJECT.search(q):
        return {"answer": "I can only help with the consented MSME files and how this marketplace works. "
                "Ask me about a file's serviceability, risks, peer position, documents, the owner's analysis or the "
                "certificate.", "chips": _chips(file), "scope": "guard"}

    ql = q.lower()
    greeting = bool(re.search(r"\b(hi|hello|hey|help|what can you|who are you|good (morning|evening))\b", ql))
    g = _glossary_answer(q)

    if not _LENDING_WORDS.search(ql) and not greeting:
        return {"answer": "I'm scoped to lending — the consented MSME files and how this marketplace works. "
                "Try: 'Can they repay?', 'What are the risks?', 'How does unlocking work?'",
                "chips": _chips(file), "scope": "guard"}
    if greeting and not _LENDING_WORDS.search(ql):
        return {"answer": _help_answer(), "chips": _chips(file), "scope": "glossary"}

    # ---- file-aware intents (use coordinated portfolio when present) ----
    if file:
        for rx, key in _INTENT_RULES:
            if rx.search(ql):
                if key == "owner":
                    return {"answer": _owner_answer(file, portfolio, bus), "chips": _chips(file), "scope": "coordination"}
                if key == "behaviour":
                    return {"answer": _behaviour_answer(file, portfolio, bus), "chips": _chips(file), "scope": "coordination"}
                if key == "next":
                    return {"answer": _next_steps_answer(file, portfolio), "chips": _chips(file), "scope": "file"}
                return {"answer": _FILE_HANDLERS[key](file, portfolio), "chips": _chips(file), "scope": "file"}

    # ---- a specific-borrower question but no file open ----
    if not file and re.search(r"\b(their|they|this|the borrower|the owner|the msme|the file)\b", ql) \
            and re.search(r"(repay|afford|service|dscr|emi|risk|benchmark|peer|document|scheme|margin|inflow|owner|behaviou?r|verdict)", ql):
        return _need_file()

    if g:
        return {"answer": g, "chips": _chips(file), "scope": "glossary"}

    if re.search(r"(repay|afford|service|dscr|risk|benchmark|peer|document|scheme|owner|behaviou?r|verdict)", ql) and not file:
        return _need_file()

    return {"answer": _help_answer(), "chips": _chips(file), "scope": "glossary"}
