"""
The Reframer and the Orchestrator, with the hosted Lyzr agents mocked (lyzr_client.acall_agent), so no credits are spent and
nothing leaves the machine. The number check is the point: a reframe that loses or invents a figure is suppressed in code.
Run (from munimai/):  python -m pytest eval/test_reframer.py -v
"""

from __future__ import annotations

import json

import pytest

from _sse_helpers import Chat, first, gw, kinds  # noqa: F401  (gw is a fixture)
from backend.agents import lyzr_client, lyzr_orchestrator as orch, lyzr_reframer as rf

SOURCE = ("Shishu: covering loans upto Rs 50,000/-. Kishor: above Rs 50,000/- and upto 5 lakh. "
          "Interest is decided by the lending institution, up to 12.5% a year. Repayment can run 5 years.")
LABEL = "https://www.mudra.org.in/offerings?utm=x"

GOOD = {
    "en": "Shishu loans go up to Rs 50,000/-.\n\nKishor covers above Rs 50,000/- and up to 5 lakh, at up to 12.5% a year.\n\nRepayment can run 5 years; ask your bank.",
    "hi": "शिशु लोन Rs 50,000/- तक मिलता है।\n\nकिशोर Rs 50,000/- से ऊपर और 5 लाख तक है, ब्याज 12.5% सालाना तक।\n\nचुकौती 5 साल तक हो सकती है; अपने बैंक से पूछें।",
    "kn": "ಶಿಶು ಸಾಲ Rs 50,000/- ವರೆಗೆ ಸಿಗುತ್ತದೆ.\n\nಕಿಶೋರ್ Rs 50,000/- ಮೇಲೆ ಮತ್ತು 5 ಲಕ್ಷದವರೆಗೆ, ಬಡ್ಡಿ ವರ್ಷಕ್ಕೆ 12.5% ವರೆಗೆ.\n\nಮರುಪಾವತಿ 5 ವರ್ಷಗಳವರೆಗೆ ಇರಬಹುದು; ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಅನ್ನು ಕೇಳಿ.",
}


@pytest.fixture()
def agent(monkeypatch):
    """Both agents 'exist', and the hosted call is a recorder whose reply the test sets."""
    box = {"reply": "", "calls": []}

    async def fake(agent_id, message):
        box["calls"].append((agent_id, message))
        if isinstance(box["reply"], Exception):
            raise box["reply"]
        return box["reply"]

    monkeypatch.setattr(lyzr_client, "acall_agent", fake)
    monkeypatch.setattr(rf, "_agent_id", lambda: "agent-reframer")
    monkeypatch.setattr(orch, "_agent_id", lambda: "agent-orchestrator")
    monkeypatch.setenv("LYZR_REFRAME", "1")
    monkeypatch.setenv("LYZR_ORCH", "1")
    return box


# ------------------------------------------------------------------------------ the number check
def test_numbers_are_compared_as_numbers_not_as_strings():
    assert rf.numbers("Rs 1,50,000 at 8.50%")["150000"] == 1 and rf.numbers("Rs 1,50,000 at 8.50%")["8.5"] == 1
    assert rf.numbers("₹50,000/-") == rf.numbers("50000")
    assert rf.numbers("५०,००० रुपये") == rf.numbers("50,000")              # Devanagari digits
    assert rf.numbers("೫೦,೦೦೦ ರೂಪಾಯಿ") == rf.numbers("50,000")           # Kannada digits
    assert rf.diff_numbers("limit 50,000", "limit 50000") == ([], [])


# ------------------------------------------------------------------------------ the reframe
@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_a_reframe_that_keeps_every_number_is_shown_with_only_the_domain(agent, lang):
    agent["reply"] = GOOD[lang]
    out = rf.reframe("What is the Shishu limit?", SOURCE, LABEL, lang)
    assert out["ok"] is True and out["missing"] == [] and out["extra"] == []
    assert out["text"].endswith("(Source: mudra.org.in)") and "http" not in out["text"] and "utm" not in out["text"]
    sent = json.loads(agent["calls"][0][1])
    assert sent["user_lang"] == lang and sent["source_label"] == "mudra.org.in" and sent["source_text"] == SOURCE
    assert agent["calls"][0][0] == "agent-reframer"


def test_a_reframe_that_drops_a_number_is_suppressed(agent):
    agent["reply"] = GOOD["en"].replace("12.5% a year", "a year set by the bank")
    out = rf.reframe("What is the Shishu limit?", SOURCE, LABEL, "en")
    assert out["ok"] is False and out["text"] == "" and out["reason"] == "numbers_changed" and out["missing"] == ["12.5"]


