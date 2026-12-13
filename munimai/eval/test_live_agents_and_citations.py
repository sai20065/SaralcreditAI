"""
v2 interface contract: the live "which agent is working" events, structured citations, the upload size cap
and the public facts endpoint. Real Postgres for the citation lookup; no model server is needed.
Run (from munimai/):  python -m pytest eval/test_live_agents_and_citations.py -v
"""

from __future__ import annotations

import json
import os

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv()

from backend import gateway as gw  # noqa: E402
from backend.trace import Trace  # noqa: E402


def _payload(sse: str) -> dict:
    """Pull the JSON body out of one `event: ...\\ndata: {...}` frame."""
    data = [ln for ln in sse.splitlines() if ln.startswith("data:")][0][5:].strip()
    return json.loads(data)


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    yield c
    c.rollback()
    c.close()


# ---- agent events -----------------------------------------------------------------------------

def test_agent_start_is_working_and_end_is_done():
    assert _payload(gw._agent_event("scheme", "agent_start", None, {}))["state"] == "working"
    assert _payload(gw._agent_event("scheme", "agent_end", None, {}))["state"] == "done"


def test_verifier_end_reports_pass_or_block():
    assert _payload(gw._agent_event("verifier", "agent_end", None, {"passed": True}))["detail"] == "passed"
    assert _payload(gw._agent_event("verifier", "agent_end", None, {"passed": False}))["detail"] == "blocked"


def test_unknown_agents_and_noise_events_are_not_shown():
    assert gw._agent_event("not_an_agent", "agent_start", None, {}) is None
    assert gw._agent_event("scheme", "message_in", None, {}) is None
    assert gw._agent_event("scheme", "error", None, {}) is None


def test_llm_call_never_leaks_its_prompt_or_model_name():
    ev = gw._agent_event("general", "llm_call", "qwen2.5-7b", {"prompt": "secret owner data"})
    body = _payload(ev)
    assert body["detail"] == "llm"
    assert "secret" not in ev and "qwen" not in ev


def test_trace_listener_sees_events_and_a_broken_listener_cannot_break_the_trace():
    seen = []
    t = Trace(business_id=None)
    t.listener = lambda agent, et, tool, payload: seen.append((agent, et))
    t.emit("scheme", "agent_start", {"x": 1})
    assert seen == [("scheme", "agent_start")]

    t2 = Trace(business_id=None)

    def boom(*a):
        raise RuntimeError("listener bug")

    t2.listener = boom
    t2.emit("scheme", "agent_start", {})  # must not raise


def test_run_with_agent_events_streams_events_then_returns_the_result():
    t = Trace(business_id=None)

    def work():
        t.emit("scheme", "agent_start", {})
        t.emit("scheme", "agent_end", {})
        return "answer"

    gen = gw._run_with_agent_events(work, t)
    events, result = [], None
    while True:
        try:
            events.append(next(gen))
        except StopIteration as stop:
            result = stop.value
            break
    assert result == "answer"
    states = [_payload(e)["state"] for e in events]
    assert states == ["working", "done"]


def test_run_with_agent_events_reraises_worker_errors():
    t = Trace(business_id=None)

    def work():
        raise ValueError("worker failed")

    gen = gw._run_with_agent_events(work, t)
    with pytest.raises(ValueError, match="worker failed"):
        for _ in gen:
            pass


# ---- citations --------------------------------------------------------------------------------

def test_citations_for_real_clauses_carry_official_source(conn):
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM scheme_clauses WHERE source_url IS NOT NULL ORDER BY id LIMIT 3").fetchall()]
    cites = gw._citations(conn, ids)
    assert [c["id"] for c in cites] == sorted(ids)
    for c in cites:
        assert c["source_url"].startswith("http")
        assert c["scheme"] and c["clause_ref"]
        assert len(c["excerpt"]) <= 420


def test_citations_empty_and_capped(conn):
    assert gw._citations(conn, []) == []
    assert gw._citations(conn, None) == []
    many = [r[0] for r in conn.execute("SELECT id FROM scheme_clauses LIMIT 20").fetchall()]
    assert len(gw._citations(conn, many)) <= 6


# ---- upload cap and facts ---------------------------------------------------------------------

def test_upload_over_the_cap_is_a_413_with_a_plain_message(monkeypatch):
    monkeypatch.setattr(gw, "UPLOAD_MAX_BYTES", 1024 * 1024)
    # _read_capped has its default bound at import time, so call the endpoint that passes no limit through
    monkeypatch.setattr(gw._read_capped, "__defaults__", (1024 * 1024,))
    client = TestClient(gw.app)
    r = client.post("/sim/stt", files={"file": ("big.wav", b"0" * (2 * 1024 * 1024), "audio/wav")},
                    data={"language": "en"})
    assert r.status_code == 413
    assert "too large" in r.json()["detail"]


def test_facts_endpoint_reports_live_counts():
    r = TestClient(gw.app).get("/sim/facts")
    assert r.status_code == 200
    body = r.json()
    assert body["clauses"] > 0 and body["schemes"] > 0 and body["languages"] == 3
