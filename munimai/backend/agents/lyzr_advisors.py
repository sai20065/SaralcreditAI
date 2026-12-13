"""
Four hosted Lyzr advisors, each with a code-owned input and a code-owned gate (same rules as the document reviewer and writer):

  scheme-matcher   ranks the schemes the deterministic Fit agent already checked and says, in plain words, which to start with.
  doc-coach        lists the papers a chosen scheme's own clauses name; CODE marks each "on file" or "still needed".
  bank-questions   lists what a loan officer may ask about the owner's computed figures, and how to prepare. It never approves.
  repay-planner    explains an EMI that CODE computed in whole paise. It cannot change or add a number.

What the model may do is choose and word things. It may not decide, compute, or invent: every id it cites must be one it was given,
every number must already be in the facts it was given, and wording that approves, promises or says "affordable" is dropped.
Only a made-up business is ever sent. LYZR_ADVISORS=1 switches the Lyzr step on; with it off, or on any failure, the local answer
(computed in code) is returned, so these questions are always answered. A daily cap (LYZR_ADVISORS_DAILY_CAP, default 150) bounds spend.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any, Callable, Optional

import psycopg

from ..analytics.grounding import ungrounded_numbers
from ..docstore import mask_ids
from ..trace import Trace
from .lyzr_chat import TIMEOUT_S, _clients, _event_loop
from .lyzr_docwriter import may_send
from .lyzr_team import agent_ids

KEYS = {"scheme_match": "scheme-matcher", "doc_coach": "doc-coach", "bank_questions": "bank-questions", "repay_plan": "repay-planner"}
FORBIDDEN = re.compile(
    r"\b(approv\w*|will be (sanction|approv|accept|grant)\w*|guarantee\w*|you (are|will be|qualify|qualifies)\b|is eligible|"
    r"(un)?affordable|can (easily )?afford|comfortabl\w*|no (issue|problem|risk)s?|safe (to|for)|definitely|certainly will|"
    r"looks? (good|fine|correct)|bank will (say|give|reject|accept))", re.I)
_PAISE = 100


# ----------------------------------------------------------------------------------------------- switch, cap, call
def enabled() -> bool:
    return os.environ.get("LYZR_ADVISORS", "") == "1"


_spent: dict[str, int] = {}


def _within_cap() -> bool:
    day = time.strftime("%Y-%m-%d")
    if day not in _spent:
        _spent.clear()
    if _spent.get(day, 0) >= int(os.environ.get("LYZR_ADVISORS_DAILY_CAP", "150")):
        return False
    _spent[day] = _spent.get(day, 0) + 1
    return True


async def _ask(key: str, prompt: str) -> str:
    studio, _ = await _clients()
    agent = await studio.aget_agent(agent_ids()[KEYS[key]])
    return (await agent.arun(prompt)).response


def _call_lyzr(key: str, prompt: str) -> str:
    return asyncio.run_coroutine_threadsafe(asyncio.wait_for(_ask(key, prompt), TIMEOUT_S), _event_loop()).result()


def _json(raw: str) -> dict:
    a, b = raw.find("{"), raw.rfind("}")
    if not 0 <= a < b:
        return {}
    try:
        out = json.loads(raw[a:b + 1])
        return out if isinstance(out, dict) else {}
    except ValueError:
        return {}


def _may_use_lyzr(conn: psycopg.Connection, bid: int) -> bool:
    return enabled() and may_send(conn, bid) and _within_cap()


_CITE = re.compile(r"\s*\[(?:clauses?\s*)?\d[\d,\s]*(?:clauses?\s*\d[\d,\s]*)*\]", re.I)


def _clean(text: str) -> str:
    """One line, with the model's own [clause 7] markers removed: the sources shown to the owner come from the ids code accepted."""
    return " ".join(_CITE.sub("", str(text or "")).split())


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", s.lower())}


def _ok_text(text: str, allowed_numbers: list[float]) -> bool:
    return bool(text) and not FORBIDDEN.search(text) and not ungrounded_numbers(text, allowed_numbers)


def _nums_in(*texts: str) -> list[float]:
    from ..analytics.grounding import numbers_in
    return [v for t in texts for v, _, _ in numbers_in(t)]


def _clause_rows(conn: psycopg.Connection, ids: list[int]) -> dict[int, tuple]:
    rows = conn.execute("SELECT id, scheme_code, clause_ref, clause_text FROM scheme_clauses WHERE id = ANY(%s) AND superseded_at IS NULL",
                        (list(ids),)).fetchall()
    return {r[0]: r for r in rows}


