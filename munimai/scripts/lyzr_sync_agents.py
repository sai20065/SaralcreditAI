"""
Push the shared skills and Global Context to the agents in Lyzr. Only changed
agents are updated; no model calls. Run from munimai/:

    python -m scripts.lyzr_sync_agents
"""

from __future__ import annotations

import asyncio

from backend.agents.lyzr_client import GLOBAL_CONTEXT_VALUE, build_studio
from backend.agents.lyzr_skills import AGENT_SKILLS, compose
from backend.agents.lyzr_team import MANAGER_INSTRUCTIONS, agent_ids

CONTEXT_ID = "6b0e53107c7ce563978be3ab"


async def main() -> None:
    studio = build_studio()
    try:
        context = await studio.aget_context(CONTEXT_ID)
        if context.value != GLOBAL_CONTEXT_VALUE:
            await context.aupdate(value=GLOBAL_CONTEXT_VALUE)
            print("global context: updated")
        ids = agent_ids()
        manager = await studio.aget_agent(ids["manager"])
        if manager.instructions != MANAGER_INSTRUCTIONS:
            await manager.aupdate(instructions=MANAGER_INSTRUCTIONS)
            print("manager: updated")
        for name in AGENT_SKILLS:
            wanted = compose(name)
            agent = await studio.aget_agent(ids[name])
            if agent.instructions != wanted:
                await agent.aupdate(instructions=wanted)
                agent = await studio.aget_agent(ids[name])
            print(f"{name}: {'in sync' if agent.instructions == wanted else 'NOT UPDATED'} "
                  f"({', '.join(AGENT_SKILLS[name])})")
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
