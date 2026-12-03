"""
Stage 4: routing and the business-data boundary. Lyzr is faked, so no credits.
Needs the live database and the demo business (scripts/lyzr_stage4_setup.py).
Run (from munimai/):  python -m pytest eval/test_lyzr_team.py -v
"""

from __future__ import annotations

import pytest

from backend.agents import lyzr_chat
from backend.agents import lyzr_team as team
from backend.trace import Trace

from eval.test_verifier import business, conn  # noqa: F401  (fixtures)


@pytest.fixture()
def demo(conn):
    row = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (team.DEMO_PHONE,)).fetchone()
    assert row, "run: python -m scripts.lyzr_stage4_setup"
    return row[0]


@pytest.mark.parametrize("reply, route", [
    ("documents", "documents"), ("Readiness.", "readiness"), ("eligibility", "eligibility"),
    ("I am not sure", "eligibility"),
])
def test_parse_route(reply, route):
    assert team.parse_route(reply) == route


def test_tool_refuses_any_other_business(business):
    numbers: list[float] = []
    assert "error" in team.make_readiness_tool(business, numbers)()
    assert numbers == []


def test_tool_returns_figures_for_the_demo_business(demo):
    numbers: list[float] = []
    data = team.make_readiness_tool(demo, numbers)()
    assert data["entries"] > 0 and data["score"] in numbers


@pytest.mark.parametrize("flag, intent, who, expected", [
    ("1", "eligibility", "other", "from lyzr"),
    ("1", "readiness", "demo", "from lyzr"),
    ("1", "readiness", "other", None),     # a real business's books stay local
    ("1", "journey", "demo", None),
    ("", "eligibility", "demo", None),     # switched off
])
def test_which_questions_reach_lyzr(monkeypatch, conn, demo, business, flag, intent, who, expected):
    from backend import gateway
    monkeypatch.setenv("LYZR_CHAT", flag)
    monkeypatch.setattr(lyzr_chat, "gated_answer", lambda *a: "from lyzr")
    bid = demo if who == "demo" else business
    assert gateway._lyzr_reply(intent, "q about MUDRA", bid, conn, Trace(business_id=bid)) == expected


def _answer(monkeypatch, conn, bid, reply, numbers):
    monkeypatch.setattr(lyzr_chat, "_run",
                        lambda q, b: {"route": "readiness", "reply": reply, "numbers": numbers})
    return lyzr_chat.gated_answer(conn, bid, "How ready are my books?", Trace(business_id=bid))


def test_computed_figures_pass_with_the_limitation(monkeypatch, conn, demo):
    out = _answer(monkeypatch, conn, demo, "Your score is 62 out of 100.", [62.0])
    assert out and "only the GST portal" in out


def test_list_numbering_is_not_treated_as_a_figure(monkeypatch, conn, demo):
    out = _answer(monkeypatch, conn, demo,
                  "### Actions\n1. Your score is 62.\n2. Add bills.\n4. Gain is 14 points.", [62.0, 14.0])
    assert out and "###" not in out and "\n2." not in out


@pytest.mark.parametrize("reply, numbers", [
    ("Your score is 95 out of 100.", [62.0]),                 # invented figure
    ("Your score is 62 out of 100.", []),                     # tool never called
    ("Your score is 62. Your return has been filed.", [62.0]),
])
def test_readiness_blocked(monkeypatch, conn, demo, reply, numbers):
    assert _answer(monkeypatch, conn, demo, reply, numbers) is None


def test_readiness_without_consent_is_blocked(monkeypatch, conn, business):
    assert _answer(monkeypatch, conn, business, "Your score is 62.", [62.0]) is None
