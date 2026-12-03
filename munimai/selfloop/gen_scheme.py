"""
Scheme-citation and router-intent scenario generation.

Gemma generates realistic MSME owner questions; ground truth (the clause id or
the router intent) is known by construction because we seed from real clauses
and real intent patterns. Same pattern as gen.py: Gemma gives variety only,
Python provides the label.
"""

from __future__ import annotations

import json
import random
import uuid

import requests

from .common import extract_json

WORKER_URL = "http://127.0.0.1:8090/v1/chat/completions"

_SYSTEM = ("You invent realistic questions that an Indian micro-business owner would ask "
           "about government loan schemes, subsidies, and business topics. Use natural "
           "language, Hindi-influenced English, varied phrasing. Never invent scheme "
           "rules or eligibility criteria.")

_ROUTER_INTENTS = [
    ("eligibility", [
        "Am I eligible for MUDRA loan?",
        "Can I get PMEGP subsidy for my shop?",
        "What schemes can help my tailoring business?",
        "Is there a government loan for street vendors?",
    ]),
    ("readiness", [
        "How ready are my books for a loan?",
        "Check my book-keeping score",
        "Are my records good enough for a bank?",
    ]),
    ("fit", [
        "Which scheme suits my business?",
        "Match me with the right government scheme",
        "What loan programme am I eligible for?",
    ]),
    ("greeting", [
        "Hello", "Hi there", "Good morning", "Namaste",
    ]),
    ("thanks", [
        "Thank you", "Thanks a lot", "Dhanyavaad", "That was helpful",
    ]),
    ("capability", [
        "What can you do?", "How can you help me?", "What services do you offer?",
    ]),
]


def _ask_gemma_questions(n: int, intent: str, examples: list[str]) -> list[str]:
    prompt = (
        f"Generate {n} diverse, natural questions from an Indian MSME owner. "
        f"The intent is '{intent}'. Example questions of this type: {examples[:3]}. "
        "Use different phrasing, include some Hindi-English mix. "
        'Return ONLY JSON: {"questions": ["..."]}'
    )
    try:
        r = requests.post(WORKER_URL, timeout=180, json={
            "model": "gemma", "temperature": 0.9, "top_p": 0.95, "max_tokens": 800,
            "messages": [{"role": "system", "content": _SYSTEM},
                         {"role": "user", "content": prompt}]})
        r.raise_for_status()
        parsed = extract_json(r.json()["choices"][0]["message"]["content"]) or {}
        return parsed.get("questions", [])[:n]
    except Exception:
        return []


def _ask_gemma_scheme_questions(n: int, clause_text: str, scheme_code: str) -> list[str]:
    prompt = (
        f"An MSME owner wants to know about the {scheme_code} scheme. "
        f"Here is one real clause: \"{clause_text[:500]}\"\n\n"
        f"Generate {n} natural questions whose answer lives in this clause. "
        "Use different phrasing and vocabulary each time. "
        'Return ONLY JSON: {"questions": ["..."]}'
    )
    try:
        from .web_grounding import grounding_context_for_scheme
        web_ctx = grounding_context_for_scheme(scheme_code)
        if web_ctx:
            prompt += web_ctx
    except Exception:
        pass
    try:
        r = requests.post(WORKER_URL, timeout=180, json={
            "model": "gemma", "temperature": 0.9, "top_p": 0.95, "max_tokens": 800,
            "messages": [{"role": "system", "content": _SYSTEM},
                         {"role": "user", "content": prompt}]})
        r.raise_for_status()
        parsed = extract_json(r.json()["choices"][0]["message"]["content"]) or {}
        return parsed.get("questions", [])[:n]
    except Exception:
        return []


def generate_router(n: int = 20) -> list[dict]:
    """Generate router-intent training scenarios with deterministic labels."""
    scenarios = []
    per_intent = max(1, n // len(_ROUTER_INTENTS))
    for intent, examples in _ROUTER_INTENTS:
        gemma_qs = _ask_gemma_questions(per_intent, intent, examples)
        if not gemma_qs:
            gemma_qs = examples[:per_intent]
        for q in gemma_qs:
            scenarios.append({
                "id": str(uuid.uuid4()),
                "task": "router",
                "question": q,
                "expected_intent": intent,
            })
    random.shuffle(scenarios)
    return scenarios[:n]


def generate_scheme(clauses: list[dict], n: int = 20) -> list[dict]:
    """Generate scheme-citation scenarios from real clauses.

    clauses: list of {"id": int, "scheme_code": str, "clause_ref": str, "clause_text": str}
    """
    if not clauses:
        return []
    scenarios = []
    sampled = random.sample(clauses, min(n, len(clauses)))
    for cl in sampled:
        qs = _ask_gemma_scheme_questions(2, cl["clause_text"], cl["scheme_code"])
        if not qs:
            qs = [f"Tell me about {cl['scheme_code']} eligibility"]
        for q in qs[:2]:
            scenarios.append({
                "id": str(uuid.uuid4()),
                "task": "scheme",
                "question": q,
                "expected_clause_id": cl["id"],
                "scheme_code": cl["scheme_code"],
                "clause_ref": cl["clause_ref"],
            })
    random.shuffle(scenarios)
    return scenarios[:n]


def score_router(pred_intent: str, expected_intent: str) -> dict:
    return {
        "correct": pred_intent.strip().lower() == expected_intent.strip().lower(),
        "predicted": pred_intent,
        "expected": expected_intent,
    }


def score_scheme(cited_ids: list[int], expected_id: int) -> dict:
    hit = expected_id in cited_ids
    return {
        "correct": hit,
        "cited_ids": cited_ids,
        "expected_id": expected_id,
    }
