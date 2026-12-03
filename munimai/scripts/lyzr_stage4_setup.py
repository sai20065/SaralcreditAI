"""
Create the Stage 4 agents (once; existing names are reused) and the made-up demo
business. Run from munimai/:  python -m scripts.lyzr_stage4_setup
"""

from __future__ import annotations

import asyncio
import json
from datetime import date

import psycopg

from backend.agents import lyzr_team as team
from backend.agents.lyzr_chat import AGENT_ID
from backend.agents.lyzr_client import DEFAULT_MODEL, build_studio
from backend.agents.readiness import CONSENT_PURPOSE
from backend.config import DBSettings

CONTEXT_ID = "6b0e53107c7ce563978be3ab"
SPECS = {
    "manager": ("saralcredit-manager", "Router", "Pick the right specialist", team.MANAGER_INSTRUCTIONS, False),
    "documents": ("saralcredit-documents", "Document checklist assistant", "List the documents a scheme asks for",
                  team.DOCUMENTS_INSTRUCTIONS, True),
    "readiness": ("saralcredit-readiness", "Books readiness assistant", "Explain how complete the books are",
                  team.READINESS_INSTRUCTIONS, True),
}


async def create_agents() -> None:
    studio = build_studio()
    try:
        existing = {a.name: a.id for a in await studio.alist_agents()}
        context = await studio.aget_context(CONTEXT_ID)
        ids = {**team.agent_ids(), "eligibility": AGENT_ID}  # keep agents added later
        for key, (name, role, goal, instructions, with_context) in SPECS.items():
            if name not in existing:
                agent = await studio.acreate_agent(name=name, role=role, goal=goal, instructions=instructions,
                                                   provider=DEFAULT_MODEL, contexts=[context] if with_context else None)
                existing[name] = agent.id
                print("created", name, agent.id)
            ids[key] = existing[name]
        team.IDS_FILE.write_text(json.dumps(ids, indent=1), encoding="utf-8")
    finally:
        await studio.aclose()


def seed_demo_business() -> None:
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        bid = conn.execute(
            "INSERT INTO businesses (whatsapp_phone, display_name, language, gstin, is_synthetic) "
            "VALUES (%s, 'Demo Tailoring Unit (made-up data)', 'en', '29ABCDE1234F1Z5', TRUE) "
            "ON CONFLICT (whatsapp_phone) DO UPDATE SET is_synthetic = TRUE RETURNING id",
            (team.DEMO_PHONE,)).fetchone()[0]
        if not conn.execute("SELECT 1 FROM ledger_entries WHERE business_id=%s LIMIT 1", (bid,)).fetchone():
            for month in (6, 7, 8, 10, 11):                 # September left empty on purpose
                for day, direction, rupees, rate, review in (
                        (3, "in", 42000, 500, False), (12, "out", 15000, 500, False),
                        (20, "out", 6000, None, False), (25, "in", 8000, None, month == 11)):
                    conn.execute(
                        "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, "
                        "gst_rate_bp, source, needs_review) VALUES (%s,%s,%s,%s,'goods',%s,'manual',%s)",
                        (bid, date(2026, month, day), direction, rupees * 100, rate, review))
        if not conn.execute("SELECT has_active_consent(%s,%s)", (bid, CONSENT_PURPOSE)).fetchone()[0]:
            conn.execute(
                "INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) "
                "VALUES (%s,%s,%s, now() + interval '90 days', 'simulated')",
                (bid, CONSENT_PURPOSE, ["ledger"]))
    print("demo business id:", bid)


if __name__ == "__main__":
    asyncio.run(create_agents())
    seed_demo_business()