def _sources(conn: psycopg.Connection, ids: list[int]) -> str:
    refs = [r[2] for r in conn.execute("SELECT id, scheme_code, clause_ref FROM scheme_clauses WHERE id = ANY(%s) ORDER BY id",
                                       (sorted(set(ids)),)).fetchall()]
    return f"\n\n(Sources: {', '.join(refs)})" if refs else ""


# ----------------------------------------------------------------------------------------------- 1. scheme matcher
_RANK = {"eligible": 0, "almost": 1, "unverified": 2, "not_eligible": 3}
_STATUS_WORDS = {"eligible": "you meet the conditions I checked", "almost": "I need a few more facts",
                 "unverified": "not yet checkable", "not_eligible": "a condition is not met"}


def match_schemes(conn: psycopg.Connection, bid: int, trace: Trace, *, ask: Optional[Callable] = None) -> Optional[dict]:
    """None when there are no owner facts to match on (the caller falls back to the normal answer)."""
    from . import fit as _fit

    attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
    if not attrs:
        return None
    fits = _fit.FitAgent(conn).evaluate(bid, attrs)
    if not fits:
        return None
    by_code = {f.code: f for f in fits}
    trace.emit("scheme_match", "agent_start", {"schemes_checked": len(fits)})
    ids = sorted({i for f in fits for i in f.cited_clause_ids} | {c.clause_id for f in fits for c in f.criteria if c.clause_id})
    clauses = _clause_rows(conn, ids)
    local = _fit.reply_text(fits)

    use = ask or (lambda p: _call_lyzr("scheme_match", p)) if (ask or _may_use_lyzr(conn, bid)) else None
    result = {"text": local, "source": "local", "citations": sorted(clauses)}
    if use:
        facts = [{"scheme_code": f.code, "name": f.name, "status": f.status, "blockers": f.blockers, "to_fix": f.to_fix,
                  "clause_ids": sorted(set(f.cited_clause_ids) | {c.clause_id for c in f.criteria if c.clause_id})} for f in fits]
        prompt = mask_ids("Owner facts: " + json.dumps(attrs, ensure_ascii=False) + "\nSchemes already checked by code:\n"
                          + json.dumps(facts, ensure_ascii=False)
                          + "\nClause text:\n" + "\n".join(f"clause {i}: {r[3][:500]}" for i, r in clauses.items()))
        try:
            picks = _gate_picks(_json(use(prompt)).get("picks", []), by_code, clauses, attrs)
        except Exception as exc:
            trace.emit("scheme_match", "error", {"error": repr(exc)[:200]})
            picks = []
        if picks:
            lines = ["Where I would start, in this order:"]
            for n, p in enumerate(picks, 1):
                f = by_code[p["scheme_code"]]
                lines.append(f"{n}. {f.name} ({_STATUS_WORDS[f.status]}). {p['reason']} First step: {p['first_step']}")
            used = sorted({i for p in picks for i in p["clause_ids"]})
            result = {"text": "\n".join(lines) + "\n\nThis ranks the checks above. The bank or portal makes the decision." + _sources(conn, used),
                      "source": "lyzr", "citations": used}
    trace.emit("scheme_match", "agent_end", {"source": result["source"]})
    return result


def _gate_picks(raw: Any, by_code: dict, clauses: dict, attrs: dict) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out, last_rank = [], -1
    for r in raw[:3]:
        if not isinstance(r, dict) or r.get("scheme_code") not in by_code:
            continue
        f = by_code[r["scheme_code"]]
        allowed_ids = set(f.cited_clause_ids) | {c.clause_id for c in f.criteria if c.clause_id}
        cids = [i for i in (r.get("clause_ids") or []) if isinstance(i, int) and i in allowed_ids and i in clauses]
        reason, step = _clean(r.get("reason")), _clean(r.get("first_step"))
        allowed = _nums_in(json.dumps(attrs), *(clauses[i][3] for i in allowed_ids if i in clauses), " ".join(f.to_fix), " ".join(f.blockers))
        if (not cids or f.status == "not_eligible" or _RANK[f.status] < last_rank or not _ok_text(reason, allowed)
                or not _ok_text(step, allowed) or any(p["scheme_code"] == f.code for p in out)):
            continue
        last_rank = _RANK[f.status]
        out.append({"scheme_code": f.code, "reason": reason, "first_step": step, "clause_ids": cids})
    return out


