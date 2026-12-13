"""
The Scheme agent.

Given a business profile and a question, it decides whether the business looks
eligible for a MUDRA category, and it may ONLY argue from clauses retrieved out
of the database. The model phrases the answer; it does not supply the facts.

The flow that keeps it honest:
  1. retrieve the most relevant clauses across ALL loaded schemes (Postgres,
     official sources only), or only one scheme if the caller names it
  2. hand ONLY those clauses to the model, with their ids
  3. the model returns a verdict plus the ids of the clauses it relied on
  4. we keep only ids that were actually in the retrieved set (no hallucinated ids)
  5. the Verifier then confirms those ids are real and current before the owner
     sees anything

So a clause the model invents cannot become a citation: step 4 drops unknown
ids, and step 5 blocks the claim if nothing real is left.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Optional

import psycopg

from .. import embed_client
from typing import TYPE_CHECKING

from ..llm import LLM
from ..trace import Trace
from .verifier import Claim

if TYPE_CHECKING:
    from .bus import AgentBus


@dataclass
class SchemeAnswer:
    text: str
    scheme_code: str
    cited_clause_ids: list[int]
    retrieved_clause_ids: list[int]


_SYSTEM = (
    "You are a cautious adviser on Indian government loan, subsidy and startup-funding "
    "schemes for micro-enterprises. You may ONLY use the numbered clauses provided; each "
    "is labelled with its scheme. Never state an eligibility rule, amount, rate or "
    "subsidy that is not in them. Name the scheme(s) your answer relies on. If the "
    "clauses come from different schemes, do not mix their rules: keep each scheme's "
    "rules separate. If the clauses do not settle the question, say what is still "
    "needed. Never say a scheme does NOT offer something just because the clauses you were given do not "
    "mention it: say that the clauses you have do not state it. Do not claim any application was filed or submitted. "
    "If the question is NOT about loans, subsidies, eligibility, documents or scheme "
    "rules, do NOT force an answer from the clauses: set cited_ids to [] and say in "
    "answer that this question is outside your scheme knowledge."
)

_STOP = frozenset(
    "the a an and or of to in for on is are was be can could do does did i my me we our you your "
    "it this that with from as at by how what which who when where why any have has will would "
    "should about get need want under into than then there their them also not no yes".split())

# words an owner uses for a scheme -> family key (forces that scheme into the candidate set)
_ALIASES = {
    "pmegp": "PMEGP", "employment generation": "PMEGP",
    "cgtmse": "CGTMSE", "credit guarantee": "CGTMSE", "guarantee fund": "CGTMSE",
    "svanidhi": "PM_SVANIDHI", "street vendor": "PM_SVANIDHI",
    "stand-up": "STANDUP_INDIA", "standup": "STANDUP_INDIA", "stand up": "STANDUP_INDIA",
    "vishwakarma": "PM_VISHWAKARMA", "artisan": "PM_VISHWAKARMA",
    "nsic": "NSIC", "single point registration": "NSIC", "raw material assistance": "NSIC",
    "sidbi": "SIDBI",
    "seed fund": "SISFS", "sisfs": "SISFS",
    "startup": "STARTUP_INDIA", "start-up": "STARTUP_INDIA", "dpiit": "STARTUP_INDIA",
    "fund of funds": "STARTUP_PLAYBOOK",
    "mudra": "MUDRA", "shishu": "MUDRA", "kishore": "MUDRA", "tarun": "MUDRA",
    "udyam": "UDYAM", "msme classification": "UDYAM", "msme definition": "UDYAM", "micro enterprise": "UDYAM",
    "nidhi": "NIDHI", "prayas": "NIDHI",
    "jan samarth": "JAN_SAMARTH", "jansamarth": "JAN_SAMARTH",
    "uttar pradesh": "UP_MSME_POLICY", "up msme": "UP_MSME_POLICY",
    "gujarat": "GUJARAT_IND_POLICY_2022",
    "tamil nadu": "TAMILNADU_STARTUP_POLICY", "tamilnadu": "TAMILNADU_STARTUP_POLICY",
    "andhra pradesh": "ANDHRA_PRADESH_STARTUP_POLICY_2024_29",
    "karnataka": "KARNATAKA_INDUSTRIAL_POLICY_2025_30",
    "telangana": "TELANGANA_MSME_HANDBOOK_2024", "we-hub": "TELANGANA_MSME_HANDBOOK_2024", "wehub": "TELANGANA_MSME_HANDBOOK_2024",
    "clcss": "TELANGANA_MSME_HANDBOOK_2024", "sclcss": "TELANGANA_MSME_HANDBOOK_2024",
    "credit linked capital subsidy": "TELANGANA_MSME_HANDBOOK_2024", "cluster development": "TELANGANA_MSME_HANDBOOK_2024",
}


def _family(scheme_code: str) -> str:
    return "MUDRA" if scheme_code.startswith("MUDRA") else scheme_code


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if len(w) < 3 or w in _STOP:
            continue
        out.append(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


RRF_K = 60
DENSE_MIN = 0.50      # cosine floor for a dense hit to count at all
DENSE_TOP = 24
BM25_W, DENSE_W = 1.0, 2.0      # fusion weights, picked from an 18-setting grid on eval/benchmark/retrieval_bench.py

# Dual-retriever agreement. BM25 and dense are two independent "paths" to the same fact (the paper's
# redundancy idea at the system level). When they converge on the same clauses, confidence is high and
# we trust the retrieval rung; when they diverge, we flag it so the ladder can seek a second opinion.
CONSENSUS_TOPK = 8
CONSENSUS_HIGH = 0.4             # Jaccard over top-K; >= 0.4 means ~3/8 agree, a strong signal with K=8


def _consensus(bm_ids: list[int], dense_ids: list[int]) -> tuple[str, int]:
    """("high"|"low"|"single", intersection_size). "single" when either retriever is absent."""
    if not bm_ids or not dense_ids:
        return "single", 0
    a, b = set(bm_ids), set(dense_ids)
    inter = len(a & b)
    union = len(a | b) or 1
    return ("high" if inter / union >= CONSENSUS_HIGH else "low", inter)


def rank_clauses(rows: list[tuple[int, str, str, str]], question: str,
                 limit: int = 12, max_schemes: int = 3,
                 dense_ranks: Optional[dict[int, int]] = None) -> list[tuple[int, str, str, str]]:
    """BM25-style relevance over every current clause, then keep the best 1-3
    schemes so one answer never mixes unrelated schemes' rules.
    rows: (id, scheme_code, clause_ref, text).
    dense_ranks: optional {clause id: 0-based rank} from embedding search; when given, BM25 and
    dense ranks are merged by reciprocal rank fusion before the scheme-family step."""
    q = _tokens(question)
    if not rows or (not q and not dense_ranks):
        return []
    docs = [_tokens(f"{r[1].replace('_', ' ')} {r[3]}") for r in rows]
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1
    df = Counter(w for d in docs for w in set(d))
    k1, b = 1.5, 0.75
    qset = set(q)
    scores = []
    for d in docs:
        tf = Counter(d)
        sc = 0.0
        for w in qset:
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                sc += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avg))
        scores.append(sc)

    if dense_ranks:
        from . import council as _council       # one shared, tested RRF implementation
        order = sorted(range(n), key=lambda i: -scores[i])
        bm_list = [rows[i][0] for i in order if scores[i] > 0]
        dense_list = [cid for cid, _ in sorted(dense_ranks.items(), key=lambda kv: kv[1])]
        fused = _council.rrf_scores([bm_list, dense_list], k=RRF_K, weights=[BM25_W, DENSE_W])
        scores = [fused.get(r[0], 0.0) for r in rows]

    ql = question.lower()
    named = {fam for alias, fam in _ALIASES.items() if alias in ql}

    by_fam: dict[str, list[float]] = {}
    for r, sc in zip(rows, scores):
        by_fam.setdefault(_family(r[1]), []).append(sc)
    fam_total = {f: sum(sorted(v, reverse=True)[:3]) for f, v in by_fam.items()}
    for f in named:                       # an explicit scheme name always wins a slot
        fam_total[f] = fam_total.get(f, 0.0) + 1000.0
    best = max(fam_total.values(), default=0.0)
    if best <= 0:
        return []
    chosen = [f for f, v in sorted(fam_total.items(), key=lambda kv: -kv[1])
              if v >= 0.5 * best][:max_schemes]

    ranked = sorted(
        ((sc, r) for r, sc in zip(rows, scores) if _family(r[1]) in chosen and sc > 0),
        key=lambda x: -x[0])
    return [r for _, r in ranked[:limit]]


class SchemeAgent:
    def __init__(self, conn: psycopg.Connection, llm: LLM, *, bus: Optional["AgentBus"] = None) -> None:
        self.conn = conn
        self.llm = llm
        self.bus = bus
        self.last_method = "bm25"
        self.last_consensus = "single"              # dual-retriever agreement: "high" | "low" | "single"
        self.last_consensus_overlap = 0             # number of clause ids shared between BM25 and dense top-K

    def ladder(self, business_id: int, question: str, intent: str, slots: Optional[dict] = None, **kw) -> "LadderResult":
        """Answer through the knowledge ladder (kb, cache, retrieval, web). See the end of this file."""
        return _scheme_ladder(self, business_id, question, intent, slots, **kw)

    def cache_put(self, business_id: int, intent: str, slots: Optional[dict], question: str, answer: SchemeAnswer, **kw) -> None:
        """Keep an answer that has passed the Verifier so the same owner asking the same question does not call the model again."""
        _scheme_cache_put(self, business_id, intent, slots, question, answer, **kw)

    def retrieve(self, scheme_code: Optional[str] = None, limit: int = 12,
                 question: str = "") -> list[tuple[int, str, str, str]]:
        """Current clauses as (id, scheme_code, clause_ref, text).
        With a scheme_code: that scheme (plus the general MUDRA rules) as before.
        Without: relevance search across every loaded scheme."""
        if scheme_code:
            rows = self.conn.execute(
                """SELECT id, scheme_code, clause_ref, clause_text FROM scheme_clauses
                   WHERE superseded_at IS NULL
                     AND (scheme_code = %s OR scheme_code = 'MUDRA_GENERAL')
                   ORDER BY scheme_code, clause_ref LIMIT %s""",
                (scheme_code, limit)).fetchall()
            return [(r[0], r[1], r[2], r[3]) for r in rows]
        rows = self.conn.execute(
            """SELECT id, scheme_code, clause_ref, clause_text FROM scheme_clauses
               WHERE superseded_at IS NULL""").fetchall()
        tuples = [(r[0], r[1], r[2], r[3]) for r in rows]
        dense = self._dense_ranks(question)
        self.last_method = "hybrid" if dense else "bm25"

        # Dual-retriever consensus: compare BM25-only top-K against dense-only top-K before fusion.
        if dense and question.strip():
            bm_only = rank_clauses(tuples, question, limit=CONSENSUS_TOPK, max_schemes=99)
            bm_ids = [r[0] for r in bm_only]
            dense_ids = [cid for cid, rk in sorted(dense.items(), key=lambda kv: kv[1])[:CONSENSUS_TOPK]]
            self.last_consensus, self.last_consensus_overlap = _consensus(bm_ids, dense_ids)
        else:
            self.last_consensus, self.last_consensus_overlap = "single", 0

        return rank_clauses(tuples, question, limit, dense_ranks=dense)

    def _dense_ranks(self, question: str) -> dict[int, int]:
        """{clause id: rank} from the embedding search, or {} when the service or the vectors are missing."""
        if not question.strip():
            return {}
        vec = embed_client.embed([question], timeout=6)
        if not vec:
            return {}
        try:
            rows = self.conn.execute(
                """SELECT id, 1 - (embedding <=> %s::vector) AS sim FROM scheme_clauses
                   WHERE superseded_at IS NULL AND embedding IS NOT NULL
                   ORDER BY embedding <=> %s::vector LIMIT %s""",
                (embed_client.to_pg(vec[0]), embed_client.to_pg(vec[0]), DENSE_TOP)).fetchall()
        except psycopg.Error:
            self.conn.rollback()
            return {}
        return {r[0]: pos for pos, r in enumerate([r for r in rows if r[1] >= DENSE_MIN])}

    def answer(
        self,
        business_id: int,
        question: str,
        scheme_code: Optional[str] = None,
        *,
        trace: Optional[Trace] = None,
        memory: str = "",
        revise: str = "",
    ) -> tuple[SchemeAnswer, Claim]:
        if trace:
            trace.emit("scheme", "agent_start", {"question": question,
                                                 "scheme": scheme_code or "auto"})
        clauses = self.retrieve(scheme_code, question=question)
        retrieved_ids = [c[0] for c in clauses]
        if trace:
            trace.emit("scheme", "tool_call",
                       {"retrieved": len(clauses), "clause_ids": retrieved_ids, "method": self.last_method,
                        "consensus": self.last_consensus, "consensus_overlap": self.last_consensus_overlap,
                        "schemes": sorted({_family(c[1]) for c in clauses})},
                       tool_name="kb.retrieve")

        clause_block = "\n".join(
            f"[{cid}] ({code} / {ref}) {text}" for cid, code, ref, text in clauses)
        bus_ctx = self.bus.summary_for_prompt() if self.bus else ""
        user = (
            f"Business question: {question}\n\n"
            + (f"{bus_ctx}\n\n" if bus_ctx else "")
            + (f"{memory}\n\n" if memory else "")
            + (f"Your previous answer was rejected by the checker: {revise}. Revise it: use only the numbered "
               "clauses below and cite their numbers.\n\n" if revise else "")
            + f"Clauses you may use:\n{clause_block}\n\n"
            "Answer the question, naming the scheme(s) used and citing clause numbers. "
            'Return JSON: {"answer": "<plain-language answer naming the scheme and the clause '
            'numbers you used>", "cited_ids": [<clause numbers>]}'
        )
        parsed = self.llm.json_call(
            _SYSTEM, user,
            schema_hint='{"answer": string, "cited_ids": [int]}',
            trace=trace, agent="scheme", max_tokens=400,
        )

        answer_text = str(parsed.get("answer", "")).strip()
        raw_ids = parsed.get("cited_ids", []) or []
        # keep only ids that were actually retrieved (drop any hallucinated id)
        retrieved_set = set(retrieved_ids)
        cited = [int(i) for i in raw_ids if isinstance(i, (int, str))
                 and str(i).isdigit() and int(i) in retrieved_set]
        dropped = [i for i in raw_ids if i not in cited]
        if trace and dropped:
            trace.emit("scheme", "verifier",
                       {"dropped_unknown_ids": dropped,
                        "note": "model cited ids that were not retrieved"})

        claim = Claim(
            business_id=business_id,
            agent="scheme",
            text=answer_text,
            cited_clause_ids=cited,
            needs_citation=True,
            check_faithfulness=True,
        )
        if trace:
            trace.emit("scheme", "agent_end",
                       {"answer": answer_text[:300], "cited": cited})
        code_by_id = {c[0]: c[1] for c in clauses}
        used = [code_by_id[i] for i in (cited or retrieved_ids) if i in code_by_id]
        resolved = scheme_code or (Counter(used).most_common(1)[0][0] if used else "")
        return (
            SchemeAnswer(answer_text, resolved, cited, retrieved_ids),
            claim,
        )


# =====================================================================================================
# The knowledge ladder
#
# Four rungs, cheapest and most certain first. A question stops at the first rung that answers it.
#   1. kb         a clause in backend/kb/*.json that the question names and matches word for word: shown verbatim,
#                 no model. Only when the owner named the scheme, so a loose match never passes for an answer.
#   2. cache      an answer this exact question (same intent, same slots, same words) already got and that passed the
#                 Verifier. No model call. The Verifier still re-checks the cited clauses are current.
#   3. retrieval  BM25 + BGE-M3 over the clause chunks, then the model words the answer from them (the code above).
#   4. web        last resort. An official page is searched, the passage that matches is passed through the Reframer,
#                 and the result is shown only if every number survived. If it did not, nothing from the web is shown:
#                 UNVERIFIED_WEB is. With the Reframer off or absent this rung is skipped and the old behaviour stands.
# =====================================================================================================
import hashlib
import json
import os
import time
from dataclasses import field
from pathlib import Path
from typing import Callable

_BACKEND = Path(__file__).resolve().parents[1]
KB_DIR = _BACKEND / "kb"
CACHE_DIR = _BACKEND / "cache" / "answers"
CACHE_TTL_S = float(os.environ.get("ANSWER_CACHE_TTL_DAYS", "7")) * 86400
KB_MIN_OVERLAP = 2
KB_MIN_RATIO = 0.5
UNVERIFIED_WEB = ("I couldn't verify this from an official page — try asking me about MUDRA, PMEGP, CGTMSE, "
                  "SVANidhi, Stand-Up India or Startup India directly.")
_SCHEME_NAME_TOKENS = frozenset("mudra pmegp cgtmse svanidhi standup startup sidbi nsic udyam nidhi prayas sisfs "
                                "vishwakarma clcss sclcss dpiit".split())


@dataclass
class LadderResult:
    tier: str                                   # kb | cache | retrieval | web | suppressed | miss
    text: str = ""
    answer: Optional[SchemeAnswer] = None       # kb / cache / retrieval: the claim goes through the Verifier
    claim: Optional[Claim] = None
    source: str = ""
    tried: list[str] = field(default_factory=list)
    held: bool = False                          # retrieval wants a second opinion (low dual-retriever consensus)


def answer_key(intent: str, slots: Optional[dict], question: str = "") -> str:
    """sha1 of the intent, the sorted slots and the question's content words. The words are in the key because two
    different questions can share an intent and have no slots at all; keyed on intent and slots alone they would collide."""
    parts = [intent or "", json.dumps(sorted((str(k), str(v)) for k, v in (slots or {}).items())),
             " ".join(sorted(set(_tokens(question))))]
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()


class AnswerCache:
    """One small JSON file per answer under backend/cache/answers/."""

    def __init__(self, directory: Optional[Path] = None, ttl_s: Optional[float] = None) -> None:
        self.dir = Path(directory) if directory is not None else CACHE_DIR
        self.ttl = CACHE_TTL_S if ttl_s is None else ttl_s

    def get(self, key: str) -> Optional[dict]:
        p = self.dir / f"{key}.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if time.time() - float(data.get("stored_at", 0)) > self.ttl or not data.get("text"):
            return None
        return data

    def put(self, key: str, data: dict) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / f"{key}.tmp"
            tmp.write_text(json.dumps({**data, "stored_at": time.time()}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.dir / f"{key}.json")
        except OSError:
            pass                                # a cache that cannot be written is just a cache that misses


_KB_CACHE: Optional[list[dict]] = None


def _kb_clauses(kb_dir: Optional[Path] = None) -> list[dict]:
    global _KB_CACHE
    if kb_dir is None and _KB_CACHE is not None:
        return _KB_CACHE
    rows: list[dict] = []
    for p in sorted(Path(kb_dir or KB_DIR).glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows += [c for c in data if isinstance(c, dict) and c.get("clause_text") and c.get("scheme_code")]
    if kb_dir is None:
        _KB_CACHE = rows
    return rows


def kb_lookup(question: str, slots: Optional[dict] = None, kb_dir: Optional[Path] = None) -> Optional[dict]:
    """The one clause from kb/*.json that the question names and matches, or None. Needs a named scheme (in the words or in
    slots['scheme']), at least KB_MIN_OVERLAP shared content words and KB_MIN_RATIO of the question's words, and a clear
    winner: a tie between clauses is not a match."""
    ql = (question or "").lower() + " " + str((slots or {}).get("scheme") or "").lower()
    named = {fam for alias, fam in _ALIASES.items() if alias in ql}
    if not named:
        return None
    q = {w for w in _tokens(question) if w not in _SCHEME_NAME_TOKENS}
    if not q:
        return None
    scored = []
    for c in _kb_clauses(kb_dir):
        if _family(c["scheme_code"]) not in named:
            continue
        words = set(_tokens(f"{c['clause_ref'].replace('.', ' ').replace('_', ' ')} {c['clause_text']}"))
        hit = len(q & words)
        scored.append((hit, hit / len(q), c))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    if not scored or scored[0][0] < KB_MIN_OVERLAP or scored[0][1] < KB_MIN_RATIO:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None
    return scored[0][2]


def relevant_passage(text: str, question: str, max_chars: int = 700, max_sentences: int = 3) -> str:
    """The sentences of a page that share the most words with the question, in page order. Keeps what is sent for
    reframing short enough that every number in it can be checked."""
    q = set(_tokens(question))
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(s.strip()) > 25]
    scored = sorted(((len(q & set(_tokens(s))), i) for i, s in enumerate(sents)), reverse=True)
    keep = sorted(i for sc, i in scored[:max_sentences] if sc > 0)
    return " ".join(sents[i] for i in keep)[:max_chars]


class KnowledgeLadder:
    """The four rungs as injected callables, so each can be tested without a database, a model or the network.
    Each rung returns a LadderResult, or None for 'not here, try the next'."""

    def __init__(self, *, kb: Callable, cache: Callable, retrieve: Callable, web: Callable) -> None:
        self._kb, self._cache, self._retrieve, self._web = kb, cache, retrieve, web

    def run(self, question: str, intent: str, slots: Optional[dict] = None) -> LadderResult:
        tried: list[str] = []
        held: Optional[LadderResult] = None
        for name, rung in (("kb", self._kb), ("cache", self._cache), ("retrieval", self._retrieve)):
            tried.append(name)
            res = rung(question, intent, slots or {})
            if res is None:
                continue
            res.tried = list(tried)
            if res.tier == "retrieval" and res.answer is not None and (not res.answer.cited_clause_ids or res.held):
                held = res                     # no citations, or BM25 and dense disagreed: the web gets a turn, this stays as the fallback
                continue
            return res
        tried.append("web")
        res = self._web(question, intent, slots or {})
        if res is not None and res.tier in ("web", "suppressed"):
            res.tried = tried
            return res
        if held is not None:
            held.tried = tried
            return held
        return LadderResult("miss", tried=tried)


def _scheme_ladder(self: "SchemeAgent", business_id: int, question: str, intent: str, slots: Optional[dict] = None, *,
                   trace: Optional[Trace] = None, memory: str = "", allow_web: bool = True, lang: str = "en",
                   cache: Optional[AnswerCache] = None) -> LadderResult:
    cache = cache or AnswerCache()
    key = answer_key(intent, {**(slots or {}), "_business": business_id}, question)   # per business: the wording may use that owner's books

    def rung_kb(q, i, s):
        c = kb_lookup(q, s)
        if c is None:
            return None
        row = self.conn.execute(
            "SELECT id FROM scheme_clauses WHERE scheme_code=%s AND clause_ref=%s AND superseded_at IS NULL ORDER BY id DESC LIMIT 1",
            (c["scheme_code"], c["clause_ref"])).fetchone()
        if not row:
            return None
        text = " ".join(c["clause_text"].split())[:600]
        body = f"{text}\n\nThis is the official wording ({c['scheme_code'].replace('_', ' ').title()}, {c['clause_ref']})."
        if trace:
            trace.emit("scheme", "tool_call", {"ladder": "kb", "clause": c["clause_ref"]}, tool_name="kb.lookup")
        return LadderResult("kb", body, SchemeAnswer(body, c["scheme_code"], [row[0]], [row[0]]),
                            Claim(business_id=business_id, agent="scheme", text=body, cited_clause_ids=[row[0]],
                                  needs_citation=True, check_faithfulness=False), c["clause_ref"])

    def rung_cache(q, i, s):
        hit = cache.get(key)
        if hit is None:
            return None
        ids = [int(x) for x in hit.get("cited_ids", [])]
        if trace:
            trace.emit("scheme", "tool_call", {"ladder": "cache", "key": key[:10]}, tool_name="answer.cache")
        return LadderResult("cache", hit["text"], SchemeAnswer(hit["text"], hit.get("scheme_code", ""), ids, ids),
                            Claim(business_id=business_id, agent="scheme", text=hit["text"], cited_clause_ids=ids,
                                  needs_citation=True, check_faithfulness=True), "cache")

    def rung_retrieval(q, i, s):
        ans, claim = self.answer(business_id, q, trace=trace, memory=memory)
        low = getattr(self, "last_consensus", "single") == "low"
        if low and trace:
            trace.emit("scheme", "route", {"consensus": "low", "overlap": getattr(self, "last_consensus_overlap", 0),
                                          "action": "will try web for a second opinion"})
        return LadderResult("retrieval", ans.text, ans, claim, "clauses" if not low else "clauses-low-consensus",
                            held=low)

    def rung_web(q, i, s):
        if not allow_web:
            return None
        from .. import websearch
        from . import lyzr_reframer as rf
        if not rf.enabled():
            return None
        if trace:
            trace.emit("web", "tool_call", {"query": q[:200]}, tool_name="web.search")
        try:
            hits = [h for h in websearch.search(q) if h.official]
        except Exception:
            hits = []
        for h in hits:
            passage = relevant_passage(h.page_text or h.snippet, q)
            if not passage:
                continue
            out = rf.reframe(q, passage, h.url, lang)
            if out["ok"]:
                return LadderResult("web", out["text"], source=rf.domain_of(h.url))
            if out["reason"] == "disabled":
                return None
            return LadderResult("suppressed", UNVERIFIED_WEB, source=rf.domain_of(h.url))
        return None

    return KnowledgeLadder(kb=rung_kb, cache=rung_cache, retrieve=rung_retrieval, web=rung_web).run(question, intent, slots)


def _scheme_cache_put(self: "SchemeAgent", business_id: int, intent: str, slots: Optional[dict], question: str,
                      answer: SchemeAnswer, cache: Optional[AnswerCache] = None) -> None:
    """Remember an answer that has passed the Verifier. Called by the gateway only after a pass."""
    if answer.cited_clause_ids and answer.text.strip():
        (cache or AnswerCache()).put(answer_key(intent, {**(slots or {}), "_business": business_id}, question),
                                     {"text": answer.text, "cited_ids": list(answer.cited_clause_ids),
                                      "scheme_code": answer.scheme_code, "intent": intent})

