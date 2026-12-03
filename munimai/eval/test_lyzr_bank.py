"""
The gate on the Lyzr bank summary. Lyzr is faked; no credits. Needs the live database.
Run (from munimai/):  python -m pytest eval/test_lyzr_bank.py -v
"""

from __future__ import annotations

import pymupdf
import pytest

from backend import bank_view, proof, schema_ext
from backend.agents import lyzr_bank as bank
from backend.trace import Trace

from eval.test_bank_view import _entry, _pdf
from eval.test_verifier import business, conn  # noqa: F401  (fixtures)


@pytest.fixture()
def setup(conn, business):
    schema_ext.ensure(conn)
    conn.execute("""UPDATE businesses SET attrs='{"activity":"service","loan_amount":200000}' WHERE id=%s""",
                 (business,))
    conn.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) VALUES "
                 "(%s,'loan_eligibility_assessment','{ledger}', now() + interval '1 day','simulated')", (business,))
    _entry(conn, business, "in", 48_000_00, "voice")
    seal = proof.create_seal(conn, business, "bank_file")
    report = bank_view.build_report(conn, business, seal.token)
    payload, numbers, allowed = bank.facts(conn, report)
    scheme = next(s for s in payload["schemes"] if s["code"] == "MUDRA")
    return business, report, numbers, allowed, scheme["clauses"][0]


def _gate(conn, setup, note="", schemes=()):
    bid, report, numbers, allowed, _ = setup
    return bank.gate(conn, bid, report, bank.BankNote(cover_note=note, schemes=list(schemes)),
                     numbers, allowed, Trace(business_id=bid))


def test_a_true_note_and_a_quoted_clause_pass(conn, setup):
    clause = setup[4]
    got = _gate(conn, setup, "Money in during November 2026 was Rs 48000.",
                [bank.SchemeNote(code="MUDRA", explanation=clause["text"], clause_ids=[clause["clause_id"]])])
    assert got["note"].startswith("Money in") and "MUDRA" in got["schemes"]
    assert "1 of 1 entries were told by the owner" in got["caveats"]


@pytest.mark.parametrize("note", [
    "Money in during November 2026 was Rs 99999.",
    "Money in was Rs 48000 and the bank should approve the loan.",
    "The business has stable income of Rs 48000.",
])
def test_invented_figures_and_judgements_are_dropped(conn, setup, note):
    assert _gate(conn, setup, note) is None


def test_a_clause_from_elsewhere_or_a_changed_amount_is_dropped(conn, setup):
    clause = setup[4]
    foreign = bank.SchemeNote(code="MUDRA", explanation=clause["text"], clause_ids=[999_999_999])
    changed = bank.SchemeNote(code="MUDRA", explanation="MUDRA loans go up to Rs 5 crore.",
                              clause_ids=[clause["clause_id"]])
    unknown = bank.SchemeNote(code="NOT_A_SCHEME", explanation=clause["text"], clause_ids=[clause["clause_id"]])
    assert _gate(conn, setup, schemes=[foreign, changed, unknown]) is None


def test_other_businesses_never_reach_lyzr(conn, setup, monkeypatch):
    bid, report = setup[0], setup[1]
    monkeypatch.setattr(bank, "_call_lyzr", lambda payload: pytest.fail("sent to Lyzr"))
    assert bank.summarise(conn, bid, report, Trace(business_id=bid)) is None


def test_the_note_is_inside_the_sealed_pdf(conn, setup):
    bid = setup[0]
    ai = {"note": "SEALED-NOTE-MARKER <b>", "caveats": "c", "schemes": {}}
    link = bank_view.create_link(conn, bid, _pdf, lambda report: ai)
    got = bank_view.open_link(conn, link["url"].rsplit("/", 1)[1], "page", "", "")
    with pymupdf.open(stream=got["pdf"], filetype="pdf") as doc:
        assert "SEALED-NOTE-MARKER" in "".join(page.get_text() for page in doc)
    assert proof.pdf_matches(conn, got["seal_token"], got["pdf"])
    page = bank_view.render(got, "t", proof.verify(conn, got["seal_token"]))
    assert "AI-written summary" in page and "SEALED-NOTE-MARKER &lt;b&gt;" in page


def test_reply_is_read_even_with_text_around_the_json():
    raw = 'Here it is:\n```json\n{"cover_note": "a", "schemes": []}\n```'
    assert bank.parse(raw).cover_note == "a"
    with pytest.raises(ValueError):
        bank.parse("I cannot do that.")