# ----------------------------------------------------------------------------------------------- 2. document coach
_ON_FILE = (("id_proof", ("aadhaar", "pan card", "pan ", "identity", "voter", "passport")), ("udyam_certificate", ("udyam",)),
            ("gst_certificate", ("gst registration", "gstin", "gst certificate")), ("bank_statement", ("bank statement", "passbook")),
            ("invoice", ("invoice", "bill")))


def _on_file_kind(name: str) -> Optional[str]:
    n = name.lower() + " "
    return next((k for k, keys in _ON_FILE if any(x in n for x in keys)), None)


def coach_documents(conn: psycopg.Connection, bid: int, scheme_code: str, trace: Trace, *, ask: Optional[Callable] = None) -> Optional[dict]:
    from ..docstore import list_docs
    from .scheme import SchemeAgent

    trace.emit("doc_coach", "agent_start", {"scheme": scheme_code})
    rows = [r for r in SchemeAgent(conn, llm=None).retrieve(question=f"documents required to apply {scheme_code.replace('_', ' ')}", limit=12)
            if r[1] == scheme_code]
    if not rows:
        trace.emit("doc_coach", "agent_end", {"source": "none"})
        return None
    clauses = {r[0]: r for r in rows}
    have = {d["kind"] for d in list_docs(conn, bid)}
    use = ask or (lambda p: _call_lyzr("doc_coach", p)) if (ask or _may_use_lyzr(conn, bid)) else None
    if not use:
        trace.emit("doc_coach", "agent_end", {"source": "local"})
        return None
    prompt = mask_ids(f"Scheme: {scheme_code}\nClauses:\n" + "\n".join(f"clause {i}: {r[3][:600]}" for i, r in clauses.items()))
    try:
        items = _gate_docs(_json(use(prompt)).get("required", []), clauses)
    except Exception as exc:
        trace.emit("doc_coach", "error", {"error": repr(exc)[:200]})
        items = []
    if not items:
        trace.emit("doc_coach", "agent_end", {"source": "local"})
        return None
    lines = [f"Papers the official {scheme_code.replace('_', ' ')} text asks for:"]
    for it in items:
        kind = _on_file_kind(it["document"])
        mark = "on file" if kind and kind in have else "still needed"
        lines.append(f"- {it['document']} ({mark})" + (f": {it['why']}" if it["why"] else ""))
    used = sorted({it["clause_id"] for it in items})
    trace.emit("doc_coach", "agent_end", {"source": "lyzr", "items": len(items)})
    return {"text": "\n".join(lines) + "\n\n'On file' is checked from the papers you uploaded here. Your bank may ask for more." + _sources(conn, used),
            "source": "lyzr", "citations": used}


_CATCH_ALL = re.compile(r"\b(any other|other (applicable|relevant|required)|etc|as applicable|if any|wherever required)\b", re.I)
_FILLER = re.compile(r"\b(is|are) included\b|included (for|where|as)|for screening|wherever (required|applicable)", re.I)


def _gate_docs(raw: Any, clauses: dict) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out, seen = [], set()
    for r in raw[:8]:
        if not isinstance(r, dict) or r.get("clause_id") not in clauses:
            continue
        name, why = _clean(r.get("document")), _clean(r.get("why"))
        text = clauses[r["clause_id"]][3]
        w = _words(name)
        # the paper must be one the cited clause itself names: most of its content words appear in that clause
        if _FILLER.search(why):
            why = ""  # "included for screening the application" says nothing: show the paper without a reason
        if (not w or len(w & _words(text)) / len(w) < 0.6 or name.lower() in seen or _CATCH_ALL.search(name)
                or (why and not _ok_text(why, _nums_in(text))) or FORBIDDEN.search(name)):
            continue
        seen.add(name.lower())
        out.append({"document": name, "why": why, "clause_id": r["clause_id"]})
    return out


# ----------------------------------------------------------------------------------------------- 3. bank-question reviewer
def _flat_facts(profile: dict) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    def walk(prefix: str, v: Any, depth: int) -> None:
        if len(out) >= 28 or depth > 3:
            return
        if isinstance(v, dict):
            for k, x in v.items():
                if k not in ("fairness_note", "limitation", "error"):
                    walk(f"{prefix}.{k}" if prefix else k, x, depth + 1)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append((prefix, f"{v:g}" if isinstance(v, float) else str(v)))
        elif isinstance(v, str) and 0 < len(v) <= 80 and prefix.split(".")[-1] in ("band", "status", "sector", "state", "headline"):
            out.append((prefix, v))

    for part in ("identity", "financial_health", "books_quality", "compliance_posture", "behaviour"):
        walk(part, profile.get(part), 0)
    return out


