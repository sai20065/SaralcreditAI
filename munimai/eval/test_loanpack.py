"""The loan pack: figures tie to the books and to hand-checked formulas, gaps are shown not filled, consent is respected."""

import importlib.util
import sys
from datetime import date
from pathlib import Path

import psycopg
import pytest

from backend.agents.doc_agent import DocAgent
from backend.config import DBSettings
from backend.docgen import loanpack, sections as S
from backend.docgen.ir import Doc
from backend.standards import ratios as R, requirements as REQ

ROOT = Path(__file__).resolve().parents[1]
CTX = {"language": "en", "loan_amount_rupees": 450000, "own_contribution_rupees": 150000, "tenure_months": 36, "interest_rate_pct": 11.5,
       "purpose": "raw paper rolls and a new die",
       "cost_items": [{"item": "Raw paper rolls", "amount": 360000}, {"item": "Plate-making die", "amount": 240000}]}


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(DBSettings.from_env().conninfo, autocommit=True) as c:
        yield c


@pytest.fixture(scope="module")
def sample(conn):
    spec = importlib.util.spec_from_file_location("seed_sample", ROOT / "scripts/seed_sample_paper_plates.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()                                   # does nothing when the sample already exists
    return conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (mod.PHONE,)).fetchone()[0]


def build(conn, bid, ctx):
    c = S.Ctx.from_dict({k: v for k, v in ctx.items() if k in ("language", "purpose")} | {"extras": {}})
    c.extras.update({k: v for k, v in ctx.items() if k not in ("language", "purpose")})
    c.purpose = ctx.get("purpose", "")
    return {k: S.build_section(conn, bid, k, c) for k in loanpack.BUILDERS}, c


def test_rupee_format_is_indian_grouping_without_paise():
    assert [loanpack.rs(x) for x in (45000000, 100, 123456700, 0, -250000)] == ["Rs 4,50,000", "Rs 1", "Rs 12,34,567", "Rs 0", "-Rs 2,500"]


def test_coverage_in_the_pack_equals_the_hand_formula(conn, sample):
    secs, ctx = build(conn, sample, CTX)
    m = ctx.extras["_lp"]
    years = R.yearly_debt_service(R.amortisation(450000, 11.5, 36))
    surplus_year = (m["in_avg"] - m["out_avg"]) * 12
    assert m["dscr_min_year"] == pytest.approx(surplus_year / years[0]["debt_service"])
    assert m["emi"] == pytest.approx(R.emi(450000, 11.5, 36))
    assert f"{m['dscr_min_year']:.2f}" in secs["lp_summary"].headline
    assert secs["lp_summary"].status == "verified" and secs["lp_capacity"].status == "verified"


def test_monthly_table_adds_up_and_no_arithmetic_flag_is_raised(conn, sample):
    secs, _ = build(conn, sample, CTX)
    codes = [f.code for s in secs.values() for f in s.flags]
    assert "arithmetic_mismatch" not in codes
    table = next(b for b in secs["lp_financials"].blocks if hasattr(b, "rows") and b.sum_col == 1)
    assert sum(r[1].value for r in table.rows[:-1]) == table.rows[-1][1].value


def test_books_exclude_the_current_month_and_future_rows(conn, sample):
    secs, ctx = build(conn, sample, CTX)
    rows = ctx.extras["_lp"]["rows"]
    assert rows and all(r[0] < date.today().replace(day=1) for r in rows) and len(rows) <= 12


def test_missing_loan_amount_is_asked_for_not_invented(conn, sample):
    secs, _ = build(conn, sample, {"language": "en"})
    s = secs["lp_summary"]
    assert s.status == "insufficient" and any(f.code == "needs_owner_input" for f in s.flags)
    assert not any(hasattr(b, "figures") for b in s.blocks)


def test_terms_the_owner_did_not_give_are_marked_as_assumptions(conn, sample):
    secs, _ = build(conn, sample, {"language": "en", "loan_amount_rupees": 300000, "own_contribution_rupees": 100000})
    s = secs["lp_summary"]
    assert any(f.code == "assumption_used" for f in s.flags)
    assert any("Terms assumed" in getattr(b, "text", "") for b in s.blocks)


def test_sections_that_read_the_books_need_consent(conn, sample, monkeypatch):
    monkeypatch.setattr(S, "_has_consent", lambda c, b: False)
    secs, _ = build(conn, sample, CTX)
    for key in loanpack.GATED:
        assert secs[key].status == "insufficient" and any(f.code == "no_consent" for f in secs[key].flags), key
    assert secs["lp_documents"].status == "verified"          # does not read the books


def test_thresholds_are_quoted_with_their_status_never_as_a_universal_norm(conn, sample):
    secs, _ = build(conn, sample, CTX)
    text = " ".join(getattr(b, "text", "") for b in secs["lp_capacity"].blocks)
    assert "each bank sets its own" in text and "typical" in text


def test_document_requirements_match_by_text_and_say_not_seen_not_missing():
    docs = [("udyam.pdf", "UDYAM REGISTRATION CERTIFICATE UDYAM-KR-03-0054321"), ("x.pdf", "BESCOM electricity bill")]
    got = {i["id"]: i for i in REQ.check(docs)}
    assert got["udyam"]["seen"] and got["address"]["seen"] and not got["pan"]["seen"]
    assert got["pan"]["basis"] == REQ.GENERAL


def test_full_pack_renders_to_pdf_and_the_json_roundtrips(conn, sample):
    ag = DocAgent(conn, None)
    g = ag.generate(sample, "loan_pack", dict(CTX), "pdf")
    assert g.data[:4] == b"%PDF" and g.kind == "loan_pack"
    j = ag.generate(sample, "loan_pack", dict(CTX), "json")
    doc = Doc.from_dict(__import__("json").loads(j.data))
    assert [s.key for s in doc.sections] == list(loanpack.BUILDERS)
    assert doc.summary is not None and doc.summary.authored_by == "code"
    assert "Rs 4,50,000" in " ".join(f.text for f in doc.figures())
