"""
The deterministic planner (backend/docgen/plan.py) and the SKILL.md loader. No database, no model.

Run (from munimai/):  python -m pytest eval/test_docgen_plan.py -v
"""

from __future__ import annotations

import shutil
from datetime import date

import pytest

from backend.agents import doc_skills
from backend.agents.application import BANKS, SCHEMES
from backend.docgen import plan as P
from backend.docgen.plan import Clarify, DocRequest, plan

TODAY = date(2026, 12, 3)


def ok(text, **kw) -> DocRequest:
    r = plan(text, today=TODAY, **kw)
    assert isinstance(r, DocRequest), f"{text!r} -> {r}"
    return r


# (text, kind, context subset, fmt)
CASES = [
    ("a receivables report for SBI in Hindi", "receivables_report", {"bank": "State Bank of India", "language": "hi"}, "pdf"),
    ("my scheme eligibility as a Word file", "scheme_eligibility", {}, "docx"),
    ("a note on my GST position", "gst_summary", {}, "pdf"),
    ("GST summary for March as excel", "gst_summary", {"month": "2026-03"}, "xlsx"),
    ("what licences do I need", "compliance_checklist", {}, "pdf"),
    ("send me my compliance checklist in Kannada", "compliance_checklist", {"language": "kn"}, "pdf"),
    ("monthly report for last month", "monthly_report", {"month": "2026-11"}, "pdf"),
    ("business profile as json", "business_profile", {}, "json"),
    ("credit summary for Canara Bank", "credit_summary", {"bank": "Canara Bank"}, "pdf"),
    ("bank-ready pack for Karnataka Bank", "bank_ready_pack", {"bank": "Karnataka Bank"}, "pdf"),
    ("DPR for PMEGP", "dpr", {"scheme": "PMEGP"}, "pdf"),
    ("loan application to Union Bank for 5 lakh over 36 months", "loan_application",
     {"bank": "Union Bank of India", "amount_rupees": 500000, "tenure_months": 36}, "pdf"),
    ("who owes me money, overdue", "receivables_report", {}, "pdf"),
    ("gst report for december 2025 in a spreadsheet", "gst_summary", {"month": "2025-12"}, "xlsx"),
    ("apply for a loan of Rs 2,50,000 at Punjab National Bank", "loan_application",
     {"bank": "Punjab National Bank", "amount_rupees": 250000}, "pdf"),
    # Hindi and Kannada script requests
    ("SBI के लिए बकाया रिपोर्ट", "receivables_report", {"bank": "State Bank of India", "language": "hi"}, "pdf"),
    ("जीएसटी सारांश वर्ड में", "gst_summary", {"language": "hi"}, "docx"),
    ("ಬಾಕಿ ವರದಿ ಕನ್ನಡದಲ್ಲಿ", "receivables_report", {"language": "kn"}, "pdf"),
    ("ಯೋಜನೆ ಅರ್ಹತೆ", "scheme_eligibility", {"language": "kn"}, "pdf"),
]


@pytest.mark.parametrize("text,kind,ctx,fmt", CASES)
def test_planner_examples(text, kind, ctx, fmt):
    r = ok(text)
    assert r.kind == kind and r.fmt == fmt
    for k, v in ctx.items():
        assert r.context.get(k) == v, (text, r.context)
    assert r.echo.startswith("Preparing: ")


def test_there_are_at_least_fifteen_phrasings_including_both_scripts():
    assert len(CASES) >= 15
    assert any("ಬಾಕಿ" in c[0] for c in CASES) and any("बकाया" in c[0] for c in CASES)


def test_echo_line_matches_the_spec_example():
    r = ok("a receivables report for SBI in Hindi")
    assert r.echo == "Preparing: Receivables report for State Bank of India, in Hindi, as PDF"


def test_requires_are_reported_not_guessed():
    r = ok("I want a loan application")
    assert r.kind == "loan_application" and r.missing == ["bank", "amount_rupees", "purpose"]
    assert ok("loan application for SBI of 3 lakh").missing == ["purpose"]


def test_delegated_kind_with_a_format_it_cannot_make_warns():
    r = ok("DPR as excel")
    assert r.fmt == "xlsx" and r.warnings and "PDF" in r.warnings[0]


# ---------------------------------------------------------------- ambiguity and unknowns
@pytest.mark.parametrize("text", ["I need a document", "report", "", "   ", "hello there", "credit summary and gst summary",
                                  "receivables and gst"])
def test_ambiguous_or_unknown_requests_are_a_clarify_never_a_guess(text):
    r = plan(text, today=TODAY)
    assert isinstance(r, Clarify) and r.options and r.message


def test_a_tie_offers_exactly_the_tied_kinds_plus_custom():
    r = plan("credit summary and gst summary", today=TODAY)
    assert r.options == ["Credit summary", "GST summary", "Custom document"]


def test_an_unknown_request_offers_every_kind():
    r = plan("report", today=TODAY)
    assert set(r.kinds) == set(doc_skills.load_all())


# ---------------------------------------------------------------- custom
def test_naming_sections_makes_a_custom_document():
    r = ok("just the receivables and my GST as xlsx")
    assert r.kind == "custom" and r.custom_sections == ["receivables", "gst_summary"] and r.fmt == "xlsx"
    assert r.echo == "Preparing: Custom document with Money owed to you and GST summary (draft), as Excel"


