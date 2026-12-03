"""
Local tools for the Lyzr track. They run on this machine (the SDK calls back
into Python), over a read-only database login.
"""

from __future__ import annotations

import os
import re

import psycopg

from backend.config import DBSettings

from .scheme import SchemeAgent

READONLY_USER = "lyzr_readonly"


def readonly_connection() -> psycopg.Connection:
    db = DBSettings.from_env()
    return psycopg.connect(host=db.host, port=db.port, dbname=db.dbname, user=READONLY_USER,
                           password=os.environ["LYZR_DB_PASSWORD"], connect_timeout=15)


KB_RESULTS = 8


def current_clauses(ids: list[int]) -> list[tuple[int, str, str, str]]:
    """Those ids that are still current, in the given order, with the database's text."""
    with readonly_connection() as conn:
        rows = conn.execute("SELECT id, scheme_code, clause_ref, clause_text FROM scheme_clauses "
                            "WHERE id = ANY(%s) AND superseded_at IS NULL", (ids,)).fetchall()
    by_id = {r[0]: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def local_clauses(query: str) -> list[tuple[int, str, str, str]]:
    with readonly_connection() as conn:
        return SchemeAgent(conn, llm=None).retrieve(question=query, limit=6)


def make_retrieve_tool(seen_ids: set[int], kb=None):
    """Returns the tool function; every clause id it hands out is added to seen_ids.
    With a Lyzr knowledge base it picks the clauses, falling back to local search."""

    async def retrieve_scheme_clauses(query: str) -> dict:
        """Search official government scheme clauses relevant to the question. Pass the question in English."""
        rows = []
        if kb is not None:
            try:
                found = await kb.aquery(query, top_k=KB_RESULTS)
                rows = current_clauses(list(dict.fromkeys(
                    i for i in map(clause_id_of, found) if i is not None)))
            except Exception:  # outside service: search locally instead
                rows = []
        rows = rows or local_clauses(query)
        seen_ids.update(r[0] for r in rows)
        return {"clauses": [{"clause_id": r[0], "scheme": r[1], "ref": r[2], "text": r[3]} for r in rows]}

    return retrieve_scheme_clauses


def clause_id_of(result) -> int | None:
    match = re.search(r"clause_(\d+)", str((result.metadata or {}).get("source", "")))
    return int(match.group(1)) if match else None


def make_plan_document_tool():
    """The Lyzr documentation agent's only tool. It turns a request into a document plan and touches no business data and no database:
    the document itself is prepared by the app, from the owner's records, in code."""
    from ..docgen.plan import Clarify, plan as _plan

    def plan_document(request: str) -> dict:
        """Work out which document the owner is asking for. Pass the request in English. Returns a plan, or a question with choices."""
        res = _plan(str(request or "")[:600])
        if isinstance(res, Clarify):
            return {"status": "ask", "question": res.message,
                    "choices": [{"kind": k, "title": t} for k, t in zip(res.kinds, res.options)]}
        return {"status": "plan", "kind": res.kind, "format": res.fmt, "details": res.context,
                "custom_sections": res.custom_sections, "understood": res.echo, "missing": list(res.missing),
                "warnings": list(res.warnings)}

    return plan_document
