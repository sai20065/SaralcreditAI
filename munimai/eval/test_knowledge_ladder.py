"""
The knowledge ladder in the scheme agent: kb clause, answer cache, retrieval, then the web through the Reframer.
Each rung is replaced by a recorder, so the tests show which rungs ran and which did not. No database, no model, no network:
the one test that goes through SchemeAgent.ladder uses a stand-in connection and a stand-in answer().
Run (from munimai/):  python -m pytest eval/test_knowledge_ladder.py -v
"""

from __future__ import annotations

import json
import time

import pytest

from backend import websearch
from backend.agents import lyzr_client, lyzr_reframer as rf
from backend.agents import scheme as S
from backend.agents.scheme import AnswerCache, KnowledgeLadder, LadderResult, SchemeAgent, SchemeAnswer, answer_key
from backend.agents.verifier import Claim


# ------------------------------------------------------------------------------ the pure ladder
def _result(tier, text="x", cited=(1,)):
    ans = SchemeAnswer(text, "MUDRA", list(cited), list(cited)) if tier in ("kb", "cache", "retrieval") else None
    return LadderResult(tier, text, ans, Claim(0, "scheme", text, list(cited)) if ans else None)


class Rungs:
    """Four recorders. `kb`, `cache`, `retrieve`, `web` hold what each rung returns (None = a miss)."""

    def __init__(self, kb=None, cache=None, retrieve=None, web=None):
        self.out = {"kb": kb, "cache": cache, "retrieve": retrieve, "web": web}
        self.calls: list[str] = []

    def _make(self, name):
        def rung(q, i, s):
            self.calls.append(name)
            return self.out[name]
        return rung

    def ladder(self):
        return KnowledgeLadder(kb=self._make("kb"), cache=self._make("cache"), retrieve=self._make("retrieve"), web=self._make("web"))


def test_a_kb_hit_short_circuits_everything_below_it():
    r = Rungs(kb=_result("kb"), cache=_result("cache"), retrieve=_result("retrieval"), web=_result("web"))
    got = r.ladder().run("q", "eligibility", {})
    assert got.tier == "kb" and r.calls == ["kb"] and got.tried == ["kb"]


def test_a_cache_hit_does_not_call_retrieval_or_the_web():
    r = Rungs(cache=_result("cache"), retrieve=_result("retrieval"), web=_result("web"))
    got = r.ladder().run("q", "eligibility", {})
    assert got.tier == "cache" and r.calls == ["kb", "cache"]          # retrieval is where the language model is called


def test_retrieval_with_citations_stops_the_ladder_before_the_web():
    r = Rungs(retrieve=_result("retrieval", cited=(7, 8)), web=_result("web"))
    got = r.ladder().run("q", "eligibility", {})
    assert got.tier == "retrieval" and r.calls == ["kb", "cache", "retrieve"]


def test_the_web_runs_only_when_every_earlier_rung_missed():
    r = Rungs(retrieve=_result("retrieval", cited=()), web=_result("web", "from an official page"))
    got = r.ladder().run("q", "eligibility", {})
    assert r.calls == ["kb", "cache", "retrieve", "web"] and got.tier == "web" and got.tried == ["kb", "cache", "retrieval", "web"]


def test_when_the_web_has_nothing_the_uncited_retrieval_answer_stands_as_before():
    r = Rungs(retrieve=_result("retrieval", "outside my scheme knowledge", cited=()), web=None)
    got = r.ladder().run("q", "eligibility", {})
    assert got.tier == "retrieval" and got.text == "outside my scheme knowledge"


def test_everything_missing_is_a_miss():
    assert Rungs().ladder().run("q", "eligibility", {}).tier == "miss"


def test_a_suppressed_web_result_is_returned_as_the_refusal():
    r = Rungs(retrieve=_result("retrieval", cited=()), web=LadderResult("suppressed", S.UNVERIFIED_WEB))
    assert r.ladder().run("q", "eligibility", {}).text == S.UNVERIFIED_WEB


# ------------------------------------------------------------------------------ rung 1: the kb files
def test_kb_lookup_finds_the_clause_a_question_names_and_matches():
    c = S.kb_lookup("what is the shishu loan limit in mudra")
    assert c and c["scheme_code"] == "MUDRA_SHISHU" and "50,000" in c["clause_text"]


@pytest.mark.parametrize("q", ["what is the weather today", "what is the loan limit", "", "hello"])
def test_kb_lookup_needs_a_named_scheme_and_real_overlap(q):
    assert S.kb_lookup(q) is None, "a loose match must never pass for an official answer"


def test_the_scheme_may_come_from_the_slots():
    assert S.kb_lookup("what is the shishu loan limit", {"scheme": "MUDRA"})["scheme_code"] == "MUDRA_SHISHU"


