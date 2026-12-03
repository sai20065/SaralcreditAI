"""
The gate between the Lyzr agent and the owner. The Lyzr call itself is faked, so
no credits are spent; the Verifier and database are real.
Run (from munimai/):  python -m pytest eval/test_lyzr_gate.py -v
"""

from __future__ import annotations

import asyncio

import pytest

from backend.agents import lyzr_chat
from backend.agents.lyzr_client import cited_ids
from backend.trace import Trace

from eval.test_verifier import business, conn  # noqa: F401  (fixtures)

# Clause 16: MUDRA does not lend directly; loans come from a bank, NBFC or MFI.
TRUE_SENTENCE = "MUDRA does not lend directly to the micro entrepreneurs."


def _fake(monkeypatch, reply: str, retrieved: list[int], seen_question: list | None = None):
    def run(question, business_id):
        if seen_question is not None:
            seen_question.append(question)
        cited = cited_ids(reply)
        return {"reply": reply, "retrieved_ids": retrieved, "cited_ids": cited,
                "ungrounded_ids": sorted(set(cited) - set(retrieved))}
    monkeypatch.setattr(lyzr_chat, "_run", run)


def _gate(conn, business, question="Does MUDRA lend directly?"):
    return lyzr_chat.gated_answer(conn, business, question, Trace(business_id=business))


def test_citation_formats():
    assert cited_ids("a [clause 7] b [clauses 8, 10] c [16] d [clause 5, clause 6]") == [5, 6, 7, 8, 10, 16]


def test_supported_answer_passes_with_sources(monkeypatch, conn, business):
    _fake(monkeypatch, f"{TRUE_SENTENCE} [clause 16]", [16])
    reply = _gate(conn, business)
    assert reply and reply.startswith(TRUE_SENTENCE)
    assert "(Sources: delivery.channel)" in reply


def test_bold_citation_leaves_no_markers(monkeypatch, conn, business):
    _fake(monkeypatch, f"{TRUE_SENTENCE} **[clause 16]**", [16])
    assert "**" not in _gate(conn, business)


@pytest.mark.parametrize("reply, retrieved", [
    (TRUE_SENTENCE, [16]),                                            # no citation
    (f"{TRUE_SENTENCE} [clause 16]", [7]),                            # cited, but never retrieved
    (f"{TRUE_SENTENCE} [clause 16] [clauses 7, 999999]", [16, 7]),    # one invented id in a list
    ("Your application has been filed. [clause 16]", [16]),           # filing claim
    ("MUDRA gives a 35% subsidy to every applicant. [clause 16]", [16]),  # not what the clause says
])
def test_blocked(monkeypatch, conn, business, reply, retrieved):
    _fake(monkeypatch, reply, retrieved)
    assert _gate(conn, business) is None


def test_lyzr_failure_falls_back(monkeypatch, conn, business):
    def boom(question, business_id):
        raise TimeoutError("lyzr down")
    monkeypatch.setattr(lyzr_chat, "_run", boom)
    assert _gate(conn, business) is None


def test_id_numbers_are_masked_before_leaving(monkeypatch, conn, business):
    sent: list[str] = []
    _fake(monkeypatch, f"{TRUE_SENTENCE} [clause 16]", [16], sent)
    _gate(conn, business, "My PAN is ABCDE1234F, can I get MUDRA?")
    assert "ABCDE1234F" not in sent[0]


def test_client_is_built_once_and_rebuilt_after_a_failure(monkeypatch):
    built: list[int] = []

    class FakeStudio:
        async def aget_knowledge_base(self, kb_id):
            return "kb"

    async def team(studio, question, business_id, kb):
        if question == "break":
            raise ConnectionError("dropped")
        return {"q": question}

    monkeypatch.setattr(lyzr_chat, "build_studio", lambda: built.append(1) or FakeStudio())
    monkeypatch.setattr(lyzr_chat, "run_team", team)
    monkeypatch.setattr(lyzr_chat, "_clients_cache", None)
    lyzr_chat._run("a", 1)
    lyzr_chat._run("b", 1)
    assert len(built) == 1
    with pytest.raises(ConnectionError):
        lyzr_chat._run("break", 1)
    lyzr_chat._run("c", 1)
    assert len(built) == 2


def test_run_works_inside_a_running_event_loop(monkeypatch):
    async def fake(question, business_id):
        return {"q": question}
    monkeypatch.setattr(lyzr_chat, "_ask_once", fake)

    async def caller():
        return lyzr_chat._run("hi", 1)

    assert asyncio.run(caller()) == {"q": "hi"}
