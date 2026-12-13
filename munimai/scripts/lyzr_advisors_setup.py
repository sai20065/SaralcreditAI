"""
Create the four advisor agents in Lyzr (once). No model calls; creating an agent is free of run credits. Run from munimai/:
    python -m scripts.lyzr_advisors_setup
Safe to re-run: an agent that already exists is reused. After editing a skill, run scripts.lyzr_sync_agents.
"""

from __future__ import annotations

import asyncio
import json

from backend.agents import lyzr_team as team
from backend.agents.lyzr_client import DEFAULT_MODEL, build_studio
from backend.agents.lyzr_skills import compose

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
AGENTS = {
    "scheme-matcher": ("saralcredit-scheme-matcher", "Orders and explains schemes that code has already checked",
                       "Tell the owner which scheme to look at first, from checked facts only"),
    "doc-coach": ("saralcredit-doc-coach", "Lists the papers a scheme's own clauses name",
                  "List required papers, each quoted from a cited clause"),
    "bank-questions": ("saralcredit-bank-questions", "Prepares an owner for a loan officer's questions",
                       "List likely officer questions about computed facts, with how to prepare"),
    "repay-planner": ("saralcredit-repay-planner", "Explains a code-computed repayment in plain words",
                      "Explain an EMI without adding or changing any number"),
}


async def main() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        ids = team.agent_ids()
        context = await studio.aget_context(CONTEXT_ID)
        for key, (name, role, goal) in AGENTS.items():
            if name not in existing:
                agent = await studio.acreate_agent(name=name, role=role, goal=goal, instructions=compose(key),
                                                   provider=DEFAULT_MODEL, contexts=[context])
                existing[name] = agent.id
                print("created", name, agent.id)
            else:
                print("exists ", name, existing[name])
            ids[key] = existing[name]
        team.IDS_FILE.write_text(json.dumps(ids, indent=1), encoding="utf-8")
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
