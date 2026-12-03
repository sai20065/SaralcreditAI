"""
Router: the intents added for receivables, compliance checks, DPRs and generated documents,
and proof that the phrasings other tests rely on still route as before. No database, no model.
Run (from munimai/):  python -m pytest eval/test_router_new_intents.py -v
"""

from __future__ import annotations

import pytest

from backend.router import classify


@pytest.mark.parametrize("q,intent", [
    ("Draft a DPR for PMEGP", "dpr"),
    ("I need a detailed project report", "dpr"),
    ("Generate a receivables report for SBI", "document"),
    ("give me my business profile as a word file", "document"),
    ("prepare a compliance checklist as excel", "document"),
    ("I want documentation of my credit summary", "document"),
    ("write a note on my GST position", "document"),
    ("send me a summary of my schemes as docx", "document"),
    ("who owes me money", "receivables"),
    ("which customers are overdue", "receivables"),
    ("what is my DSO", "receivables"),
    ("show my receivables", "receivables"),
    ("unpaid invoices", "receivables"),
    ("what registrations do I need", "compliance_check"),
    ("do I need an FSSAI licence", "compliance_check"),
    ("compliance checklist for my unit", "compliance_check"),
    ("do I need pollution consent", "compliance_check"),
])
def test_new_intents(q, intent):
    assert classify(q) == intent


@pytest.mark.parametrize("q,intent", [
    ("save this answer as a pdf", "export"),
    ("give me this reply as an image", "export"),
    ("prepare my bank file", "dossier"),
    ("pdf of my documents", "dossier"),
    ("draft my loan application", "application"),
    ("What do I need to do to qualify?", "fit"),
    ("Can I get a MUDRA loan?", "eligibility"),
    ("Does Telangana have an MSME incentive for women?", "eligibility"),
    ("What should I do next?", "journey"),
    ("what documents do I need", "documents"),
    ("How ready are my accounts for a bank loan?", "readiness"),
    ("write a summary of the MUDRA scheme", "eligibility"),
])
def test_existing_phrasings_keep_their_intent(q, intent):
    assert classify(q) == intent


@pytest.mark.parametrize("q", [
    "What is TReDS?",
    "how can I get money early against my unpaid invoices",
    "my buyer is not paying, can I discount my invoice",
    "tell me about invoice discounting",
    "can I do factoring for my receivables",
    "I want cash against my pending bills",
    "how do I get paid faster",
])
def test_raising_cash_against_invoices_goes_to_the_cited_scheme_path(q):
    assert classify(q) == "eligibility"


@pytest.mark.parametrize("q", ["who owes me money", "unpaid invoices", "which customers are overdue", "show my receivables",
                               "customers are paying late", "pending payments from buyers"])
def test_asking_who_owes_money_is_still_receivables(q):
    assert classify(q) == "receivables"
