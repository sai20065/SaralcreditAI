"""
The Lyzr agents inside the app's chat. Opt-in with LYZR_CHAT=1, because every
question spends credits.

A scheme or document answer reaches the owner only if every cited clause came
from the retrieval tool and it passes the same Verifier as the local scheme
agent. A readiness answer needs the owner's consent and may quote only figures
the code computed. Anything else returns None and the caller answers with the
local agent instead.
"""

from __future__ import annotations

import asyncio
import os
import re
import threading
from typing import Optional

import psycopg

from ..docstore import mask_ids
from ..trace import Trace
from .lyzr_client import CITATION, DEFAULT_MODEL, build_studio
from .lyzr_kb import KB_ID
from .lyzr_team import run_team
from .readiness import CONSENT_PURPOSE, Readiness
from .verifier import Claim, Verifier

AGENT_ID = os.environ.get("LYZR_AGENT_ID", "6b0e4df871b8212fe9370278")
TIMEOUT_S = 90  # a manager call, then a specialist


# Creating the client and fetching the knowledge base cost about 6 s, so both are
# kept between questions. Their connections belong to one event loop, which runs
# in its own thread (some chat routes call in from inside another running loop).
# Agents are not kept: each carries one request's tools.
_loop: Optional[asyncio.AbstractEventLoop] = None
_loop_lock = threading.Lock()
_clients_cache: Optional[tuple] = None


def _event_loop() -> asyncio.AbstractEventLoop:
    global _loop
    with _loop_lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, daemon=True, name="lyzr").start()
        return _loop


async def _clients() -> tuple:
    global _clients_cache
    if _clients_cache is None:
        studio = build_studio()
        _clients_cache = (studio, await studio.aget_knowledge_base(KB_ID))
    return _clients_cache


async def _ask_once(question: str, business_id: int) -> dict:
    global _clients_cache
    studio, kb = await _clients()
    try:
        return await run_team(studio, question, business_id, kb)
    except Exception:
        _clients_cache = None  # a broken connection must not poison later questions
        raise


def _run(question: str, business_id: int) -> dict:
    return asyncio.run_coroutine_threadsafe(
        asyncio.wait_for(_ask_once(question, business_id), TIMEOUT_S), _event_loop()).result()


def warm_up() -> None:
    """Connect in the background so the first question does not pay for it. No model call."""
    asyncio.run_coroutine_threadsafe(_clients(), _event_loop())


def _plain(reply: str) -> str:
    # The chat shows plain text; bold markers left around a removed citation would show as "****".
    text = CITATION.sub("", reply).replace("**", "")
    text = re.sub(r"\bRs\.\s*", "Rs ", text)  # the number check skips a figure glued to "Rs."
    # Headings are dropped and numbered lists become bullets: "2." is layout, not a figure to verify.
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*\d{1,2}\.\s+", "- ", text)
    return mask_ids("\n".join(line.rstrip() for line in text.splitlines()).strip())


def gated_answer(conn: psycopg.Connection, business_id: int, question: str,
                 trace: Trace) -> Optional[str]:
    question = mask_ids(question)  # it leaves this machine
    trace.emit("lyzr", "agent_start", {"question": question, "model": DEFAULT_MODEL})
    try:
        result = _run(question, business_id)
    except Exception as exc:  # outside service: the local agent takes over
        trace.emit("lyzr", "error", {"error": repr(exc)[:300]})
        return None
    route = result.get("route", "eligibility")
    trace.emit("lyzr", "agent_start", {"manager_routed_to": route})
    if route == "readiness":
        return _gate_readiness(conn, business_id, result, trace)
    return _gate_cited(conn, business_id, result, trace)


def _gate_cited(conn: psycopg.Connection, business_id: int, result: dict, trace: Trace) -> Optional[str]:
    trace.emit("lyzr", "tool_call", {"clause_ids": result["retrieved_ids"], "cited": result["cited_ids"]},
               tool_name="kb.retrieve")
    if result["ungrounded_ids"]:
        trace.emit("lyzr", "verifier", {"passed": False, "reasons": [
            f"cited clauses the tool never returned: {result['ungrounded_ids']}"]})
        return None
    text = _plain(result["reply"])
    verdict = Verifier(conn).check(Claim(
        business_id=business_id, agent="lyzr", text=text,
        cited_clause_ids=result["cited_ids"], needs_citation=True, check_faithfulness=True))
    trace.emit("lyzr", "verifier", {"passed": verdict.passed, "reasons": verdict.reasons})
    if not verdict.passed:
        return None
    refs = conn.execute("SELECT clause_ref FROM scheme_clauses WHERE id = ANY(%s) ORDER BY id",
                        (verdict.valid_clause_ids,)).fetchall()
    return f"{text}\n\n(Sources: {', '.join(r[0] for r in refs)})"


def _gate_readiness(conn: psycopg.Connection, business_id: int, result: dict, trace: Trace) -> Optional[str]:
    if not result["numbers"]:  # the tool refused or was never called
        trace.emit("lyzr", "verifier", {"passed": False, "reasons": ["no figures came from a books tool"]})
        return None
    text = _plain(result["reply"])
    verdict = Verifier(conn).check(Claim(
        business_id=business_id, agent="lyzr", text=text, needs_citation=False,
        used_financial_data=True, consent_purpose=CONSENT_PURPOSE,
        allowed_numbers=result["numbers"] + [100.0]))
    trace.emit("lyzr", "verifier", {"passed": verdict.passed, "reasons": verdict.reasons})
    note = (Readiness.limitation if result.get("used_readiness", True)
            else "From your books. Entries still waiting for review are not counted.")
    return f"{text}\n\n{note}" if verdict.passed else None
