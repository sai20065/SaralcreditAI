"""
The Lyzr tools' database login must be unable to write or to read business data.
Needs the live database; spends no Lyzr credits.
Run (from munimai/):  python -m pytest eval/test_lyzr_readonly.py -v
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import psycopg
import pytest

from backend.agents.lyzr_tools import make_retrieve_tool, readonly_connection


@pytest.mark.parametrize("statement", [
    "INSERT INTO scheme_clauses DEFAULT VALUES",
    "UPDATE scheme_clauses SET clause_text = 'x'",
    "DELETE FROM scheme_clauses",
    "TRUNCATE scheme_clauses",
    "CREATE TABLE lyzr_probe (x int)",
    "SELECT * FROM ledger_entries LIMIT 1",
    "SELECT * FROM businesses LIMIT 1",
])
def test_postgres_refuses(statement):
    with readonly_connection() as conn:
        # Switch off the read-only default first, so it is the grants that refuse.
        conn.execute("SET default_transaction_read_only = off")
        conn.commit()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)
        conn.rollback()


def _call(kb=None):
    seen: set[int] = set()
    tool = make_retrieve_tool(seen, kb)
    result = asyncio.run(tool("Can I get a MUDRA loan for my tailoring shop?"))
    ids = [c["clause_id"] for c in result["clauses"]]
    assert seen == set(ids)
    return ids


def test_tool_returns_real_clauses_and_records_their_ids():
    assert _call()


def test_knowledge_base_results_keep_order_and_drop_unknown_ids():
    class FakeKB:
        async def aquery(self, query, top_k):
            return [SimpleNamespace(metadata={"source": f"clause_{i}"}) for i in (16, 999999999, 7, 16)]

    assert _call(FakeKB()) == [16, 7]


def test_knowledge_base_failure_falls_back_to_local_search():
    class DownKB:
        async def aquery(self, query, top_k):
            raise TimeoutError("lyzr down")

    assert _call(DownKB())
