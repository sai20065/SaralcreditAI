"""
Create the two interaction agents in Lyzr (once): the Orchestrator and the Reframer.

    python -m scripts.lyzr_interact_setup            # from munimai/

Both are created on openai/gpt-4o-mini. The project-wide default model (LYZR_MODEL, google/gemini-2.0-flash) is NOT
changed: the model is passed here, explicitly, for these two agents only. Creating an agent spends no run credits, but
every later call to either agent does, so run this only once you have checked your Lyzr credits.

Safe to re-run: an agent whose name already exists is reused, not created again. Ids are written to
backend/agents/lyzr_agents.json under "orchestrator" and "reframer". Until they exist both agents stay switched off
(LYZR_ORCH and LYZR_REFRAME are forced off when the id is missing) and the app behaves as before.
"""

from __future__ import annotations

import asyncio
import json

from backend.agents import lyzr_orchestrator as orch
from backend.agents import lyzr_reframer as reframer
from backend.agents import lyzr_team as team
from backend.agents.lyzr_client import build_studio

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
PROVIDER = "openai/gpt-4o-mini"
AGENTS = {
    orch.AGENT_KEY: (orch.NAME, orch.ROLE, orch.GOAL, orch.INSTRUCTIONS),
    reframer.AGENT_KEY: (reframer.NAME, reframer.ROLE, reframer.GOAL, reframer.INSTRUCTIONS),
}


async def main() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        ids = team.agent_ids()
        context = await studio.aget_context(CONTEXT_ID)
        for key, (name, role, goal, instructions) in AGENTS.items():
            if name not in existing:
                agent = await studio.acreate_agent(name=name, role=role, goal=goal, instructions=instructions,
                                                   provider=PROVIDER, contexts=[context])
                existing[name] = agent.id
                print("created", name, agent.id)
            else:
                print("exists ", name, existing[name])
            ids[key] = existing[name]
        team.IDS_FILE.write_text(json.dumps(ids, indent=1), encoding="utf-8")
        print("saved ids to", team.IDS_FILE)
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
