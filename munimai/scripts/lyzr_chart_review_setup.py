"""
Create the chart-picker and document-reviewer agents in Lyzr (once; existing ones are reused). No model calls.
Run from munimai/:  python -m scripts.lyzr_chart_review_setup
Then switch them on with LYZR_CHARTS=1 and LYZR_REVIEW=1 (see backend/agents/lyzr_chartpicker.py and lyzr_reviewer.py).
"""

from __future__ import annotations

import asyncio
import json

from backend.agents import lyzr_team as team
from backend.agents.lyzr_chartpicker import AGENT as PICKER, PicksSchema
from backend.agents.lyzr_client import DEFAULT_MODEL, build_studio
from backend.agents.lyzr_reviewer import AGENT as REVIEWER, ReviewSchema
from backend.agents.lyzr_skills import compose

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
SPECS = {
    PICKER: ("saralcredit-chart-picker", "Chooser of charts for a business document",
             "Pick the clearest chart type for each piece of data from its shape alone, never seeing a figure", PicksSchema),
    REVIEWER: ("saralcredit-doc-reviewer", "Reviewer of a draft business document against official scheme clauses",
               "Report where the document contradicts or overstates a listed clause, citing the clause id, and never approve", ReviewSchema),
}


async def main() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        ids = dict(team.agent_ids())
        context = await studio.aget_context(CONTEXT_ID)
        for key, (name, role, goal, model) in SPECS.items():
            if name not in existing:
                agent = await studio.acreate_agent(name=name, role=role, goal=goal, instructions=compose(key),
                                                   provider=DEFAULT_MODEL, contexts=[context], response_model=model)
                existing[name] = agent.id
                print("created", name, agent.id)
            else:
                print("already exists", name, existing[name])
            ids[key] = existing[name]
        team.IDS_FILE.write_text(json.dumps(ids, indent=1), encoding="utf-8")
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
