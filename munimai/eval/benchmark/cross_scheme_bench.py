"""
Do the existing searches find the clauses that link two schemes? Run before
deciding whether a knowledge graph is worth building. Spends one Lyzr search
per question.

Gold ids were picked by hand from the clauses on 2026-12-01 (ids change when a
page is re-fetched).

Run (from munimai/):  python -m eval.benchmark.cross_scheme_bench
"""

from __future__ import annotations

import asyncio

import psycopg

from backend.agents.lyzr_client import build_studio
from backend.agents.lyzr_kb import KB_ID
from backend.agents.lyzr_tools import clause_id_of
from backend.agents.scheme import SchemeAgent
from backend.config import DBSettings

K = 8
VISHWAKARMA = {1248}
PMEGP_SECOND_LOAN = {1909, 1928, 1946}
PMEGP_CGTMSE = {1933}
SVANIDHI_CGTMSE = {1028}
NSIC_UDYAM = {1197}
PMEGP_UDYAM = {1910, 1929, 1947}

QUESTIONS = [
    ("I already took a MUDRA loan. Can I still apply for PM Vishwakarma?", VISHWAKARMA),
    ("I took a PM SVANidhi loan last year, am I eligible for PM Vishwakarma?", VISHWAKARMA),
    ("Maine pehle PMEGP loan liya tha, kya Vishwakarma yojana mil sakti hai?", VISHWAKARMA),
    ("My unit was financed under MUDRA. Can I get a second loan from PMEGP to upgrade it?", PMEGP_SECOND_LOAN),
    ("Can a PMEGP applicant use CGTMSE to get the loan without collateral?", PMEGP_CGTMSE),
    ("Are PM SVANidhi loans covered by the CGTMSE guarantee?", SVANIDHI_CGTMSE),
    ("Do I need Udyam registration to register with NSIC?", NSIC_UDYAM),
    ("Is Udyam registration compulsory for a second PMEGP loan?", PMEGP_UDYAM),
]


async def lyzr_search(questions: list[str]) -> list[list[int]]:
    studio = build_studio()
    try:
        kb = await studio.aget_knowledge_base(KB_ID)
        return [[clause_id_of(r) for r in await kb.aquery(q, top_k=K)] for q in questions]
    finally:
        await studio.aclose()


def main() -> None:
    questions = [q for q, _ in QUESTIONS]
    lyzr = asyncio.run(lyzr_search(questions))
    totals = [0, 0]
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        agent = SchemeAgent(conn, None)
        for (question, gold), found in zip(QUESTIONS, lyzr):
            local = [r[0] for r in agent.retrieve(question=question)][:K]
            ranks = [next((n for n, i in enumerate(ids, 1) if i in gold), None) for ids in (local, found)]
            totals = [t + (r is not None) for t, r in zip(totals, ranks)]
            print(f"local rank {str(ranks[0]):5} lyzr rank {str(ranks[1]):5} | {question}")
    print(f"\nfound in top {K}: local hybrid {totals[0]}/{len(QUESTIONS)}, Lyzr {totals[1]}/{len(QUESTIONS)}")


if __name__ == "__main__":
    main()