@pytest.mark.parametrize("lang", ["hi", "kn"])
def test_dropping_a_number_is_caught_in_hindi_and_kannada_too(agent, lang):
    agent["reply"] = GOOD[lang].replace("5 लाख", "कुछ लाख").replace("5 ಲಕ್ಷ", "ಕೆಲವು ಲಕ್ಷ")
    out = rf.reframe("limits?", SOURCE, LABEL, lang)
    assert out["ok"] is False and "5" in out["missing"]


def test_a_reframe_that_invents_a_number_is_suppressed(agent):
    agent["reply"] = GOOD["en"] + "\n\nMost owners get 9% in practice."
    out = rf.reframe("limits?", SOURCE, LABEL, "en")
    assert out["ok"] is False and out["extra"] == ["9"]


def test_digits_written_in_the_owners_script_still_count(agent):
    agent["reply"] = GOOD["hi"].replace("50,000", "५०,०००").replace("12.5", "१२.५").replace("5 लाख", "५ लाख").replace("5 साल", "५ साल")
    assert rf.reframe("limits?", SOURCE, LABEL, "hi")["ok"] is True


def test_a_url_in_the_reply_collapses_to_its_domain(agent):
    agent["reply"] = GOOD["en"] + "\n\nSee https://www.mudra.org.in/offerings/page for more."
    out = rf.reframe("limits?", SOURCE, LABEL, "en")
    assert out["ok"] and "https://" not in out["text"] and "mudra.org.in" in out["text"]


def test_the_question_is_masked_before_it_leaves(agent):
    agent["reply"] = GOOD["en"]
    rf.reframe("my aadhaar is 1234 5678 9012, what is the limit?", SOURCE, LABEL, "en")
    assert "1234 5678 9012" not in agent["calls"][0][1] and "XXXX XXXX 9012" in agent["calls"][0][1]


@pytest.mark.parametrize("failure", [TimeoutError("slow"), RuntimeError("down")])
def test_a_service_error_means_no_reframe_not_a_crash(agent, failure):
    agent["reply"] = failure
    out = rf.reframe("limits?", SOURCE, LABEL, "en", timeout=5)
    assert out["ok"] is False and out["reason"] == "error"


def test_an_empty_reply_is_dropped(agent):
    agent["reply"] = "   "
    assert rf.reframe("limits?", SOURCE, LABEL, "en")["reason"] == "empty"


def test_with_no_agent_id_it_is_forced_off_and_nothing_is_called(agent, monkeypatch):
    monkeypatch.setattr(rf, "_agent_id", lambda: None)
    assert rf.enabled() is False
    assert rf.reframe("limits?", SOURCE, LABEL, "en")["reason"] == "disabled" and agent["calls"] == []


def test_the_switch_turns_it_off_even_with_an_agent(agent, monkeypatch):
    monkeypatch.setenv("LYZR_REFRAME", "0")
    assert rf.enabled() is False and rf.reframe("limits?", SOURCE, LABEL, "en")["ok"] is False and agent["calls"] == []


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_the_unverified_message_names_the_original_citation_only(lang):
    msg = rf.unverified_message(lang, "https://www.mudra.org.in/offerings?x=1")
    assert rf.UNVERIFIED[lang] in msg and msg.endswith("(Source: mudra.org.in)")
    assert rf.unverified_message(lang) == rf.UNVERIFIED[lang]


# ------------------------------------------------------------------------------ the orchestrator
def _ask(**over):
    d = {"action": "ask", "target": "dpr", "text": "What is it for?",
         "options": [{"id": "loan", "label": "A bank loan"}, {"id": "own", "label": "My own planning"}]}
    d.update(over)
    return d


@pytest.mark.parametrize("raw,ok", [
    (_ask(), True),
    ({"action": "delegate", "target": "scheme", "text": ""}, True),
    ({"action": "reply", "target": "general", "text": "Hello!"}, True),
    ({"action": "reply", "text": "Hello!"}, True),
    (json.dumps(_ask()), True),
    ("```json\n" + json.dumps(_ask()) + "\n```", True),
    ({"action": "launch", "target": "scheme", "text": "x"}, False),
    ({"action": "delegate", "target": "payroll", "text": ""}, False),
    ({"action": "delegate", "text": ""}, False),
    (_ask(options=[{"id": "a", "label": "only one"}]), False),
    (_ask(options=[{"id": str(i), "label": f"o{i}"} for i in range(5)]), False),
    (_ask(options="yes,no"), False),
    (_ask(text=""), False),
    (_ask(target="payroll"), False),
    (_ask(options=[{"id": "a", "label": "x"}, {"id": "a", "label": "y"}]), False),
    ({"action": "reply", "target": "general", "text": ""}, False),
    ("I think you should delegate this to the scheme handler", False),
    ("", False), (None, False), ([], False),
])
def test_orchestrator_output_is_validated(raw, ok):
    assert (orch.validate(raw) is not None) is ok


