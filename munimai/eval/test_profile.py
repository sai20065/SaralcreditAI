"""
Tests for backend/agents/profile.py (Layer B of Business Personal Intelligence).

Run (from munimai/):  python -m pytest eval/test_profile.py -v
"""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

from backend.agents.profile import assemble, to_dict
from backend.agents.readiness import CONSENT_PURPOSE
from backend.agents.credit import FAIRNESS_NOTE

load_dotenv()


@pytest.fixture()
def conn():
    c = psycopg.connect(
        host=os.environ["PGHOST"], port=os.environ["PGPORT"],
        dbname=os.environ["PGDATABASE"], user=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"], connect_timeout=20,
    )
    yield c
    c.rollback(); c.close()


@pytest.fixture()
def business(conn):
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, language, attrs) VALUES (%s,%s,%s,%s)"
        " RETURNING id", (phone, "Profile Test Unit", "en", Jsonb({"sector": "tailoring"})),
    ).fetchone()[0]
    conn.commit()
    return bid


def _grant_consent(conn, bid):
    conn.execute(
        "INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via)"
        " VALUES (%s,%s,'{bank_statement}',%s,'simulated')",
        (bid, CONSENT_PURPOSE, datetime.now(timezone.utc) + timedelta(days=30)),
    )
    conn.commit()


def test_thin_business_every_section_is_insufficient_or_labelled(conn, business):
    """A business with almost no data must never crash, and must never silently
    claim more than it knows."""
    p = assemble(conn, business)
    d = to_dict(p)
    assert d["business_id"] == business
    assert d["fairness_note"] == FAIRNESS_NOTE
    assert d["limitation"]
    # financial_health must be insufficient (0 months of ledger)
    assert d["financial_health"].get("band") == "insufficient"
    # behaviour signals must each report their own status, never crash
    for key, sig in d["behaviour"].items():
        assert "status" in sig, f"{key} missing status"


def test_profile_never_emits_a_top_level_score(conn, business):
    """BPI is a container, not a 7th scoring agent -- no top-level `score` field."""
    p = assemble(conn, business)
    d = to_dict(p)
    assert "score" not in d, "BusinessProfile must not emit a competing top-level score"


def test_healthy_business_has_populated_sections(conn, business):
    for i in range(20):
        d1 = date(2026, 1 + (i % 6), 1 + (i % 25))
        conn.execute(
            "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise,"
            " counterparty, category, source) VALUES (%s,%s,'in',%s,%s,'sales','manual')",
            (business, d1, 50000 + i * 1000, f"Buyer {i % 3}"),
        )
    conn.commit()
    _grant_consent(conn, business)
    p = assemble(conn, business)
    d = to_dict(p)
    assert d["financial_health"].get("band") != "insufficient"
    assert d["identity"]["sector"] == "tailoring"


def test_persist_writes_a_snapshot_and_is_idempotent_on_same_content(conn, business):
    assemble(conn, business, persist=True)
    row = conn.execute(
        "SELECT COUNT(*) FROM business_intelligence WHERE business_id=%s", (business,)
    ).fetchone()
    assert row[0] == 1
    # calling again with identical data must not create a second row (same signature)
    assemble(conn, business, persist=True)
    row2 = conn.execute(
        "SELECT COUNT(*) FROM business_intelligence WHERE business_id=%s", (business,)
    ).fetchone()
    assert row2[0] == 1
