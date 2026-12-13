"""
Clause Fact Extractor (local agent, Gemma worker on the lab box, no paid API).

Official clause text is often OCR noise: broken lines, stray symbols, table fragments. This agent reads one clause at a time and copies
out the few facts an owner cares about (limit, who can apply, collateral, fee, tenure, interest) so the clause card can show a clean
"Key facts" line above the official wording.

The model only SELECTS spans. Every value it returns must be found, word for word (ignoring case, spacing and line breaks), inside
the clause it came from, otherwise that value is dropped. Nothing is paraphrased and nothing is computed, so a fact on screen is always
a quote from the source. Results are stored in `clause_facts`; a failed or empty extraction stores nothing the UI would show.

Run in the background, resumable:  python -m backend.agents.clause_facts --limit 200
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import psycopg

FIELDS = ("limit", "who", "collateral", "fee", "tenure", "interest")
MAX_SPAN = 140
MIN_CLAUSE_CHARS = 60
EXTRACTOR = "gemma-3-4b-it/verbatim-v2"

SYSTEM = (
    "You copy facts out of one government scheme clause. Copy short exact phrases from the clause. Never reword, never add, never "
    "calculate. If the clause does not say something, leave that field empty."
)
SCHEMA = '{"limit": "", "who": "", "collateral": "", "fee": "", "tenure": "", "interest": ""}'


def ensure(conn: psycopg.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS clause_facts (
               clause_id    BIGINT PRIMARY KEY REFERENCES scheme_clauses(id) ON DELETE CASCADE,
               facts        JSONB       NOT NULL,
               extractor    TEXT        NOT NULL,
               extracted_at TIMESTAMPTZ NOT NULL DEFAULT now()
           )""")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w₹%./-]+", " ", s or "").lower()).strip()


# A quote can be real and still filed under the wrong label (a tenure under "limit"), so each label also has to look like itself.
_SHAPE = {
    "limit": re.compile(r"(₹|\brs\b|\binr\b|\blakhs?\b|\bcrores?\b|\d{4,})", re.I),
    "fee": re.compile(r"(₹|\brs\b|\binr\b|%|\bfree\b|\bnil\b|waiv)", re.I),
    "interest": re.compile(r"(%|\binterest[- ]free\b|subvention)", re.I),
    "tenure": re.compile(r"(year|month|day|week|tenure|repay|moratorium|yrs?)", re.I),
    "collateral": re.compile(r"(collateral|security|guarantee|hypothec|mortgage|pledge|lien)", re.I),
}


# A quote can look right and still belong to another subject (a guarantee-fee rate filed under "interest"). The label's own word has to
# appear within NEAR characters of the quote in the clause. "who" and "collateral" are phrases that carry their own meaning.
NEAR = 90
_CONTEXT = {
    "limit": re.compile(r"\b(loans?|limit|up ?to|upto|amount|credit|finance|assistance|cover(age)?|ceiling|maximum|project cost)\b", re.I),
    "fee": re.compile(r"\b(fees?|charges?|premium|payable|free|waiv\w*|rate)\b", re.I),
    "interest": re.compile(r"\b(interest|subvention|rate of interest|roi)\b", re.I),
    "tenure": re.compile(r"\b(tenure|repay\w*|period|moratorium|term|years?|months?)\b", re.I),
}


def _near_ok(label: str, quote_norm: str, hay: str) -> bool:
    rx = _CONTEXT.get(label)
    if rx is None:
        return True
    i = hay.find(quote_norm)
    if i < 0:
        return False
    window = hay[max(0, i - NEAR): i + len(quote_norm) + NEAR]
    window = window.replace(quote_norm, " ", 1)  # the quote itself does not count as its own context
    return bool(rx.search(window))


