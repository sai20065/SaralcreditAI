"""
The two local agents (no paid API): the Clause Fact Extractor's verbatim gate and the Translation Checker.
Fixture pairs are real Bhashini translations, saved so the checks run offline except the one embedding test.
Run (from munimai/):  python -m pytest eval/test_local_agents.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import embed_client
from backend.agents import clause_facts as cf
from backend.agents import translation_check as tc
from backend.agents import lyzr_advisors as adv

CLAUSE = "Loans of ₹10 lakh to ₹1 Crore. Repayment 3 years. A fee of 0.37% applies. No collateral security is required."
PAIRS = json.loads((Path(__file__).parent / "fixtures_translation_pairs.json").read_text(encoding="utf-8"))


# ---- Clause Fact Extractor: only word-for-word quotes that look like their label ------------------------------------------
def test_a_value_not_in_the_clause_is_dropped():
    assert cf.keep_verbatim({"limit": "₹50 lakh"}, CLAUSE) == {}


def test_a_real_quote_with_the_right_shape_is_kept():
    out = cf.keep_verbatim({"limit": "₹10 lakh to ₹1 Crore", "fee": "0.37%", "collateral": "No collateral security is required"}, CLAUSE)
    assert set(out) == {"limit", "fee", "collateral"}


def test_a_real_quote_under_the_wrong_label_is_dropped():
    assert "limit" not in cf.keep_verbatim({"limit": "3 years"}, CLAUSE)          # a tenure is not a limit
    assert "fee" not in cf.keep_verbatim({"fee": "Repayment 3 years"}, CLAUSE)


def test_vague_values_are_dropped():
    assert cf.keep_verbatim({"fee": "applicable fee", "who": "CGTMSE"}, "The applicable fee is set by CGTMSE.") == {}


def test_matching_ignores_case_spacing_and_line_breaks():
    assert cf.keep_verbatim({"collateral": "no  collateral\nsecurity is required"}, CLAUSE) == {"collateral": "no collateral security is required"}


def test_non_string_and_oversized_values_are_dropped():
    assert cf.keep_verbatim({"limit": 100000, "fee": "0.37% " * 40}, CLAUSE) == {}


# ---- Translation Checker ------------------------------------------------------------------------------------------------
def test_native_digits_count_as_the_same_number():
    assert tc.missing_numbers("The limit is Rs 50,000.", "सीमा ५०,००० रुपये है।") == []
    assert tc.missing_numbers("The limit is Rs 50,000.", "ಮಿತಿ ೫೦,೦೦೦ ರೂಪಾಯಿ.") == []


def test_lakh_written_out_still_matches():
    assert tc.missing_numbers("up to Rs 5 lakh", "5,00,000 रुपये तक".replace("5,00,000", "500000")) == []
    assert tc.missing_numbers("up to Rs 5 lakh", "५ लाख रुपये तक") == []


def test_a_changed_number_is_caught():
    assert tc.missing_numbers("up to Rs 5 lakh", "15 लाख रुपये तक") == [5.0]


def test_sources_tail_is_not_checked():
    assert tc.missing_numbers("Answer. (Sources: a.1, b.22)", "उत्तर।") == []


@pytest.mark.parametrize("pair", PAIRS, ids=[f"{p['lang']}-{i % 12}" for i, p in enumerate(PAIRS)])
def test_real_bhashini_translations_never_raise_a_number_alarm(pair):
    assert tc.missing_numbers(pair["en"], pair["local"]) == []


def test_meaning_check_separates_right_from_wrong_translations():
    if not embed_client.available():
        pytest.skip("embedding service is not reachable")
    right = tc.check(PAIRS[0]["en"], PAIRS[0]["local"])
    wrong = tc.check(PAIRS[0]["en"], PAIRS[3]["local"])      # a different answer (Udyam registration)
    assert right.ok and right.similarity >= tc.THRESHOLD
    assert not wrong.ok and "meaning_drift" in wrong.reasons


def test_without_the_embedding_service_only_numbers_are_checked(monkeypatch):
    monkeypatch.setattr(tc.embed_client, "embed", lambda texts, **k: None)
    res = tc.check("Up to Rs 5 lakh.", "15 लाख तक।")
    assert not res.ok and res.reasons == ["number_missing"] and res.meaning_checked is False


# ---- advisor text hygiene ------------------------------------------------------------------------------------------------
def test_fact_tags_are_removed_from_owner_text():
    assert "F3" not in adv._untag("The books (F3, F4) show one customer at 45 percent.")
    assert "_" not in adv._untag("status is verified_no_findings")


def test_catch_all_papers_are_refused():
    clauses = {1: (1, "A", "a.1", "Submit the project report and any other applicable document.")}
    out = adv._gate_docs([{"document": "Any other applicable document", "why": "", "clause_id": 1},
                          {"document": "Project report", "why": "", "clause_id": 1}], clauses)
    assert [d["document"] for d in out] == ["Project report"]


def test_a_quote_filed_under_a_label_the_clause_does_not_support_is_dropped():
    clause = "The applicable fee rate for a guarantee coverage of ₹10 lakh would be 0.34%. Standard Rate (SR) 0.37% applies to all."
    out = cf.keep_verbatim({"fee": "0.34%", "interest": "0.37%"}, clause)
    assert out == {"fee": "0.34%"}                      # "0.37%" is a rate, but nothing near it says "interest"


def test_citations_carry_extracted_facts():
    import os
    import psycopg
    from backend import gateway as gw
    conn = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                           user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    try:
        row = conn.execute("SELECT clause_id FROM clause_facts WHERE facts <> '{}'::jsonb LIMIT 1").fetchone()
        if not row:
            pytest.skip("no extracted facts in this database yet")
        cite = gw._citations(conn, [row[0]])[0]
        assert cite["facts"] and all({"label", "value"} <= set(f) for f in cite["facts"])
    finally:
        conn.rollback()
        conn.close()
