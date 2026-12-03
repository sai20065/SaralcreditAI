"""
The Lyzr documentation skill and its planning tool. No network, no credits, no database.
Run (from munimai/):  python -m pytest eval/test_lyzr_documentation.py -v
"""

from __future__ import annotations

import json

from backend.agents.lyzr_skills import AGENT_SKILLS, NOT_YET_IN_LYZR, SKILLS_DIR, compose
from backend.agents.lyzr_team import agent_ids
from backend.agents.lyzr_tools import make_plan_document_tool


def _body(skill: str) -> str:
    return (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[2].strip()


def test_the_documentation_agent_is_defined_but_not_pushed():
    assert "documentation" in NOT_YET_IN_LYZR and "documentation" not in AGENT_SKILLS
    assert set(AGENT_SKILLS) <= set(agent_ids()), "every agent the sync script walks must already have a Lyzr id"


def test_it_carries_the_safety_skills_and_its_own_exactly_once():
    text = compose("documentation")
    assert text.count("call plan_document first") == 1
    for skill in NOT_YET_IN_LYZR["documentation"]:
        assert text.count(_body(skill)) == 1
    assert {"honest-status", "protect-ids"} <= set(NOT_YET_IN_LYZR["documentation"])


def test_the_skill_forbids_writing_documents_and_claiming_they_were_sent():
    body = _body("documentation")
    assert "never write a document" in body.lower() and "Never say a document was sent, filed or submitted" in body


def test_the_tool_turns_a_clear_request_into_a_plan():
    r = make_plan_document_tool()("a receivables report for SBI as excel")
    assert r["status"] == "plan" and r["kind"] == "receivables_report" and r["format"] == "xlsx"
    assert "State Bank of India" in r["understood"]


def test_the_tool_asks_instead_of_guessing():
    for text in ("give me a document", ""):
        r = make_plan_document_tool()(text)
        assert r["status"] == "ask" and r["choices"] and all({"kind", "title"} <= set(c) for c in r["choices"])


def test_the_tool_output_is_plain_json_with_no_business_data():
    r = make_plan_document_tool()("compliance checklist as word")
    json.dumps(r)
    assert not ({"business_id", "figures", "ledger", "gstin"} & set(r))
