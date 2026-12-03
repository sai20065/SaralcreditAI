"""
Agent Skill Learning — agents improve their own strategies, not just LLM weights.

The selfloop today only fine-tunes the LLM (Qwen QLoRA on ledger/scheme tasks).
This module adds a second learning axis: each agent tracks WHERE it fails,
clusters those failures into named "skill gaps", and the loop generates
*targeted* scenarios that stress-test exactly those gaps. When a gap's pass
rate rises above the threshold, that skill is marked "learned".

This is NOT about changing agent code at runtime. It is about:
  1. Measuring per-skill performance, not just an aggregate score.
  2. Directing scenario generation toward the weakest skills.
  3. Stopping generation for skills that are already strong (concept saturation).
  4. Logging skill progression so the team can see what improved and what didn't.

Agent skills are defined per agent, manually, as the capabilities that matter.
The learning loop fills a JSONL skill ledger on disk.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class SkillDef:
    agent: str                   # e.g. "ledger", "scheme", "router"
    skill: str                   # e.g. "gst_rate_extraction", "hindi_paraphrase_retrieval"
    description: str             # human-readable: what this skill tests
    scenario_filter: dict        # keys/values to match in a scenario dict to find relevant evals
    learned_threshold: float     # pass rate above which the skill is "learned"
    priority: float = 1.0        # higher = generate more scenarios for this skill when below threshold


@dataclass
class SkillScore:
    agent: str
    skill: str
    pass_rate: float
    n: int
    learned: bool
    timestamp: str
    failures: list[str] = field(default_factory=list)  # scenario IDs that failed


# ---------------------------------------------------------------------------
# Predefined skill definitions for each agent
# ---------------------------------------------------------------------------

AGENT_SKILLS: list[SkillDef] = [
    # --- Ledger agent ---
    SkillDef("ledger", "amount_extraction",
             "Correctly extract the total payable amount from a bill",
             {"task": "ledger"}, 0.95),
    SkillDef("ledger", "gst_rate_extraction",
             "Correctly identify GST rate (including CGST+SGST addition)",
             {"task": "ledger"}, 0.90),
    SkillDef("ledger", "direction_inference",
             "Correctly identify if the business is seller or buyer",
             {"task": "ledger"}, 0.92),
    SkillDef("ledger", "name_extraction",
             "Correctly copy seller and buyer names from the bill",
             {"task": "ledger"}, 0.93),
    SkillDef("ledger", "messy_bill_handling",
             "Handle poorly formatted, handwritten-style or truncated bills",
             {"task": "ledger", "tag": "messy"}, 0.80, priority=1.5),

    # --- Router agent ---
    SkillDef("router", "intent_classification",
             "Correctly classify user intent (eligibility/readiness/fit/greeting/etc.)",
             {"task": "router"}, 0.92),
    SkillDef("router", "hindi_english_mix",
             "Handle Hindi-English code-mixed questions correctly",
             {"task": "router"}, 0.85, priority=1.3),

    # --- Scheme agent ---
    SkillDef("scheme", "correct_citation",
             "Cite the right clause IDs for the question asked",
             {"task": "scheme"}, 0.88),
    SkillDef("scheme", "cross_scheme_discrimination",
             "Never cite scheme A's clauses when answering about scheme B",
             {"task": "scheme"}, 0.95, priority=1.5),
    SkillDef("scheme", "hindi_paraphrase_retrieval",
             "Retrieve correct clauses when the question uses Hindi phrasing",
             {"task": "scheme"}, 0.80, priority=1.4),
    SkillDef("scheme", "no_hallucinated_clause",
             "Never invent a clause ID that wasn't in the retrieved set",
             {"task": "scheme"}, 0.98, priority=2.0),
]


def _matches(scenario: dict, filt: dict) -> bool:
    return all(scenario.get(k) == v for k, v in filt.items())


class SkillLedger:
    """Tracks per-skill performance over time, stored as JSONL on disk."""

    def __init__(self, path: Path):
        self._path = path
        self._history: list[dict] = []
        if path.exists():
            with path.open(encoding="utf-8") as f:
                self._history = [json.loads(l) for l in f if l.strip()]

    def score_skills(self, scenarios: list[dict], results: list[dict]) -> list[SkillScore]:
        """Given evaluated scenarios and their pass/fail results, compute per-skill scores."""
        scores = []
        ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        for sd in AGENT_SKILLS:
            relevant = [(sc, res) for sc, res in zip(scenarios, results) if _matches(sc, sd.scenario_filter)]
            if not relevant:
                continue
            passed = sum(1 for _, res in relevant if res.get("pass", False))
            n = len(relevant)
            rate = passed / n if n > 0 else 0.0
            failures = [sc.get("id", "?") for sc, res in relevant if not res.get("pass", False)]
            ss = SkillScore(agent=sd.agent, skill=sd.skill, pass_rate=rate, n=n,
                            learned=rate >= sd.learned_threshold, timestamp=ts,
                            failures=failures[:10])
            scores.append(ss)
        return scores

    def record(self, scores: list[SkillScore]) -> None:
        """Append skill scores to the ledger file."""
        with self._path.open("a", encoding="utf-8") as f:
            for s in scores:
                entry = asdict(s)
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
                self._history.append(entry)

    def weak_skills(self) -> list[SkillDef]:
        """Return skills that are below threshold (most recent measurement), sorted by priority."""
        latest: dict[str, dict] = {}
        for entry in self._history:
            key = f"{entry['agent']}|{entry['skill']}"
            latest[key] = entry
        weak = []
        for sd in AGENT_SKILLS:
            key = f"{sd.agent}|{sd.skill}"
            entry = latest.get(key)
            if entry is None or not entry.get("learned", False):
                weak.append(sd)
        weak.sort(key=lambda s: s.priority, reverse=True)
        return weak

    def generation_weights(self) -> dict[str, float]:
        """Return task -> weight mapping for scenario generation, based on weak skills.

        Tasks with more/higher-priority weak skills get more generation budget.
        """
        weights: dict[str, float] = {"ledger": 1.0, "router": 1.0, "scheme": 1.0}
        for sd in self.weak_skills():
            task = sd.scenario_filter.get("task", "ledger")
            weights[task] = weights.get(task, 1.0) + sd.priority
        total = sum(weights.values())
        return {k: v / total for k, v in weights.items()}

    def summary(self) -> dict:
        """Human-readable summary of current skill status."""
        latest: dict[str, dict] = {}
        for entry in self._history:
            key = f"{entry['agent']}|{entry['skill']}"
            latest[key] = entry
        learned = [k for k, v in latest.items() if v.get("learned")]
        below = {k: v.get("pass_rate", 0) for k, v in latest.items() if not v.get("learned")}
        return {"total_skills": len(AGENT_SKILLS), "learned": len(learned),
                "below_threshold": len(below), "weakest": dict(sorted(below.items(), key=lambda x: x[1])[:5])}


def hallucination_check(scenario: dict, result: dict) -> Optional[str]:
    """Check a single scenario+result for hallucination indicators.

    Returns a reason string if hallucination detected, None if clean.
    Works across all task types.
    """
    task = scenario.get("task", "ledger")

    if task == "scheme":
        cited = set(result.get("cited_ids", []))
        expected = scenario.get("expected_clause_id")
        retrieved = set(result.get("retrieved_ids", []))
        hallucinated_ids = cited - retrieved
        if hallucinated_ids:
            return f"hallucinated clause IDs: {hallucinated_ids} not in retrieved set"
        if expected and expected not in cited and cited:
            return f"cited {cited} but expected clause {expected} was missed"

    if task == "ledger":
        pred = result.get("prediction", {})
        if not isinstance(pred, dict):
            return None
        amount = pred.get("amount_rupees")
        expected_paise = scenario.get("expected_amount_paise")
        if amount is not None and expected_paise is not None:
            try:
                pred_paise = int(round(float(amount) * 100))
                if abs(pred_paise - expected_paise) > expected_paise * 0.5:
                    return f"amount wildly off: predicted Rs {amount} vs expected {expected_paise/100:.2f}"
            except (ValueError, TypeError):
                pass

    if task == "router":
        pred_intent = result.get("predicted_intent", "")
        expected_intent = scenario.get("expected_intent", "")
        valid_intents = {"eligibility", "readiness", "fit", "greeting", "thanks",
                         "capability", "dossier", "application", "documents"}
        if pred_intent and pred_intent.lower() not in valid_intents:
            return f"predicted unknown intent '{pred_intent}'"

    return None
