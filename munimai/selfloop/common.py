"""
Shared helpers for the self-improvement loop. Stdlib only, so the same files
run on the supercomputer (unsloth env has no psycopg/dotenv).

The Ledger prompts are NOT written here: deploy.py exports them from the real
LedgerAgent into prompts.json so training always matches inference.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
_PROMPTS = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))
SYSTEM_PROMPT: str = _PROMPTS["system"]


def user_prompt(bill_text: str) -> str:
    return f"Bill text:\n{bill_text}\n\nCopy the fields."


def name_matches(ours: str, other: Optional[str]) -> bool:
    """Same loose matcher the LedgerAgent uses to decide direction."""
    if not other:
        return False
    words = {w for w in re.findall(r"[a-z]+", ours.lower()) if len(w) > 2}
    if not words:
        return False
    other_l = other.lower()
    return sum(1 for w in words if w in other_l) >= max(1, len(words) // 2)


def is_heldout(scenario_id: str) -> bool:
    return int(hashlib.sha256(scenario_id.encode()).hexdigest(), 16) % 5 == 0


def extract_json(text: str) -> Optional[dict]:
    t = text.strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e < s:
        return None
    try:
        obj = json.loads(t[s:e + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def score_prediction(pred: Optional[dict], sc: dict) -> dict:
    """Strict per-field check against deterministic ground truth.
    Direction is derived exactly as the LedgerAgent does: from the copied
    seller/buyer names vs our business name, never from the model."""
    out = {"direction": False, "amount": False, "gst": False}
    if not pred:
        return {**out, "pass": False}
    seller, buyer = pred.get("seller_name"), pred.get("buyer_name")
    ours = sc["our_business_name"]
    s_ok, b_ok = name_matches(ours, seller), name_matches(ours, buyer)
    if s_ok and not b_ok:
        direction = "in"
    elif b_ok and not s_ok:
        direction = "out"
    else:
        direction = None
    out["direction"] = direction == sc["expected_direction"]
    try:
        out["amount"] = abs(int(round(float(pred.get("amount_rupees")) * 100))) == sc["expected_amount_paise"]
    except (TypeError, ValueError):
        out["amount"] = False
    g = pred.get("gst_rate_percent")
    gst_bp = int(round(float(g) * 100)) if isinstance(g, (int, float)) else None
    out["gst"] = gst_bp == sc["expected_gst_rate_bp"]
    return {**out, "pass": all(out.values())}


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


# ---------------------------------------------------------------------------
# Concept deduplication: prevent the selfloop from grinding on the same ideas
# ---------------------------------------------------------------------------

def _concept_key(sc: dict) -> str:
    """Extract a normalised concept fingerprint from a scenario.

    For ledger scenarios: (business_type, direction, gst_rate) tuple.
    For router scenarios: (intent, first 5 words of question).
    For scheme scenarios: (scheme_code, clause_ref).
    """
    task = sc.get("task", "ledger")
    if task == "router":
        words = re.findall(r"\w+", sc.get("question", "").lower())[:5]
        return f"router|{sc.get('expected_intent', '')}|{' '.join(words)}"
    if task == "scheme":
        return f"scheme|{sc.get('scheme_code', '')}|{sc.get('clause_ref', '')}"
    tag = sc.get("tag", "general").lower().strip()
    direction = sc.get("expected_direction", "?")
    gst = sc.get("expected_gst_rate_bp")
    return f"ledger|{tag}|{direction}|{gst}"


def _text_shingle(text: str, k: int = 3) -> set[str]:
    """k-character-gram shingles of lowercased text for Jaccard similarity."""
    t = re.sub(r"\s+", " ", text.lower().strip())
    return {t[i:i + k] for i in range(max(1, len(t) - k + 1))}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class NoveltyFilter:
    """Tracks seen concepts and rejects duplicates above a similarity threshold.

    concept_cap: max scenarios per concept key (business_type+direction+gst combo etc.)
    text_sim_threshold: Jaccard similarity above which a bill_text/question is "too similar"
    """

    def __init__(self, existing: list[dict], concept_cap: int = 15,
                 text_sim_threshold: float = 0.70):
        self._concept_cap = concept_cap
        self._text_sim = text_sim_threshold
        self._concept_counts: dict[str, int] = {}
        self._shingles: list[set[str]] = []
        for sc in existing:
            key = _concept_key(sc)
            self._concept_counts[key] = self._concept_counts.get(key, 0) + 1
            text = sc.get("bill_text") or sc.get("question") or ""
            if text:
                self._shingles.append(_text_shingle(text))

    def is_novel(self, sc: dict) -> bool:
        key = _concept_key(sc)
        if self._concept_counts.get(key, 0) >= self._concept_cap:
            return False
        text = sc.get("bill_text") or sc.get("question") or ""
        if text:
            sh = _text_shingle(text)
            for existing_sh in self._shingles[-200:]:
                if jaccard(sh, existing_sh) > self._text_sim:
                    return False
        return True

    def accept(self, sc: dict) -> None:
        key = _concept_key(sc)
        self._concept_counts[key] = self._concept_counts.get(key, 0) + 1
        text = sc.get("bill_text") or sc.get("question") or ""
        if text:
            self._shingles.append(_text_shingle(text))

    def stats(self) -> dict:
        total = sum(self._concept_counts.values())
        unique_concepts = len(self._concept_counts)
        saturated = sum(1 for c in self._concept_counts.values() if c >= self._concept_cap)
        return {"total_scenarios": total, "unique_concepts": unique_concepts,
                "saturated_concepts": saturated, "text_shingles_tracked": len(self._shingles)}
