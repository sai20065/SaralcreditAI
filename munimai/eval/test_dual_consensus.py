"""Dual-retriever consensus: BM25 and dense (BGE-M3) as two independent paths to the same fact,
mirroring the paper's redundancy idea at the system level. No database, no embedding service."""

from backend.agents.scheme import (
    CONSENSUS_HIGH, CONSENSUS_TOPK, KnowledgeLadder, LadderResult, SchemeAnswer, _consensus,
)


def test_consensus_single_when_either_list_empty():
    assert _consensus([], [1, 2, 3])[0] == "single"
    assert _consensus([1, 2, 3], [])[0] == "single"
    assert _consensus([], [])[0] == "single"


def test_consensus_high_when_top_lists_overlap_enough():
    # 5 shared of 11 unique → Jaccard = 5/11 ≈ 0.45, over the 0.4 threshold
    label, overlap = _consensus([1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 4, 5, 9, 10, 11])
    assert label == "high"
    assert overlap == 5


def test_consensus_low_when_top_lists_diverge():
    label, overlap = _consensus([1, 2, 3, 4, 5, 6, 7, 8], [9, 10, 11, 12, 13, 14, 15, 16])
    assert label == "low"
    assert overlap == 0


def test_consensus_low_with_one_shared():
    # 1 shared, 15 total unique → Jaccard = 1/15 ≈ 0.067, well under the threshold
    label, overlap = _consensus([1, 2, 3, 4, 5, 6, 7, 8], [1, 9, 10, 11, 12, 13, 14, 15])
    assert label == "low"
    assert overlap == 1


def test_consensus_threshold_boundary_is_strict():
    # 3 shared, 13 total unique → 3/13 ≈ 0.23, still low
    label, _ = _consensus([1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 9, 10, 11, 12, 13, 14, 15])
    assert label == "low"
    # at 0.4 exactly it is high
    assert _consensus([1, 2, 3, 4], [1, 2, 3, 5])[0] == "high"


def test_topk_constant_matches_test_fixture():
    assert CONSENSUS_TOPK == 8
    assert 0.3 < CONSENSUS_HIGH < 0.5


def _make_result(tier: str, cited: list[int], held: bool = False) -> LadderResult:
    ans = SchemeAnswer(text="x", scheme_code="PMEGP", cited_clause_ids=cited, retrieved_clause_ids=[1, 2])
    return LadderResult(tier=tier, text="x", answer=ans, claim=None, source="clauses", held=held)


def test_ladder_holds_retrieval_when_consensus_is_low_and_tries_web():
    calls = []

    def kb(q, i, s):
        calls.append("kb"); return None

    def cache(q, i, s):
        calls.append("cache"); return None

    def retrieve(q, i, s):
        calls.append("retrieve")
        return _make_result("retrieval", cited=[7], held=True)        # cited ids exist but retrievers disagreed

    def web(q, i, s):
        calls.append("web")
        return LadderResult(tier="web", text="official page says X", source="mudra.org.in")

    res = KnowledgeLadder(kb=kb, cache=cache, retrieve=retrieve, web=web).run("q", "scheme_qa")
    assert calls == ["kb", "cache", "retrieve", "web"]                 # web WAS tried as second opinion
    assert res.tier == "web"
    assert res.tried == ["kb", "cache", "retrieval", "web"]


def test_ladder_keeps_retrieval_when_consensus_is_high():
    def kb(q, i, s): return None
    def cache(q, i, s): return None
    def retrieve(q, i, s): return _make_result("retrieval", cited=[7], held=False)
    def web(q, i, s): raise AssertionError("web must not be called when retrieval is confident")

    res = KnowledgeLadder(kb=kb, cache=cache, retrieve=retrieve, web=web).run("q", "scheme_qa")
    assert res.tier == "retrieval"
    assert res.answer.cited_clause_ids == [7]


def test_ladder_falls_back_to_held_retrieval_when_web_fails():
    def kb(q, i, s): return None
    def cache(q, i, s): return None
    def retrieve(q, i, s): return _make_result("retrieval", cited=[7], held=True)
    def web(q, i, s): return None                                     # web rung gave nothing

    res = KnowledgeLadder(kb=kb, cache=cache, retrieve=retrieve, web=web).run("q", "scheme_qa")
    assert res.tier == "retrieval"                                    # fell back to the held retrieval answer
    assert res.answer.cited_clause_ids == [7]
    assert res.tried == ["kb", "cache", "retrieval", "web"]
