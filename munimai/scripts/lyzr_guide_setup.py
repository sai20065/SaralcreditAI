"""
Create the guide agent (once). No model calls. Run from munimai/:
    python -m scripts.lyzr_guide_setup
"""

from __future__ import annotations

import asyncio
import json

from backend.agents import lyzr_team as team
from backend.agents.lyzr_client import DEFAULT_MODEL, build_studio
from backend.agents.lyzr_skills import compose

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
NAME = "saralcredit-guide"


async def main() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        if NAME not in existing:
            context = await studio.aget_context(CONTEXT_ID)
            agent = await studio.acreate_agent(
                name=NAME, role="Read-only guide for government, scheme and bank web pages",
                goal="Explain the page the owner is on from official scheme clauses",
                instructions=compose("guide"), provider=DEFAULT_MODEL, contexts=[context])
            existing[NAME] = agent.id
            print("created", NAME, agent.id)
        team.IDS_FILE.write_text(json.dumps({**team.agent_ids(), "guide": existing[NAME]}, indent=1),
                                 encoding="utf-8")
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
