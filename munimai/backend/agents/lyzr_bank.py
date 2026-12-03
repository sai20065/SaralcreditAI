"""
The Lyzr part of the bank view: a short cover note and, per matched scheme, what
it means for the loan. One model call per bank link, only for the made-up demo
business.

The code picks the schemes, the clauses and the figures. The model only words
them, and each piece is shown only if the local checks pass: current clause ids
from that scheme, faithful to their text, no figure the code did not compute, no
credit judgement. A piece that fails is left out.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from typing import Optional

import psycopg
from pydantic import BaseModel

from ..docstore import mask_ids
from ..pdfdoc import inr
from ..trace import Trace
from .lyzr_chat import TIMEOUT_S, _clients, _event_loop, _plain
from .lyzr_client import cited_ids
from .lyzr_team import agent_ids, is_demo
from .readiness import CONSENT_PURPOSE
from .verifier import Claim, Verifier

# Words that would turn a description into a lender's judgement.
JUDGEMENT = re.compile(
    r"\b(approv\w*|reject\w*|sanction\w*|recommend\w*|credit[- ]?worth\w*|should|suitable|risk\w*|healthy|"
    r"stable|steady|consistent\w*|strong|robust|promising|good candidate)\b", re.I)


class SchemeNote(BaseModel):
    code: str
    explanation: str
    clause_ids: list[int]


class BankNote(BaseModel):
    cover_note: str
    schemes: list[SchemeNote]


def facts(conn: psycopg.Connection, report: dict) -> tuple[dict, list[float], dict[str, list[int]]]:
    """(what is sent to Lyzr, every figure it may quote, clause ids allowed per scheme)."""
    rows = report["months"]
    total_in, total_out = sum(i for _, i, _ in rows), sum(o for _, _, o in rows)
    active = sum(1 for _, i, o in rows if i or o)
    names = [f"{datetime.strptime(m, '%Y-%m'):%B %Y}" for m, _, _ in rows]

    def money(paise: int) -> str:  # ready to copy, so the model never formats a figure itself
        return inr(paise).removesuffix(".00")

    books = {"period": f"{names[0]} to {names[-1]}" if names else "", "entries": report["entries"],
             "months_covered": len(rows), "months_with_entries": active,
             "total_money_in": money(total_in), "total_money_out": money(total_out),
             "total_net": money(total_in - total_out),
             "months": [{"month": name, "money_in": money(i), "money_out": money(o), "net": money(i - o)}
                        for name, (_, i, o) in zip(names, rows)]}
    numbers = [v / 100 for _, i, o in rows for v in (i, o, i - o)]
    numbers += [total_in / 100, total_out / 100, (total_in - total_out) / 100, report["entries"], len(rows), active]

    allowed: dict[str, list[int]] = {}
    schemes = []
    for s in report["schemes"]:
        ids = sorted({c["clause_id"] for c in s["criteria"] if c["clause_id"] and c["status"] != "unknown"})
        if not ids:
            continue
        allowed[s["code"]] = ids
        texts = conn.execute("SELECT id, clause_text FROM scheme_clauses WHERE id = ANY(%s) AND superseded_at IS NULL"
                             " ORDER BY id", (ids,)).fetchall()
        schemes.append({"code": s["code"], "name": s["name"],
                        "conditions": [{"condition": c["label"], "state": c["state"]} for c in s["criteria"]],
                        "clauses": [{"clause_id": i, "text": t[:1200]} for i, t in texts]})
    return {"books": books, "schemes": schemes}, numbers, allowed


def _caveats(report: dict) -> str:
    """Written by code, so the weak points of the data are never left to the model."""
    told = sum(n for label, _, _, n in report["sources"] if label == "Told by the owner")
    empty = sum(1 for _, i, o in report["months"] if not (i or o))
    text = f"{told} of {report['entries']} entries were told by the owner and are not backed by a bill."
    if empty:
        text += f" {empty} of {len(report['months'])} months have no entries."
    return text


def gate(conn: psycopg.Connection, business_id: int, report: dict, reply: BankNote,
         numbers: list[float], allowed: dict[str, list[int]], trace: Trace) -> Optional[dict]:
    verifier = Verifier(conn)
    out: dict = {"note": None, "caveats": _caveats(report), "schemes": {}}

    note = _plain(reply.cover_note)
    verdict = verifier.check(Claim(
        business_id=business_id, agent="lyzr-bank", text=note, needs_citation=False,
        used_financial_data=True, consent_purpose=CONSENT_PURPOSE, allowed_numbers=numbers))
    judged = JUDGEMENT.search(note)
    reasons = verdict.reasons + ([f"gives a judgement: '{judged.group(0)}'"] if judged else [])
    trace.emit("lyzr", "verifier", {"part": "cover_note", "passed": not reasons, "reasons": reasons})
    if note and not reasons:
        out["note"] = note

    for item in reply.schemes:
        ids = allowed.get(item.code)
        text = _plain(item.explanation)
        stray = sorted(set(item.clause_ids + cited_ids(item.explanation)) - set(ids or []))
        if not ids or not item.clause_ids or stray or not text:
            trace.emit("lyzr", "verifier", {"part": item.code, "passed": False,
                                            "reasons": [f"clauses outside this scheme: {stray}"]})
            continue
        verdict = verifier.check(Claim(
            business_id=business_id, agent="lyzr-bank", text=text, cited_clause_ids=item.clause_ids,
            needs_citation=True, check_faithfulness=True))
        trace.emit("lyzr", "verifier", {"part": item.code, "passed": verdict.passed, "reasons": verdict.reasons})
        if verdict.passed:
            refs = conn.execute("SELECT clause_ref, source_url FROM scheme_clauses WHERE id = ANY(%s) ORDER BY id",
                                (verdict.valid_clause_ids,)).fetchall()
            out["schemes"][item.code] = {"text": text, "refs": [[r[0], r[1]] for r in refs]}
    return out if (out["note"] or out["schemes"]) else None


def parse(raw: str) -> BankNote:
    """The JSON object in the reply, whatever the model wrapped around it."""
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"no JSON in the reply: {raw[:160]!r}")
    return BankNote.model_validate_json(raw[start:end + 1])


async def _ask(payload: str) -> BankNote:
    studio, _ = await _clients()
    agent = await studio.aget_agent(agent_ids()["bank-note"])
    try:
        return parse((await agent.arun(payload)).response)
    except ValueError:  # seen live: a reply that was not JSON; one more try
        return parse((await agent.arun(payload)).response)


def _call_lyzr(payload: str) -> BankNote:
    return asyncio.run_coroutine_threadsafe(
        asyncio.wait_for(_ask(payload), TIMEOUT_S), _event_loop()).result()


def summarise(conn: psycopg.Connection, business_id: int, report: dict, trace: Trace) -> Optional[dict]:
    """None whenever nothing may be sent or nothing passes; the bank view then stands without it."""
    if not is_demo(conn, business_id):
        return None
    if not conn.execute("SELECT has_active_consent(%s,%s)", (business_id, CONSENT_PURPOSE)).fetchone()[0]:
        return None
    payload, numbers, allowed = facts(conn, report)
    trace.emit("lyzr", "agent_start", {"agent": "bank-note", "schemes": list(allowed)})
    try:
        reply = _call_lyzr(mask_ids(json.dumps(payload, ensure_ascii=False)))
    except Exception as exc:  # outside service: the file goes out without the note
        trace.emit("lyzr", "error", {"error": repr(exc)[:300]})
        return None
    return gate(conn, business_id, report, reply, numbers, allowed, trace)
