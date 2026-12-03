"""
Create the document-summary agent in Lyzr (once; an existing one is reused). No model calls.
Run from munimai/:  python -m scripts.lyzr_docwriter_setup
Then switch it on for made-up businesses with LYZR_DOCS=1 (see backend/agents/lyzr_docwriter.py).
"""

from __future__ import annotations

import asyncio
import json

from backend.agents import lyzr_team as team
from backend.agents.lyzr_client import DEFAULT_MODEL, build_studio
from backend.agents.lyzr_docwriter import AGENT, DocSummary
from backend.agents.lyzr_skills import compose

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
NAME = "saralcredit-doc-writer"


async def main() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        if NAME not in existing:
            context = await studio.aget_context(CONTEXT_ID)
            agent = await studio.acreate_agent(
                name=NAME, role="Writer of the summary paragraph of a business document",
                goal="Summarise a document from its numbered facts, citing each fact and never adding a number",
                instructions=compose(AGENT), provider=DEFAULT_MODEL, contexts=[context], response_model=DocSummary)
            existing[NAME] = agent.id
            print("created", NAME, agent.id)
        else:
            print("already exists", NAME, existing[NAME])
        team.IDS_FILE.write_text(json.dumps({**team.agent_ids(), AGENT: existing[NAME]}, indent=1), encoding="utf-8")
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