def test_sections_with_no_kind_become_custom_but_a_kind_wins_over_loose_words():
    assert ok("show me my customers and my licences").kind == "custom"
    assert ok("a receivables report with gst").kind == "receivables_report"


def test_every_section_keyword_table_entry_names_a_real_section():
    from backend.docgen.sections import SECTIONS
    assert set(P.SECTION_KEYWORDS) <= set(SECTIONS) and set(P.SECTION_TITLES) == set(SECTIONS)


# ---------------------------------------------------------------- vocabulary
def test_every_bank_and_scheme_alias_resolves_to_a_known_name():
    assert set(P._BANK_ALIASES.values()) <= set(BANKS)
    known = set(SCHEMES) | {"MUDRA", "PM Vishwakarma", "Startup India"}
    assert set(P._SCHEME_ALIASES.values()) <= known


@pytest.mark.parametrize("text,bank", [("sbi", "State Bank of India"), ("Karnataka Gramin Bank", "Karnataka Gramin Bank"),
                                       ("karnataka bank", "Karnataka Bank"), ("pnb", "Punjab National Bank"),
                                       ("bank of baroda", "Bank of Baroda")])
def test_bank_aliases(text, bank):
    ctx, _ = P.extract_context(f"for {text}", TODAY)
    assert ctx["bank"] == bank


@pytest.mark.parametrize("text,month", [("for March", "2026-03"), ("for december", "2026-12"), ("in Jan 2025", "2025-01"),
                                        ("last month", "2026-11"), ("this month", "2026-12"), ("for May 2026", "2026-05")])
def test_months(text, month):
    ctx, _ = P.extract_context(text, TODAY)
    assert ctx["month"] == month


def test_may_the_verb_is_not_may_the_month():
    assert "month" not in P.extract_context("may I get my report", TODAY)[0]


@pytest.mark.parametrize("text,amount", [("5 lakh", 500000), ("Rs 2,50,000", 250000), ("₹3.5 lakh", 350000),
                                         ("1 crore", 10_000_000), ("10k", 10_000)])
def test_amounts(text, amount):
    assert P.extract_context(f"loan of {text}", TODAY)[0]["amount_rupees"] == amount


def test_a_year_or_a_tenure_is_not_an_amount():
    ctx, _ = P.extract_context("for 2026 over 36 months", TODAY)
    assert "amount_rupees" not in ctx and ctx["tenure_months"] == 36


def test_context_is_limited_to_what_the_kind_accepts():
    assert "bank" not in ok("compliance checklist for SBI").context          # that kind has no bank key
    assert ok("compliance checklist for SBI in Hindi").context == {"language": "hi"}


def test_scheme_aliases():
    assert P.extract_context("under MUDRA Kishore", TODAY)[0]["scheme"] == "MUDRA Kishore"
    assert P.extract_context("PM SVANidhi", TODAY)[0]["scheme"] == "PM SVANidhi"
    assert P.extract_context("stand-up india", TODAY)[0]["scheme"] == "Stand-Up India"


# ---------------------------------------------------------------- the skill files are the single source of truth
def test_every_skill_parses_and_names_known_sections():
    from backend.docgen.sections import SECTIONS
    skills = doc_skills.load_all()
    assert set(skills) == {"business_profile", "credit_summary", "scheme_eligibility", "compliance_checklist", "receivables_report",
                           "gst_summary", "monthly_report", "bank_ready_pack", "loan_application", "dpr", "loan_pack", "readiness_roadmap", "custom"}
    for k, s in skills.items():
        assert s.title and s.description and s.body and s.triggers, k
        assert set(s.sections) <= set(SECTIONS), k
        assert bool(s.sections) != bool(s.delegate or k == "custom"), k          # a kind is sections XOR delegated (custom picks its own)
        if s.delegate:
            assert s.formats == ("pdf",)
    assert {s.delegate for s in skills.values()} == {"", "dossier", "application", "dpr"}


def test_editing_a_trigger_in_a_skill_file_changes_the_planner(tmp_path):
    root = tmp_path / "skills"
    shutil.copytree(doc_skills.SKILLS_DIR, root, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    assert isinstance(plan("khata statement please", root, TODAY), Clarify)
    f = root / "receivables_report" / "SKILL.md"
    f.write_text(f.read_text(encoding="utf-8").replace("triggers: ", "triggers: khata statement, ", 1), encoding="utf-8")
    assert plan("khata statement please", root, TODAY).kind == "receivables_report"


def test_loader_rejects_a_bad_skill_file_naming_the_problem():
    with pytest.raises(ValueError, match="frontmatter"):
        doc_skills.parse("no frontmatter here", "x")
    with pytest.raises(ValueError, match="audience"):
        doc_skills.parse("---\nname: x\naudience: nobody\n---\nbody", "x")
    with pytest.raises(ValueError, match="only offer pdf"):
        doc_skills.parse("---\nname: x\ndelegate: dpr\nformats: pdf, docx\n---\nbody", "x")
    with pytest.raises(ValueError, match="key: value"):
        doc_skills.parse("---\nname x\n---\nbody", "x")
