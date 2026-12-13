"""
Intent and slots, in English, Hindi and Kannada: 20 messages per language, each with the intent it must give and the slot
names that must be found. No database; the regex tests need no model. The model tests (the Qwen2.5-7B boss on the lab box, :8077)
run only when it answers, and are skipped otherwise.

Target: at least 90% of the cases per language. The regex layer alone is held to it, so the floor does not depend on a server.
Run (from munimai/):  python -m pytest eval/test_intent_slots.py -v
"""

from __future__ import annotations

import pytest

from backend.agents import intent_slots as isl

# (text, intent, slot names that must be present)
EN = [
    ("give me DPR", "dpr", []),
    ("I need a DPR for a 5 lakh bank loan", "dpr", ["loan_size", "purpose"]),
    ("draft a detailed project report for PMEGP", "dpr", ["scheme"]),
    ("write a loan application for SBI of 3 lakh", "application", ["loan_size", "bank"]),
    ("prepare my bank file", "dossier", []),
    ("generate a GST summary for last month", "document", ["period"]),
    ("I want a receivables report", "document", []),
    ("who owes me money", "receivables", []),
    ("which customers are overdue this month", "receivables", ["period"]),
    ("do I need an FSSAI licence in Karnataka", "compliance_check", ["state"]),
    ("what documents should I send", "documents", []),
    ("can I get a MUDRA loan of 8 lakh in Karnataka", "eligibility", ["scheme", "loan_size", "state"]),
    ("am I eligible for PMEGP", "eligibility", ["scheme"]),
    ("hello", "greeting", []),
    ("thanks", "thanks", []),
    ("what can you do", "capability", []),
    ("what should I do next", "journey", []),
    ("how ready are my books for a loan", "readiness", []),
    ("why am I not eligible for MUDRA", "fit", ["scheme"]),
    ("save this answer as a pdf", "export", []),
]
HI = [
    ("मुझे डीपीआर चाहिए", "dpr", []),
    ("5 लाख के बैंक लोन के लिए डीपीआर बनाओ", "dpr", ["loan_size", "purpose"]),
    ("PMEGP के लिए प्रोजेक्ट रिपोर्ट चाहिए", "dpr", ["scheme"]),
    ("बैंक फाइल तैयार करो", "dossier", []),
    ("SBI के लिए 3 लाख का लोन आवेदन लिखो", "application", ["loan_size", "bank"]),
    ("पिछले महीने की जीएसटी रिपोर्ट चाहिए", "document", ["period"]),
    ("बकाया रिपोर्ट बनाओ", "document", []),
    ("किसने मेरे पैसे नहीं दिए", "receivables", []),
    ("इस महीने कितना बकाया है", "receivables", ["period"]),
    ("कर्नाटक में FSSAI लाइसेंस चाहिए क्या", "compliance_check", ["state"]),
    ("कौन से दस्तावेज़ भेजने हैं", "documents", []),
    ("कर्नाटक में 8 लाख का मुद्रा लोन मिलेगा क्या", "eligibility", ["scheme", "loan_size", "state"]),
    ("क्या मैं पीएमईजीपी के लिए पात्र हूँ", "eligibility", ["scheme"]),
    ("नमस्ते", "greeting", []),
    ("धन्यवाद", "thanks", []),
    ("आप क्या कर सकते हैं", "capability", []),
    ("अब मुझे आगे क्या करना चाहिए", "journey", []),
    ("मेरा क्रेडिट स्कोर कैसा है", "readiness", []),
    ("मैं पात्र क्यों नहीं हूँ", "fit", []),
    ("इस जवाब को पीडीएफ में सेव करो", "export", []),
]
KN = [
    ("ನನಗೆ ಡಿಪಿಆರ್ ಬೇಕು", "dpr", []),
    ("5 ಲಕ್ಷ ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕಾಗಿ ಡಿಪಿಆರ್ ಮಾಡಿ", "dpr", ["loan_size", "purpose"]),
    ("PMEGP ಗಾಗಿ ಯೋಜನಾ ವರದಿ ಬೇಕು", "dpr", ["scheme"]),
    ("ಬ್ಯಾಂಕ್ ಫೈಲ್ ತಯಾರಿಸಿ", "dossier", []),
    ("SBI ಗೆ 3 ಲಕ್ಷ ಸಾಲದ ಅರ್ಜಿ ಬರೆಯಿರಿ", "application", ["loan_size", "bank"]),
    ("ಕಳೆದ ತಿಂಗಳ ಜಿಎಸ್‌ಟಿ ವರದಿ ಬೇಕು", "document", ["period"]),
    ("ಬಾಕಿ ವರದಿ ಮಾಡಿ", "document", []),
    ("ನನಗೆ ಯಾರು ಹಣ ಕೊಟ್ಟಿಲ್ಲ", "receivables", []),
    ("ಈ ತಿಂಗಳು ಎಷ್ಟು ಬಾಕಿ ಇದೆ", "receivables", ["period"]),
    ("ಕರ್ನಾಟಕದಲ್ಲಿ FSSAI ಪರವಾನಗಿ ಬೇಕೇ", "compliance_check", ["state"]),
    ("ಯಾವ ದಾಖಲೆಗಳನ್ನು ಕಳುಹಿಸಬೇಕು", "documents", []),
    ("ಕರ್ನಾಟಕದಲ್ಲಿ 8 ಲಕ್ಷ ಮುದ್ರಾ ಸಾಲ ಸಿಗುತ್ತದೆಯೇ", "eligibility", ["scheme", "loan_size", "state"]),
    ("ನಾನು ಪಿಎಂಇಜಿಪಿಗೆ ಅರ್ಹನೇ", "eligibility", ["scheme"]),
    ("ನಮಸ್ಕಾರ", "greeting", []),
    ("ಧನ್ಯವಾದ", "thanks", []),
    ("ನೀವು ಏನು ಮಾಡಬಲ್ಲಿರಿ", "capability", []),
    ("ಮುಂದೆ ಏನು ಮಾಡಬೇಕು", "journey", []),
    ("ನನ್ನ ಕ್ರೆಡಿಟ್ ಸ್ಕೋರ್ ಹೇಗಿದೆ", "readiness", []),
    ("ನಾನು ಏಕೆ ಅರ್ಹನಲ್ಲ", "fit", []),
    ("ಈ ಉತ್ತರವನ್ನು ಪಿಡಿಎಫ್ ಆಗಿ ಉಳಿಸಿ", "export", []),
]
# phrasings with none of the router's keywords: only a model can read these, so they run only when the model is up
LLM_ONLY = [
    ("hi", "शाखा को देने के लिए मेरी पूरी फाइल बना दो", "dossier"),
    ("hi", "ग्राहकों से अटके हुए पैसे कैसे वापस मिलें", "receivables"),
    ("kn", "ಶಾಖೆಗೆ ಕೊಡಲು ನನ್ನ ಪೂರ್ಣ ಫೈಲ್ ಮಾಡಿ", "dossier"),
    ("kn", "ಗ್ರಾಹಕರಿಂದ ಬರಬೇಕಾದ ಹಣ ಯಾರದ್ದು", "receivables"),
    ("en", "put together everything my bank manager will ask to see", "dossier"),
    ("en", "which of my customers are late in paying", "receivables"),
]
LANGS = {"en": EN, "hi": HI, "kn": KN}


