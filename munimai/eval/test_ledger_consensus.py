"""
The ledger agent with LEDGER_CONSENSUS_N on: disagreement between reads sends
the entry to the owner, agreement does not, and the default stays one call.

Run (from munimai/):  python -m pytest eval/test_ledger_consensus.py -v
"""

from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from dotenv import load_dotenv

from backend.agents.ledger import LedgerAgent

load_dotenv()


class _FakeLLM:
    def __init__(self, amounts):
        self.amounts, self.calls = amounts, 0

    def json_call(self, *a, **k):
        amount = self.amounts[self.calls % len(self.amounts)]
        self.calls += 1
        return {"date": "2026-11-01", "seller_name": "Acme Textiles", "buyer_name": "Meera Tailors",
                "amount_rupees": amount, "category": "fabric", "gst_rate_percent": 5}


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    yield c
    c.rollback()
    c.close()


@pytest.fixture()
def business(conn):
    bid = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name) VALUES (%s,%s) RETURNING id",
                       (f"+9199{uuid.uuid4().int % 100_000_000:08d}", "Meera Tailors")).fetchone()[0]
    conn.commit()
    return bid


def test_default_is_still_a_single_call(conn, business, monkeypatch):
    monkeypatch.delenv("LEDGER_CONSENSUS_N", raising=False)
    llm = _FakeLLM([500])
    entry = LedgerAgent(conn, llm).from_text(business, "bill")
    assert llm.calls == 1 and not entry.needs_review


def test_agreeing_reads_are_accepted(conn, business, monkeypatch):
    monkeypatch.setenv("LEDGER_CONSENSUS_N", "4")
    llm = _FakeLLM([500])
    entry = LedgerAgent(conn, llm).from_text(business, "bill")
    assert llm.calls == 4 and not entry.needs_review
    assert entry.amount_paise == 50000 and entry.direction == "out"


def test_differing_reads_go_to_review_with_a_read_value_kept(conn, business, monkeypatch):
    monkeypatch.setenv("LEDGER_CONSENSUS_N", "4")
    entry = LedgerAgent(conn, _FakeLLM([500, 500, 500, 5000])).from_text(business, "bill")
    assert entry.needs_review and "disagreed" in entry.review_reason
    assert entry.amount_paise == 50000
