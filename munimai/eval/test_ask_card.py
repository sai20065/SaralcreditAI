"""
The `ask` event and the multiple-choice card: the event's shape, trilingual options, the option round trip, the two-question
cap with an assumed default, and the browser files that draw the card. Real Postgres through the in-process gateway; the
language model is stubbed and Bhashini is off.
Run (from munimai/):  python -m pytest eval/test_ask_card.py -v
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf
import pytest

from _sse_helpers import Chat, first, gw, kinds, parse_sse  # noqa: F401  (gw is a fixture)
from backend.agents import doc_skills, doc_slots

UI = Path(__file__).resolve().parents[1] / "sim_ui_v2"
SLOT_KINDS = ["dpr", "loan_application", "bank_ready_pack", "gst_summary", "receivables_report", "compliance_checklist", "scheme_eligibility"]
LANGS = ("en", "hi", "kn")


# ------------------------------------------------------------------------------ the event itself
def test_ask_event_shape(gw):
    opts = [{"id": "loan", "label_by_lang": {"en": "For a bank loan", "hi": "बैंक लोन के लिए", "kn": "ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕಾಗಿ"}},
            {"id": "own", "label_by_lang": {"en": "For my own planning", "hi": "अपनी योजना के लिए", "kn": "ನನ್ನ ಯೋಜನೆಗಾಗಿ"}}]
    q = {"en": "What is it for?", "hi": "यह किसलिए है?", "kn": "ಇದು ಯಾವುದಕ್ಕಾಗಿ?"}
    raw = gw._ask_event(q, opts, lang="hi", slot="purpose", kind="dpr", asked=1)
    assert raw.startswith("event: ask\ndata: ") and raw.endswith("\n\n")
    ev = parse_sse(raw)[0][1]
    assert ev["question"] == "यह किसलिए है?" and ev["language"] == "hi"
    assert [o["id"] for o in ev["options"]] == ["loan", "own"]
    assert ev["options"][0]["label"] == "बैंक लोन के लिए"
    assert set(ev["options"][0]["label_by_lang"]) == set(LANGS)
    assert ev["slot"] == "purpose" and ev["kind"] == "dpr" and ev["asked"] == 1 and ev["max"] == 2
    assert ev["hint"] == doc_slots.HINT["hi"]


def test_ask_event_caps_options_at_four_and_falls_back_to_english(gw):
    opts = [{"id": str(i), "label_by_lang": {"en": f"opt {i}"}} for i in range(7)]
    ev = parse_sse(gw._ask_event({"en": "Pick"}, opts, lang="kn"))[0][1]
    assert len(ev["options"]) == 4 and ev["question"] == "Pick" and ev["options"][0]["label"] == "opt 0"
    assert parse_sse(gw._ask_event({"en": "Pick"}, opts, lang="zz"))[0][1]["language"] == "en"


# ------------------------------------------------------------------------------ the manifests
@pytest.mark.parametrize("kind", SLOT_KINDS)
def test_every_skill_has_a_well_formed_slot_manifest(kind):
    assert (doc_skills.SKILLS_DIR / kind / "SLOTS.json").is_file()
    m = doc_slots.manifest(kind)
    assert set(m["required"]).isdisjoint(m["optional"])
    for slot in m["required"]:
        assert set(m["questions"][slot]) >= set(LANGS), f"{kind}.{slot}: question missing a language"
        opts = m["options"][slot]
        assert 2 <= len(opts) <= 4 and len({o["id"] for o in opts}) == len(opts)
        assert m["defaults"][slot] in {o["id"] for o in opts}, f"{kind}.{slot}: the default is not one of the options"
    for slot, opts in m["options"].items():
        for o in opts:
            assert all((o["label"].get(l) or "").strip() for l in LANGS), f"{kind}.{slot}.{o['id']}: label missing in a language"


def test_hindi_and_kannada_labels_are_really_in_their_script():
    for kind in SLOT_KINDS:
        m = doc_slots.manifest(kind)
        for opts in m["options"].values():
            for o in opts:
                assert re.search(r"[ऀ-ॿ]", o["label"]["hi"]) and re.search(r"[ಀ-೿]", o["label"]["kn"])
        for q in m["questions"].values():
            assert re.search(r"[ऀ-ॿ]", q["hi"]) and re.search(r"[ಀ-೿]", q["kn"])


def test_option_matching_accepts_ids_and_labels_in_any_language():
    m = doc_slots.manifest("dpr")
    for o in m["options"]["purpose"]:
        assert doc_slots.match_option(m, "purpose", o["id"]) == o["id"]
        for l in LANGS:
            assert doc_slots.match_option(m, "purpose", o["label"][l]) == o["id"]
            assert doc_slots.match_option(m, "purpose", "  " + o["label"][l].upper() + "! ") == o["id"]
    assert doc_slots.match_option(m, "purpose", "what is the weather") is None


# ------------------------------------------------------------------------------ the round trip
@pytest.mark.parametrize("lang,ask_text", [("en", "give me DPR"), ("hi", "मुझे डीपीआर चाहिए"), ("kn", "ನನಗೆ ಡಿಪಿಆರ್ ಬೇಕು")])
def test_picking_an_option_sends_its_label_and_completes_the_request(gw, lang, ask_text):
    chat = Chat(gw)
    ev = chat.say(ask_text)
    assert kinds(ev)[-1] == "done" and "ask" in kinds(ev) and "file" not in kinds(ev)
    ask = first(ev, "ask")
    assert ask["language"] == lang and ask["slot"] == "purpose" and 2 <= len(ask["options"]) <= 4
    assert ask["question"] == ask["question_by_lang"][lang]
    assert all(o["label"] == o["label_by_lang"][lang] for o in ask["options"])
    picked = ask["options"][0]["label"]                 # what the browser posts when the owner taps the first option
    ev2 = chat.say(picked)
    assert "file" in kinds(ev2) and "ask" not in kinds(ev2)
    assert first(ev2, "file")["name"].endswith(".pdf")
    assert chat.fetch(first(ev2, "file")["url"])[:5] == b"%PDF-"


def test_a_typed_answer_in_the_owners_own_words_also_resumes_the_request(gw):
    chat = Chat(gw)
    assert "ask" in kinds(chat.say("give me DPR"))
    ev = chat.say("it is for a bank loan")
    assert "file" in kinds(ev) and "ask" not in kinds(ev)


def test_an_unrelated_message_drops_the_waiting_question(gw):
    chat = Chat(gw)
    assert "ask" in kinds(chat.say("give me DPR"))
    ev = chat.say("hello")                              # a new topic: no file, no second ask, and the question is forgotten
    assert "file" not in kinds(ev) and "ask" not in kinds(ev)
    assert "ask" in kinds(chat.say("give me DPR")) and gw._PENDING


def test_a_question_is_never_asked_when_the_slot_was_already_given(gw):
    ev = Chat(gw).say("give me DPR for a bank loan")
    assert "ask" not in kinds(ev) and "file" in kinds(ev)


# ------------------------------------------------------------------------------ the two-question cap
def test_at_most_two_questions_then_a_default_marked_assumed(gw):
    chat = Chat(gw)
    e1 = chat.say("draft a loan application")
    assert first(e1, "ask")["slot"] == "bank" and first(e1, "ask")["asked"] == 1
    e2 = chat.say(first(e1, "ask")["options"][0]["label"])
    assert first(e2, "ask")["slot"] == "loan_size" and first(e2, "ask")["asked"] == 2
    e3 = chat.say(first(e2, "ask")["options"][1]["label"])
    assert "ask" not in kinds(e3), "a third question must never be asked"
    reply = first(e3, "reply")
    assert "default" in reply["text"] and "assumed" in reply["text"].lower()
    pdf = chat.fetch(first(e3, "file")["url"])
    page1 = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
    assert "ASSUMED" in page1 and "purpose" in page1


@pytest.mark.parametrize("lang,text", [("hi", "मुझे लोन आवेदन लिखना है"), ("kn", "ನನಗೆ ಸಾಲದ ಅರ್ಜಿ ಬರೆಯಿರಿ")])
def test_the_assumed_note_is_written_in_the_owners_language_on_page_one(gw, lang, text):
    chat = Chat(gw)
    e = chat.say(text)
    for _ in range(2):
        e = chat.say(first(e, "ask")["options"][0]["label"])
    reply = first(e, "reply")["text"]
    assert doc_slots.PROCEED[lang].split("{items}")[0] in reply
    page1 = pymupdf.open(stream=chat.fetch(first(e, "file")["url"]), filetype="pdf")[0].get_text()
    assert "ASSUMED" in page1 and doc_slots.ASSUMED_TAG[lang] in page1


# ------------------------------------------------------------------------------ the browser files
def test_browser_handles_the_ask_event_and_draws_a_card():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert "ev[1]==='ask'" in js and "function addAsk" in js
    assert "sendText(opts[i].label)" in js, "a tapped option must go back as the owner's next message"
    assert "slice(0,4)" in js
    css = (UI / "app.css").read_text(encoding="utf-8")
    assert ".askcard" in css and ".ask-opt" in css and "min-height:44px" in css.split(".askcard .ask-opt{", 1)[1].split("}", 1)[0]


@pytest.mark.parametrize("lang", LANGS)
def test_ui_strings_exist_in_every_language(lang):
    src = (UI / "i18n_v2.js").read_text(encoding="utf-8")
    block = src.split(f"const {lang} = {{", 1)[1].split("\n  };", 1)[0]
    for key in ("askHint", "askDefault", "askPick"):
        assert re.search(rf"\b{key}:\s*'[^']+'", block), f"{key} missing in {lang}"
    assert "{max}" in block.split("askHint:", 1)[1].split("',", 1)[0]
    if lang != "en":
        script = r"[ऀ-ॿ]" if lang == "hi" else r"[ಀ-೿]"
        assert re.search(script, block.split("askHint:", 1)[1].split("',", 1)[0])


def test_ask_event_is_a_plain_json_event_the_public_guard_lets_through():
    from backend import public_guard as pg
    assert pg.HEAVY.match("/sim/chat"), "the ask flow runs inside /sim/chat, so it is already inside the heavy rate limits"
    assert not any("/sim/chat".startswith(p.rstrip("/")) for p in pg.CLOSED_PREFIXES)
