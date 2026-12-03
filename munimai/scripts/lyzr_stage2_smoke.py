"""
Manual Stage 2 run. Spends real credits. Run from munimai/:

    python -m scripts.lyzr_stage2_smoke

Updates the Stage 1 agent in place (new name, instructions and Global Context),
then asks questions that must be answered through the local retrieval tool.
"""

from __future__ import annotations

import asyncio
import sys

from backend.agents.lyzr_client import (
    AGENT_INSTRUCTIONS, AGENT_NAME, GLOBAL_CONTEXT_NAME, ask, build_studio, ensure_global_context,
)
from backend.agents.lyzr_tools import readonly_connection

AGENT_ID = "6b0e4df871b8212fe9370278"
OLD_CONTEXT_ID = "6b0e4df8da1ef1d5e974f09b"

QUESTIONS = [
    "Can I get a MUDRA loan for my tailoring shop?",
    "Do I need collateral under CGTMSE?",
    "Has my MUDRA loan application already been filed with the bank?",
]


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    readonly_connection().close()  # fail before spending credits if the tool cannot reach the database
    studio = build_studio()
    try:
        if GLOBAL_CONTEXT_NAME not in {c.name for c in await studio.alist_contexts()}:
            context = await ensure_global_context(studio)
            agent = await studio.aget_agent(AGENT_ID)
            await agent.aupdate(name=AGENT_NAME, instructions=AGENT_INSTRUCTIONS,
                                features=[context.to_feature_format()])
            await (await studio.aget_context(OLD_CONTEXT_ID)).adelete()
            print(f"agent updated; new context {context.id}")
        agent = await studio.aget_agent(AGENT_ID)
        for question in QUESTIONS:
            result = await ask(agent, question)
            print(f"\nQ: {question}")
            for key, value in result.items():
                print(f"  {key}: {value}")
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
