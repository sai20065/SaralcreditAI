"""Unit tests for the Council engine (backend/agents/council).

Pure decision logic plus the orchestrator with fake proposers -- no DB, no model.
"""
from backend.agents import council


def _c(agent, text, ids, *, source="clause", faith_ok=True, number=None):
    d = {"agent": agent, "text": text, "clause_ids": ids, "source": source, "faith_ok": faith_ok}
    if number is not None:
        d["number"] = number
    return d


def test_agreement_on_clauses_is_verified():
    d = council.decide([_c("scheme", "Yes, under MUDRA.", [10, 11]),
                        _c("advisor", "MUDRA fits.", [10, 11])])
    assert d["trust"] == "verified"
    assert d["agreement"] == "strong"
    assert d["consensus_clause_ids"] == [10, 11]


def test_different_clauses_is_a_split_not_verified():
    d = council.decide([_c("scheme", "MUDRA.", [10, 11]),
                        _c("advisor", "PMEGP.", [20])])
    assert d["trust"] == "indicative"
    assert d["agreement"] in ("split", "weak")
    assert any("different clauses" in x["why"] for x in d["dissent"])


def test_number_disagreement_is_flagged():
    d = council.decide([_c("credit", "About 3 lakh.", [10], number=300000),
                        _c("advisor", "About 3.9 lakh.", [10], number=390000)])
    assert d["number"]["agree"] is False
    assert d["number"]["low"] == 300000 and d["number"]["high"] == 390000
    assert d["trust"] == "indicative"


def test_unfaithful_candidate_is_dropped():
    d = council.decide([_c("scheme", "Hallucinated.", [10], faith_ok=False),
                        _c("advisor", "Grounded.", [11], faith_ok=True)])
    assert d["chosen"]["agent"] == "advisor"
    assert d["trust"] == "verified"


def test_nothing_faithful_is_insufficient_when_ungrounded():
    d = council.decide([_c("a", "guess", [], source="model", faith_ok=False),
                        _c("b", "guess", [], source="model", faith_ok=False)])
    assert d["trust"] == "insufficient"


def test_disabled_returns_none(monkeypatch):
    monkeypatch.delenv("COUNCIL", raising=False)
    assert council.run("q", "eligibility", [lambda: _c("s", "x", [1])]) is None


def test_wrong_intent_returns_none(monkeypatch):
    monkeypatch.setenv("COUNCIL", "1")
    assert council.run("q", "smalltalk", [lambda: _c("s", "x", [1])]) is None


def test_convenes_and_returns_best(monkeypatch):
    monkeypatch.setenv("COUNCIL", "1")
    res = council.run("Am I eligible for MUDRA?", "eligibility",
                      [lambda: _c("scheme", "Yes, under MUDRA.", [10, 11]),
                       lambda: _c("advisor", "MUDRA fits.", [10, 11])],
                      faith_check=lambda c: (True, []))
    assert res is not None
    assert res["trust"] == "verified"
    assert res["clause_ids"] == [10, 11]
    assert res["n_proposers"] == 2


def test_rerank_fuses_ranked_lists():
    bm25 = [10, 11, 12]
    emb = [12, 10, 99]
    out = council.rerank([bm25, emb])
    assert out[0] == 10                      # ranked high by both signals
    assert set(out) == {10, 11, 12, 99}


def test_rrf_scores_respects_weights():
    # the retriever's fusion: a heavier list pulls its top item up
    s = council.rrf_scores([[1, 2], [2, 1]], k=0, weights=[3.0, 1.0])
    assert s[1] > s[2]                        # id 1 is rank 0 in the heavier list
    order = council.rerank([[1, 2], [2, 1]], k=0, weights=[3.0, 1.0])
    assert order[0] == 1


def test_judge_picks_the_declared_index():
    cands = [_c("a", "weaker", [1]), _c("b", "grounded", [2])]
    assert council.judge(cands, lambda p: '{"best": 1, "why": "grounded"}') == 1


def test_judge_rejects_garbage_or_out_of_range():
    cands = [_c("a", "x", [1]), _c("b", "y", [2])]
    assert council.judge(cands, lambda p: "no json here") is None
    assert council.judge(cands, lambda p: '{"best": 9}') is None


def test_a_failing_proposer_does_not_break_the_turn(monkeypatch):
    monkeypatch.setenv("COUNCIL", "1")
    def boom():
        raise RuntimeError("proposer crashed")
    res = council.run("Am I eligible?", "eligibility",
                      [boom, lambda: _c("advisor", "MUDRA fits.", [10])],
                      faith_check=lambda c: (True, []))
    assert res is not None
    assert res["chosen_agent"] == "advisor"
