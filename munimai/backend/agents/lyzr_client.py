"""
Stage 1 of the Lyzr AI integration (competition-mandated track, separate from
the self-hosted Qwen/Gemma stack). Defines the Eligibility/Scheme agent and
the Global Context every agent in this track inherits.

See C:\\Users\\saivikas\\.claude\\plans\\cosmic-juggling-russell.md, Addendum 14.
"""

from __future__ import annotations

import os
import re

from lyzr import Agent, Context, Studio

from backend import config  # noqa: F401  (loads .env)

from .lyzr_skills import compose
from .lyzr_tools import make_retrieve_tool

DEFAULT_MODEL = os.environ.get("LYZR_MODEL", "google/gemini-2.0-flash")

GLOBAL_CONTEXT_NAME = "saralcredit_honesty_rules"
# Identity only. Behaviour rules live in backend/agents/lyzr_skills.
GLOBAL_CONTEXT_VALUE = "You are part of SaralCredit AI, an assistant for Indian micro-business owners."


def build_studio() -> Studio:
    api_key = os.environ["LYZR_API_KEY"]
    return Studio(api_key=api_key)


async def ensure_global_context(studio: Studio) -> Context:
    """Creates the Global Context once. Lyzr has no get-or-create for
    contexts by name, so callers that run this more than once will get
    duplicate contexts - track the returned id in docs/lyzr_stages.md."""
    return await studio.acreate_context(
        name=GLOBAL_CONTEXT_NAME, value=GLOBAL_CONTEXT_VALUE
    )


AGENT_NAME = "saralcredit-eligibility"
AGENT_INSTRUCTIONS = compose("eligibility")

# Matches [clause 7], [clauses 7, 8] and [7].
CITATION = re.compile(r"\s*\[(?:clauses?\s*)?(\d[\d,\s]*(?:clauses?\s*\d[\d,\s]*)*)\]", re.I)


def cited_ids(text: str) -> list[int]:
    return sorted({int(n) for group in CITATION.findall(text) for n in re.findall(r"\d+", group)})


async def build_eligibility_agent(studio: Studio, context: Context) -> Agent:
    return await studio.acreate_agent(
        name=AGENT_NAME,
        role="Eligibility and government scheme assistant for Indian MSME owners",
        goal=(
            "Answer questions about government loan and subsidy scheme "
            "eligibility, always grounded in retrieved clause text"
        ),
        instructions=AGENT_INSTRUCTIONS,
        provider=DEFAULT_MODEL,
        contexts=[context],
    )


async def ask(agent: Agent, question: str, kb=None) -> dict:
    """One grounded turn. `ungrounded_ids` are cited ids the tool never returned."""
    seen: set[int] = set()
    agent.add_tool(make_retrieve_tool(seen, kb))
    reply = (await agent.arun(question)).response
    cited = cited_ids(reply)
    return {"reply": reply, "retrieved_ids": sorted(seen), "cited_ids": cited,
            "ungrounded_ids": sorted(set(cited) - seen)}


# ---- one plain call to a saved agent, for the small routing/rewording agents -----------------------------------
async def acall_agent(agent_id: str, message: str) -> str:
    """Send one message to a saved Lyzr agent and return its text. No tools, no knowledge base. Costs run credits.
    The client is the one the chat already keeps open (creating one costs about 6 s)."""
    from .lyzr_chat import _clients

    studio, _kb = await _clients()
    agent = await studio.aget_agent(agent_id)
    return str((await agent.arun(message)).response or "")


def call_agent(agent_id: str, message: str, timeout: float = 20.0) -> str:
    """Blocking form of acall_agent, run on the shared Lyzr event-loop thread. Raises on timeout or any service error."""
    import asyncio

    from .lyzr_chat import _event_loop

    fut = asyncio.run_coroutine_threadsafe(asyncio.wait_for(acall_agent(agent_id, message), timeout), _event_loop())
    return fut.result(timeout + 2)
