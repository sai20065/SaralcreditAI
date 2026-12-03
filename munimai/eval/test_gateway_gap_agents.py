"""
Gateway wiring for the receivables, compliance-check and DPR agents: endpoints, chat routing, isolation
between browsers. Real Postgres; the language model is stubbed so no model server is needed.
Run (from munimai/):  python -m pytest eval/test_gateway_gap_agents.py -v
"""

from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv()


class _NoModel:
    """A model that never answers usefully, so every LLM-written paragraph takes its template fallback."""
    def chat(self, *a, **k):
        return ""


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    yield c
    c.rollback(); c.close()


@pytest.fixture()
def gw(monkeypatch):
    from backend import gateway
    monkeypatch.setattr(gateway, "_llm", _NoModel())
    return gateway


@pytest.fixture()
def browser():
    return {"X-Munim-Id": "pytest-" + uuid.uuid4().hex[:12]}


def _bid(conn, headers) -> int:
    return conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s",
                        ("web:" + headers["X-Munim-Id"],)).fetchone()[0]


def _sale(conn, bid, day, paise, who="Anita Stores"):
    return conn.execute(
        "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, source)"
        " VALUES (%s,%s,'in',%s,'sales',%s,'manual') RETURNING id", (bid, day, paise, who)).fetchone()[0]


def test_receivables_endpoint_starts_insufficient_and_never_invents_overdue(gw, browser):
    client = TestClient(gw.app)
    r = client.get("/sim/receivables", headers=browser).json()
    assert r["status"] == "insufficient" and r["overdue_paise"] == 0 and r["recent_sales"] == []


def test_marking_a_sale_unpaid_makes_it_a_receivable(gw, conn, browser):
    client = TestClient(gw.app)
    client.get("/sim/receivables", headers=browser)
    bid = _bid(conn, browser)
    entry = _sale(conn, bid, "2026-08-01", 5_000_000)
    conn.commit()
    ok = client.post(f"/sim/receivables/{entry}/payment", headers=browser,
                     json={"status": "pending", "due_date": "2026-08-31"}).json()
    assert ok["ok"] and ok["payment_status"] == "pending"
    after = client.get("/sim/receivables", headers=browser).json()
    assert after["total_pending_paise"] == 5_000_000 and after["overdue_paise"] == 5_000_000
    assert any(s["id"] == entry and s["status"] == "pending" for s in after["recent_sales"])


def test_another_browser_cannot_mark_my_sale(gw, conn, browser):
    client = TestClient(gw.app)
    client.get("/sim/receivables", headers=browser)
    entry = _sale(conn, _bid(conn, browser), "2026-08-01", 100_000)
    conn.commit()
    other = {"X-Munim-Id": "pytest-" + uuid.uuid4().hex[:12]}
    res = client.post(f"/sim/receivables/{entry}/payment", headers=other, json={"status": "pending"}).json()
    assert "error" in res
    assert client.post(f"/sim/receivables/{entry}/payment", headers=browser, json={"status": "bogus"}).json().get("error")


def test_compliance_endpoint_returns_items_and_the_disclaimer(gw, browser):
    r = TestClient(gw.app).get("/sim/compliance-check", headers=browser).json()
    assert r["items"] and r["disclaimer"] and r["status"] in ("insufficient", "indicative")
    assert "reply" in r


def test_dpr_endpoint_returns_a_pdf_and_the_blanks_it_needs(gw, browser):
    client = TestClient(gw.app)
    r = client.post("/sim/dpr", headers=browser, json={"scheme": "PMEGP", "project_cost": 500000,
                                                      "own_contribution": 50000, "activity": "manufacturing"}).json()
    assert r["draft"] is True and r["url"].startswith("/sim/file/")
    assert isinstance(r["still_needed"], list)
    pdf = client.get(r["url"])
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_dpr_rejects_non_numeric_amounts(gw, browser):
    r = TestClient(gw.app).post("/sim/dpr", headers=browser, json={"project_cost": "lots"}).json()
    assert "error" in r


@pytest.mark.parametrize("question,needle", [
    ("who owes me money", "unpaid"),
    ("what registrations do I need", "verify"),
])
def test_chat_questions_are_answered_by_the_new_agents_not_the_scheme_path(gw, conn, browser, question, needle):
    TestClient(gw.app).get("/sim/receivables", headers=browser)
    bid = _bid(conn, browser)
    from backend.trace import Trace
    tr = Trace(business_id=bid); tr.attach_db(conn)
    reply = gw._handle_question(question, bid, conn, tr)
    assert needle in reply.lower()
    assert "clause" not in reply.lower()


def test_docgen_kinds_lists_every_kind_with_its_formats(gw, browser):
    kinds = {k["kind"]: k for k in TestClient(gw.app).get("/sim/docgen/kinds", headers=browser).json()["kinds"]}
    assert {"receivables_report", "compliance_checklist", "business_profile", "dpr", "custom"} <= set(kinds)
    assert "docx" in kinds["receivables_report"]["formats"] and kinds["dpr"]["formats"] == ["pdf"]