def bank_questions(conn: psycopg.Connection, bid: int, trace: Trace, *, ask: Optional[Callable] = None) -> Optional[dict]:
    from . import profile as _profile

    if not (ask or _may_use_lyzr(conn, bid)):
        return None
    trace.emit("bank_questions", "agent_start", {})
    facts = _flat_facts(_profile.to_dict(_profile.assemble(conn, bid)))
    if len(facts) < 3:
        trace.emit("bank_questions", "agent_end", {"source": "none"})
        return None
    prompt = mask_ids("Computed facts (code-made, read-only):\n"
                      + "\n".join(f"F{i}: {k.replace('_', ' ').replace('.', ' / ')}: {str(v).replace('_', ' ')}"
                                  for i, (k, v) in enumerate(facts, 1)))
    try:
        qs = _gate_questions(_json((ask or (lambda p: _call_lyzr("bank_questions", p)))(prompt)).get("questions", []), facts)
    except Exception as exc:
        trace.emit("bank_questions", "error", {"error": repr(exc)[:200]})
        qs = []
    trace.emit("bank_questions", "agent_end", {"source": "lyzr" if qs else "none", "questions": len(qs)})
    if not qs:
        return None
    lines = ["Questions a loan officer may ask about your figures, and how to prepare:"]
    for n, q in enumerate(qs, 1):
        lines.append(f"{n}. {q['question']}\n   Why it comes up: {q['why']}\n   To prepare: {q['fix']}")
    return {"text": "\n".join(lines) + "\n\nThis is a preparation list, not a verdict. Only the bank decides.", "source": "lyzr", "citations": []}


def _gate_questions(raw: Any, facts: list[tuple[str, str]]) -> list[dict]:
    if not isinstance(raw, list):
        return []
    allowed = _nums_in(" ".join(v for _, v in facts)) + [float(i) for i in range(1, len(facts) + 1)]
    out = []
    for r in raw[:5]:
        if not isinstance(r, dict):
            continue
        q, why, fix = _clean(r.get("question")), _clean(r.get("why")), _clean(r.get("fix"))
        refs = [x for x in (r.get("facts") or []) if isinstance(x, str) and re.fullmatch(r"F\d+", x) and 1 <= int(x[1:]) <= len(facts)]
        text = " ".join((q, why, fix))
        if not refs or not q.endswith("?") or not why or not fix or not _ok_text(text, allowed):
            continue
        out.append({"question": _untag(q), "why": _untag(why), "fix": _untag(fix)})
    return out


_TAG = re.compile(r"\s*\(?\bF\d+\b(?:\s*(?:,|and|&)\s*F\d+\b)*\)?", re.I)


def _untag(text: str) -> str:
    """The model sometimes writes its fact tags (F3) into a sentence. They mean nothing to the owner."""
    return " ".join(_TAG.sub("", text).replace("_", " ").split())


# ----------------------------------------------------------------------------------------------- 4. repayment planner
def emi_paise(principal_paise: int, annual_rate_pct: float, months: int) -> int:
    """Whole-paise EMI. A zero rate is a plain split. Computed in code only."""
    if months <= 0:
        raise ValueError("months must be positive")
    r = annual_rate_pct / 1200.0
    if r == 0:
        return round(principal_paise / months)
    f = (1 + r) ** months
    return round(principal_paise * r * f / (f - 1))


def _monthly_net_paise(conn: psycopg.Connection, bid: int, months: int = 6) -> list[tuple[str, int]]:
    rows = conn.execute(
        "SELECT to_char(entry_date,'YYYY-MM') m, SUM(CASE WHEN direction='in' THEN amount_paise ELSE -amount_paise END) "
        "FROM ledger_entries WHERE business_id=%s GROUP BY 1 ORDER BY 1 DESC LIMIT %s", (bid, months)).fetchall()
    return [(m, int(v)) for m, v in reversed(rows)]


def _rs(paise: int) -> str:
    return f"Rs {paise // _PAISE:,}"


