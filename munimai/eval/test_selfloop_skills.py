"""
Tests for the selfloop enhancements:
  - NoveltyFilter (concept deduplication)
  - SkillLedger (agent skill tracking)
  - hallucination_check
  - Temperature constants
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from selfloop.common import NoveltyFilter, jaccard, _text_shingle
from selfloop.agent_skills import (
    AGENT_SKILLS, SkillLedger, SkillScore, hallucination_check,
)


# ---------------------------------------------------------------------------
# NoveltyFilter
# ---------------------------------------------------------------------------

class TestNoveltyFilter:
    def _ledger_scenario(self, tag="kirana store", direction="in", gst=1800,
                         bill_text="Seller: ABC\nBuyer: XYZ\nTotal 500.00"):
        import uuid
        return {"id": str(uuid.uuid4()), "task": "ledger", "tag": tag,
                "expected_direction": direction, "expected_gst_rate_bp": gst,
                "bill_text": bill_text}

    def test_novel_scenario_accepted(self):
        nf = NoveltyFilter([])
        sc = self._ledger_scenario()
        assert nf.is_novel(sc) is True

    def test_duplicate_concept_rejected_after_cap(self):
        cap = 3
        nf = NoveltyFilter([], concept_cap=cap, text_sim_threshold=0.95)
        texts = [
            "TAX INVOICE\nSeller: Raju Traders, Mumbai\nGSTIN: 27AAXYZ1234E1Z5\nBill to: Priya Fabrics\nDate: 15/03/2026\nSilk fabric qty 20  45000.00\nCGST 6%   2700.00\nSGST 6%   2700.00\nGrand Total  50400.00",
            "CASH MEMO\nNo. 0042   Date 22/06/2026\nFrom: Suresh Hardware\nTo: Amit Constructions\nCement bags qty 50  25000.00\nIGST 18%   4500.00\nTotal payable  29500.00",
            "MAHALAXMI ENTERPRISES\nBangalore\nGSTIN: 29BCCDE5678F2G3\nInvoice No: 1234\nCustomer: Deepa Store\nSpices assorted qty 100  8000.00\nGST @5%   400.00\nNet Amount  8400.00",
        ]
        for i in range(cap):
            sc = self._ledger_scenario(bill_text=texts[i])
            assert nf.is_novel(sc) is True
            nf.accept(sc)
        sc_over = self._ledger_scenario(bill_text="Sold by: New Vendor Pvt Ltd\nBuyer: Some Other Shop\nInv 9999 | 01/01/2026\nWidgets qty 5  999.00\nTotal payable  999.00")
        assert nf.is_novel(sc_over) is False

    def test_different_concept_always_novel(self):
        nf = NoveltyFilter([], concept_cap=2, text_sim_threshold=0.95)
        long_texts = [
            "TAX INVOICE from Alpha Bakery to Beta Cafe for bread loaves qty 100 at Rs 5000 total CGST 2.5% SGST 2.5% Grand Total 5250",
            "CASH MEMO from Gamma Auto Parts to Delta Garage for spark plugs qty 50 at Rs 3000 total IGST 18% Net Amount 3540",
            "INVOICE from Epsilon Textiles Mumbai to Zeta Fashion Pune for cotton fabric 200m at Rs 40000 total GST 5% Amount Due 42000",
            "BILL from Theta Electronics Chennai to Iota Computers for hard drives qty 25 at Rs 75000 total CGST 9% SGST 9% Grand Total 88500",
            "TAX INVOICE from Kappa Chemicals to Lambda Pharma for reagents qty 30 at Rs 15000 total IGST 12% Net Amount 16800",
        ]
        for i in range(5):
            sc = self._ledger_scenario(tag=f"type_{i}", bill_text=long_texts[i])
            assert nf.is_novel(sc) is True
            nf.accept(sc)

    def test_text_similarity_rejection(self):
        nf = NoveltyFilter([], concept_cap=100, text_sim_threshold=0.6)
        sc1 = self._ledger_scenario(bill_text="Seller: Raju Traders\nBuyer: Meena Store\nTotal 1500.00")
        nf.accept(sc1)
        sc2 = self._ledger_scenario(bill_text="Seller: Raju Traders\nBuyer: Meena Store\nTotal 1500.00")
        assert nf.is_novel(sc2) is False

    def test_stats(self):
        nf = NoveltyFilter([self._ledger_scenario(), self._ledger_scenario(tag="bakery")])
        s = nf.stats()
        assert s["total_scenarios"] == 2
        assert s["unique_concepts"] == 2


class TestJaccard:
    def test_identical_sets(self):
        s = {"abc", "bcd", "cde"}
        assert jaccard(s, s) == 1.0

    def test_disjoint_sets(self):
        assert jaccard({"abc"}, {"xyz"}) == 0.0

    def test_empty(self):
        assert jaccard(set(), {"abc"}) == 0.0

    def test_partial_overlap(self):
        a = {"abc", "bcd"}
        b = {"bcd", "cde"}
        assert 0.0 < jaccard(a, b) < 1.0


class TestShingles:
    def test_basic(self):
        sh = _text_shingle("hello world", k=3)
        assert "hel" in sh
        assert "wor" in sh


# ---------------------------------------------------------------------------
# SkillLedger
# ---------------------------------------------------------------------------

class TestSkillLedger:
    def test_score_skills_all_pass(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False, mode="w") as f:
            path = Path(f.name)
        try:
            sl = SkillLedger(path)
            scenarios = [{"id": "1", "task": "ledger"}, {"id": "2", "task": "ledger"}]
            results = [{"pass": True, "task": "ledger"}, {"pass": True, "task": "ledger"}]
            scores = sl.score_skills(scenarios, results)
            assert any(s.skill == "amount_extraction" for s in scores)
            for s in scores:
                if s.agent == "ledger":
                    assert s.pass_rate == 1.0
        finally:
            path.unlink(missing_ok=True)

    def test_score_skills_some_fail(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False, mode="w") as f:
            path = Path(f.name)
        try:
            sl = SkillLedger(path)
            scenarios = [{"id": str(i), "task": "ledger"} for i in range(10)]
            results = [{"pass": i < 7, "task": "ledger"} for i in range(10)]
            scores = sl.score_skills(scenarios, results)
            for s in scores:
                if s.agent == "ledger":
                    assert s.pass_rate == pytest.approx(0.7, abs=0.01)
        finally:
            path.unlink(missing_ok=True)

    def test_weak_skills_identified(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False, mode="w") as f:
            path = Path(f.name)
        try:
            sl = SkillLedger(path)
            scenarios = [{"id": str(i), "task": "ledger"} for i in range(10)]
            results = [{"pass": i < 5, "task": "ledger"} for i in range(10)]
            scores = sl.score_skills(scenarios, results)
            sl.record(scores)
            weak = sl.weak_skills()
            assert len(weak) > 0
            for sd in weak:
                if sd.agent == "ledger":
                    assert sd.learned_threshold > 0.5
        finally:
            path.unlink(missing_ok=True)

    def test_generation_weights_favor_weak(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False, mode="w") as f:
            path = Path(f.name)
        try:
            sl = SkillLedger(path)
            scenarios = [{"id": str(i), "task": "ledger"} for i in range(10)]
            results = [{"pass": False, "task": "ledger"} for _ in range(10)]
            scores = sl.score_skills(scenarios, results)
            sl.record(scores)
            weights = sl.generation_weights()
            assert "ledger" in weights
            assert sum(weights.values()) == pytest.approx(1.0, abs=0.01)
        finally:
            path.unlink(missing_ok=True)

    def test_record_and_reload(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False, mode="w") as f:
            path = Path(f.name)
        try:
            sl = SkillLedger(path)
            scenarios = [{"id": "1", "task": "router"}]
            results = [{"pass": True, "task": "router"}]
            scores = sl.score_skills(scenarios, results)
            sl.record(scores)
            sl2 = SkillLedger(path)
            assert len(sl2._history) > 0
        finally:
            path.unlink(missing_ok=True)

    def test_summary(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False, mode="w") as f:
            path = Path(f.name)
        try:
            sl = SkillLedger(path)
            s = sl.summary()
            assert s["total_skills"] == len(AGENT_SKILLS)
        finally:
            path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# hallucination_check
# ---------------------------------------------------------------------------

class TestHallucinationCheck:
    def test_scheme_hallucinated_clause(self):
        sc = {"task": "scheme", "expected_clause_id": 42, "scheme_code": "MUDRA"}
        result = {"cited_ids": [99], "retrieved_ids": [42, 43, 44]}
        reason = hallucination_check(sc, result)
        assert reason is not None
        assert "hallucinated" in reason

    def test_scheme_correct_citation(self):
        sc = {"task": "scheme", "expected_clause_id": 42, "scheme_code": "MUDRA"}
        result = {"cited_ids": [42], "retrieved_ids": [42, 43]}
        reason = hallucination_check(sc, result)
        assert reason is None

    def test_ledger_wildly_off_amount(self):
        sc = {"task": "ledger", "expected_amount_paise": 100000}
        result = {"prediction": {"amount_rupees": 50000}}
        reason = hallucination_check(sc, result)
        assert reason is not None
        assert "wildly off" in reason

    def test_ledger_reasonable_amount(self):
        sc = {"task": "ledger", "expected_amount_paise": 100000}
        result = {"prediction": {"amount_rupees": 1000}}
        reason = hallucination_check(sc, result)
        assert reason is None

    def test_router_unknown_intent(self):
        sc = {"task": "router", "expected_intent": "eligibility"}
        result = {"predicted_intent": "nonsense_category"}
        reason = hallucination_check(sc, result)
        assert reason is not None
        assert "unknown intent" in reason

    def test_router_valid_intent(self):
        sc = {"task": "router", "expected_intent": "eligibility"}
        result = {"predicted_intent": "eligibility"}
        reason = hallucination_check(sc, result)
        assert reason is None

    def test_clean_scenario_no_hallucination(self):
        sc = {"task": "ledger"}
        result = {"pass": True, "task": "ledger", "prediction": {}}
        assert hallucination_check(sc, result) is None


# ---------------------------------------------------------------------------
# Temperature constants sanity
# ---------------------------------------------------------------------------

class TestThermalConstants:
    def test_ceiling_above_resume(self):
        from selfloop.loop import GPU_TEMP_CEILING_C, GPU_TEMP_RESUME_C
        assert GPU_TEMP_CEILING_C > GPU_TEMP_RESUME_C

    def test_ceiling_is_55(self):
        from selfloop.loop import GPU_TEMP_CEILING_C
        assert GPU_TEMP_CEILING_C == 55

    def test_hysteresis_gap(self):
        from selfloop.loop import GPU_TEMP_CEILING_C, GPU_TEMP_RESUME_C
        assert GPU_TEMP_CEILING_C - GPU_TEMP_RESUME_C >= 5


# ---------------------------------------------------------------------------
# AGENT_SKILLS definitions sanity
# ---------------------------------------------------------------------------

class TestAgentSkillDefs:
    def test_all_skills_have_required_fields(self):
        for sd in AGENT_SKILLS:
            assert sd.agent
            assert sd.skill
            assert sd.description
            assert 0 < sd.learned_threshold <= 1.0
            assert sd.priority > 0

    def test_hallucination_skill_has_highest_priority(self):
        halluc = [s for s in AGENT_SKILLS if "hallucin" in s.skill]
        if halluc:
            assert halluc[0].priority >= max(s.priority for s in AGENT_SKILLS if "hallucin" not in s.skill)

    def test_unique_skill_names(self):
        keys = [(s.agent, s.skill) for s in AGENT_SKILLS]
        assert len(keys) == len(set(keys))
