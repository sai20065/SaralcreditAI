"""
The two new Lyzr agents: the chart-picker and the document reviewer (backend/agents/lyzr_chartpicker.py, lyzr_reviewer.py).

Lyzr is faked, no credits are spent, no database or network is used. What is proved: the code gates everything an agent says, a bad
or unreachable agent leaves the document exactly as it was, and the reviewer can only add warnings.

Run (from munimai/):  python -m pytest eval/test_lyzr_review_charts.py -v
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from backend.agents import lyzr_chartpicker as cp
from backend.agents import lyzr_reviewer as rv
from backend.agents.lyzr_skills import AGENT_SKILLS, NOT_YET_IN_LYZR, compose
from backend.docgen.ir import Doc, Figure, FigureRow, Note, Para, Section, Table, Cell


# ------------------------------------------------------------------------------------------------ chart-picker
def opp(section="sales", types=("line_chart", "sparkline"), data=None, reason="monthly sales"):
    return SimpleNamespace(section_key=section, chart_types_possible=list(types), data=data or {"values": [1, 2, 3, 4]}, reason=reason)


OPPS = [opp(), opp("customers", ("donut", "h_bars"), {"items": [("A", 5), ("B", 3)]}), opp("dso", ("gauge", "bullet"), {"value": 41})]


def test_the_agent_is_shown_the_shape_of_the_data_never_a_figure():
    prompt = cp.build_prompt(OPPS, "bank")
    assert "line_chart" in prompt and '"points": 4' in prompt and "bank" in prompt
    assert "41" not in prompt.replace('"points": 1', "") and "[1, 2, 3, 4]" not in prompt


def test_the_gate_drops_unoffered_types_bad_indexes_repeats_and_blanks_numeric_captions():
    picks = [cp.ChartPick(idx=0, chart_type="line_chart", caption="Sales rose 12% over the year"),
             cp.ChartPick(idx=0, chart_type="sparkline", caption="second chart for the same data"),
             cp.ChartPick(idx=1, chart_type="radar", caption="not offered for this data"),
             cp.ChartPick(idx=9, chart_type="donut", caption="no such opportunity"),
             cp.ChartPick(idx=2, chart_type="bullet", caption="Collection speed against a target")]
    kept = cp.gate(picks, OPPS)
    assert [(p.idx, p.chart_type) for p in kept] == [(0, "line_chart"), (2, "bullet")]
    assert kept[0].caption == "" and kept[1].caption == "Collection speed against a target"


def test_the_gate_caps_the_number_of_charts():
    many = [opp(f"s{i}") for i in range(12)]
    picks = [cp.ChartPick(idx=i, chart_type="sparkline") for i in range(12)]
    assert len(cp.gate(picks, many, 5)) == 5


def test_a_plain_text_or_broken_reply_gives_no_picks():
    assert cp.parse("I think a pie chart would be nice") == [] and cp.parse('{"selections": "x"}') == []
    assert len(cp.parse('Sure: {"selections": [{"idx": 1, "chart_type": "donut", "caption": "Customer share"}]}')) == 1


class FakeLocal:
    def __init__(self, reply):
        self.reply = reply

    def json_call(self, system, user, **kw):
        return self.reply


def test_the_local_model_is_used_when_lyzr_is_off_and_none_means_use_the_fixed_rules(monkeypatch):
    monkeypatch.delenv("LYZR_CHARTS", raising=False)
    good = FakeLocal({"selections": [{"idx": 1, "chart_type": "donut", "caption": "Customer share"}]})
    assert [(p.idx, p.chart_type) for p in cp.pick(None, None, OPPS, local=good)] == [(1, "donut")]
    assert cp.pick(None, None, OPPS, local=FakeLocal({"selections": [{"idx": 1, "chart_type": "radar"}]})) is None
    assert cp.pick(None, None, OPPS, local=None) is None and cp.pick(None, None, [], local=good) == []


def test_lyzr_is_asked_first_for_a_made_up_business_and_a_failure_falls_through_to_the_local_model(monkeypatch):
    monkeypatch.setenv("LYZR_CHARTS", "1")
    monkeypatch.setattr(cp, "may_send", lambda conn, bid: True)
    calls = []

    def lyzr(prompt):
        calls.append(prompt)
        return json.dumps({"selections": [{"idx": 2, "chart_type": "gauge", "caption": "Collection speed"}]})

    monkeypatch.setattr(cp, "_call_lyzr", lyzr)
    assert [(p.idx, p.chart_type) for p in cp.pick(object(), 1, OPPS, local=FakeLocal({}))] == [(2, "gauge")] and len(calls) == 1

    monkeypatch.setattr(cp, "_call_lyzr", lambda p: (_ for _ in ()).throw(TimeoutError()))
    local = FakeLocal({"selections": [{"idx": 0, "chart_type": "sparkline"}]})
    assert [(p.idx, p.chart_type) for p in cp.pick(object(), 1, OPPS, local=local)] == [(0, "sparkline")]


def test_a_real_business_is_never_sent_to_lyzr(monkeypatch):
    monkeypatch.setenv("LYZR_CHARTS", "1")
    monkeypatch.setattr(cp, "may_send", lambda conn, bid: False)
    monkeypatch.setattr(cp, "_call_lyzr", lambda p: pytest.fail("a real business reached Lyzr"))
    assert cp.pick(object(), 1, OPPS, local=None) is None


# ------------------------------------------------------------------------------------------------ reviewer
CLAUSES = [rv.Clause(11, "eligibility.loan_amount", "MUDRA_KISHORE", "Loans above Rs 50,000 and up to Rs 5,00,000."),
           rv.Clause(12, "eligibility.collateral", "MUDRA_KISHORE", "No collateral is required for these loans.")]


def make_doc() -> Doc:
    s = Section("scheme_eligibility", "Scheme eligibility", blocks=[
        Para("MUDRA Kishore lends up to Rs 5,00,000 and needs a guarantor."),
        FigureRow([Figure("Loan wanted", "Rs 4,00,000")]),
        Table(["Scheme", "Result"], [[Cell("MUDRA Kishore"), Cell("Likely fits")]])])
    return Doc(kind="scheme_eligibility", title="Scheme eligibility", business_name="Unit", generated_on="2026-12-05",
               audience="bank", sections=[s, Section("assumptions", "Assumptions", blocks=[Note("None.")])])


def warn(section="scheme_eligibility", issue="The document says a guarantor is needed, but the clause says no collateral is required.",
         clause_id=12, severity="note"):
    return rv.ReviewWarning(section=section, issue=issue, clause_id=clause_id, severity=severity)


def test_a_grounded_warning_survives_the_gate():
    assert [w.clause_id for w in rv.gate([warn()], make_doc(), CLAUSES)] == [12]


def test_the_gate_drops_invented_clauses_unknown_sections_missing_citations_and_invented_numbers():
    doc = make_doc()
    bad = [warn(clause_id=999), warn(clause_id=None), warn(section="nowhere"), warn(issue=""),
           warn(issue="The clause caps loans at Rs 9,99,999, which the document ignores.")]
    assert rv.gate(bad, doc, CLAUSES) == []
    assert len(rv.gate([warn(issue="The document says up to Rs 5,00,000, matching clause 11's upper limit.", clause_id=11)], doc, CLAUSES)) == 1


@pytest.mark.parametrize("said", ["This document looks good.", "It is safe to submit to the bank.", "You are eligible for the loan.",
                                  "Approved against the clause.", "The bank will be sanctioning this.", "No issues found."])
def test_approval_promise_and_decision_wording_is_dropped(said):
    assert rv.gate([warn(issue=said)], make_doc(), CLAUSES) == []


def test_duplicates_are_removed_and_the_count_is_capped():
    doc = make_doc()
    assert len(rv.gate([warn(), warn()], doc, CLAUSES)) == 1
    many = [warn(issue=f"Point {chr(97 + i)} differs from the clause text.") for i in range(20)]
    assert len(rv.gate(many, doc, CLAUSES)) == rv.MAX_WARNINGS


def test_kept_warnings_are_only_added_as_notes_and_everything_else_is_unchanged():
    doc = make_doc()
    before = json.dumps(doc.to_dict(), sort_keys=True)
    rv.apply(doc, [warn(severity="critical")], CLAUSES)
    after = doc.to_dict()
    assert len(doc.sections[0].blocks) == 4 and isinstance(doc.sections[0].blocks[-1], Note)
    note = doc.sections[0].blocks[-1]
    assert note.kind == "warning" and "AI-written" in note.text and "MUDRA_KISHORE" in note.text and "Reviewer warning" in note.text
    after["sections"][0]["blocks"].pop()
    assert json.dumps(after, sort_keys=True) == before


def test_review_adds_what_passes_and_counts_what_was_dropped(monkeypatch):
    monkeypatch.setattr(rv, "clauses_for", lambda conn, doc: CLAUSES)
    doc = make_doc()
    reply = json.dumps({"warnings": [warn().model_dump(), warn(clause_id=999).model_dump(), warn(issue="Looks good overall.").model_dump()]})
    out = rv.review(None, 1, doc, ask=lambda prompt: reply)
    assert out == {"added": 1, "dropped": 2, "clauses": 2}


def test_an_unreachable_agent_or_a_document_with_no_clauses_leaves_the_document_alone(monkeypatch):
    doc = make_doc()
    before = json.dumps(doc.to_dict(), sort_keys=True)
    monkeypatch.setattr(rv, "clauses_for", lambda conn, d: CLAUSES)
    assert "skipped" in rv.review(None, 1, doc, ask=lambda p: (_ for _ in ()).throw(TimeoutError()))
    monkeypatch.setattr(rv, "clauses_for", lambda conn, d: [])
    assert "skipped" in rv.review(None, 1, doc, ask=lambda p: "{}")
    assert json.dumps(doc.to_dict(), sort_keys=True) == before


def test_review_is_off_by_default_and_never_sends_a_real_business(monkeypatch):
    monkeypatch.delenv("LYZR_REVIEW", raising=False)
    assert rv.review(None, 1, make_doc()) == {"skipped": "LYZR_REVIEW is not set"}
    monkeypatch.setenv("LYZR_REVIEW", "1")
    monkeypatch.setattr(rv, "may_send", lambda conn, bid: False)
    assert "made-up" in rv.review(None, 1, make_doc())["skipped"]


def test_the_prompt_masks_identity_numbers_and_lists_each_clause_with_its_id():
    doc = make_doc()
    doc.sections[0].blocks.append(Para("Aadhaar 2345 6789 0123 was read from the upload."))
    prompt = rv.build_prompt(doc, CLAUSES)
    assert "2345 6789 0123" not in prompt and "clause 12 (MUDRA_KISHORE / eligibility.collateral)" in prompt and "[section assumptions]" in prompt


# ------------------------------------------------------------------------------------------------ instructions
def test_the_two_agents_have_their_rules_and_are_in_the_lyzr_sync():
    assert {"chart-picker", "doc-reviewer"} <= set(AGENT_SKILLS) and not {"chart-picker", "doc-reviewer"} & set(NOT_YET_IN_LYZR)
    assert "never see the figures" in compose("chart-picker") and "never approve" in compose("doc-reviewer")
    assert "clause_id" in compose("doc-reviewer")
