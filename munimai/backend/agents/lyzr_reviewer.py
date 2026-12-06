"""
The Lyzr document reviewer: one hosted agent that reads a draft document next to the official scheme clauses and reports problems.

It can only ADD warnings. It cannot approve, remove or change anything, and a clean review adds nothing to the document. Every warning
it returns is gated by code before it is kept:
  - it must name a real section of this document;
  - it must cite a clause id that was in the list it was given (an invented clause drops the warning);
  - every number in it must already appear in the document or that clause's text;
  - it must not use approval, promise or decision wording.
Kept warnings are appended to the section as warning notes marked AI-written, with the clause they rest on.

Only made-up businesses may be sent (the demo business or a synthetic MSME). LYZR_REVIEW=1 switches it on. Any error, an uncreated agent
or an unset switch means no review: the document is made exactly as before.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass
from typing import Any, Literal, Optional

import psycopg
from pydantic import BaseModel

from ..analytics.grounding import numbers_in
from ..docgen.ir import Doc, Figure, FigureRow, Note, Para, Table
from ..docstore import mask_ids
from .lyzr_chat import TIMEOUT_S, _clients, _event_loop
from .lyzr_docwriter import may_send
from .lyzr_team import agent_ids

AGENT = "doc-reviewer"
MAX_WARNINGS = 8
MAX_CLAUSES = 40
FORBIDDEN = re.compile(r"\b(approv\w*|looks? (good|fine|correct)|is correct|safe to (submit|file|send)|no issues?|"
                       r"will be (sanction|approv|accept)\w*|guarantee\w*|you (are|will be) eligible|is eligible)\b", re.I)


class ReviewWarning(BaseModel):
    section: str
    issue: str
    clause_id: Optional[int] = None
    severity: Literal["critical", "note"] = "note"


class WarningSchema(BaseModel):                 # what Lyzr is asked to return: every field required, no defaults or Literal (see lyzr_chartpicker)
    section: str
    issue: str
    clause_id: int
    severity: str


class ReviewSchema(BaseModel):
    warnings: list[WarningSchema]


@dataclass(frozen=True)
class Clause:
    id: int
    ref: str
    scheme: str
    text: str


def enabled() -> bool:
    return os.environ.get("LYZR_REVIEW", "") == "1"


# ------------------------------------------------------------------------------------------------ what the agent is shown
def _fig(f: Figure) -> str:
    return f"{f.label}: {f.text}"


def doc_text(doc: Doc) -> dict[str, str]:
    """Each section's readable text, keyed by section key."""
    out: dict[str, str] = {}
    for s in doc.sections:
        lines = [s.headline] if s.headline else []
        for b in s.blocks:
            if isinstance(b, Para):
                lines.append(b.text)
            elif isinstance(b, Note):
                lines.append(b.text)
            elif isinstance(b, FigureRow):
                lines.extend(_fig(f) for f in b.figures)
            elif isinstance(b, Table):
                lines.append(" | ".join(b.headers))
                lines.extend(" | ".join(c.text for c in r) for r in b.rows)
        out[s.key] = "\n".join(x for x in lines if x)
    return out


def clauses_for(conn: psycopg.Connection, doc: Doc) -> list[Clause]:
    """Current clauses of every scheme the document names, plus any clause reference quoted in it."""
    text = " ".join(doc_text(doc).values()).lower().replace("_", " ")
    rows = conn.execute("SELECT id, clause_ref, scheme_code, clause_text FROM scheme_clauses WHERE superseded_at IS NULL "
                        "ORDER BY scheme_code, id").fetchall()
    return [Clause(r[0], r[1], r[2], r[3]) for r in rows
            if r[2].lower().replace("_", " ") in text or r[1].lower() in text][:MAX_CLAUSES]


def build_prompt(doc: Doc, clauses: list[Clause]) -> str:
    sections = "\n\n".join(f"[section {k}]\n{t}" for k, t in doc_text(doc).items())
    cl = "\n".join(f"clause {c.id} ({c.scheme} / {c.ref}): {c.text}" for c in clauses)
    return mask_ids(f"Document: {doc.title} (for {doc.audience})\n\n{sections}\n\nClauses:\n{cl}")


