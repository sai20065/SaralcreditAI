"""The Council: a selectively-convened panel that makes hard answers better.

For high-stakes questions (eligibility, scheme fit, affordability) a single agent's
answer can be confident and wrong. The Council runs two or three *diverse* proposers,
cross-checks each one, and lets **code** decide what is trustworthy before the normal
verifier gate has the final word. For everything else the fast single-agent path is
untouched, so latency and GPU heat only rise where the stakes justify it.

It draws on well-known work: Mixture-of-Agents (proposers + aggregator), Self-Consistency
(agreement across samples), Chain-of-Verification and Multi-Agent Debate (cross-checking a
draft), and LLM-as-a-Judge (tie-breaking). But the *decision* here is deterministic —
`decide()` is a pure function over candidate answers, so it is cheap to test and it can
never invent a claim. The model work (producing and, later, rewriting candidates) lives in
the injected proposers, not here.

Safety:
  * Off unless COUNCIL=1. With it off, `run()` returns None and the caller uses today's path.
  * Only convened for HIGH_STAKES intents.
  * Bounded: a handful of proposers, each wrapped so one failure never breaks the turn.
  * Never the final word: the existing Verifier still gates whatever this returns.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Optional

HIGH_STAKES = {"eligibility", "scheme", "affordability", "fit", "credit"}


def enabled() -> bool:
    return os.environ.get("COUNCIL", "") == "1"


def _ids(c: dict) -> set[int]:
    out: set[int] = set()
    for x in c.get("clause_ids") or []:
        try:
            out.add(int(x))
        except (TypeError, ValueError):
            continue
    return out


def _jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _numbers(cands: list[dict]) -> list[float]:
    out = []
    for c in cands:
        v = c.get("number")
        if isinstance(v, (int, float)):
            out.append(float(v))
    return out


def decide(candidates: list[dict], *, quorum: int = 2) -> dict:
    """Pure: choose the best candidate and say how much to trust it.

    Each candidate: {agent, text, clause_ids:[int], source:'clause'|'web'|'model',
    faith_ok:bool, number?:float}. Returns a decision dict — never raises.
    """
    valid = [c for c in candidates if (c.get("text") or "").strip()]
    if not valid:
        return {"chosen": None, "trust": "insufficient", "agreement": "none",
                "consensus_clause_ids": [], "dissent": [], "number": None, "n_proposers": 0}

    faithful = [c for c in valid if c.get("faith_ok", True)]
    pool = faithful or valid

    # Clauses the panel agrees on: cited by at least `quorum` proposers (or, with a single
    # proposer, that one's clauses). A named scheme's clause always carries weight.
    if len(pool) >= 2:
        counts: dict[int, int] = {}
        for c in pool:
            for i in _ids(c):
                counts[i] = counts.get(i, 0) + 1
        quorum_ids = sorted(i for i, n in counts.items() if n >= quorum)
        real_consensus = bool(quorum_ids)
        # no quorum overlap: fall back to the most-grounded proposer's clauses (not "consensus")
        consensus = quorum_ids or sorted(_ids(max(pool, key=lambda c: len(_ids(c)))))
    else:
        consensus = sorted(_ids(pool[0]))
        real_consensus = False  # a single proposer cannot form a consensus

    consensus_set = set(consensus)

    def rank(c: dict) -> tuple:
        return (
            0 if c.get("faith_ok", True) else 1,
            0 if c.get("source") == "clause" else 1,
            -len(_ids(c) & consensus_set),
            -len(_ids(c)),
        )

    chosen = sorted(pool, key=rank)[0]

    # Numeric agreement (affordability): identical -> agree; else indicative range.
    nums = _numbers(pool)
    number: Optional[dict] = None
    numbers_agree = True
    if nums:
        lo, hi = min(nums), max(nums)
        numbers_agree = (lo == hi)
        number = {"value": lo if numbers_agree else None, "low": lo, "high": hi,
                  "agree": numbers_agree}

    # Agreement level across the two best-grounded proposers.
    agreement = "weak"
    if len(pool) >= 2:
        top2 = sorted(pool, key=lambda c: -len(_ids(c)))[:2]
        overlap = _jaccard(_ids(top2[0]), _ids(top2[1]))
        if (overlap >= 0.5 and numbers_agree) and consensus:
            agreement = "strong"
        elif overlap > 0 or consensus:
            agreement = "split"
        else:
            agreement = "weak"
    elif consensus:
        agreement = "single"

    # Trust: verified needs a faithful choice with no numeric clash AND either a real
    # multi-proposer consensus, or a single grounded proposer. Two proposers that cite
    # different clauses (no quorum overlap) are a split -> only indicative.
    single_grounded = (len(pool) == 1 and (consensus or chosen.get("source") == "clause"))
    if chosen.get("faith_ok", True) and numbers_agree and (real_consensus or single_grounded):
        trust = "verified"
    elif consensus or faithful:
        trust = "indicative"
    else:
        trust = "insufficient"

    dissent = []
    for c in pool:
        if c is chosen:
            continue
        why = []
        if not c.get("faith_ok", True):
            why.append("not grounded in its cited clauses")
        if nums and isinstance(c.get("number"), (int, float)) and not numbers_agree:
            why.append(f"different figure ({c.get('number')})")
        if _jaccard(_ids(c), _ids(chosen)) == 0 and (_ids(c) or _ids(chosen)):
            why.append("cited different clauses")
        if why:
            dissent.append({"agent": c.get("agent"), "why": "; ".join(why)})

    return {
        "chosen": chosen,
        "trust": trust,
        "agreement": agreement,
        "consensus_clause_ids": consensus,
        "dissent": dissent,
        "number": number,
        "n_proposers": len(valid),
    }


def run(question: str, intent: str, proposers: list[Callable[[], Optional[dict]]], *,
        faith_check: Optional[Callable[[dict], tuple[bool, Any]]] = None,
        bus: Any = None, trace: Any = None, quorum: int = 2) -> Optional[dict]:
    """Convene the Council for a high-stakes turn. Returns a result dict, or None to tell
    the caller to use the normal single-agent path (disabled, wrong intent, or no proposals).

    `proposers` are zero-arg callables that each return a candidate dict (or None). They are
    injected by the gateway so this module never hard-depends on a specific agent's API, and
    so the orchestration is testable with fakes.
    """
    if not enabled() or intent not in HIGH_STAKES:
        return None
    if trace:
        trace.emit("council", "agent_start", {"intent": intent, "proposers": len(proposers)})

    candidates: list[dict] = []
    for propose in proposers:
        try:
            c = propose()
        except Exception as exc:   # one proposer failing must never break the turn
            if trace:
                trace.emit("council", "error", {"stage": "propose", "error": repr(exc)[:160]})
            continue
        if not c or not (c.get("text") or "").strip():
            continue
        if faith_check is not None:
            try:
                ok, issues = faith_check(c)
                c["faith_ok"] = bool(ok)
                c["faith_issues"] = issues
            except Exception:
                c.setdefault("faith_ok", True)
        candidates.append(c)
        if bus is not None:
            bus.publish("council", f"proposal.{c.get('agent', 'anon')}",
                        {"status": "verified" if c.get("faith_ok", True) else "indicative",
                         "clause_ids": c.get("clause_ids") or [], "source": c.get("source")})

    if not candidates:
        if trace:
            trace.emit("council", "agent_end", {"result": "no_proposals"})
        return None

    d = decide(candidates, quorum=quorum)
    chosen = d["chosen"] or candidates[0]
    result = {
        "text": chosen.get("text", ""),
        "clause_ids": d["consensus_clause_ids"] or (chosen.get("clause_ids") or []),
        "source": chosen.get("source", "model"),
        "trust": d["trust"],
        "agreement": d["agreement"],
        "dissent": d["dissent"],
        "number": d["number"],
        "chosen_agent": chosen.get("agent"),
        "n_proposers": d["n_proposers"],
    }
    if bus is not None:
        bus.publish("council", "decision",
                    {"status": d["trust"], "agreement": d["agreement"],
                     "n": d["n_proposers"], "clause_ids": result["clause_ids"]})
    if trace:
        trace.emit("council", "agent_end",
                   {"trust": d["trust"], "agreement": d["agreement"],
                    "chosen": chosen.get("agent"), "dissent": len(d["dissent"])})
    return result


def rrf_scores(ranked_lists: list[list[int]], k: int = 60,
               weights: Optional[list[float]] = None) -> dict[int, float]:
    """Reciprocal Rank Fusion -> {item: fused score}. `weights` gives a per-list weight
    (default 1.0 each). Pure. This is the shared fusion core used both by the Council and by
    the scheme retriever (BM25 + embedding ranks), so there is one tested implementation of
    the 'attend to the evidence several signals agree on' step."""
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    scores: dict[int, float] = {}
    for lst, w in zip(ranked_lists, weights):
        for rank, item in enumerate(lst or []):
            scores[item] = scores.get(item, 0.0) + w / (k + rank + 1)
    return scores


def rerank(ranked_lists: list[list[int]], k: int = 60,
           weights: Optional[list[float]] = None) -> list[int]:
    """Fused order (best first) over several ranked lists of clause ids. Thin wrapper on
    `rrf_scores`; ties broken by id for determinism."""
    s = rrf_scores(ranked_lists, k, weights)
    return [i for i, _ in sorted(s.items(), key=lambda kv: (-kv[1], kv[0]))]


def judge(candidates: list[dict], ask: Callable[[str], str]) -> Optional[int]:
    """LLM-as-judge tie-breaker for a split. `ask(prompt) -> str` returns the boss's reply;
    we parse {"best": <index>}. Returns the chosen index, or None if it cannot decide.
    Pure except for the injected `ask`, so it is testable with a fake."""
    import json as _json
    usable = [c for c in candidates if (c.get("text") or "").strip()]
    if len(usable) < 2:
        return None
    blocks = []
    for i, c in enumerate(candidates):
        blocks.append(f"[{i}] cites clauses {c.get('clause_ids') or []}:\n{(c.get('text') or '')[:600]}")
    prompt = (
        "Two answers to the SAME eligibility question are below, each with the clause ids it "
        "cites. Choose the ONE better supported by its cited clauses -- not the longer or more "
        "confident one, and never one that asserts more than its clauses say. "
        'Reply ONLY as JSON: {"best": <index>, "why": "<short reason>"}.\n\n' + "\n\n".join(blocks))
    try:
        raw = ask(prompt) or ""
        chunk = raw[raw.find("{"): raw.rfind("}") + 1] if "{" in raw and "}" in raw else ""
        idx = int(_json.loads(chunk).get("best"))
        return idx if 0 <= idx < len(candidates) else None
    except Exception:
        return None