@pytest.fixture()
def regex_only(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "0")


def _score(cases):
    ok, bad = 0, []
    for text, intent, names in cases:
        got = isl.classify_and_extract(text)
        if got["intent"] == intent and all(n in got["slots"] for n in names):
            ok += 1
        else:
            bad.append((text, intent, names, got["intent"], sorted(got["slots"])))
    return ok, bad


def test_there_are_at_least_sixty_cases_twenty_per_language():
    assert all(len(c) == 20 for c in LANGS.values())
    assert sum(len(c) for c in LANGS.values()) >= 60


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_regex_layer_meets_ninety_percent(regex_only, lang):
    ok, bad = _score(LANGS[lang])
    assert ok / len(LANGS[lang]) >= 0.9, f"{lang}: {ok}/{len(LANGS[lang])}, misses: {bad}"


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_language_is_detected_from_the_script(regex_only, lang):
    for text, _i, _s in LANGS[lang]:
        # a message that is mostly Latin with a short Indic word is judged by its script characters
        if lang == "en":
            assert isl.classify_and_extract(text)["lang"] == "en"
        else:
            assert isl.classify_and_extract(text)["lang"] == lang
    assert isl.classify_and_extract("hello", lang_hint="kn")["lang"] == "kn"


def test_every_case_returns_the_documented_shape(regex_only):
    for text, _i, _s in EN + HI + KN:
        got = isl.classify_and_extract(text)
        assert set(got) == {"intent", "slots", "confidence", "lang"}
        assert got["intent"] in isl.INTENTS and isinstance(got["slots"], dict) and 0 <= got["confidence"] <= 1


def test_confident_router_intent_never_calls_the_model(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "1")
    monkeypatch.setattr(isl, "_call_llm", lambda text: pytest.fail("the model must not be called for an unambiguous request"))
    got = isl.classify_and_extract("give me DPR")
    assert got["intent"] == "dpr" and got["confidence"] == 0.95