# ------------------------------------------------------------------------------------------------ the gate
def gate(warnings: list[ReviewWarning], doc: Doc, clauses: list[Clause]) -> list[ReviewWarning]:
    by_id = {c.id: c for c in clauses}
    texts = doc_text(doc)
    seen, kept = set(), []
    for w in warnings:
        if len(kept) >= MAX_WARNINGS:
            break
        issue = w.issue.strip()
        if w.section not in texts or w.clause_id not in by_id or not issue or FORBIDDEN.search(issue):
            continue
        allowed = [v for v, _, _ in numbers_in(" ".join(texts.values()) + " " + by_id[w.clause_id].text)] + [float(i) for i in by_id]
        if any(not _matches(v, allowed) for v, _, _ in numbers_in(issue)):
            continue
        if (w.section, w.clause_id, issue) in seen:
            continue
        seen.add((w.section, w.clause_id, issue))
        kept.append(ReviewWarning(section=w.section, issue=issue, clause_id=w.clause_id, severity=w.severity))
    return kept


def _matches(v: float, allowed: list[float]) -> bool:
    return any(abs(v - a) <= max(0.051, 0.006 * abs(a)) for a in allowed)


def parse(raw: str) -> list[ReviewWarning]:
    """Lenient on purpose: a missing or non-numeric clause id becomes None (and is then dropped by the gate); an unknown severity is a note."""
    start, end = raw.find("{"), raw.rfind("}")
    if not 0 <= start < end:
        return []
    try:
        rows = json.loads(raw[start:end + 1]).get("warnings", [])
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            cid = r.get("clause_id")
            out.append(ReviewWarning(section=str(r.get("section", "")), issue=str(r.get("issue", "")),
                                     clause_id=int(cid) if isinstance(cid, (int, float, str)) and str(cid).lstrip("-").isdigit() else None,
                                     severity="critical" if r.get("severity") == "critical" else "note"))
        return out
    except (ValueError, TypeError, AttributeError):
        return []


# ------------------------------------------------------------------------------------------------ applying and calling
def apply(doc: Doc, kept: list[ReviewWarning], clauses: list[Clause]) -> int:
    """Append each kept warning to its section as a warning note. Adds only; nothing else in the document changes."""
    refs = {c.id: c for c in clauses}
    sections = {s.key: s for s in doc.sections}
    for w in kept:
        c = refs[w.clause_id]
        label = "Reviewer warning" if w.severity == "critical" else "Reviewer note"
        sections[w.section].blocks.append(
            Note(f"{label} (AI-written, checked against clause {c.scheme} / {c.ref}): {w.issue}", "warning"))
    return len(kept)


async def _ask(prompt: str) -> str:
    studio, _ = await _clients()
    agent = await studio.aget_agent(agent_ids()[AGENT])
    return (await agent.arun(prompt)).response


def _call_lyzr(prompt: str) -> str:
    return asyncio.run_coroutine_threadsafe(asyncio.wait_for(_ask(prompt), TIMEOUT_S), _event_loop()).result()


def review(conn: psycopg.Connection, business_id: int, doc: Doc, *, ask: Any = None) -> dict:
    """Review `doc` in place. Returns {"added": n, "dropped": n, "clauses": n} or {"skipped": reason}. Never raises."""
    if ask is None:
        if not enabled():
            return {"skipped": "LYZR_REVIEW is not set"}
        if not may_send(conn, business_id):
            return {"skipped": "only made-up businesses may be sent"}
        ask = _call_lyzr
    try:
        clauses = clauses_for(conn, doc)
        if not clauses:
            return {"skipped": "the document names no scheme with a current clause"}
        raw = parse(ask(build_prompt(doc, clauses)))
        kept = gate(raw, doc, clauses)
        return {"added": apply(doc, kept, clauses), "dropped": len(raw) - len(kept), "clauses": len(clauses)}
    except Exception as e:                                  # outside service or an uncreated agent: no review, document unchanged
        return {"skipped": f"{type(e).__name__}"}
