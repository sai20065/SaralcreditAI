"""
Lyzr's knowledge base against the local retrieval, same questions and gold
clauses as retrieval_bench.py. Spends Lyzr credits: one search per question.

Run (from munimai/):  python -m eval.benchmark.lyzr_rag_bench
"""

from __future__ import annotations

import asyncio
import json

from backend.agents.lyzr_client import build_studio
from backend.agents.lyzr_kb import KB_ID
from backend.agents.lyzr_tools import clause_id_of, readonly_connection
from backend.agents.scheme import _family

from .retrieval_bench import FIXTURE, REPORTS, evaluate

KS = [8, 12]
VARIANTS = ("en", "hinglish", "hi", "all")


def load_items() -> tuple[list[dict], dict[int, str]]:
    items = json.loads(FIXTURE.read_text(encoding="utf-8"))["items"]
    with readonly_connection() as conn:
        rows = conn.execute("SELECT id, scheme_code, clause_ref FROM scheme_clauses "
                            "WHERE superseded_at IS NULL").fetchall()
    current = {(r[1], r[2]): r[0] for r in rows}
    for it in items:
        it["gold_id"] = current.get((it["gold_scheme"], it["gold_ref"]))
    return [it for it in items if it["gold_id"] is not None], {r[0]: r[1] for r in rows}


async def search_all(items: list[dict]) -> None:
    studio = build_studio()
    try:
        kb = await studio.aget_knowledge_base(KB_ID)
        for n, it in enumerate(items, 1):
            results = await kb.aquery(it["question"], top_k=max(KS))
            it["lyzr_ids"] = list(dict.fromkeys(i for i in map(clause_id_of, results) if i is not None))
            if n % 25 == 0:
                print(f"  searched {n}/{len(items)}", flush=True)
    finally:
        await studio.aclose()


def score(items: list[dict], scheme_of: dict[int, str]) -> dict:
    out = {}
    for v in VARIANTS:
        group = [it for it in items if v in ("all", it["variant"])]
        if not group:
            continue
        n = len(group)
        out[v] = {"n": n, **{f"recall@{k}": round(sum(it["gold_id"] in it["lyzr_ids"][:k] for it in group) / n, 3)
                             for k in KS},
                  "family_hit": round(sum(_family(it["gold_scheme"]) in
                                          {_family(scheme_of[i]) for i in it["lyzr_ids"] if i in scheme_of}
                                          for it in group) / n, 3),
                  "empty": sum(not it["lyzr_ids"] for it in group)}
    return out


def main() -> None:
    items, scheme_of = load_items()
    asyncio.run(search_all(items))
    results = evaluate(KS)  # local bm25 and hybrid, today's clauses
    results["lyzr"] = score(items, scheme_of)
    print(f"\n{'variant':9} {'mode':7} " + " ".join(f"R@{k:<4}" for k in KS) + " family")
    for v in VARIANTS:
        for mode in ("bm25", "hybrid", "lyzr"):
            r = results[mode].get(v)
            if r:
                print(f"{v:9} {mode:7} " + " ".join(f"{r[f'recall@{k}']:<6}" for k in KS) + f" {r['family_hit']}  (n={r['n']})")
    print("lyzr questions with no result:", results["lyzr"]["all"]["empty"], "| meta:", results["_meta"])
    REPORTS.mkdir(exist_ok=True)
    results["lyzr_items"] = [{k: it[k] for k in ("variant", "question", "gold_id", "lyzr_ids")} for it in items]
    (REPORTS / "lyzr_rag_bench.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
