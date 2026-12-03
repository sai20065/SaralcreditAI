"""
Tests for backend/agents/compliance_check.py (registrations and licences checklist).

Pure-function tests pass facts directly; the database tests use real Postgres with a unique phone per test.
Run (from munimai/):  python -m pytest eval/test_compliance_check.py -v
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

from backend import schema_ext
from backend.agents import compliance_check as C
from backend.agents import memory
from backend.agents.fit import CONSENT_PURPOSE

load_dotenv()

KB_DIR = Path(__file__).resolve().parent.parent / "backend" / "kb"


def _by_key(view):
    return {i.key: i for i in view.items}


def _view(**kw):
    return C.view_from_facts(C.make_facts(**kw))


# ------------------------------------------------------------------ pure tests

def test_food_business_in_karnataka_with_15_staff():
    v = _by_key(_view(sector="bakery", state="Karnataka", employees=15))
    assert v["fssai"].status == "applies"
    assert v["factories_act"].status in ("applies", "maybe")
    assert v["pollution_consent"].status in ("applies", "maybe")
    assert v["epf"].status == "maybe" and v["esi"].status == "maybe"


def test_pure_manufacturer_is_not_a_shop():
    v = _by_key(_view(sector="furniture", activity="manufacturing", state="Karnataka", employees=12))
    assert v["shops_establishments"].status == "not_applicable"
    assert v["factories_act"].status == "maybe"


def test_tailoring_unit_with_three_staff():
    v = _by_key(_view(sector="tailoring", state="Karnataka", employees=3))
    assert v["shops_establishments"].status == "maybe" and v["trade_licence"].status == "maybe"
    assert v["epf"].status == "not_applicable" and v["esi"].status == "not_applicable"
    assert v["factories_act"].status == "not_applicable" and v["fssai"].status == "not_applicable"


def test_unknown_facts_become_questions_and_overall_insufficient():
    view = _view()
    assert view.status == "insufficient"
    by = _by_key(view)
    for key in ("gst", "shops_establishments", "fssai", "factories_act", "epf", "esi", "pollution_consent",
                "professional_tax", "trade_licence"):
        assert by[key].status == "needs_info" and by[key].question, key
    assert "employees" in by["epf"].question.lower() or "people" in by["epf"].question.lower()
    assert "state" in by["professional_tax"].question.lower()
    assert view.needs_info == 9


def test_known_facts_are_indicative_never_verified():
    assert _view(state="Karnataka").status == "indicative"
    assert _view(sector="bakery", state="Karnataka", employees=15).status == "indicative"


def test_other_state_gets_generic_wording_not_made_up_specifics():
    by = _by_key(_view(sector="tailoring", state="Kerala", employees=3))
    assert "Kerala law" in by["shops_establishments"].why
    assert "Karnataka" not in by["shops_establishments"].why
    assert by["professional_tax"].status == "maybe"


def test_udyam_number_marks_held_yes_and_nothing_else_is_claimed_held():
    by = _by_key(_view(sector="tailoring", state="Karnataka", employees=3, has_udyam=True))
    assert by["udyam"].held == "yes"
    assert all(i.held == "unknown" for k, i in by.items() if k != "udyam")
    by2 = _by_key(_view(sector="tailoring", has_gst=True))
    assert by2["gst"].held == "yes" and by2["udyam"].held == "unknown"


def test_gst_threshold_logic_only_when_turnover_known():
    gst = next(r for r in C.RULES if r.key == "gst")
    assert gst.applies(C.make_facts(sector="tailoring")) == "needs_info"
    assert gst.applies(C.make_facts(sector="tailoring", turnover_rupees=5 * C.LAKH)) == "no"
    assert gst.applies(C.make_facts(sector="tailoring", turnover_rupees=18 * C.LAKH)) == "maybe"   # near the services line
    assert gst.applies(C.make_facts(sector="tailoring", turnover_rupees=25 * C.LAKH)) == "yes"
    assert gst.applies(C.make_facts(sector="furniture", turnover_rupees=35 * C.LAKH)) == "maybe"   # near the goods line
    assert gst.applies(C.make_facts(sector="furniture", turnover_rupees=25 * C.LAKH)) == "no"      # goods line is higher
    why = _by_key(_view(sector="tailoring", turnover_rupees=5 * C.LAKH))["gst"].why
    assert "thresholds change" in why


def test_every_source_is_the_general_literal_or_a_real_kb_clause():
    real = set()
    for p in KB_DIR.glob("*.json"):
        for c in json.loads(p.read_text(encoding="utf-8")):
            real.add(f"{c['scheme_code']}:{c['clause_ref']}")
    sources = {r.source for r in C.RULES} | {s for r in C.RULES for s in r.state_sources.values()}
    for s in sources:
        assert s == C.GENERAL or s in real, s
    assert len(C.RULES) >= 10 and {r.key for r in C.RULES} >= {
        "udyam", "gst", "shops_establishments", "fssai", "factories_act", "epf", "esi", "pollution_consent",
        "professional_tax", "trade_licence"}
    # every item the agent emits carries one of those sources too
    for view in (_view(), _view(sector="bakery", state="Karnataka", employees=15)):
        for i in view.items:
            assert i.source == C.GENERAL or i.source in real


def test_fairness_output_depends_only_on_facts():
    a = C.make_facts(sector="bakery", state="Karnataka", employees=15, turnover_rupees=3_000_000)
    b = dict(a)   # same facts; a name or language can never reach this function
    assert [vars(i) for i in C.evaluate(a)] == [vars(i) for i in C.evaluate(b)]
    import inspect
    queries = " ".join(inspect.getsource(C.load_facts).lower().split())
    for banned in ("display_name", "language", "gender", "caste", "religion"):
        assert banned not in queries, banned


def test_reply_text_has_disclaimer_questions_and_no_bare_must():
    full = C.reply_text(_view(sector="bakery", state="Karnataka", employees=15))
    empty = C.reply_text(_view())
    for text in (full, empty):
        assert C.DISCLAIMER in text
        assert "you must" not in text.lower()
    assert full.index("Likely to apply") < full.index("May apply")
    assert "Tell me these" in empty and "How many people" in empty
    assert full.splitlines()[0].startswith("Registrations")


def test_to_dict_round_trips():
    d = C.to_dict(_view(sector="bakery", state="Karnataka", employees=15))
    assert d["status"] == "indicative" and d["disclaimer"] and isinstance(d["items"], list)
    assert {"key", "title", "why", "status", "held", "where", "source", "severity", "question"} <= set(d["items"][0])
    json.dumps(d)


# ------------------------------------------------------------------ database tests

@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    schema_ext.ensure(c)
    yield c
    c.rollback()
    c.close()


def _business(conn, name="Compliance Test Unit", lang="kn", udyam=None, gstin=None, attrs=None):
    phone = f"+9196{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, language, udyam_number, gstin, attrs)"
        " VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
        (phone, name, lang, udyam, gstin, json.dumps(attrs or {}))).fetchone()[0]
    conn.commit()
    return bid


def test_agent_reads_owner_stated_facts_from_memory(conn):
    bid = _business(conn)
    memory.record_turn(conn, bid, "I run a bakery in Karnataka with 15 workers", "ok", "general", "en")
    view = C.ComplianceCheckAgent(conn).assess(bid)
    by = _by_key(view)
    assert view.status == "indicative"
    assert view.facts_used["state"] == "Karnataka" and view.facts_used["employees"] == 15
    assert by["fssai"].status == "applies" and by["factories_act"].status == "maybe"


def test_agent_with_no_facts_is_insufficient(conn):
    view = C.ComplianceCheckAgent(conn).assess(_business(conn))
    assert view.status == "insufficient" and view.needs_info >= 8
    assert all(i.question for i in view.items if i.status == "needs_info")


def test_valid_udyam_number_on_file_is_held(conn):
    bid = _business(conn, udyam="UDYAM-KR-03-0012345")
    assert _by_key(C.ComplianceCheckAgent(conn).assess(bid))["udyam"].held == "yes"
    bad = _business(conn, udyam="not-a-number")
    assert _by_key(C.ComplianceCheckAgent(conn).assess(bad))["udyam"].held == "unknown"


def test_udyam_certificate_document_marks_held(conn):
    bid = _business(conn)
    conn.execute("INSERT INTO documents (business_id, filename, path, kind, text, facts) VALUES (%s,%s,%s,%s,%s,%s)",
                 (bid, "udyam.pdf", "x", "udyam_certificate", "t", json.dumps({"udyam": "UDYAM-KR-03-0054321"})))
    conn.commit()
    assert _by_key(C.ComplianceCheckAgent(conn).assess(bid))["udyam"].held == "yes"


def test_form_activity_in_attrs_is_used(conn):
    bid = _business(conn, attrs={"activity": "manufacturing"})
    by = _by_key(C.ComplianceCheckAgent(conn).assess(bid))
    assert by["shops_establishments"].status == "not_applicable"
    assert by["factories_act"].status == "needs_info"   # employees not known


def test_turnover_needs_consent_then_drives_gst(conn):
    bid = _business(conn, attrs={"activity": "service"})
    for m in range(3):
        conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, source)"
                     " VALUES (%s,%s,'in',%s,'sales','manual')", (bid, date.today() - timedelta(days=30 * m + 1), 800_000_000))
    conn.commit()
    assert _by_key(C.ComplianceCheckAgent(conn).assess(bid))["gst"].status == "needs_info"   # no consent: books not read
    conn.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) VALUES (%s,%s,'{bank_statement}',%s,'whatsapp_reply')",
                 (bid, CONSENT_PURPOSE, datetime.now(timezone.utc) + timedelta(days=30)))
    conn.commit()
    gst = _by_key(C.ComplianceCheckAgent(conn).assess(bid))["gst"]
    assert gst.status == "applies"   # Rs 2.4 crore recorded, well above the services line
    assert "thresholds change" in gst.why


def test_name_and_language_do_not_change_the_result(conn):
    attrs = {"activity": "service", "state": "Karnataka"}
    a = _business(conn, name="Lakshmi Tailors", lang="kn", attrs=attrs)
    b = _business(conn, name="Mohammed Ali Garments Works", lang="hi", attrs=attrs)
    for bid in (a, b):
        memory.record_turn(conn, bid, "I run a tailoring unit in Karnataka with 3 workers", "ok", "general", "en")
    ra = C.to_dict(C.ComplianceCheckAgent(conn).assess(a))
    rb = C.to_dict(C.ComplianceCheckAgent(conn).assess(b))
    assert ra == rb
