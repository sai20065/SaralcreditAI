"""
Tests for the server-authoritative marketplace ledger (backend/market_ledger.py):
unlock grants (#7), owner<->bank thread (#6), and DPDP consent/audit/grievance (#9).

Each test points the ledger at a throwaway JSON file so nothing touches the real
demo state.
"""

import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import backend.market_ledger as L  # noqa: E402


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    # Redirect persistence to a temp file for isolation.
    monkeypatch.setattr(L, "_DATA", tmp_path)
    monkeypatch.setattr(L, "_FILE", tmp_path / "ledger.json")
    return L


def test_unlock_is_recorded_and_idempotent(ledger):
    r1 = ledger.record_unlock("bankA", "F1", 500)
    assert r1["ok"] and not r1["already"]
    assert ledger.is_unlocked("bankA", "F1")
    r2 = ledger.record_unlock("bankA", "F1", 500)
    assert r2["ok"] and r2["already"]
    assert len(ledger.list_unlocks("bankA")) == 1
    assert not ledger.is_unlocked("bankB", "F1")


def test_revoke_blocks_unlock_and_reinstate_restores(ledger):
    ledger.revoke("F1")
    assert ledger.is_revoked("F1")
    r = ledger.record_unlock("bankA", "F1", 500)
    assert not r["ok"] and "withdrawn" in r["reason"].lower()
    ledger.reinstate("F1")
    assert not ledger.is_revoked("F1")
    assert ledger.record_unlock("bankA", "F1", 500)["ok"]


def test_revoke_hides_existing_unlock(ledger):
    ledger.record_unlock("bankA", "F1", 500)
    assert ledger.is_unlocked("bankA", "F1")
    ledger.revoke("F1")
    assert not ledger.is_unlocked("bankA", "F1")  # consent withdrawn => no access


def test_question_thread_round_trip(ledger):
    msg = ledger.ask("F1", "bankA", "Share last 2 months statements?")
    assert msg["answer"] is None
    assert ledger.pending_for_owner("F1") == 1
    ans = ledger.answer("F1", msg["id"], "Yes, attached.")
    assert ans["answer"] == "Yes, attached."
    assert ledger.pending_for_owner("F1") == 0
    assert ledger.thread("F1")[0]["answer"] == "Yes, attached."


def test_answer_unknown_question_is_safe(ledger):
    assert "error" in ledger.answer("F1", "nope", "x")


def test_access_log_records_unlock_question_answer(ledger):
    ledger.record_unlock("bankA", "F1", 500)
    m = ledger.ask("F1", "bankA", "q?")
    ledger.answer("F1", m["id"], "a")
    kinds = {e["kind"] for e in ledger.access_log("F1")}
    assert {"unlock", "question", "answer"} <= kinds


def test_grievance_and_notice(ledger):
    g = ledger.add_grievance("F1", "bankA", "Please delete my data.")
    assert g["status"] == "received" and g["officer"] == L.GRIEVANCE_OFFICER["name"]
    notice = ledger.dpdp_notice()
    assert notice["grievance_officer"]["email"].endswith(".example")
    assert len(notice["rights"]) >= 3
    assert "consent" in notice["lawful_basis"].lower()


def test_input_is_length_capped(ledger):
    msg = ledger.ask("F1", "bankA", "x" * 5000)
    assert len(msg["question"]) <= 800