def test_switch_off_is_exactly_the_router(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "0")
    monkeypatch.setattr(isl, "_call_llm", lambda text: pytest.fail("the model must not be called when the switch is off"))
    from backend.router import classify
    for text, _i, _s in EN + HI + KN:
        assert isl.classify_and_extract(text)["intent"] == classify(text)
    assert isl.classify_and_extract("what is the weather in Bengaluru")["intent"] == "unknown"


def test_model_answer_is_used_when_the_router_has_none(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "1")
    monkeypatch.setattr(isl, "_call_llm", lambda text: {"intent": "dossier", "slots": {"bank": "Canara Bank"}, "confidence": 0.8})
    got = isl.classify_and_extract("put together everything my bank manager will ask to see")
    assert got["intent"] == "dossier" and got["slots"]["bank"] == "Canara Bank" and got["confidence"] == 0.8


def test_model_failure_falls_back_to_the_router(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "1")
    monkeypatch.setattr(isl, "_call_llm", lambda text: None)
    got = isl.classify_and_extract("what is the weather in Bengaluru")
    assert got["intent"] == "unknown" and got["confidence"] < 0.6


@pytest.mark.parametrize("content", [
    "not json", "{}", '{"intent": "launch_missiles", "slots": {}}', '{"intent": "dpr", "slots": "x"}[', "",
])
def test_off_schema_model_output_is_dropped(content):
    got = isl._parse_llm(content)
    assert got is None or got["intent"] in isl.INTENTS


def test_model_slots_are_limited_to_the_names_the_intent_understands():
    got = isl._parse_llm('{"intent": "dpr", "slots": {"purpose": "loan", "loan_size": "5,00,000", "favourite_colour": "red", "bank": "SBI"}, "confidence": 0.9}')
    assert got["intent"] == "dpr"
    assert got["slots"] == {"purpose": "loan", "loan_size": 500000}      # bank is not a DPR slot; favourite_colour is nobody's


def test_model_json_inside_a_think_block_or_fence_is_read():
    got = isl._parse_llm('<think>hmm</think>```json\n{"intent": "receivables", "slots": {}, "confidence": 0.7}\n```')
    assert got and got["intent"] == "receivables"


def test_unreachable_model_costs_at_most_the_timeout_once(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "1")
    monkeypatch.setattr(isl, "_down_until", 0.0)
    monkeypatch.setenv("INTENT_LLM_URL", "http://127.0.0.1:9/v1")     # nothing listens here
    monkeypatch.setenv("INTENT_LLM_MODEL", "qwen2.5-7b")
    import time
    t0 = time.time()
    got = isl.classify_and_extract("what is the weather in Bengaluru")
    assert got["intent"] == "unknown" and time.time() - t0 < isl.LLM_TIMEOUT_S + 1
    t1 = time.time()                                    # the breaker is now open: the next message does not wait at all
    isl.classify_and_extract("what is the weather in Pune")
    assert time.time() - t1 < 0.5
    monkeypatch.setattr(isl, "_down_until", 0.0)


# ---------------------------------------------------------------------------------- the real model, when it is up
needs_model = pytest.mark.skipif(not isl.reachable(), reason="the Qwen2.5-7B boss (lab box :8077) is not reachable")


@needs_model
@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_boss_meets_ninety_percent_on_the_full_set(monkeypatch, lang):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "1")
    extra = [(t, i, []) for (l, t, i) in LLM_ONLY if l == lang]
    cases = LANGS[lang] + extra
    ok, bad = _score(cases)
    assert ok / len(cases) >= 0.9, f"{lang}: {ok}/{len(cases)}, misses: {bad}"


@needs_model
def test_boss_returns_valid_json_for_every_case(monkeypatch):
    monkeypatch.setenv("INTENT_SLOTS_LLM", "1")
    valid = sum(1 for t, _i, _s in EN + HI + KN if isl._call_llm(t) is not None)
    assert valid / 60 >= 0.95, f"valid JSON for {valid}/60"


def test_the_model_endpoint_and_name_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("INTENT_LLM_URL", raising=False)
    monkeypatch.delenv("INTENT_LLM_MODEL", raising=False)
    assert isl.llm_base() == "http://100.86.188.31:8077/v1" and isl.llm_model() == "qwen2.5-7b"
    monkeypatch.setenv("INTENT_LLM_URL", "http://example.invalid:1/v1/")
    monkeypatch.setenv("INTENT_LLM_MODEL", "stub")
    assert isl.llm_base() == "http://example.invalid:1/v1" and isl.llm_model() == "stub"