def plan_repayment(conn: psycopg.Connection, bid: int, trace: Trace, amount_rs: int, annual_rate_pct: float, months: int,
                   *, rate_assumed: bool = False, ask: Optional[Callable] = None) -> dict:
    trace.emit("repay_plan", "agent_start", {"months": months})
    emi = emi_paise(amount_rs * _PAISE, annual_rate_pct, months)
    total = emi * months
    net = _monthly_net_paise(conn, bid)
    avg_net = round(sum(v for _, v in net) / len(net)) if net else None
    short = sum(1 for _, v in net if v < emi) if net else None
    facts = [f"Loan amount: {_rs(amount_rs * _PAISE)}",
             f"Interest rate: {annual_rate_pct:g}% a year" + (" (assumed by the app, not from any bank)" if rate_assumed else ""),
             f"Months: {months}", f"Monthly instalment (EMI): {_rs(emi)}",
             f"Total interest over the loan: {_rs(total - amount_rs * _PAISE)}"]
    if avg_net is not None:
        facts += [f"Average monthly net from the books over {len(net)} months: {_rs(avg_net)}",
                  f"Months (of those {len(net)}) where net was below the EMI: {short}"]
    local = ("Here is the repayment arithmetic, worked out in code:\n" + "\n".join(f"- {f}" for f in facts)
             + ("\nThe rate is only an example. Tell me your bank's rate and I will redo it." if rate_assumed else "")
             + "\nThis is arithmetic on your past books. It is not advice that you can or cannot repay.")
    result = {"text": local, "source": "local", "citations": [], "emi_paise": emi}
    if ask or _may_use_lyzr(conn, bid):
        prompt = "Facts (code-computed):\n" + "\n".join(f"F{i}: {f}" for i, f in enumerate(facts, 1))
        try:
            data = _json((ask or (lambda p: _call_lyzr("repay_plan", p)))(prompt))
            summary = re.sub(r"\s*\[F\d+\]", "", _clean(data.get("summary")))
            allowed = _nums_in(" ".join(facts)) + [float(emi // _PAISE), float(total // _PAISE)]
            cited = set(re.findall(r"\[F(\d+)\]", str(data.get("summary", ""))))
            if _ok_text(summary, allowed) and cited and all(1 <= int(c) <= len(facts) for c in cited):
                result = {"text": summary + "\n\n" + "\n".join(f"- {f}" for f in facts)
                          + "\n\nThis is arithmetic on your past books, not advice that you can or cannot repay.",
                          "source": "lyzr", "citations": [], "emi_paise": emi}
        except Exception as exc:
            trace.emit("repay_plan", "error", {"error": repr(exc)[:200]})
    trace.emit("repay_plan", "agent_end", {"source": result["source"], "emi_paise": emi})
    return result


_AMT = re.compile(r"(?:rs\.?|₹|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k)?", re.I)


def parse_loan_terms(question: str, default_amount: Optional[int]) -> tuple[Optional[int], float, int, bool]:
    """(amount in rupees or None, annual rate %, months, rate_was_assumed)."""
    q = question.lower()
    months = 36
    if m := re.search(r"(\d+)\s*(?:months?|mos?)\b", q):
        months = int(m.group(1))
    elif m := re.search(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\b", q):
        months = round(float(m.group(1)) * 12)
    rate, assumed = 12.0, True
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", q):
        rate, assumed = float(m.group(1)), False
    amount = None
    for m in _AMT.finditer(re.sub(r"\d+(?:\.\d+)?\s*(?:%|percent|per cent|months?|mos?|years?|yrs?)", " ", q)):
        v = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        v *= 1e5 if unit.startswith(("lakh", "lac")) else 1e7 if unit.startswith("crore") else 1e3 if unit == "k" else 1
        if v >= 1000:
            amount = int(v)
            break
    return amount or default_amount, rate, max(1, min(months, 360)), assumed


# ----------------------------------------------------------------------------------------------- which advisor a chat question wants
INTENTS = (
    ("repay_plan", re.compile(r"\b(emi|instal+ments?|repay(ment)?s?|monthly (payment|pay)|how much (will|would) i (pay|owe)|loan calculator)\b", re.I)),
    ("scheme_match", re.compile(r"\b(which|what) (scheme|loan)s? (is|are|suits?|should|best|fits?)|best (scheme|loan)s? for me|where should i (apply|start)|"
                                r"scheme.{0,15}(suit|fit|match)", re.I)),
    ("bank_questions", re.compile(r"\b(what|which) (will|would|might|can|does) (the )?(bank|loan officer|lender|manager) ask|"
                                  r"(prepare|ready|check) (me |my file )?(for|before).{0,20}(bank|lender|loan officer)|why (would|might|do) (a )?bank (reject|refuse)", re.I)),
)


DOC_QUESTION = re.compile(r"\b(documents?|papers?|proofs?|checklist|certificates?)\b", re.I)


def which_advisor(question: str) -> Optional[str]:
    return next((k for k, rx in INTENTS if rx.search(question or "")), None)
