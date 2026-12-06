"""
The DocAgent facade (backend/agents/doc_agent.py): generation, validation fallbacks, storage, review, audit.
Real Postgres, stub model objects with .chat(), no model server and no network.

Run (from munimai/):  python -m pytest eval/test_doc_agent.py -v
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.agents import doc_agent as DA
from backend.agents import doc_skills
from backend.agents.doc_agent import DocAgent, GeneratedDoc
from backend.docgen import render, sections as S, store, validate
from backend.docgen.ir import Doc, FigureRow, Note, Table
from backend.docgen.plan import Clarify, DocRequest
import os

import psycopg
from dotenv import load_dotenv

from backend import docstore
from backend.agents import receivables as R
from test_docgen_sections import grant_consent, make_business as _make_business  # noqa: F401

load_dotenv()

AS_OF = "2026-12-01"
SECTION_KINDS = ["business_profile", "credit_summary", "scheme_eligibility", "compliance_checklist", "receivables_report",
                 "gst_summary", "monthly_report", "custom"]
CTX = {"as_of": AS_OF, "month": "2026-03"}


@pytest.fixture(scope="module")
def conn():
    """One connection for the module (the database is remote, so every round trip costs ~80 ms)."""
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    R.ensure(c)
    docstore.ensure_table(c)
    store.ensure(c)
    c._made, c._shared = [], {}                      # type: ignore[attr-defined]
    yield c
    c.rollback()
    for bid in c._made:
        c.execute("DELETE FROM businesses WHERE id=%s", (bid,))
    c.commit()
    c.close()


@pytest.fixture(autouse=True)
def _clean_transaction(conn):
    conn.rollback()


def make_business(conn, fresh: bool = False, **kw) -> int:
    """Seeded businesses are shared inside this module unless a test needs its own (fresh=True)."""
    if fresh:
        return _make_business(conn, **kw)
    key = json.dumps(kw, sort_keys=True, default=str)
    if key not in conn._shared:
        conn._shared[key] = _make_business(conn, **kw)
    return conn._shared[key]


@pytest.fixture(autouse=True)
def audit_file(tmp_path, monkeypatch):
    p = tmp_path / "docgen_audit.jsonl"
    monkeypatch.setattr(store, "AUDIT_PATH", p)
    return p


def audit_lines(p: Path) -> list[dict]:
    """The document events only; the security check logs its own security_* lines to the same file."""
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    return [r for r in rows if not str(r.get("event", "")).startswith("security_")]


class StubLLM:
    """Writes a grounded summary by quoting the first fact it is given, unless told to misbehave."""
    s = SimpleNamespace(model_served_name="stub-model")

    def __init__(self, mode="good", text=None):
        self.mode, self.text, self.calls = mode, text, []

    def chat(self, messages, **kw):
        self.calls.append((messages, kw))
        if self.mode == "raise":
            raise RuntimeError("model server is down")
        if self.text is not None:
            return SimpleNamespace(text=self.text)
        facts = re.findall(r"^(F\d+): ([^:]+): (.+)$", messages[-1]["content"], re.M)
        fid, label, text = next(f for f in facts if f[1] == "Average monthly money in") if any(f[1] == "Average monthly money in" for f in facts) else facts[0]
        return SimpleNamespace(text=f"{label} is {text} [{fid}].")


def fig_texts(doc: Doc) -> list[tuple]:
    return [(f.label, f.text, f.value, f.unit, f.prov.kind if f.prov else None, f.prov.ref if f.prov else None) for f in doc.figures()]


def stored_doc(conn, bid, doc_id) -> Doc:
    return Doc.from_dict(store.get(conn, bid, doc_id)["ir"])


# ---------------------------------------------------------------- catalogue
def test_kinds_come_from_the_skill_files(conn):
    ks = DocAgent(conn).kinds()
    assert [k["kind"] for k in ks] == list(doc_skills.load_all())
    one = next(k for k in ks if k["kind"] == "receivables_report")
    assert set(one) >= {"kind", "title", "description", "audience", "formats", "context_keys"}
    assert one["formats"] == ["pdf", "docx", "xlsx", "json"] and "bank" in one["context_keys"]
    assert next(k for k in ks if k["kind"] == "dpr")["formats"] == ["pdf"]


def test_plan_is_the_deterministic_planner(conn):
    a = DocAgent(conn)
    assert isinstance(a.plan("a receivables report for SBI in Hindi"), DocRequest)
    assert isinstance(a.plan("hello"), Clarify)


# ---------------------------------------------------------------- every kind makes a real document
@pytest.mark.parametrize("kind", SECTION_KINDS)
def test_every_section_kind_generates_a_nonempty_draft_with_provenance_on_every_figure(conn, kind):
    bid = make_business(conn, consent=True, attrs={"activity": "manufacturing", "loan_amount": 500000})
    sections = ["receivables", "gst_summary"] if kind == "custom" else None
    g = DocAgent(conn).generate(bid, kind, CTX, "pdf", custom_sections=sections)
    assert isinstance(g, GeneratedDoc) and g.data.startswith(b"%PDF") and len(g.data) > 5000
    assert g.status == "draft" and g.doc_id > 0 and g.mime == "application/pdf" and g.filename.endswith(".pdf")
    assert g.echo.startswith("Prepared: ") and isinstance(g.review_required, bool)
    doc = stored_doc(conn, bid, g.doc_id)
    assert doc.sections and doc.summary is not None and doc.summary.text and doc.disclaimer == DA.DISCLAIMER
    figs = list(doc.figures())
    assert figs and all(f.prov is not None and f.prov.kind and f.prov.ref for f in figs)
    assert all(f.fid for f in figs) and len({f.fid for f in figs}) == len(figs)
    assert all(s.title and s.key in S.SECTIONS for s in doc.sections)
    assert g.metrics["sections_total"] == len(doc.sections) and g.metrics["figures_with_provenance_rate"] == 1.0
    row = store.get(conn, bid, g.doc_id)
    assert row["status"] == "draft" and row["kind"] == kind and row["fmt"] == "pdf" and row["sha256"]
    assert [f["code"] for f in row["flags"]] == [f["code"] for f in g.flags]


def test_a_bank_in_the_context_is_in_the_title_and_the_echo(conn):
    bid = make_business(conn)
    g = DocAgent(conn).generate(bid, "receivables_report", {**CTX, "bank": "State Bank of India", "language": "en"}, "json")
    assert g.echo == "Prepared: Receivables report for State Bank of India for March 2026, as JSON"
    assert json.loads(g.data)["title"] == "Receivables report for State Bank of India"


def test_all_four_formats_for_one_kind(conn):
    bid = make_business(conn)
    a = DocAgent(conn)
    first = a.generate(bid, "receivables_report", CTX, "json")
    assert json.loads(first.data)["kind"] == "receivables_report"
    for fmt, magic in (("pdf", b"%PDF"), ("docx", b"PK"), ("xlsx", b"PK")):
        g = a.render_stored(bid, first.doc_id, fmt)
        assert g.data.startswith(magic) and g.fmt == fmt and g.filename.endswith("." + fmt)


# ---------------------------------------------------------------- consent: no silent degrade
def test_credit_summary_without_consent_marks_the_section_and_shows_no_score_anywhere(conn):
    from backend.agents.credit import CreditAgent
    bid = make_business(conn)                                            # no consent
    score = CreditAgent(conn).assess(bid)[0].score
    llm = StubLLM()
    g = DocAgent(conn, llm).generate(bid, "credit_summary", CTX, "json")
    d = json.loads(g.data)
    sec = {s["key"]: s for s in d["sections"]}
    assert sec["credit"]["status"] == "insufficient" and sec["credit"]["blocks"] == []
    assert {f["code"] for f in sec["credit"]["flags"]} == {"no_consent", "insufficient_data"}
    assert "no_consent" in {f["code"] for f in g.flags}
    blob = g.data.decode("utf-8") + json.dumps(llm.calls, default=str)
    assert f"{score} out of 100" not in blob and "Affordability score" not in blob
    assert "consent" in sec["credit"]["reason"].lower()


def test_with_consent_the_credit_section_appears_and_is_cited(conn):
    bid = make_business(conn, consent=True)
    g = DocAgent(conn).generate(bid, "credit_summary", CTX, "json")
    credit = next(s for s in json.loads(g.data)["sections"] if s["key"] == "credit")
    assert credit["status"] == "indicative" and any(b["_t"] == "figures" for b in credit["blocks"])


# ---------------------------------------------------------------- the executive summary and its fallbacks
def test_a_grounded_model_summary_is_used_and_cited(conn):
    bid = make_business(conn)
    llm = StubLLM()
    g = DocAgent(conn, llm).generate(bid, "receivables_report", CTX, "json")
    d = json.loads(g.data)
    assert d["summary"]["authored_by"] == "model" and d["summary"]["cites"]
    assert g.metrics["summary_by"] == "model"
    msgs, kw = llm.calls[0]
    assert len(llm.calls) == 1 and kw["max_tokens"] == DA.SUMMARY_TOKENS and kw["temperature"] == 0.0
    assert "F1:" in msgs[-1]["content"] and "[F3]" in msgs[0]["content"]
    assert store.get(conn, bid, g.doc_id)["model_used"] == "stub-model"


@pytest.mark.parametrize("text,why", [
    ("Average monthly money in is Rs 99,999.00 [F1].", "ungrounded"),                   # invents a number
    ("Average monthly money in is high [F99].", "ungrounded"),                           # cites a fact that does not exist
    ("Things look healthy overall.", "no_citation"),                                      # cites nothing
    ("The loan will be approved [F1].", "banned_claim"),                                  # promises an outcome
    ("", "empty_or_too_long"),
    ("x" * 1300, "empty_or_too_long"),
])
def test_a_bad_model_summary_is_replaced_by_the_template(conn, text, why):
    bid = make_business(conn)
    g = DocAgent(conn, StubLLM(text=text)).generate(bid, "receivables_report", CTX, "json")
    d = json.loads(g.data)
    assert d["summary"]["authored_by"] == "code" and d["summary"]["cites"] == []
    assert g.metrics["summary_by"] == "template" and g.metrics["summary_fallback"] == why
    assert store.get(conn, bid, g.doc_id)["model_used"] == "none"


def test_a_model_that_raises_or_is_absent_still_gives_a_document(conn):
    bid = make_business(conn)
    for agent, why in ((DocAgent(conn, StubLLM("raise")), "model_error"), (DocAgent(conn), "no_model")):
        g = agent.generate(bid, "receivables_report", CTX, "pdf")
        assert g.data.startswith(b"%PDF") and g.metrics["summary_by"] == "template" and g.metrics["summary_fallback"] == why


def test_a_model_with_a_narrow_chat_signature_still_works(conn):
    class Narrow:
        def chat(self, messages):
            return SimpleNamespace(text="Total owed to you is something [F1].")
    bid = make_business(conn)
    g = DocAgent(conn, Narrow()).generate(bid, "receivables_report", CTX, "json")
    assert g.metrics["summary_by"] in ("model", "template")


# ---------------------------------------------------------------- editing a skill changes the document, no code change
def test_editing_a_recipe_in_a_skill_file_changes_the_document(conn, tmp_path):
    root = tmp_path / "skills"
    shutil.copytree(doc_skills.SKILLS_DIR, root, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    bid = make_business(conn)
    a = DocAgent(conn, skills_root=root)
    before = [s["key"] for s in json.loads(a.generate(bid, "receivables_report", CTX, "json").data)["sections"]]
    assert before == ["identity", "receivables", "assumptions"]
    f = root / "receivables_report" / "SKILL.md"
    f.write_text(f.read_text(encoding="utf-8").replace("sections: identity, receivables, assumptions",
                                                       "sections: receivables, financials_12m, findings"), encoding="utf-8")
    after = [s["key"] for s in json.loads(a.generate(bid, "receivables_report", CTX, "json").data)["sections"]]
    # the recipe decides the sections; the one thing code adds is `assumptions`, so a figure that rests on an
    # assumption is always disclosed even when a recipe forgets to ask for that section
    assert after[:3] == ["receivables", "financials_12m", "findings"]
    assert after[3:] in ([], ["assumptions"])
    f.write_text(f.read_text(encoding="utf-8").replace("findings", "no_such_section"), encoding="utf-8")
    with pytest.raises(ValueError, match="no_such_section"):
        a.generate(bid, "receivables_report", CTX, "json")


def test_editing_the_writing_guidance_changes_what_the_model_is_told(conn, tmp_path):
    root = tmp_path / "skills"
    shutil.copytree(doc_skills.SKILLS_DIR, root, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    f = root / "receivables_report" / "SKILL.md"
    f.write_text(f.read_text(encoding="utf-8") + "\nALWAYS-MENTION-THE-FESTIVAL-SEASON.\n", encoding="utf-8")
    bid = make_business(conn)
    llm = StubLLM()
    DocAgent(conn, llm, skills_root=root).generate(bid, "receivables_report", CTX, "json")
    assert "ALWAYS-MENTION-THE-FESTIVAL-SEASON." in llm.calls[0][0][0]["content"]


# ---------------------------------------------------------------- stored documents re-render exactly
def test_a_stored_document_in_another_format_keeps_every_figure(conn):
    bid = make_business(conn, consent=True)
    a = DocAgent(conn, StubLLM())
    g = a.generate(bid, "monthly_report", CTX, "json")
    again = a.render_stored(bid, g.doc_id, "json")
    # identical content, nothing recomputed (JSONB does not keep key order, so compare parsed JSON, not bytes)
    # (every file issued gets its own passport, so only the `verification` block differs, and its document code must)
    first, second = json.loads(g.data), json.loads(again.data)
    assert first["verification"]["document_code"] != second["verification"]["document_code"]
    assert {k: v for k, v in second.items() if k != "verification"} == {k: v for k, v in first.items() if k != "verification"}
    original = Doc.from_dict({k: v for k, v in first.items() if k != "verification"})
    assert fig_texts(stored_doc(conn, bid, g.doc_id)) == fig_texts(original)
    for fmt in ("pdf", "docx", "xlsx"):
        other = a.render_stored(bid, g.doc_id, fmt)
        assert other.data and other.status == "draft"
    xlsx = a.render_stored(bid, g.doc_id, "xlsx")
    from io import BytesIO
    import openpyxl
    text = " ".join(str(c.value) for ws in openpyxl.load_workbook(BytesIO(xlsx.data)).worksheets for row in ws.iter_rows() for c in row if c.value is not None)
    for label, shown, *_ in fig_texts(original)[:6]:
        assert shown in text, (label, shown)


def test_render_stored_refuses_another_business_and_unknown_formats(conn):
    a, b = make_business(conn, fresh=True), make_business(conn, fresh=True)
    ag = DocAgent(conn)
    g = ag.generate(a, "receivables_report", CTX, "json")
    with pytest.raises(ValueError, match="no such document"):
        ag.render_stored(b, g.doc_id, "pdf")
    with pytest.raises(ValueError, match="not 'odt'"):
        ag.render_stored(a, g.doc_id, "odt")


# ---------------------------------------------------------------- review: the owner decides, nothing auto-reviews
def test_only_mark_reviewed_turns_a_draft_into_reviewed_and_only_for_the_owner(conn):
    a, b = make_business(conn, fresh=True), make_business(conn, fresh=True)
    ag = DocAgent(conn, StubLLM())
    g = ag.generate(a, "receivables_report", CTX, "pdf")
    ag.render_stored(a, g.doc_id, "docx")
    ag.feedback(a, g.doc_id, 5, "good")
    assert store.get(conn, a, g.doc_id)["status"] == "draft"             # generate, re-render and feedback never review
    with pytest.raises(ValueError):
        ag.review(b, g.doc_id)                                            # another business cannot
    assert store.get(conn, a, g.doc_id)["status"] == "draft"
    out = ag.review(a, g.doc_id)
    assert out["status"] == "reviewed" and out["reviewed_at"] and "ir" not in out
    assert ag.review(a, g.doc_id)["reviewed_at"] == out["reviewed_at"]   # idempotent, keeps the first time
    assert store.get(conn, b, g.doc_id) is None


def test_no_code_path_writes_reviewed_except_mark_reviewed():
    root = Path(DA.__file__).resolve().parents[1]
    hits = []
    for p in list((root / "docgen").glob("*.py")) + [Path(DA.__file__)]:
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"status\s*=\s*'reviewed'", line) or re.search(r"status\s*=\s*[\"']reviewed[\"']", line):
                hits.append((p.name, n))
    assert hits == [("store.py", hits[0][1])] and len(hits) == 1
    assert "status" not in store.save.__code__.co_varnames[: store.save.__code__.co_argcount]


# ---------------------------------------------------------------- feedback
@pytest.mark.parametrize("rating", [0, 6, -1, True, 3.5, "5", None])
def test_feedback_rejects_bad_ratings(conn, rating):
    bid = make_business(conn)
    ag = DocAgent(conn)
    g = ag.generate(bid, "receivables_report", CTX, "json")
    with pytest.raises(ValueError, match="1 to 5"):
        ag.feedback(bid, g.doc_id, rating)
    assert store.get(conn, bid, g.doc_id)["rating"] is None


def test_feedback_is_stored_validated_and_scoped(conn):
    a, b = make_business(conn, fresh=True), make_business(conn, fresh=True)
    ag = DocAgent(conn)
    g = ag.generate(a, "receivables_report", CTX, "json")
    out = ag.feedback(a, g.doc_id, 4, "  the overdue list was useful  ")
    assert out["rating"] == 4 and out["feedback"] == "the overdue list was useful"
    with pytest.raises(ValueError, match="no such document"):
        ag.feedback(b, g.doc_id, 5)
    with pytest.raises(ValueError, match="too long"):
        ag.feedback(a, g.doc_id, 5, "x" * 1001)
    assert store.get(conn, a, g.doc_id)["rating"] == 4
    listed = store.list_for(conn, a)
    assert [d["id"] for d in listed] == [g.doc_id] and listed[0]["has_ir"] is True and "ir" not in listed[0]


# ---------------------------------------------------------------- audit log: what happened, never what it said
def test_audit_line_has_no_business_name_no_figure_text_and_no_context_values(conn, audit_file):
    secret_name = "Zephyr Quill Traders"
    bid = make_business(conn, fresh=True, name=secret_name, consent=True)
    g = DocAgent(conn, StubLLM()).generate(bid, "monthly_report", {**CTX, "bank": "State Bank of India"}, "json")
    lines = audit_lines(audit_file)
    assert len(lines) == 1
    raw = audit_file.read_text(encoding="utf-8")
    line = lines[0]
    assert secret_name not in raw and "Zephyr" not in raw
    assert "State Bank of India" not in raw and "bank" in line["context_keys"]
    doc = Doc.from_dict(json.loads(g.data))
    for f in doc.figures():
        if len(f.text) >= 6:        # a one-digit count such as "6" legitimately appears in timestamps and counters
            assert f.text not in raw, f.text
    for s in doc.sections:
        assert s.headline not in raw or not s.headline
    assert line["doc_id"] == g.doc_id and line["kind"] == "monthly_report" and line["fmt"] == "json"
    assert line["sha256"] == __import__("hashlib").sha256(g.data).hexdigest()
    assert set(line["context_keys"]) == {"as_of", "audience", "bank", "language", "month"}   # keys only, never values
    assert line["section_statuses"]["identity"] == "verified" and "flag_codes" in line
    assert line["metrics"]["summary_by"] == "model" and line["metrics"]["sections_total"] == 7
    assert line["duration_ms"] >= 0 and line["review_required"] in (True, False)
    assert not any(k in line for k in ("text", "summary", "title", "business_name", "figures"))


def test_audit_metrics_drop_free_text():
    assert store._safe_metrics({"a": 1, "b": "ok_code", "c": "a sentence with spaces", "d": ["x_y", "two words"],
                                "e": {"n": 2.5, "t": "free text here"}}) == {"a": 1, "b": "ok_code", "e": {"n": 2.5}}


def test_rerender_review_and_feedback_are_logged_too(conn, audit_file):
    bid = make_business(conn)
    ag = DocAgent(conn)
    g = ag.generate(bid, "receivables_report", CTX, "json")
    ag.render_stored(bid, g.doc_id, "pdf")
    ag.feedback(bid, g.doc_id, 3)
    ag.review(bid, g.doc_id)
    assert [x["event"] for x in audit_lines(audit_file)] == ["generate", "rerender", "feedback", "review"]


# ---------------------------------------------------------------- delegating kinds
class FakeAgent:
    built = []

    def __init__(self, *a, **k):
        self.args, self.fallbacks = a, []

    def build(self, bid, *args, **kw):
        FakeAgent.built.append((type(self).__name__, bid, args))
        import pymupdf
        d = pymupdf.open()
        d.new_page().insert_text((72, 72), "delegated document")
        out = d.tobytes()
        d.close()
        return out


class FakeDossier(FakeAgent): pass
class FakeApplication(FakeAgent): pass
class FakeDpr(FakeAgent): pass


@pytest.fixture()
def fakes(monkeypatch):
    FakeAgent.built = []
    monkeypatch.setattr(DA, "DossierAgent", FakeDossier)
    monkeypatch.setattr(DA, "ApplicationAgent", FakeApplication)
    monkeypatch.setattr(DA, "DprAgent", FakeDpr)
    return FakeAgent


@pytest.mark.parametrize("kind,ctx,agent", [
    ("bank_ready_pack", {"bank": "State Bank of India"}, "FakeDossier"),
    ("loan_application", {"bank": "Canara Bank", "amount_rupees": "500000", "purpose": "buy a machine"}, "FakeApplication"),
    ("dpr", {"scheme": "PMEGP", "activity": "manufacturing", "project_cost_rupees": 800000, "interest_rate_pct": "10.5"}, "FakeDpr"),
])
def test_delegating_kinds_are_saved_with_null_ir_and_audited(conn, audit_file, fakes, kind, ctx, agent):
    bid = make_business(conn)
    g = DocAgent(conn).generate(bid, kind, ctx, "pdf")
    assert g.data.startswith(b"%PDF") and g.status == "draft" and g.review_required is True and g.flags == []
    assert FakeAgent.built[0][0] == agent
    row = store.get(conn, bid, g.doc_id)
    assert row["ir"] is None and row["kind"] == kind and row["status"] == "draft" and row["metrics"]["delegate"]
    line = audit_lines(audit_file)[0]
    assert line["kind"] == kind and line["model_used"].startswith("delegate:") and "bank" not in str(line.get("metrics", ""))


def test_the_delegated_agents_receive_the_typed_request(conn, fakes):
    bid = make_business(conn)
    DocAgent(conn).generate(bid, "loan_application", {"bank": "Canara Bank", "amount_rupees": "5,00,000", "purpose": "stock"}, "pdf")
    req = FakeAgent.built[-1][2][0]
    assert (req.bank, req.scheme, req.amount_rupees, req.purpose, req.tenure_months) == ("Canara Bank", "Other", 500000, "stock", 36)
    DocAgent(conn).generate(bid, "dpr", {"project_cost_rupees": "800000", "interest_rate_pct": "10.5", "activity": "service"}, "pdf")
    d = FakeAgent.built[-1][2][0]
    assert (d.project_cost_rupees, d.interest_rate_pct, d.activity, d.scheme, d.tenure_months) == (800000, 10.5, "service", "PMEGP", 60)


@pytest.mark.parametrize("kind", ["bank_ready_pack", "loan_application", "dpr"])
@pytest.mark.parametrize("fmt", ["docx", "xlsx", "json"])
def test_delegating_kinds_reject_formats_other_than_pdf(conn, fakes, kind, fmt):
    bid = make_business(conn)
    with pytest.raises(ValueError, match="only available as PDF"):
        DocAgent(conn).generate(bid, kind, {"bank": "x", "amount_rupees": 1, "purpose": "y"}, fmt)
    assert not FakeAgent.built


def test_a_loan_application_without_its_required_facts_asks_for_them_and_a_delegate_cannot_be_re_rendered(conn, fakes):
    bid = make_business(conn)
    ag = DocAgent(conn)
    with pytest.raises(ValueError, match="amount_rupees, purpose"):
        ag.generate(bid, "loan_application", {"bank": "Canara Bank"}, "pdf")
    with pytest.raises(ValueError, match="no sections to pick"):
        ag.generate(bid, "dpr", {}, "pdf", custom_sections=["receivables"])
    g = ag.generate(bid, "dpr", {}, "pdf")
    with pytest.raises(ValueError, match="existing agent"):
        ag.render_stored(bid, g.doc_id, "pdf")


def test_real_dpr_agent_end_to_end_without_a_model(conn):
    bid = make_business(conn)
    g = DocAgent(conn).generate(bid, "dpr", {"scheme": "PMEGP", "activity": "trading", "project_cost_rupees": 500000,
                                             "own_contribution_rupees": 50000, "interest_rate_pct": 10.0, "employees": 2,
                                             "product_or_service": "garments"}, "pdf")
    assert g.data.startswith(b"%PDF") and len(g.data) > 3000 and store.get(conn, bid, g.doc_id)["ir"] is None


# ---------------------------------------------------------------- translation is an aid; figures are never translated
def test_translation_touches_only_prose_and_never_a_figure(conn):
    bid = make_business(conn)
    seen = []

    def to_hi(text):
        seen.append(text)
        return "HI:" + text

    en = DocAgent(conn, StubLLM()).generate(bid, "receivables_report", {**CTX, "language": "en"}, "json")
    hi = DocAgent(conn, StubLLM(), translate=to_hi).generate(bid, "receivables_report", {**CTX, "language": "hi"}, "json")
    d_en, d_hi = Doc.from_dict(json.loads(en.data)), Doc.from_dict(json.loads(hi.data))
    assert d_hi.language == "hi" and d_en.language == "en"
    assert fig_texts(d_en) == fig_texts(d_hi)
    figure_texts = {f.text for f in d_en.figures()} | {f.label for f in d_en.figures()}
    assert not (set(seen) & figure_texts)                                  # no figure text or label was ever sent
    assert all(s.title.startswith("HI:") for s in d_hi.sections)
    assert d_hi.summary.text.startswith("HI:") and d_hi.disclaimer.startswith("HI:")
    assert hi.metrics["translation"] == "applied" and hi.metrics["translated_items"] > 5
    for s_en, s_hi in zip(d_en.sections, d_hi.sections):                   # tables and tiles are identical
        assert [b for b in s_en.blocks if isinstance(b, Table)] == [b for b in s_hi.blocks if isinstance(b, Table)]


def test_a_translation_that_changes_a_digit_keeps_the_english_for_that_item(conn):
    bid = make_business(conn)
    hi = DocAgent(conn, StubLLM(), translate=lambda t: t.replace("2", "3").replace("1", "7")).generate(
        bid, "receivables_report", {**CTX, "language": "hi"}, "json")
    en = DocAgent(conn, StubLLM()).generate(bid, "receivables_report", CTX, "json")
    d_hi, d_en = json.loads(hi.data), json.loads(en.data)
    for a, b in zip(d_en["sections"], d_hi["sections"]):
        if re.search(r"[12]", a["headline"]):
            assert a["headline"] == b["headline"]                        # digits would have changed: English kept
    assert hi.metrics["kept_english_items"] >= 1


def test_translator_errors_and_a_missing_translator_never_break_the_document(conn):
    bid = make_business(conn)

    def broken(text):
        raise RuntimeError("bhashini is down")
    g = DocAgent(conn, translate=broken).generate(bid, "receivables_report", {**CTX, "language": "kn"}, "pdf")
    assert g.data.startswith(b"%PDF") and g.metrics["translated_items"] == 0
    g = DocAgent(conn).generate(bid, "receivables_report", {**CTX, "language": "kn"}, "json")
    d = json.loads(g.data)
    assert d["language"] == "en" and "translation was not available" in d["disclaimer"] and g.metrics["translation"] == "unavailable"


def test_a_two_argument_translator_receives_the_language(conn):
    got = []

    def tr(text, lang):
        got.append(lang)
        return text
    bid = make_business(conn)
    DocAgent(conn, translate=tr).generate(bid, "receivables_report", {**CTX, "language": "kn"}, "json")
    assert got and set(got) == {"kn"}


def test_hindi_and_kannada_documents_render_to_pdf(conn):
    bid = make_business(conn)
    for lang, word in (("hi", "बकाया राशि"), ("kn", "ಬಾಕಿ ಮೊತ್ತ")):
        g = DocAgent(conn, translate=lambda t, w=word: w + " " + t).generate(bid, "receivables_report", {**CTX, "language": lang}, "pdf")
        assert g.data.startswith(b"%PDF") and len(g.data) > 5000


# ---------------------------------------------------------------- resilience and argument checks
def test_one_failing_section_builder_does_not_kill_the_document(conn, monkeypatch):
    bid = make_business(conn)

    def boom(conn, bid, ctx):
        raise ZeroDivisionError("bug in a builder")
    monkeypatch.setitem(S.SECTIONS, "receivables", boom)
    g = DocAgent(conn, StubLLM()).generate(bid, "monthly_report", CTX, "json")
    sec = {s["key"]: s for s in json.loads(g.data)["sections"]}
    assert sec["receivables"]["status"] == "insufficient" and "ZeroDivisionError" in sec["receivables"]["reason"]
    assert sec["financials_12m"]["status"] == "verified" and sec["gst_summary"]["status"] in ("verified", "indicative")
    assert "insufficient_data" in {f["code"] for f in g.flags}


def test_custom_documents_pick_their_own_sections_in_a_fixed_order(conn):
    bid = make_business(conn)
    ag = DocAgent(conn)
    g = ag.generate(bid, "custom", CTX, "json", custom_sections=["gst_summary", "receivables", "gst_summary"])
    d = json.loads(g.data)
    assert [s["key"] for s in d["sections"]][:2] == ["receivables", "gst_summary"]
    assert "assumptions" in [s["key"] for s in d["sections"]]               # added because a figure rests on an assumption
    assert g.echo.startswith("Prepared: Custom document with Money owed to you and GST summary (draft)")
    with pytest.raises(ValueError, match="at least one section"):
        ag.generate(bid, "custom", CTX, "json")
    with pytest.raises(ValueError, match="only apply to the custom"):
        ag.generate(bid, "receivables_report", CTX, "json", custom_sections=["receivables"])
    with pytest.raises(ValueError, match="unknown section"):
        ag.generate(bid, "custom", CTX, "json", custom_sections=["nonsense"])


def test_bad_arguments_fail_clearly_before_anything_is_saved(conn):
    bid = make_business(conn, fresh=True, months=0, receivables=False)
    ag = DocAgent(conn)
    for args, msg in (
            (("no_such_kind", {}, "pdf"), "unknown document kind"),
            (("receivables_report", {}, "odt"), "only available as"),
            (("receivables_report", {"language": "fr"}, "pdf"), "language must be"),
            (("receivables_report", {"as_of": "yesterday"}, "pdf"), "ISO date"),
            (("receivables_report", {"month": "2026-13"}, "pdf"), "YYYY-MM")):
        with pytest.raises(ValueError, match=msg):
            ag.generate(bid, *args)
    with pytest.raises(ValueError, match="no such business"):
        ag.generate(-1, "receivables_report", {}, "pdf")
    assert store.list_for(conn, bid) == []


def test_trace_events_carry_the_model_tag_and_no_figures(conn):
    class T:
        def __init__(self): self.events = []
        def emit(self, agent, event, payload=None, **kw): self.events.append((agent, event, payload or {}))
    bid = make_business(conn)
    t = T()
    DocAgent(conn, StubLLM()).generate(bid, "receivables_report", CTX, "json", trace=t)
    assert [e[1] for e in t.events] == ["agent_start", "agent_end"] and all(e[0] == "doc_agent" for e in t.events)
    end = t.events[1][2]
    assert end["model"] == "stub-model" and end["summary_by"] == "model" and end["doc_id"] > 0
    assert "Rs" not in json.dumps(t.events)


def test_the_planner_output_can_be_fed_straight_into_generate(conn):
    bid = make_business(conn)
    ag = DocAgent(conn, StubLLM(), translate=lambda t: t)
    req = ag.plan("a receivables report for SBI in Hindi")
    assert isinstance(req, DocRequest)
    g = ag.generate(bid, req.kind, {**req.context, **CTX}, req.fmt, custom_sections=req.custom_sections or None)
    assert g.kind == "receivables_report" and g.echo.startswith("Prepared: Receivables report for State Bank of India")


def test_validate_and_render_contract_is_what_the_agent_relies_on():
    for name in ("check", "check_model_text", "template_summary", "score", "review_required"):
        assert callable(getattr(validate, name))
    assert callable(render.render) and callable(render.filename)
