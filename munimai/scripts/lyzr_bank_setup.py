"""
Create the bank-note agent (once) and give the made-up demo business its
eligibility answers so the bank view has schemes to show. No model calls.
Run from munimai/:  python -m scripts.lyzr_bank_setup
"""

from __future__ import annotations

import asyncio
import json

import psycopg

from backend.agents import lyzr_team as team
from backend.agents.lyzr_bank import BankNote
from backend.agents.lyzr_client import DEFAULT_MODEL, build_studio
from backend.agents.lyzr_skills import compose
from backend.config import DBSettings

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
NAME = "saralcredit-bank-note"
DEMO_ANSWERS = {  # made up, like the rest of the demo business
    "activity": "service", "loan_amount": 200000, "age": 32, "gender": "female", "new_business": False,
    "msme_category": "micro", "artisan_trade": True, "loan_last_5y": False, "govt_service": False,
    "street_vendor": False, "entity_type": "proprietorship",
}


async def create_agent() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        if NAME not in existing:
            context = await studio.aget_context(CONTEXT_ID)
            agent = await studio.acreate_agent(
                name=NAME, role="Writer of factual notes for a bank loan officer",
                goal="Describe a business's sealed books and matched schemes without judging them",
                instructions=compose("bank-note"), provider=DEFAULT_MODEL, contexts=[context],
                response_model=BankNote)
            existing[NAME] = agent.id
            print("created", NAME, agent.id)
        team.IDS_FILE.write_text(json.dumps({**team.agent_ids(), "bank-note": existing[NAME]}, indent=1),
                                 encoding="utf-8")
    finally:
        await studio.aclose()


def answer_for_demo() -> None:
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        done = conn.execute(
            "UPDATE businesses SET attrs=%s WHERE whatsapp_phone=%s AND is_synthetic AND attrs = '{}'::jsonb",
            (json.dumps(DEMO_ANSWERS), team.DEMO_PHONE)).rowcount
    print("demo eligibility answers:", "added" if done else "already present")


if __name__ == "__main__":
    asyncio.run(create_agent())
    answer_for_demo()
