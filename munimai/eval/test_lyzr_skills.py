"""
Stage 5: shared skills. No network, no credits.
Run (from munimai/):  python -m pytest eval/test_lyzr_skills.py -v
"""

from __future__ import annotations

import shutil

import pytest

from backend.agents.lyzr_client import GLOBAL_CONTEXT_VALUE
from backend.agents.lyzr_skills import AGENT_SKILLS, SKILLS_DIR, compose


def _body(skill: str) -> str:
    return (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[2].strip()


@pytest.mark.parametrize("agent", AGENT_SKILLS)
def test_agent_carries_exactly_its_skills(agent):
    text = compose(agent)
    every = {s for skills in AGENT_SKILLS.values() for s in skills}
    for skill in every:
        assert text.count(_body(skill)) == (1 if skill in AGENT_SKILLS[agent] else 0)


def test_every_agent_has_the_safety_skills():
    for skills in AGENT_SKILLS.values():
        assert {"honest-status", "protect-ids"} <= set(skills)


def test_global_context_does_not_repeat_the_rules():
    assert not any(word in GLOBAL_CONTEXT_VALUE for word in ("PAN", "filing", "clause"))


def test_one_edit_reaches_every_agent_that_uses_the_skill(tmp_path):
    root = tmp_path / "skills"
    shutil.copytree(SKILLS_DIR, root, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    skill = root / "protect-ids" / "SKILL.md"
    skill.write_text(skill.read_text(encoding="utf-8") + "\nMARKER-RULE.\n", encoding="utf-8")
    assert all("MARKER-RULE." in compose(agent, root) for agent in AGENT_SKILLS)