def test_a_tie_between_clauses_is_not_a_match(tmp_path):
    d = tmp_path
    (d / "x.json").write_text(json.dumps([
        {"scheme_code": "MUDRA_A", "clause_ref": "a.one", "clause_text": "Tenure repayment moratorium period"},
        {"scheme_code": "MUDRA_B", "clause_ref": "b.two", "clause_text": "Tenure repayment moratorium period"}]), encoding="utf-8")
    assert S.kb_lookup("mudra tenure repayment moratorium", kb_dir=d) is None


# ------------------------------------------------------------------------------ rung 2: the answer cache
def test_the_cache_key_depends_on_intent_slots_and_words_but_not_slot_order():
    a = answer_key("eligibility", {"scheme": "MUDRA", "state": "Karnataka"}, "Can I get a loan?")
    assert a == answer_key("eligibility", {"state": "Karnataka", "scheme": "MUDRA"}, "can i get a LOAN")
    assert a != answer_key("eligibility", {"scheme": "PMEGP", "state": "Karnataka"}, "Can I get a loan?")
    assert a != answer_key("fit", {"scheme": "MUDRA", "state": "Karnataka"}, "Can I get a loan?")
    assert answer_key("eligibility", {}, "mudra limit") != answer_key("eligibility", {}, "pmegp margin money"), \
        "two questions with no slots must not share an answer"


def test_cache_round_trip_expiry_and_a_corrupt_file(tmp_path):
    c = AnswerCache(tmp_path, ttl_s=60)
    assert c.get("k") is None
    c.put("k", {"text": "answer", "cited_ids": [1]})
    assert c.get("k")["text"] == "answer" and (tmp_path / "k.json").is_file()
    (tmp_path / "old.json").write_text(json.dumps({"text": "stale", "stored_at": time.time() - 3600}), encoding="utf-8")
    assert c.get("old") is None
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert c.get("bad") is None


def test_the_default_cache_lives_under_backend_cache_answers():
    assert S.CACHE_DIR.parts[-3:] == ("backend", "cache", "answers")


# ------------------------------------------------------------------------------ through SchemeAgent.ladder
class _Conn:
    """Stands in for the database connection: any clause lookup finds id 123."""
    def execute(self, *a, **k):
        class _R:
            def fetchone(self_inner):
                return (123,)
        return _R()


class _Calls:
    def __init__(self):
        self.model = 0
        self.web = 0
        self.reframer = 0


@pytest.fixture()
def world(monkeypatch, tmp_path):
    calls = _Calls()
    agent = SchemeAgent(_Conn(), None)

    def answer(business_id, q, **kw):
        calls.model += 1                                        # the language model is called here and nowhere else
        return SchemeAnswer("A cited answer.", "MUDRA", [123], [123]), Claim(business_id, "scheme", "A cited answer.", [123])

    monkeypatch.setattr(agent, "answer", answer)
    box = {"hits": [], "reply": ""}

    def search(q, *a, **k):
        calls.web += 1
        return box["hits"]

    monkeypatch.setattr(websearch, "search", search)

    async def fake(agent_id, message):
        calls.reframer += 1
        return box["reply"]

    monkeypatch.setattr(lyzr_client, "acall_agent", fake)
    monkeypatch.setattr(rf, "_agent_id", lambda: "agent-reframer")
    monkeypatch.setenv("LYZR_REFRAME", "1")
    return agent, calls, box, AnswerCache(tmp_path)


def _hit(text="Kishor loans go above Rs 50,000/- and upto 5 lakh for small shops that need working capital.",
         official=True):
    return websearch.WebHit(url="https://www.mudra.org.in/offerings", title="t", snippet=text, official=official, page_text=text)


def test_kb_clause_is_answered_verbatim_with_no_model_call(world):
    agent, calls, _, cache = world
    got = agent.ladder(1, "what is the shishu loan limit in mudra", "eligibility", {}, cache=cache)
    assert got.tier == "kb" and "50,000" in got.text and got.answer.cited_clause_ids == [123]
    assert calls.model == 0 and calls.web == 0 and calls.reframer == 0
    assert got.claim.check_faithfulness is False                # verbatim: nothing to paraphrase-check


def test_second_identical_question_is_a_cache_hit_with_no_second_model_call(world):
    agent, calls, _, cache = world
    q = "what papers does a small shop need for a working capital loan"       # no scheme named: kb cannot answer it
    first = agent.ladder(1, q, "eligibility", {}, cache=cache)
    assert first.tier == "retrieval" and calls.model == 1
    agent.cache_put(1, "eligibility", {}, q, first.answer, cache=cache)               # what the gateway does after a Verifier pass
    again = agent.ladder(1, q, "eligibility", {}, cache=cache)
    assert again.tier == "cache" and again.text == "A cited answer." and calls.model == 1
    other_owner = agent.ladder(2, q, "eligibility", {}, cache=cache)
    assert other_owner.tier == "retrieval" and calls.model == 2, "an answer may quote one owner's books: it is never shared"


