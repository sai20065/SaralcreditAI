"""
Documents helper: what banks ask for, what is already on file, and a question budget that never wears the owner out.
Real Postgres (run `python -m backend.migrate` first). Creates its own owners and removes them afterwards.
Run (from munimai/):  python -m pytest eval/test_doc_checklist.py -v
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from dotenv import load_dotenv

load_dotenv()

from backend import gateway as gw  # noqa: E402
from backend.agents import doc_checklist as D  # noqa: E402
from backend.intelligence import roadmap  # noqa: E402

try:
    from test_accounts import _profile, owners  # noqa: E402,F401
except ImportError:
    from eval.test_accounts import _profile, owners  # noqa: E402,F401

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def _bare(owners, **over):
    """An owner with a profile that has none of the papers on it, so the helper has something to ask."""
    c = owners()
    assert c.post("/owner/profile", json=_profile(gstin="", udyam="", pan="", **over)).status_code == 200
    return c


# ---------------------------------------------------------------- the knowledge file
def test_every_document_is_sourced_and_translated():
    k = D.kb()
    assert set(k["sources"]) >= {"kotak", "iob", "idbi", "hsbc", "bom"}
    ids = set()
    for d in k["documents"]:
        assert d["id"] not in ids
        ids.add(d["id"])
        assert d.get("seen_in"), d["id"]
        assert all(s in k["sources"] for s in d["seen_in"]), d["id"]
        for lang in D.LANGS:
            assert d["label"].get(lang), (d["id"], lang)
            if d.get("ask"):
                assert d["q"].get(lang) and d["tip"].get(lang), (d["id"], lang)
    for lang in D.LANGS:
        assert all(o.get(lang) for o in k["entity_question"]["options"])
    assert all(D.SAY[key].get(lang) for key in D.SAY for lang in D.LANGS)


def test_core_papers_are_asked_first_and_the_bank_only_papers_never():
    docs = D.kb()["documents"]
    tier1 = {d["id"] for d in docs if d["tier"] == 1}
    assert tier1 == {"id_proof", "pan", "address_proof", "udyam", "bank_statement"}
    not_asked = {d["id"] for d in docs if not d.get("ask")}
    assert {"board_resolution", "property_papers", "cma_rating", "audited_financials"} <= not_asked


# ---------------------------------------------------------------- what is already known
def test_papers_on_the_profile_are_marked_on_file_and_not_asked(owners):
    c = owners()
    assert c.post("/owner/profile", json=_profile()).status_code == 200      # has udyam, gstin, pan
    ov = c.get("/owner/documents").json()
    state = {i["id"]: i["state"] for i in ov["items"]}
    assert state["udyam"] == state["pan"] == state["gst_certificate"] == "on_file"
    assert ov["question"]["id"] not in ("udyam", "pan", "gst_certificate")


def test_gst_returns_only_listed_for_a_gst_registered_business(owners):
    no_gst = _bare(owners).get("/owner/documents").json()
    assert "gst_returns" not in {i["id"] for i in no_gst["items"]}
    with_gst = owners()
    assert with_gst.post("/owner/profile", json=_profile()).status_code == 200
    assert "gst_returns" in {i["id"] for i in with_gst.get("/owner/documents").json()["items"]}


def test_small_loan_skips_tax_papers_and_term_loan_adds_quotation(owners):
    small = _bare(owners, loan_amount="150000").get("/owner/documents").json()
    ids = {i["id"] for i in small["items"]}
    assert "itr" not in ids and "net_worth" not in ids and "quotation" not in ids
    term = _bare(owners, loan_amount="600000", loan_purpose="buy a new die machine").get("/owner/documents").json()
    assert {"itr", "quotation"} <= {i["id"] for i in term["items"]}


# ---------------------------------------------------------------- answering
def test_not_have_is_final_gives_a_tip_and_is_never_asked_again(owners):
    c = _bare(owners)
    q = c.get("/owner/documents").json()["question"]
    assert q["kind"] == "doc" and q["id"] in {"id_proof", "pan", "address_proof", "udyam", "bank_statement"}
    r = c.post("/owner/documents/answer", json={"doc_id": q["id"], "action": "not_have"}).json()
    assert r["reply"].endswith(D.SAY["not_have"]["en"]) and len(r["reply"]) > len(D.SAY["not_have"]["en"])     # tip first, then the reassurance
    with _open() as conn:
        assert q["id"] in D.declined(conn, c.bid)
    nxt = r["question"]
    assert nxt is None or nxt["id"] != q["id"]
    state = {i["id"]: i["state"] for i in r["overview"]["items"]}
    assert state[q["id"]] == "not_have"


def _open():
    import psycopg
    from backend.config import DBSettings
    return psycopg.connect(DBSettings.from_env().conninfo, autocommit=True)


def test_two_skips_in_a_row_stop_the_questions_for_the_day(owners):
    c = _bare(owners)
    first = c.get("/owner/documents").json()["question"]
    r1 = c.post("/owner/documents/answer", json={"doc_id": first["id"], "action": "not_have"}).json()
    second = r1["question"]
    assert second is not None, "one skip must not stop the helper"
    r2 = c.post("/owner/documents/answer", json={"doc_id": second["id"], "action": "not_have"}).json()
    assert r2["question"] is None and r2["quiet"]["reason"] == "easing_off"
    assert c.get("/owner/documents").json()["question"] is None      # still quiet on the next visit


def test_a_yes_between_skips_keeps_it_going_until_the_daily_limit(owners):
    c = _bare(owners)
    seen = []
    for action in ("not_have", "have", "not_have"):
        q = c.get("/owner/documents").json()["question"]
        assert q is not None
        seen.append(q["id"])
        res = c.post("/owner/documents/answer", json={"doc_id": q["id"], "action": action}).json()
    assert len(set(seen)) == 3
    assert res["question"] is None and res["quiet"]["reason"] == "enough_today"      # DAILY_LIMIT reached


def test_later_comes_back_once_after_the_snooze(owners):
    c = _bare(owners)
    q = c.get("/owner/documents").json()["question"]
    c.post("/owner/documents/answer", json={"doc_id": q["id"], "action": "later"})
    ov = c.get("/owner/documents").json()
    assert {i["id"]: i["state"] for i in ov["items"]}[q["id"]] == "later"
    assert ov["question"] is None or ov["question"]["id"] != q["id"]
    with _open() as conn:                                                # pretend three days passed
        later = datetime.now(timezone.utc) + timedelta(days=D.SNOOZE_DAYS + 1)
        again = D.overview(conn, c.bid, "en", now=later)
        assert again["question"]["id"] == q["id"]
        D.answer(conn, c.bid, q["id"], "later", now=later)                # a second "later" is never asked a third time
        much_later = later + timedelta(days=30)
        ids_asked = []
        for _ in range(8):
            o = D.overview(conn, c.bid, "en", now=much_later)
            if o["question"] is None:
                break
            ids_asked.append(o["question"]["id"])
            D.answer(conn, c.bid, o["question"]["id"], "skip" if o["question"]["kind"] == "entity" else "have", now=much_later)
            much_later += timedelta(days=2)
        assert q["id"] not in ids_asked


def test_stop_asking_silences_it_for_a_week_then_it_resumes(owners):
    c = _bare(owners)
    r = c.post("/owner/documents/answer", json={"doc_id": "__pause__", "action": "stop"}).json()
    assert r["question"] is None and r["quiet"]["reason"] == "paused"
    with _open() as conn:
        assert D.overview(conn, c.bid, "en", now=datetime.now(timezone.utc) + timedelta(days=3))["question"] is None
        assert D.overview(conn, c.bid, "en", now=datetime.now(timezone.utc) + timedelta(days=D.PAUSE_DAYS + 1))["question"] is not None


def test_after_three_not_have_only_the_most_important_papers_are_asked(owners):
    c = _bare(owners, loan_amount="600000")
    with _open() as conn:
        now = T0
        for doc in ("itr", "net_worth", "rent_agreement"):
            D.answer(conn, c.bid, doc, "not_have", now=now)
            now += timedelta(days=2)                                     # different days, so the daily rules do not interfere
        tiers = []
        for _ in range(12):
            o = D.overview(conn, c.bid, "en", now=now)
            q = o["question"]
            if q is None:
                break
            tiers.append(q.get("tier", 1))
            D.answer(conn, c.bid, q["id"], "have" if q["kind"] == "doc" else "skip", now=now)
            now += timedelta(days=2)
        assert tiers and set(tiers) == {1}


def test_business_type_question_comes_after_the_basics_and_unlocks_the_deed(owners):
    c = _bare(owners)
    with _open() as conn:
        now = T0
        kinds = []
        for _ in range(10):
            o = D.overview(conn, c.bid, "en", now=now)
            q = o["question"]
            if q is None:
                break
            kinds.append((q["kind"], q.get("tier")))
            if q["kind"] == "entity":
                D.answer(conn, c.bid, D.ENTITY_KEY, "partnership", now=now)
            else:
                D.answer(conn, c.bid, q["id"], "have", now=now)
            now += timedelta(days=2)
        entity_at = next(i for i, k in enumerate(kinds) if k[0] == "entity")
        assert all(k[1] == 1 for k in kinds[:entity_at])                 # basics first, then the one tap
        ov = D.overview(conn, c.bid, "en", now=now)
        assert ov["entity"] == "partnership" and "partnership_deed" in {i["id"] for i in ov["items"]}


def test_unknown_documents_and_answers_are_refused(owners):
    c = _bare(owners)
    assert c.post("/owner/documents/answer", json={"doc_id": "made_up", "action": "have"}).status_code == 422
    assert c.post("/owner/documents/answer", json={"doc_id": "pan", "action": "maybe"}).status_code == 422
    assert c.post("/owner/documents/answer", json={"doc_id": D.ENTITY_KEY, "action": "alien"}).status_code == 422


def test_questions_come_in_the_owners_language(owners):
    c = _bare(owners)
    kn = c.get("/owner/documents?lang=kn").json()["question"]["text"]
    hi = c.get("/owner/documents?lang=hi").json()["question"]["text"]
    en = c.get("/owner/documents?lang=en").json()["question"]["text"]
    assert len({kn, hi, en}) == 3 and any("ಀ" <= ch <= "೿" for ch in kn) and any("ऀ" <= ch <= "ॿ" for ch in hi)
    assert c.get("/owner/documents?lang=xx").json()["question"]["text"] == en       # unknown language falls back to English


# ---------------------------------------------------------------- other parts stop nagging
def test_roadmap_stops_asking_for_a_paper_the_owner_said_they_do_not_have(owners):
    c = _bare(owners)
    with _open() as conn:
        before = {s["id"] for s in roadmap.build(conn, c.bid)["steps"]}
        assert "doc_udyam" in before
        D.answer(conn, c.bid, "udyam", "not_have", now=T0)
        after = {s["id"] for s in roadmap.build(conn, c.bid)["steps"]}
        assert "doc_udyam" not in after and "doc_pan" in after


def test_routes_need_a_login():
    from fastapi.testclient import TestClient
    t = TestClient(gw.app)
    assert t.get("/owner/documents").status_code == 401
    assert t.post("/owner/documents/answer", json={"doc_id": "pan", "action": "have"}).status_code == 401


def test_the_knowledge_file_is_valid_json_with_a_version():
    raw = json.loads(D.KB_PATH.read_text(encoding="utf-8"))
    assert raw["version"] and raw["documents"]


def test_the_shared_helper_script_is_served_and_loaded_by_the_owner_page():
    from fastapi.testclient import TestClient
    t = TestClient(gw.app)
    js = t.get("/ui2/docshelper.js")
    assert js.status_code == 200
    for needle in ('data-up="cam"', 'data-up="gal"', "ScaiCamera", "/sim/image", "chatPrompt"):   # camera, gallery, upload, chat entry
        assert needle in js.text, needle
    assert "/ui2/docshelper.js" in t.get("/ui2/").text
