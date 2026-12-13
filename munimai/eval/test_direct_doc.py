"""
Direct document delivery: "give me DPR" asks what it is for, and once the owner picks an answer the PDF arrives in the
same chat, in English, Hindi and Kannada. Other documents, the questions that must stay questions, the kill switch.
Real Postgres through the in-process gateway; the language model is stubbed and Bhashini is off.
Run (from munimai/):  python -m pytest eval/test_direct_doc.py -v
"""

from __future__ import annotations

import pymupdf
import pytest

from _sse_helpers import Chat, first, gw, kinds  # noqa: F401  (gw is a fixture)

DPR_REQUEST = {"en": "give me DPR", "hi": "मुझे डीपीआर चाहिए", "kn": "ನನಗೆ ಡಿಪಿಆರ್ ಬೇಕು"}
PURPOSE_FIRST = {"en": "give me DPR for a bank loan", "hi": "मुझे बैंक लोन के लिए डीपीआर चाहिए", "kn": "ನನಗೆ ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕಾಗಿ ಡಿಪಿಆರ್ ಬೇಕು"}
QUESTION = {"en": "What is this project report for?", "hi": "यह परियोजना रिपोर्ट किसलिए चाहिए?", "kn": "ಈ ಯೋಜನಾ ವರದಿ ಯಾವುದಕ್ಕಾಗಿ ಬೇಕು?"}


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_give_me_dpr_asks_for_the_purpose_then_delivers_the_pdf(gw, lang):
    chat = Chat(gw)
    ev = chat.say(DPR_REQUEST[lang])
    assert kinds(ev)[0] == "start" and kinds(ev)[-1] == "done"
    assert "file" not in kinds(ev), "nothing is built until the purpose is known"
    ask = first(ev, "ask")
    assert ask["question"] == QUESTION[lang] and ask["slot"] == "purpose" and ask["kind"] == "dpr"
    ev2 = chat.say(ask["options"][0]["label"])             # the owner taps the first option; the browser posts its label
    assert "ask" not in kinds(ev2)
    f = first(ev2, "file")
    assert f["name"].startswith("saralcredit_dpr_") and f["name"].endswith(".pdf")
    card = first(ev2, "card")
    assert card["kind"] == "document" and card["data"]["kind"] == "dpr" and card["data"]["fmt"] == "pdf"
    pdf = chat.fetch(f["url"])
    assert pdf[:5] == b"%PDF-" and len(pdf) > 3000
    text = "".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
    assert "Detailed Project Report" in text or "project report" in text.lower()
    reply = first(ev2, "reply")
    assert reply["language"] == lang and "draft" in reply["text_en"].lower()


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_a_request_that_already_says_the_purpose_gets_the_file_with_no_question(gw, lang):
    ev = Chat(gw).say(PURPOSE_FIRST[lang])
    assert "ask" not in kinds(ev) and "file" in kinds(ev)


@pytest.mark.parametrize("lang,text", [("en", "give me DPR"), ("hi", "मुझे डीपीआर चाहिए"), ("kn", "ನನಗೆ ಡಿಪಿಆರ್ ಬೇಕು")])
@pytest.mark.parametrize("option_index", [0, 1, 2])
def test_every_purpose_option_leads_to_a_file(gw, lang, text, option_index):
    chat = Chat(gw)
    ask = first(chat.say(text), "ask")
    ev = chat.say(ask["options"][option_index]["label"])
    assert "file" in kinds(ev)


def test_the_scheme_purpose_puts_the_scheme_in_the_report(gw):
    chat = Chat(gw)
    ask = first(chat.say("give me DPR"), "ask")
    scheme_opt = next(o for o in ask["options"] if o["id"] == "scheme")
    ev = chat.say(scheme_opt["label"])
    text = "".join(p.get_text() for p in pymupdf.open(stream=chat.fetch(first(ev, "file")["url"]), filetype="pdf"))
    assert "PMEGP" in text


def test_gst_summary_asks_for_the_month_and_builds_it(gw):
    chat = Chat(gw)
    ev = chat.say("generate a GST summary")
    ask = first(ev, "ask")
    assert ask["slot"] == "period" and ask["kind"] == "gst_summary"
    ev2 = chat.say(ask["options"][1]["label"])
    assert first(ev2, "card")["data"]["kind"] == "gst_summary" and "file" in kinds(ev2)


def test_a_month_named_in_the_request_needs_no_question(gw):
    ev = Chat(gw).say("generate a GST summary for October")
    assert "ask" not in kinds(ev) and "file" in kinds(ev)


def test_receivables_report_has_no_required_slot_so_it_is_built_at_once(gw):
    ev = Chat(gw).say("I want a receivables report")
    assert "ask" not in kinds(ev) and first(ev, "card")["data"]["kind"] == "receivables_report"


def test_a_plain_receivables_question_is_still_answered_in_words_not_with_a_file(gw):
    ev = Chat(gw).say("who owes me money")
    assert "file" not in kinds(ev) and "ask" not in kinds(ev) and "reply" in kinds(ev)


def test_a_word_file_request_keeps_its_format(gw):
    ev = Chat(gw).say("prepare a compliance checklist as a word file")
    assert first(ev, "file")["name"].endswith(".docx")


def test_the_kill_switch_restores_the_older_behaviour(gw, monkeypatch):
    monkeypatch.setenv("DIRECT_DOCS", "0")
    ev = Chat(gw).say("give me DPR")
    assert "ask" not in kinds(ev) and ("action", {"name": "open_dpr"}) in ev


def test_one_browser_cannot_resume_another_browsers_question(gw):
    a, b = Chat(gw), Chat(gw)
    ask = first(a.say("give me DPR"), "ask")
    ev = b.say(ask["options"][0]["label"])          # b never asked for a DPR: the label alone is just a question about a loan
    assert "file" not in kinds(ev)