def test_an_answer_with_no_citation_is_never_cached(world):
    agent, _, _, cache = world
    agent.cache_put(1, "eligibility", {}, "q", SchemeAnswer("no cites", "", [], []), cache=cache)
    assert not list(cache.dir.glob("*.json")) if cache.dir.exists() else True


def test_web_runs_last_and_only_through_the_reframer(world):
    agent, calls, box, cache = world
    agent.answer = lambda business_id, q, **kw: (SchemeAnswer("outside my scheme knowledge", "", [], []),
                                                 Claim(business_id, "scheme", "x", []))
    box["hits"] = [_hit(official=False), _hit()]
    box["reply"] = ("Kishor loans cover above Rs 50,000/- and up to 5 lakh.\n\nThey suit small shops needing working capital.\n\n"
                    "Check the limits with your bank.")
    got = agent.ladder(1, "tell me about small shop working capital finance", "eligibility", {}, cache=cache, allow_web=True)
    assert got.tier == "web" and calls.web == 1 and calls.reframer == 1
    assert got.text.endswith("(Source: mudra.org.in)") and "http" not in got.text


def test_a_web_answer_that_loses_a_number_is_suppressed_with_the_refusal(world):
    agent, calls, box, cache = world
    agent.answer = lambda business_id, q, **kw: (SchemeAnswer("outside", "", [], []), Claim(business_id, "scheme", "x", []))
    box["hits"] = [_hit()]
    box["reply"] = "Kishor loans cover a middle range.\n\nThey suit small shops.\n\nCheck with your bank."     # both numbers gone
    got = agent.ladder(1, "tell me about small shop working capital finance", "eligibility", {}, cache=cache, allow_web=True)
    assert got.tier == "suppressed" and got.text == S.UNVERIFIED_WEB
    assert "MUDRA, PMEGP, CGTMSE, SVANidhi, Stand-Up India or Startup India" in got.text and "50,000" not in got.text


def test_web_is_skipped_when_not_allowed_or_when_the_reframer_is_off(world, monkeypatch):
    agent, calls, box, cache = world
    agent.answer = lambda business_id, q, **kw: (SchemeAnswer("outside", "", [], []), Claim(business_id, "scheme", "x", []))
    box["hits"] = [_hit()]
    got = agent.ladder(1, "tell me about small shop working capital finance", "eligibility", {}, cache=cache, allow_web=False)
    assert got.tier == "retrieval" and calls.web == 0
    monkeypatch.setattr(rf, "_agent_id", lambda: None)
    got = agent.ladder(1, "tell me about small shop working capital finance", "eligibility", {}, cache=cache, allow_web=True)
    assert got.tier == "retrieval" and calls.web == 0 and calls.reframer == 0


@pytest.mark.parametrize("lang,reply", [
    ("hi", "किशोर लोन Rs 50,000/- से ऊपर और 5 लाख तक हैं।\n\nये छोटी दुकानों के लिए हैं।\n\nअपने बैंक से जाँचें।"),
    ("kn", "ಕಿಶೋರ್ ಸಾಲ Rs 50,000/- ಮೇಲೆ ಮತ್ತು 5 ಲಕ್ಷದವರೆಗೆ.\n\nಇವು ಸಣ್ಣ ಅಂಗಡಿಗಳಿಗೆ.\n\nನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಅನ್ನು ಕೇಳಿ."),
])
def test_the_reframer_is_asked_in_the_owners_language(world, lang, reply):
    agent, calls, box, cache = world
    agent.answer = lambda business_id, q, **kw: (SchemeAnswer("outside", "", [], []), Claim(business_id, "scheme", "x", []))
    box["hits"] = [_hit()]
    box["reply"] = reply
    got = agent.ladder(1, "tell me about small shop working capital finance", "eligibility", {}, cache=cache, allow_web=True, lang=lang)
    assert got.tier == "web" and got.text.startswith(reply.split("\n")[0])


def test_relevant_passage_keeps_the_matching_sentences_short_enough_to_check():
    page = ("Cookie settings and navigation links here. " * 3 + "Shishu loans go up to Rs 50,000 for new micro units. "
            "The office is closed on Sundays and public holidays all year. Kishor loans cover Rs 50,000 to 5 lakh for working capital.")
    out = S.relevant_passage(page, "what is the kishor loan limit for working capital", max_chars=300)
    assert "Kishor" in out and "Sundays" not in out and len(out) <= 300
