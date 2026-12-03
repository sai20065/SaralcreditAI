"""
Stage 4: a manager agent that picks a route, and one specialist per route.

The manager only names the route; this code runs the specialist. The SDK sends
laptop tools with the top-level agent's run, and the specialists need theirs,
so their answers also reach the gate unedited.

Business data: only the made-up demo business may be read by the readiness tool.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import psycopg

from backend.config import DBSettings

from .lyzr_books import make_books_tool
from .lyzr_client import ask
from .lyzr_skills import compose
from .readiness import CONSENT_PURPOSE, ReadinessAgent, to_dict

DEMO_BROWSER_ID = "lyzr-demo"
DEMO_PHONE = f"web:{DEMO_BROWSER_ID}"
IDS_FILE = Path(__file__).with_name("lyzr_agents.json")
ROUTES = ("eligibility", "documents", "readiness")

MANAGER_INSTRUCTIONS = (
    "You route a small-business owner's question. Reply with exactly one word and "
    "nothing else: 'documents' if they ask which papers or proofs they need; "
    "'readiness' if they ask about their own books, meaning their sales, purchases, "
    "money, GST amounts, or how ready or complete the books are; "
    "otherwise 'eligibility'."
)
BOOKS_QUESTION = re.compile(
    r"\b(sales?|sold|sell|purchases?|bought|spen[dt]|profit|gst (did|have|i)|money (came )?(in|out)|net cash)\b", re.I)
DOCUMENTS_INSTRUCTIONS = compose("documents")
READINESS_INSTRUCTIONS = compose("readiness")


def agent_ids() -> dict[str, str]:
    return json.loads(IDS_FILE.read_text(encoding="utf-8"))


def parse_route(reply: str) -> str:
    words = re.findall(r"[a-z]+", reply.lower())
    return next((w for w in words if w in ROUTES), "eligibility")


def is_demo(conn: psycopg.Connection, business_id: int) -> bool:
    return conn.execute("SELECT 1 FROM businesses WHERE id=%s AND whatsapp_phone=%s AND is_synthetic",
                        (business_id, DEMO_PHONE)).fetchone() is not None


def _numbers(value) -> list[float]:
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers(v)]
    if isinstance(value, list):
        return [n for v in value for n in _numbers(v)]
    if isinstance(value, str):
        return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", value)]
    return [float(value)] if isinstance(value, (int, float)) else []


def make_readiness_tool(business_id: int, numbers: list[float]):
    """The business is fixed here, never chosen by the model. `numbers` collects every figure handed out."""

    def get_readiness() -> dict:
        """How complete and tidy this business's books are, with the actions that would improve the score."""
        with psycopg.connect(DBSettings.from_env().conninfo) as conn:
            conn.read_only = True
            if not is_demo(conn, business_id):
                return {"error": "business data is not available for this account"}
            if not conn.execute("SELECT has_active_consent(%s,%s)", (business_id, CONSENT_PURPOSE)).fetchone()[0]:
                return {"error": "the owner has not given consent to read the books"}
            view, _ = ReadinessAgent(conn).assess(business_id)
        data = to_dict(view)
        numbers.extend(_numbers(data))
        return data

    return get_readiness


async def run_team(studio, question: str, business_id: int, kb) -> dict:
    ids = agent_ids()
    manager = await studio.aget_agent(ids["manager"])
    route = parse_route((await manager.arun(question)).response)
    if route == "readiness":
        numbers: list[float] = []
        rows: list[dict] = []
        agent = await studio.aget_agent(ids["readiness"])
        agent.add_tool(make_readiness_tool(business_id, numbers))
        agent.add_tool(make_books_tool(business_id, rows))
        reply = (await agent.arun(question)).response
        used_readiness = bool(numbers)
        return {"route": route, "reply": reply, "used_readiness": used_readiness,
                "numbers": numbers + _numbers(rows)}
    agent = await studio.aget_agent(ids[route])
    return {"route": route, **await ask(agent, question, kb)}