def test_the_orchestrator_may_not_ask_a_third_question():
    assert orch.validate(_ask(), open_questions=1) is not None
    assert orch.validate(_ask(), open_questions=2) is None


def test_decide_returns_a_validated_decision(agent):
    agent["reply"] = json.dumps(_ask())
    got = orch.decide("blorp", "unknown", {"purpose": "loan"}, 0)
    assert got["action"] == "ask" and [o["id"] for o in got["options"]] == ["loan", "own"]
    sent = json.loads(agent["calls"][0][1])
    assert set(sent) == {"user_message", "extracted_intent", "slots", "open_questions_count"}


def test_decide_drops_an_off_schema_answer_and_a_dead_service(agent):
    agent["reply"] = '{"action": "delegate", "target": "payroll"}'
    assert orch.decide("blorp", "unknown", {}) is None
    agent["reply"] = RuntimeError("down")
    assert orch.decide("blorp", "unknown", {}) is None


def test_no_agent_id_forces_the_orchestrator_off(agent, monkeypatch):
    monkeypatch.setattr(orch, "_agent_id", lambda: None)
    assert orch.enabled() is False and orch.decide("blorp", "unknown", {}) is None and agent["calls"] == []


def test_every_handler_maps_to_an_intent_the_router_knows():
    from backend.agents.intent_slots import INTENTS
    assert set(orch.HANDLERS.values()) <= set(INTENTS)


# ------------------------------------------------------------------------------ the orchestrator inside the chat
@pytest.mark.parametrize("lang,text", [("en", "blorp zzz qwerty"), ("hi", "ब्लॉर्प ज़ज़ क्वर्टी"), ("kn", "ಬ್ಲಾರ್ಪ್ ಜ಼ಜ಼್ ಕ್ವರ್ಟಿ")])
def test_an_orchestrator_question_is_asked_and_its_answer_runs_the_chosen_handler(gw, agent, monkeypatch, lang, text):
    monkeypatch.setattr(gw, "_is_synthetic", lambda conn, bid: True)
    agent["reply"] = json.dumps({"action": "ask", "target": "receivables", "text": "Which do you mean?",
                                 "options": [{"id": "owed", "label": "Money owed to me"}, {"id": "docs", "label": "My papers"}]})
    chat = Chat(gw)
    ev = chat.say(text)
    ask = first(ev, "ask")
    assert ask["slot"] == "orchestrator" and [o["id"] for o in ask["options"]] == ["owed", "docs"]
    assert len(agent["calls"]) == 1
    agent["reply"] = RuntimeError("must not be called again")
    ev2 = chat.say("Money owed to me")
    assert "reply" in kinds(ev2) and "ask" not in kinds(ev2)


def test_an_invalid_orchestrator_answer_falls_through_to_the_router(gw, agent, monkeypatch):
    monkeypatch.setattr(gw, "_is_synthetic", lambda conn, bid: True)
    agent["reply"] = '{"action": "delegate", "target": "payroll"}'
    ev = Chat(gw).say("who owes me money")             # the router is sure about this one, so the model is never asked
    assert "reply" in kinds(ev) and agent["calls"] == []
    ev = Chat(gw).say("blorp zzz qwerty")              # unsure: asked, answer is off-schema, the old path answers
    assert "reply" in kinds(ev) and "ask" not in kinds(ev) and len(agent["calls"]) == 1


def test_a_real_business_is_never_sent_to_the_hosted_agent(gw, agent):
    ev = Chat(gw).say("blorp zzz qwerty")              # a pytest browser is not a synthetic business
    assert "reply" in kinds(ev) and agent["calls"] == []


# ------------------------------------------------------------------------------ the setup script is prepared, not run
def test_setup_script_creates_both_agents_on_gpt_4o_mini_and_leaves_the_default_alone():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "scripts" / "lyzr_interact_setup.py").read_text(encoding="utf-8")
    assert 'PROVIDER = "openai/gpt-4o-mini"' in src and "provider=PROVIDER" in src
    assert "6b0e53107c7ce563978be3ab" in src and "contexts=[context]" in src
    assert "orchestrator" in src and "reframer" in src.lower()
    assert "LYZR_MODEL" not in src.split('"""', 2)[2], "the setup must not touch the default model"
    assert lyzr_client.DEFAULT_MODEL == __import__("os").environ.get("LYZR_MODEL", "google/gemini-2.0-flash")
