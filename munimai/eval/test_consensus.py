"""
Tests for backend/agents/consensus.py -- self-consistency sampling and
statistical arbitration.

Deterministic -- a FakeLLM cycles through a fixed list of candidate payloads,
so these tests never touch a real model. They cover identical reads (agree),
a single slightly different amount (disagree, and no average is recorded),
wildly different reads (disagree), too few reads (insufficient), and that the
amount kept is always one that was actually read.

Run (from munimai/):  python -m pytest eval/test_consensus.py -v
"""

from __future__ import annotations

from backend.agents import consensus as C


class _FakeLLM:
    """Returns payloads from a fixed list, one per json_call, cycling if called more times than len(payloads)."""
    def __init__(self, payloads: list[dict]):
        self.payloads = payloads
        self.i = 0

    def json_call(self, *a, **k):
        p = self.payloads[self.i % len(self.payloads)]
        self.i += 1
        return p

    def health(self):
        return True


FIELDS = {"amount_rupees": "numeric", "seller_name": "categorical"}


def test_identical_candidates_agree_on_both_fields():
    llm = _FakeLLM([{"amount_rupees": 500, "seller_name": "Acme Textiles"}] * 6)
    consensus, report = C.sample_and_arbitrate(llm, "sys", "user", schema_hint="{}", fields=FIELDS, n=4)
    assert report["amount_rupees"].status == "agree"
    assert report["seller_name"].status == "agree"
    assert consensus["amount_rupees"] == 500
    assert consensus["seller_name"] == "Acme Textiles"


def test_one_differing_amount_goes_to_review_and_no_average_is_invented():
    # 3 reads say 500, 1 says 505: close, but one of them is wrong
    llm = _FakeLLM([
        {"amount_rupees": 500, "seller_name": "Acme Textiles"},
        {"amount_rupees": 500, "seller_name": "Acme Textiles"},
        {"amount_rupees": 500, "seller_name": "Acme Textiles"},
        {"amount_rupees": 505, "seller_name": "Acme Textiles"},
    ])
    consensus, report = C.sample_and_arbitrate(llm, "sys", "user", schema_hint="{}", fields=FIELDS, n=4)
    assert report["amount_rupees"].status == "disagree"
    assert report["seller_name"].status == "agree"
    assert consensus["amount_rupees"] == 500          # a value that was read, not 501.25


def test_wildly_disagreeing_candidates_disagree():
    llm = _FakeLLM([
        {"amount_rupees": 500, "seller_name": "Acme Textiles"},
        {"amount_rupees": 5000, "seller_name": "Beta Fabrics"},
        {"amount_rupees": 50, "seller_name": "Gamma Threads"},
        {"amount_rupees": 2500, "seller_name": "Delta Weaves"},
    ])
    consensus, report = C.sample_and_arbitrate(llm, "sys", "user", schema_hint="{}", fields=FIELDS, n=4)
    assert report["amount_rupees"].status == "disagree"
    assert report["seller_name"].status == "disagree"
    assert "disagreed" in report["amount_rupees"].reason
    assert "disagreed" in report["seller_name"].reason


def test_below_bootstrap_floor_is_insufficient_not_a_false_agreement():
    # n=3 numeric candidates is below quant.MIN_FOR_BOOTSTRAP=4 -- must not silently "agree"
    llm = _FakeLLM([{"amount_rupees": 500, "seller_name": "Acme"}] * 3)
    consensus, report = C.sample_and_arbitrate(llm, "sys", "user", schema_hint="{}", fields=FIELDS, n=3)
    assert report["amount_rupees"].status == "insufficient"


def test_no_successful_extraction_reports_insufficient_for_every_field():
    class _AlwaysFails:
        def json_call(self, *a, **k):
            from backend.llm import LLMError
            raise LLMError("model down")
        def health(self):
            return False
    consensus, report = C.sample_and_arbitrate(_AlwaysFails(), "sys", "user", schema_hint="{}", fields=FIELDS, n=4)
    assert consensus == {}
    assert all(a.status == "insufficient" for a in report.values())


def test_every_number_in_a_disagree_reason_traces_back_to_an_actual_candidate():
    """Grounding guarantee: the arbitration never invents a number -- the Rs
    range it reports must be derivable from the real candidate values."""
    candidates = [500, 5000, 50, 2500]
    llm = _FakeLLM([{"amount_rupees": v, "seller_name": "Acme"} for v in candidates])
    _, report = C.sample_and_arbitrate(llm, "sys", "user", schema_hint="{}", fields=FIELDS, n=4)
    detail = report["amount_rupees"].detail
    assert set(detail["candidates"]) == {float(v) for v in candidates}
    assert detail["value"] in detail["candidates"]
    assert "50.00" in report["amount_rupees"].reason and "5,000.00" in report["amount_rupees"].reason


def test_passthrough_field_not_listed_in_fields_keeps_first_candidate_value():
    llm = _FakeLLM([
        {"amount_rupees": 500, "seller_name": "Acme", "date": "2026-01-01"},
        {"amount_rupees": 500, "seller_name": "Acme", "date": "2026-01-02"},
        {"amount_rupees": 500, "seller_name": "Acme", "date": "2026-01-03"},
        {"amount_rupees": 500, "seller_name": "Acme", "date": "2026-01-04"},
    ])
    consensus, _ = C.sample_and_arbitrate(llm, "sys", "user", schema_hint="{}", fields=FIELDS, n=4)
    assert consensus["date"] == "2026-01-01"
