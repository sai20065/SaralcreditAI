"""
Stage 3: the scheme clauses in a Lyzr knowledge base. One document per clause,
with source "clause_<id>" so a search result maps back to a real clause id.
Only public clause text is uploaded.
"""

from __future__ import annotations

import asyncio

from lyzr import KnowledgeBase, Studio

from .lyzr_client import build_studio
from .lyzr_tools import readonly_connection

KB_ID = "6b0e559336bf09a7023607ab"
KB_NAME = "saralcredit_scheme_clauses"
EMBEDDING_MODEL = "text-embedding-3-large"  # the benchmark has Hindi and Hinglish questions
BATCH = 50


def clause_documents() -> list[dict]:
    """Same text the local BM25 ranks on: scheme name plus the clause."""
    with readonly_connection() as conn:
        rows = conn.execute("SELECT id, scheme_code, clause_text FROM scheme_clauses "
                            "WHERE superseded_at IS NULL ORDER BY id").fetchall()
    return [{"source": f"clause_{r[0]}", "text": f"{r[1].replace('_', ' ')}: {r[2]}"} for r in rows]


async def get_or_create_kb(studio: Studio) -> KnowledgeBase:
    for kb in await studio.alist_knowledge_bases():
        if kb.name.startswith(KB_NAME):
            return await studio.aget_knowledge_base(kb.id)
    return await studio.acreate_knowledge_base(
        name=KB_NAME, vector_store="qdrant", embedding_model=EMBEDDING_MODEL,
        description="Official government scheme clauses")


async def upload(kb: KnowledgeBase, documents: list[dict]) -> None:
    # The public add_text sends one document per request; this sends BATCH at a time (lyzr-adk 0.1.12).
    for i in range(0, len(documents), BATCH):
        await kb._kb_module._atrain_text(kb.id, documents[i:i + BATCH], chunk_size=1024, chunk_overlap=0)
        print(f"  uploaded {min(i + BATCH, len(documents))}/{len(documents)}", flush=True)


if __name__ == "__main__":
    # First-time load only: running it again on a filled knowledge base duplicates every clause.
    async def _load() -> None:
        studio = build_studio()
        try:
            await upload(await get_or_create_kb(studio), clause_documents())
        finally:
            await studio.aclose()

    asyncio.run(_load())