def keep_verbatim(raw: dict, clause_text: str) -> dict[str, str]:
    """The gate: only values that are literally in the clause, and look like their label, survive."""
    hay = _norm(clause_text)
    out: dict[str, str] = {}
    for k in FIELDS:
        v = raw.get(k)
        if not isinstance(v, str):
            continue
        v = " ".join(v.split())
        n = _norm(v)
        shape = _SHAPE.get(k)
        if k == "who" and len(v.split()) < 3:  # a bare name ("CGTMSE") says nothing about who may apply
            continue
        if 2 <= len(v) <= MAX_SPAN and n and n in hay and (shape is None or shape.search(v)) and _near_ok(k, n, hay):
            out[k] = v
    return out


def extract_one(llm, clause_text: str) -> dict[str, str]:
    raw = llm.json_call(SYSTEM, f"<clause>\n{clause_text[:1800]}\n</clause>", schema_hint=SCHEMA, max_tokens=260, retries=0,
                        agent="clause_facts")
    return keep_verbatim(raw if isinstance(raw, dict) else {}, clause_text)


def facts_for(conn: psycopg.Connection, clause_ids) -> dict[int, list[dict]]:
    """clause id -> [{label, value}] for the clause cards. Missing table or no rows means no facts, never an error."""
    ids = [int(i) for i in (clause_ids or [])]
    if not ids:
        return {}
    try:
        rows = conn.execute("SELECT clause_id, facts FROM clause_facts WHERE clause_id = ANY(%s)", (ids,)).fetchall()
    except psycopg.errors.UndefinedTable:
        conn.rollback()
        return {}
    return {cid: [{"label": k, "value": f[k]} for k in FIELDS if f.get(k)] for cid, f in rows if f}


_PRIORITY = ("MUDRA", "PMEGP", "CGTMSE", "STAND", "PM_SVA", "PMSVA", "UDYAM", "JAN_SAMARTH", "PMFME")


def _todo(conn: psycopg.Connection, limit: int) -> list[tuple[int, str, str]]:
    rows = conn.execute(
        """SELECT c.id, c.scheme_code, c.clause_text FROM scheme_clauses c
             LEFT JOIN clause_facts f ON f.clause_id = c.id
            WHERE c.superseded_at IS NULL AND f.clause_id IS NULL AND length(c.clause_text) >= %s
            ORDER BY c.id""", (MIN_CLAUSE_CHARS,)).fetchall()
    rows.sort(key=lambda r: (0 if any(p in (r[1] or "").upper() for p in _PRIORITY) else 1, r[0]))
    return rows[:limit]


def run(conninfo: str, limit: int = 100, workers: int = 2, llm=None) -> dict:
    from ..config import LLMSettings
    from ..llm import LLM

    llm = llm or LLM(LLMSettings.from_env_worker())
    with psycopg.connect(conninfo) as conn:
        ensure(conn)
        conn.commit()
        todo = _todo(conn, limit)
    done = kept = empty = failed = 0
    t0 = time.time()

    def work(row):
        cid, _code, text = row
        try:
            return cid, extract_one(llm, text), None
        except Exception as exc:  # one bad clause must not stop the batch
            return cid, None, repr(exc)[:160]

    with psycopg.connect(conninfo) as conn, ThreadPoolExecutor(max_workers=workers) as pool:
        for cid, facts, err in pool.map(work, todo):
            done += 1
            if err:
                failed += 1
                continue
            conn.execute(
                "INSERT INTO clause_facts(clause_id, facts, extractor) VALUES (%s, %s, %s) "
                "ON CONFLICT (clause_id) DO UPDATE SET facts=EXCLUDED.facts, extractor=EXCLUDED.extractor, extracted_at=now()",
                (cid, json.dumps(facts), EXTRACTOR))
            conn.commit()
            kept += bool(facts)
            empty += not facts
            if done % 10 == 0:
                print(f"[clause_facts] {done}/{len(todo)}  with facts {kept}  empty {empty}  failed {failed}  "
                      f"{(time.time() - t0) / done:.1f}s each", file=sys.stderr, flush=True)
    return {"processed": done, "with_facts": kept, "empty": empty, "failed": failed, "seconds": round(time.time() - t0)}


if __name__ == "__main__":
    from ..config import DBSettings

    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    print(json.dumps(run(DBSettings.from_env().conninfo, a.limit, a.workers)))