def test_docgen_makes_a_document_then_the_owner_reviews_and_rates_it(gw, browser):
    client = TestClient(gw.app)
    made = client.post("/sim/docgen", headers=browser, json={"kind": "receivables_report", "fmt": "docx"}).json()
    assert made["status"] == "draft" and made["fmt"] == "docx" and made["url"].startswith("/sim/file/")
    assert client.get(made["url"]).content[:2] == b"PK"                       # a real .docx
    again = client.post(f"/sim/docgen/{made['doc_id']}/render", headers=browser, json={"fmt": "xlsx"}).json()
    assert again["doc_id"] == made["doc_id"] and again["fmt"] == "xlsx"
    other = {"X-Munim-Id": "pytest-" + uuid.uuid4().hex[:12]}
    assert "error" in client.post(f"/sim/docgen/{made['doc_id']}/review", headers=other).json()
    assert client.post(f"/sim/docgen/{made['doc_id']}/review", headers=browser).json() == {"ok": True, "status": "reviewed"}
    assert client.post(f"/sim/docgen/{made['doc_id']}/feedback", headers=browser, json={"rating": 5, "note": "clear"}).json() == {"ok": True}
    assert "error" in client.post(f"/sim/docgen/{made['doc_id']}/feedback", headers=browser, json={"rating": 9}).json()
    listed = client.get("/sim/docgen/list", headers=browser).json()["documents"]
    assert [d["id"] for d in listed] == [made["doc_id"]] and listed[0]["status"] == "reviewed" and listed[0]["rating"] == 5


def test_docgen_plans_free_text_and_asks_when_it_cannot(gw, browser):
    client = TestClient(gw.app)
    r = client.post("/sim/docgen", headers=browser, json={"text": "a receivables report for SBI as excel"}).json()
    assert r["kind"] == "receivables_report" and r["fmt"] == "xlsx" and "State Bank of India" in r["echo"]
    unclear = client.post("/sim/docgen", headers=browser, json={"text": "give me a document"}).json()
    assert unclear["clarify"]["options"] and all({"kind", "title"} <= set(o) for o in unclear["clarify"]["options"])


def test_docgen_refuses_an_unavailable_format_politely(gw, browser):
    r = TestClient(gw.app).post("/sim/docgen", headers=browser, json={"kind": "dpr", "fmt": "xlsx"}).json()
    assert "error" in r and "PDF" in r["error"]


def test_document_chat_intent_returns_the_file_and_a_review_card(gw, conn, browser):
    TestClient(gw.app).get("/sim/receivables", headers=browser)
    bid = _bid(conn, browser)
    from backend.trace import Trace
    tr = Trace(business_id=bid); tr.attach_db(conn)
    events = "".join(gw._special("document", "generate a compliance checklist as a word file", bid, conn, tr, "en", browser["X-Munim-Id"]))
    assert "event: file" in events and "event: card" in events and '"kind": "document"' in events
    assert "draft" in events.lower()


def test_dpr_chat_intent_opens_the_form(gw, conn, browser):
    TestClient(gw.app).get("/sim/receivables", headers=browser)
    bid = _bid(conn, browser)
    from backend.trace import Trace
    tr = Trace(business_id=bid); tr.attach_db(conn)
    events = "".join(gw._special("dpr", "draft a dpr", bid, conn, tr, "en", browser["X-Munim-Id"]))
    assert "open_dpr" in events and "event: reply" in events


def test_progress_endpoint_records_steps_in_order_and_returns_the_plan(gw, browser):
    client = TestClient(gw.app)
    first = client.post("/sim/goal/progress", headers=browser, json={"stage": "acknowledged"}).json()
    assert "error" in first and "tell me first" in first["error"]
    ok = client.post("/sim/goal/progress", headers=browser, json={"stage": "submitted", "date": "2026-12-01"}).json()
    assert ok["ok"] and ok["reported_on"] == "2026-12-01"
    after = {s["key"]: s for s in ok["plan"]["after"]}
    assert after["submitted"]["status"] == "done" and after["acknowledged"]["status"] == "needs_you"
    assert "error" in client.post("/sim/goal/progress", headers=browser, json={"stage": "submitted", "date": "tomorrow"}).json()
    undone = client.post("/sim/goal/progress", headers=browser, json={"stage": "submitted", "undo": True}).json()
    assert undone["ok"] and {s["key"]: s for s in undone["plan"]["after"]}["submitted"]["reported_on"] is None
    other = {"X-Munim-Id": "pytest-" + uuid.uuid4().hex[:12]}
    client.post("/sim/goal/progress", headers=browser, json={"stage": "submitted", "date": "2026-12-01"})
    assert {s["key"]: s for s in client.get("/sim/goal", headers=other).json()["after"]}["submitted"]["reported_on"] is None
