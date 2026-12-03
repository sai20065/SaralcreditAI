"""
The Lyzr summary writer for generated documents: only made-up businesses are sent, any failure falls back, and a summary from Lyzr
reaches a document only through the DocAgent's own checks. The Lyzr call is faked: no credits, no network.

Run (from munimai/):  python -m pytest eval/test_lyzr_docwriter.py -v
"""

from __future__ import annotations

import os
import re
import uuid
from types import SimpleNamespace

import psycopg
import pytest
from dotenv import load_dotenv

from backend.agents import lyzr_docwriter as W
from backend.agents.doc_agent import DocAgent
from test_docgen_sections import make_business

load_dotenv()


@pytest.fixture(scope="module")
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    c._made = []                                                          # type: ignore[attr-defined]
    yield c
    c.rollback()
    for b in c._made:
        c.execute("DELETE FROM businesses WHERE id=%s", (b,))
    c.commit()
    c.close()


def _biz(conn, phone: str, synthetic: bool) -> int:
    b = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name, is_synthetic) VALUES (%s,'Test Unit',%s) RETURNING id",
                     (phone, synthetic)).fetchone()[0]
    conn.commit(); conn._made.append(b)
    return b


def test_parse_accepts_json_json_inside_text_and_plain_text():
    assert W.parse('{"summary": "Money in is Rs 5 [F1]."}') == "Money in is Rs 5 [F1]."
    assert W.parse('Here you go: {"summary": "Hello [F2]"} thanks') == "Hello [F2]"
    assert W.parse("Just text [F3]") == "Just text [F3]"


def test_only_made_up_businesses_may_be_sent(conn):
    tag = uuid.uuid4().hex[:8]
    assert W.may_send(conn, _biz(conn, f"{W.SYNTHETIC_PREFIX}t-{tag}", True))
    assert not W.may_send(conn, _biz(conn, f"{W.SYNTHETIC_PREFIX}u-{tag}", False)), "a real business with the same prefix"
    assert not W.may_send(conn, _biz(conn, f"web:{tag}", True)), "a synthetic business that is not one of the test MSMEs"
    assert not W.may_send(conn, _biz(conn, f"web:{tag}-real", False))


def test_writer_for_needs_the_switch_and_a_made_up_business(conn, monkeypatch):
    synth = _biz(conn, f"{W.SYNTHETIC_PREFIX}w-{uuid.uuid4().hex[:8]}", True)
    real = _biz(conn, f"web:{uuid.uuid4().hex[:8]}", False)
    local = object()
    monkeypatch.delenv("LYZR_DOCS", raising=False)
    assert W.writer_for(conn, synth, local) is local
    monkeypatch.setenv("LYZR_DOCS", "1")
    assert isinstance(W.writer_for(conn, synth, local), W.LyzrDocWriter)
    assert W.writer_for(conn, real, local) is local and W.writer_for(conn, None, local) is local


def test_a_lyzr_failure_uses_the_local_model_or_raises_when_there_is_none(monkeypatch):
    def boom(prompt):
        raise TimeoutError("lyzr down")
    monkeypatch.setattr(W, "_call_lyzr", boom)
    local = SimpleNamespace(chat=lambda messages, **kw: SimpleNamespace(text="local words [F1]"))
    w = W.LyzrDocWriter(local)
    assert w.chat([{"role": "user", "content": "x"}]).text == "local words [F1]" and "lyzr" not in w.s.model_served_name
    with pytest.raises(TimeoutError):
        W.LyzrDocWriter(None).chat([{"role": "user", "content": "x"}])


def test_the_prompt_sent_to_lyzr_has_identity_numbers_masked(monkeypatch):
    seen = []
    monkeypatch.setattr(W, "_call_lyzr", lambda prompt: seen.append(prompt) or "ok [F1]")
    W.LyzrDocWriter(None).chat([{"role": "system", "content": "PAN ABCDE1234F and Aadhaar 2345 6789 0123"}])
    assert "ABCDE1234F" not in seen[0] and "2345 6789 0123" not in seen[0]


def test_a_summary_from_lyzr_reaches_the_document_only_if_the_docagent_accepts_it(conn):
    bid = make_business(conn)
    asked = {}

    def writer(reply):
        def chat(messages, **kw):
            asked["facts"] = messages[-1]["content"]
            return SimpleNamespace(text=reply(asked["facts"]))
        return SimpleNamespace(chat=chat)

    first = lambda facts: re.search(r"F1: (.+)", facts).group(1).strip() + " [F1]."          # noqa: E731
    good = DocAgent(conn, None, None, summary_llm=writer(first)).generate(bid, "business_profile", {"as_of": "2026-12-01"}, "pdf")
    assert good.metrics["summary_by"] == "model"
    bad = DocAgent(conn, None, None, summary_llm=writer(lambda f: "Money in is Rs 99,99,999 [F1].")).generate(
        bid, "business_profile", {"as_of": "2026-12-01"}, "pdf")
    assert bad.metrics["summary_by"] == "template" and bad.metrics["summary_fallback"] == "ungrounded"
    promise = DocAgent(conn, None, None, summary_llm=writer(lambda f: "Your loan is guaranteed [F1].")).generate(
        bid, "business_profile", {"as_of": "2026-12-01"}, "pdf")
    assert promise.metrics["summary_by"] == "template"
