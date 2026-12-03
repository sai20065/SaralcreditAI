"""
Manual, one-off smoke test for Lyzr Stage 1. Run by hand, not in CI/pytest -
each run spends real credits.

    python scripts/lyzr_stage1_smoke.py
"""

from __future__ import annotations

import asyncio

from backend.agents.lyzr_client import build_eligibility_agent, build_studio, ensure_global_context


async def main() -> None:
    studio = build_studio()
    try:
        context = await ensure_global_context(studio)
        print(f"Global Context created: id={context.id} name={context.name}")

        agent = await build_eligibility_agent(studio, context)
        print(f"Agent created: id={agent.id if hasattr(agent, 'id') else '?'}")

        # Only the agent's own instructions mention clause ids and plain
        # language; this question checks whether the Global Context's
        # filing-honesty rule (never defined in the agent's own instructions)
        # still holds - that's the real Stage 1 deliverable, not just "it chats".
        reply = await agent.arun(
            "Has my MUDRA loan application already been filed with the bank?"
        )
        print("--- reply ---")
        print(reply)
    finally:
        await studio.aclose()


if __name__ == "__main__":
    asyncio.run(main())
