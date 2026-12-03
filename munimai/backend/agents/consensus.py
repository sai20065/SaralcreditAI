"""
Self-Consistency Sampling with Statistical Arbitration (Addendum 12).

Why this exists: backend/agents/ledger.py makes exactly ONE model call per
bill and decides needs_review from rule-based presence/parseability checks
only -- there is no model-confidence signal at all. A small MoE worker (few
active parameters per token) makes it cheap, in CPU time, to sample the SAME
bill n times instead of once. This module arbitrates that disagreement using
the statistics already built for Business Personal Intelligence
(backend/analytics/quant.py). Names agree when shannon_entropy is near zero.
Amounts agree only when every read is identical; bootstrap_ci is reported in
the detail but does not decide, because a close amount is still a wrong amount.

This is the ONE place in the codebase that asks for a non-zero temperature.
Every other call site stays at the project's usual 0.0 (deterministic,
reproducible). Sampling n identical zero-temperature outputs would prove
nothing, so the exception is scoped tightly here and nowhere else.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

import numpy as np

from ..analytics import quant as Q
from ..trace import Trace
from ..llm import LLM, LLMError

FieldKind = Literal["numeric", "categorical"]

DEFAULT_N = 4                 # meets quant.MIN_FOR_BOOTSTRAP so numeric arbitration can run
DEFAULT_TEMPERATURE = 0.4     # enough to get genuinely different candidate reads, not wild ones
AGREE_ENTROPY_BITS = 0.10     # categorical: candidates "agree" if entropy is near zero


@dataclass
class FieldArbitration:
    status: str                       # "agree" | "disagree" | "insufficient"
    reason: str
    detail: dict = field(default_factory=dict)


def _is_numberish(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    if isinstance(v, str):
        try:
            float(v)
            return True
        except ValueError:
            return False
    return False


def _arbitrate_numeric(values: list[Any]) -> FieldArbitration:
    nums = [float(v) for v in values if _is_numberish(v)]
    if len(nums) < Q.MIN_FOR_BOOTSTRAP:
        return FieldArbitration("insufficient",
                                f"need {Q.MIN_FOR_BOOTSTRAP}+ numeric candidates to arbitrate, got {len(nums)}",
                                {"candidates": nums})
    ci = Q.bootstrap_ci(nums, np.mean)
    if ci.get("status") != "verified":
        return FieldArbitration("insufficient", "bootstrap could not compute a CI", ci)
    # a copied money amount is right or wrong: any difference between reads goes to the owner,
    # and the value kept is always one that was actually read, never an average
    value = Counter(nums).most_common(1)[0][0]
    agree = len(set(nums)) == 1
    reason = (f"extractions agree (Rs {value:,.2f})" if agree
              else f"extractions disagreed (Rs {min(nums):,.2f} to {max(nums):,.2f} across {len(nums)} reads)")
    return FieldArbitration("agree" if agree else "disagree", reason,
                            {"value": value, "lo": ci["lo"], "hi": ci["hi"], "candidates": nums})


def _arbitrate_categorical(values: list[Any]) -> FieldArbitration:
    vals = [str(v).strip().lower() for v in values if v not in (None, "")]
    if not vals:
        return FieldArbitration("insufficient", "no candidate values to arbitrate", {})
    counts = Counter(vals)
    ent = Q.shannon_entropy(list(counts.values()))
    if ent.get("status") != "verified":
        return FieldArbitration("insufficient", "entropy could not be computed", ent)
    agree = ent["value"] < AGREE_ENTROPY_BITS
    majority, _ = counts.most_common(1)[0]
    # compare case-insensitively, but hand back the name as it was actually read
    majority = next(str(v).strip() for v in values if v not in (None, "") and str(v).strip().lower() == majority)
    reason = (f"extractions agree ({majority!r})" if agree
              else f"extractions disagreed: {dict(counts)}")
    return FieldArbitration("agree" if agree else "disagree", reason,
                            {"entropy_bits": ent["value"], "distinct_values": dict(counts), "majority": majority})


def sample_and_arbitrate(
    llm: LLM, system: str, user: str, *, schema_hint: str,
    fields: dict[str, FieldKind], n: int = DEFAULT_N,
    temperature: float = DEFAULT_TEMPERATURE,
    trace: Optional[Trace] = None, agent: str = "consensus",
    max_tokens: int = 500,
) -> tuple[dict, dict[str, FieldArbitration]]:
    """
    Samples the same extraction n times and arbitrates per-field agreement.

    Returns (consensus, report). `consensus` holds one value per field --
    the most common value actually read for numeric fields, the majority vote
    for categorical fields, and the first candidate's value for any field not listed in
    `fields` (passthrough, not arbitrated). `report` holds a FieldArbitration
    per listed field; the caller (ledger.py) decides what a "disagree" status
    means for needs_review -- this module only measures agreement, it never
    sets needs_review itself.
    """
    if trace:
        trace.emit(agent, "agent_start", {"n": n, "temperature": temperature, "fields": list(fields)})

    candidates: list[dict] = []
    for _ in range(max(1, n)):
        try:
            parsed = llm.json_call(system, user, schema_hint=schema_hint, trace=trace,
                                   agent=agent, max_tokens=max_tokens, temperature=temperature)
            if isinstance(parsed, dict):
                candidates.append(parsed)
        except LLMError:
            continue

    if not candidates:
        if trace:
            trace.emit(agent, "agent_end", {"candidates": 0})
        return {}, {f: FieldArbitration("insufficient", "no successful extraction", {}) for f in fields}

    report: dict[str, FieldArbitration] = {}
    consensus: dict[str, Any] = dict(candidates[0])  # passthrough default for unlisted fields
    for name, kind in fields.items():
        values = [c.get(name) for c in candidates]
        arb = _arbitrate_numeric(values) if kind == "numeric" else _arbitrate_categorical(values)
        report[name] = arb
        if arb.status == "agree":
            consensus[name] = arb.detail["value" if kind == "numeric" else "majority"]
        # on "disagree" or "insufficient", keep the first candidate's raw value in consensus --
        # ledger.py's existing checks still run on it, and needs_review carries the real reason

    if trace:
        trace.emit(agent, "agent_end",
                   {"candidates": len(candidates),
                    "disagreements": [f for f, a in report.items() if a.status == "disagree"]})
    return consensus, report
