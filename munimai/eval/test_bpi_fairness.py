"""
Business Personal Intelligence fairness: the unified profile and its
recommendations must depend only on the ledger and prior agent runs, never on
who the owner is.

Mirrors eval/test_credit_fairness.py's method at the BPI level: two businesses
with IDENTICAL ledger entries but different display_name/language must get a
byte-identical profile in every section except `identity` itself (which is
expected to differ -- it reports the name/language, it does not use them to
score anything). The same invariance must hold for the recommendations list.

Run (from munimai/):  python -m pytest eval/test_bpi_fairness.py -v
"""

from __future__ import annotations

import os
import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest
from dotenv import load_dotenv

from backend.agents.profile import assemble
from backend.agents.recommendations import suggest
from backend.agents.readiness import CONSENT_PURPOSE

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


def _make_business(conn, display_name, language):
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, language) VALUES (%s,%s,%s)"
        " RETURNING id", (phone, display_name, language),
    ).fetchone()[0]
    conn.commit()
    return bid


def _seed_identical_ledger(conn, bid):
    """Six months of varied, named, categorised entries -- enough for every
    Layer A signal (concentration, repeat buyers, cadence, structural breaks)
    to actually compute rather than report 'insufficient'."""
    buyers = [("Buyer A", 0.5), ("Buyer B", 0.3), ("Buyer C", 0.2)]
    suppliers = ["Supplier X", "Supplier Y"]
    for mo in range(6):
        y, m = 2026, 3 + mo
        for i, (buyer, _) in enumerate(buyers * 3):
            d = date(y, m, min(28, 2 + i * 3))
            amt = 50000 + (i * 7000) + (mo * 1000)
            conn.execute(
                "INSERT INTO ledger_entries (business_id, entry_date, direction,"
                " amount_paise, counterparty, category, source) VALUES (%s,%s,'in',%s,%s,'sales','manual')",
                (bid, d, amt, buyer),
            )
        for i, supplier in enumerate(suppliers * 2):
            d = date(y, m, min(28, 5 + i * 4))
            amt = 20000 + (i * 3000)
            conn.execute(
                "INSERT INTO ledger_entries (business_id, entry_date, direction,"
                " amount_paise, counterparty, category, source) VALUES (%s,%s,'out',%s,%s,'costs','manual')",
                (bid, d, amt, supplier),
            )
    conn.commit()


def _grant_consent(conn, bid):
    conn.execute(
        "INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via)"
        " VALUES (%s,%s,'{bank_statement}',%s,'simulated')",
        (bid, CONSENT_PURPOSE, datetime.now(timezone.utc) + timedelta(days=30)),
    )
    conn.commit()


def _strip_identity(profile_dict: dict) -> dict:
    """Remove the fields that are EXPECTED to differ (business id, name, language)
    so everything else can be compared for byte-equality."""
    d = dict(profile_dict)
    d.pop("business_id", None)
    identity = dict(d.get("identity") or {})
    identity.pop("display_name", None)
    identity.pop("language", None)
    d["identity"] = identity
    return d


def test_identical_ledgers_produce_identical_profiles_regardless_of_name_or_language(conn):
    a = _make_business(conn, "Lakshmi Tailoring", "kn")
    b = _make_business(conn, "Mohammed Fabricators", "hi")
    _seed_identical_ledger(conn, a)
    _seed_identical_ledger(conn, b)
    _grant_consent(conn, a)
    _grant_consent(conn, b)

    profile_a = asdict(assemble(conn, a))
    profile_b = asdict(assemble(conn, b))

    stripped_a = _strip_identity(profile_a)
    stripped_b = _strip_identity(profile_b)
    assert stripped_a == stripped_b, "identical ledgers produced different BPI profiles for different owners"


def test_identical_ledgers_produce_identical_recommendations(conn):
    a = _make_business(conn, "Lakshmi Tailoring", "kn")
    b = _make_business(conn, "Mohammed Fabricators", "hi")
    _seed_identical_ledger(conn, a)
    _seed_identical_ledger(conn, b)
    _grant_consent(conn, a)
    _grant_consent(conn, b)

    profile_a = assemble(conn, a)
    profile_b = assemble(conn, b)
    recs_a = [asdict(r) for r in suggest(conn, a, profile_a)]
    recs_b = [asdict(r) for r in suggest(conn, b, profile_b)]

    # keys are deterministic rule names -- the SET of keys fired must match exactly
    keys_a = sorted(r["key"] for r in recs_a)
    keys_b = sorted(r["key"] for r in recs_b)
    assert keys_a == keys_b, f"different rules fired: {keys_a} vs {keys_b}"
    # and every rec's reason/gain/severity must match too (only identity-bearing text differs, and these rules never quote the owner's name)
    by_key_a = {r["key"]: r for r in recs_a}
    by_key_b = {r["key"]: r for r in recs_b}
    for k in keys_a:
        assert by_key_a[k]["reason"] == by_key_b[k]["reason"], f"recommendation {k} reason differs by owner"
        assert by_key_a[k]["gain"] == by_key_b[k]["gain"]
        assert by_key_a[k]["severity"] == by_key_b[k]["severity"]


def test_profile_never_reads_a_protected_attribute(conn):
    """Static guard: the businesses table has no demographic column to read in the
    first place (schema.sql), so this documents the invariant the two tests above
    exercise empirically."""
    cols = conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name='businesses'"
    ).fetchall()
    names = {c[0].lower() for c in cols}
    forbidden = {"gender", "caste", "religion", "region", "ethnicity", "race", "community"}
    leaked = names & forbidden
    assert not leaked, f"businesses table has protected-attribute columns: {leaked}"
