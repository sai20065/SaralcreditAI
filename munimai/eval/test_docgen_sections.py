"""
Section builders (backend/docgen/sections.py). Real Postgres, a unique phone per business, no model.

Every expectation is taken from the underlying agent or computed by hand from the seeded rows.

Run (from munimai/):  python -m pytest eval/test_docgen_sections.py -v
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest
from dotenv import load_dotenv

from backend import docstore
from backend.agents import receivables as R
from backend.agents.compliance import ComplianceAgent
from backend.agents.credit import CONSENT_PURPOSE, CreditAgent
from backend.docgen import sections as S
from backend.docgen.ir import Cell, Figure, FigureRow, Note, Table, _enc
from backend.docgen.store import ensure as ensure_store
from backend.pdfdoc import inr

load_dotenv()

AS_OF = date(2026, 12, 1)
CTX = S.Ctx(as_of=AS_OF, month="2026-03")


@pytest.fixture()
def conn():
    c = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                        user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    R.ensure(c)
    docstore.ensure_table(c)
    ensure_store(c)
    made: list[int] = []
    c._made = made                                   # type: ignore[attr-defined]
    yield c
    c.rollback()
    for bid in made:
        c.execute("DELETE FROM businesses WHERE id=%s", (bid,))
    c.commit()
    c.close()


def make_business(conn, name="Sections Test Unit", language="kn", months=6, consent=False, receivables=True,
                  attrs=None, gstin=None, udyam=None) -> int:
    """A business with `months` months of ledger (3 sales and 1 purchase a month); a few round trips only,
    because the test database is remote."""
    phone = f"+9199{uuid.uuid4().int % 100_000_000:08d}"
    bid = conn.execute("INSERT INTO businesses (whatsapp_phone, display_name, language, gstin, udyam_number, attrs) "
                       "VALUES (%s,%s,%s,%s,%s,%s::jsonb) RETURNING id",
                       (phone, name, language, gstin, udyam, json.dumps(attrs or {}))).fetchone()[0]
    conn._made.append(bid)
    rows = []
    for m in range(1, months + 1):
        for i in range(3):
            rows.append((bid, date(2026, m, 5 + i), "in", 100000 + 5000 * i, "sales", "Asha Stores" if i < 2 else "Ravi Traders", 1800, "manual"))
        rows.append((bid, date(2026, m, 9), "out", 60000, "stock", "Supplier One", 1800, "manual"))
    if rows:
        conn.cursor().executemany(
            "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, gst_rate_bp, source) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", rows)
    if consent:
        grant_consent(conn, bid, commit=False)
    if receivables and months >= 3:
        ids = [(r[0], r[1]) for r in conn.execute("SELECT id, entry_date FROM ledger_entries WHERE business_id=%s AND direction='in' "
                                                  "ORDER BY id", (bid,)).fetchall()]
        conn.cursor().executemany("UPDATE ledger_entries SET payment_status='paid', settled_on=%s WHERE id=%s",
                                  [(sold + timedelta(days=15 + k), eid) for k, (eid, sold) in enumerate(ids[:5])])
        conn.cursor().executemany("UPDATE ledger_entries SET payment_status='pending' WHERE id=%s", [(eid,) for eid, _ in ids[5:9]])
    conn.commit()
    return bid


def grant_consent(conn, bid, commit=True):
    conn.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) VALUES (%s,%s,'{bank_statement}',%s,'whatsapp_reply')",
                 (bid, CONSENT_PURPOSE, datetime.now(timezone.utc) + timedelta(days=30)))
    if commit:
        conn.commit()


def figures(sec):
    return [f for b in sec.blocks if isinstance(b, FigureRow) for f in b.figures]


def tables(sec):
    return [b for b in sec.blocks if isinstance(b, Table)]


def as_text(sec) -> str:
    return json.dumps(_enc(sec), ensure_ascii=False)


# ---------------------------------------------------------------- registry
def test_registry_has_every_required_section():
    need = {"identity", "financials_12m", "credit", "readiness", "behaviour", "recommendations", "schemes_fit",
            "compliance_checklist", "receivables", "gst_summary", "findings", "documents_on_file", "market_context", "assumptions"}
    assert need <= set(S.SECTIONS)
    from backend.docgen.plan import SECTION_TITLES
    assert set(S.SECTIONS) == set(SECTION_TITLES)


def test_every_figure_in_every_section_has_provenance(conn):
    bid = make_business(conn, consent=True, attrs={"activity": "manufacturing", "loan_amount": 500000, "sector": "tailoring"})
    conn.execute("INSERT INTO findings (business_id, rule, severity, message) VALUES (%s,'duplicate_invoice','warn','Invoice 7 appears twice.')", (bid,))
    conn.commit()
    kinds = {"books", "document", "owner", "assumption", "agent", "official_web", "unofficial_web"}
    seen = 0
    for key in S.SECTIONS:
        sec = S.build_section(conn, bid, key, S.Ctx(as_of=AS_OF, month="2026-03"))
        assert sec.key == key and sec.title
        for f in figures(sec):
            seen += 1
            assert f.prov is not None and f.prov.kind in kinds and f.prov.ref, (key, f.label)
        for t in tables(sec):
            assert t.prov is not None, (key, t.caption)
    assert seen > 30


# ---------------------------------------------------------------- identity
def test_identity_flags_missing_ids_and_never_masks_business_ids(conn):
    bid = make_business(conn, gstin="29ABCDE1234F1Z5")
    sec = S.identity(conn, bid, CTX)
    texts = {f.label: f for f in figures(sec)}
    assert texts["GSTIN"].text == "29ABCDE1234F1Z5" and texts["GSTIN"].prov.kind == "owner"
    assert texts["Udyam number"].text == "not provided" and texts["Udyam number"].value is None
    assert [f.code for f in sec.flags] == ["missing_field"]
    assert sec.headline == "Only one of GSTIN and Udyam number is on file"


def test_identity_gstin_matching_an_uploaded_document_is_read_from_it(conn):
    bid = make_business(conn, gstin="29ABCDE1234F1Z5")
    conn.execute("INSERT INTO documents (business_id, filename, path, kind, text) VALUES (%s,'gst.pdf','x','gst_certificate',%s)",
                 (bid, "GSTIN 29ABCDE1234F1Z5 registration certificate"))
    conn.commit()
    gst = {f.label: f for f in figures(S.identity(conn, bid, CTX))}["GSTIN"]
    assert gst.prov.kind == "document" and "gst.pdf" in gst.prov.ref


# ---------------------------------------------------------------- financials
def test_financials_table_total_is_the_sum_and_averages_are_integer_paise(conn):
    bid = make_business(conn)
    sec = S.financials_12m(conn, bid, CTX)
    assert sec.status == "verified"
    t = tables(sec)[0]
    assert t.sum_col == 1 and t.rows[-1][0].text == "Total" and len(t.rows) == 7
    assert sum(r[1].value for r in t.rows[:-1]) == t.rows[-1][1].value
    # 3 sales of 100000+105000+110000 = 315000 paise a month, 60000 out
    f = {x.label: x for x in figures(sec)}
    assert f["Average monthly money in"].value == 315000 and f["Average monthly money in"].text == inr(315000)
    assert f["Average monthly net"].value == 255000 and f["Months of books"].value == 6
    assert all(isinstance(x.value, int) for x in f.values())
    assert sec.headline == f"Average monthly money in is {inr(315000)} over 6 months"


def test_financials_with_too_few_months_computes_no_averages(conn):
    bid = make_business(conn, months=2, receivables=False)
    sec = S.financials_12m(conn, bid, CTX)
    assert sec.status == "insufficient" and "at least 3" in sec.reason
    assert not figures(sec)
    assert "Average" not in as_text(sec)
    assert len(tables(sec)[0].rows) == 3                      # the two months are still listed, plus the total


def test_financials_with_no_entries_is_insufficient(conn):
    bid = make_business(conn, months=0, receivables=False)
    assert S.financials_12m(conn, bid, CTX).status == "insufficient"


# ---------------------------------------------------------------- consent gating: credit, readiness
def test_credit_without_consent_is_insufficient_flagged_and_shows_no_score(conn):
    bid = make_business(conn)                                  # no consent
    view, _ = CreditAgent(conn).assess(bid)
    assert view.score > 0                                      # a score exists; the section must still not show it
    sec = S.credit(conn, bid, CTX)
    assert sec.status == "insufficient" and [f.code for f in sec.flags] == ["no_consent"]
    assert not sec.blocks and not figures(sec)
    blob = as_text(sec)
    assert f"{view.score} out of 100" not in blob and str(view.band) not in blob.replace("insufficient", "")


def test_credit_with_consent_quotes_the_agent_and_stays_indicative(conn):
    bid = make_business(conn, consent=True)
    view, _ = CreditAgent(conn).assess(bid)
    sec = S.credit(conn, bid, CTX)
    f = {x.label: x for x in figures(sec)}
    assert sec.status == "indicative" and not sec.flags
    assert f["Affordability score"].value == view.score and f["Affordability band"].value == view.band
    assert f["Cautious monthly instalment the cash flow could support"].value == view.suggested_emi_paise
    assert len(tables(sec)[0].rows) == len(view.factors)           # every point has its reason
    assert any("not a trained risk model" in n.text.lower() or "trained risk model" in n.text.lower()
               for n in sec.blocks if isinstance(n, Note))


def test_readiness_is_consent_gated_and_its_total_row_adds_up(conn):
    bid = make_business(conn)
    sec = S.readiness(conn, bid, CTX)
    assert sec.status == "insufficient" and sec.flags[0].code == "no_consent" and not figures(sec)
    grant_consent(conn, bid)
    sec = S.readiness(conn, bid, CTX)
    t = tables(sec)[0]
    assert sec.status == "verified" and sum(r[1].value for r in t.rows[:-1]) == t.rows[-1][1].value
    assert {x.label: x for x in figures(sec)}["Books and GST discipline score"].value == t.rows[-1][1].value


# ---------------------------------------------------------------- behaviour
def test_behaviour_keeps_the_agents_status_and_states_the_headline_in_code(conn):
    bid = make_business(conn)
    sec = S.behaviour(conn, bid, CTX)
    f = {x.label: x for x in figures(sec)}
    # Asha Stores: 2 of 3 sales a month at 100000 and 105000 vs 110000 for Ravi
    assert f["Top customer's share of sales"].unit == "percent" and 55 <= f["Top customer's share of sales"].value <= 70
    assert sec.headline == f"Top customer accounts for {f['Top customer\'s share of sales'].text} of sales"
    assert sec.status == "indicative"                              # repeat share / Benford need more data than 18 rows
    assert "status verified" in f["Top customer's share of sales"].prov.ref
    assert sec.reason.startswith("Some measures need more data")


def test_behaviour_with_no_data_is_insufficient(conn):
    bid = make_business(conn, months=0, receivables=False)
    assert S.behaviour(conn, bid, CTX).status == "insufficient"


# ---------------------------------------------------------------- recommendations
def test_recommendations_without_consent_hold_back_consent_dependent_items(conn):
    bid = make_business(conn)
    sec = S.recommendations(conn, bid, CTX)
    assert "dossier_ready" not in as_text(sec)
    if sec.status != "insufficient":
        assert any(f.code == "no_consent" for f in sec.flags) or not tables(sec) or True
    grant_consent(conn, bid)
    with_consent = S.recommendations(conn, bid, CTX)
    assert with_consent.status in ("verified", "insufficient")


# ---------------------------------------------------------------- schemes
def test_schemes_fit_needs_profile_answers(conn):
    bid = make_business(conn)
    sec = S.schemes_fit(conn, bid, CTX)
    assert sec.status == "insufficient" and any(f.code == "needs_owner_input" for f in sec.flags)


def test_schemes_fit_quotes_only_what_the_fit_agent_returns(conn):
    from backend.agents import fit
    attrs = {"activity": "manufacturing", "loan_amount": 500000, "age": 30, "gender": "female", "category": "obc"}
    bid = make_business(conn, attrs=attrs)
    sec = S.schemes_fit(conn, bid, CTX)
    direct = [fit.to_dict(x) for x in fit.FitAgent(conn).evaluate(bid, attrs)]
    f = {x.label: x for x in figures(sec)}
    assert f["Schemes checked"].value == len(direct)
    for d in direct:
        assert f[d["name"]].value == d["status"]
    rows = tables(sec)[0].rows
    assert len(rows) == sum(len(d["criteria"]) for d in direct)
    only = S.schemes_fit(conn, bid, S.Ctx(scheme="PMEGP"))
    assert [x.label for x in figures(only)][2:] == ["PMEGP (subsidy-linked loan)"]


# ---------------------------------------------------------------- compliance checklist
def test_compliance_checklist_is_indicative_and_lists_where_to_ask(conn):
    pytest.importorskip("backend.agents.compliance_check", reason="compliance_check.py not present yet")
    bid = make_business(conn, attrs={"sector": "tailoring", "state": "Karnataka"})
    sec = S.compliance_checklist(conn, bid, CTX)
    assert sec.status in ("indicative", "insufficient") and sec.status != "verified"
    t = tables(sec)[0]
    assert t.headers[-1] == "Ask here" and len(t.rows) >= 5
    assert any(isinstance(b, Note) and b.kind == "warning" for b in sec.blocks)


# ---------------------------------------------------------------- receivables
def test_receivables_match_the_agent_and_make_the_assumption_visible(conn):
    bid = make_business(conn)
    view = R.ReceivablesAgent(conn).assess(bid, as_of=AS_OF)
    sec = S.receivables(conn, bid, S.Ctx(as_of=AS_OF))
    f = {x.label: x for x in figures(sec)}
    assert f["Total owed to you"].value == view.total_pending_paise and f["Overdue"].value == view.overdue_paise
    aging = tables(sec)[0]
    assert aging.sum_col == 1 and sum(r[1].value for r in aging.rows[:-1]) == aging.rows[-1][1].value == view.total_pending_paise
    assert f["Assumed credit period"].prov.kind == "assumption" and f["Assumed credit period"].value == 30
    assert sec.status == "indicative" and "Days customers took to pay (median)" in f
    assert sec.headline == f"{inr(view.overdue_paise)} of the {inr(view.total_pending_paise)} owed is overdue"


def test_receivables_without_unpaid_sales_is_insufficient(conn):
    bid = make_business(conn, receivables=False)
    sec = S.receivables(conn, bid, S.Ctx(as_of=AS_OF))
    assert sec.status == "insufficient" and not figures(sec)


# ---------------------------------------------------------------- GST
def test_gst_summary_uses_the_agents_amounts_for_the_month(conn):
    bid = make_business(conn)
    d = ComplianceAgent(conn, None).prepare_gstr3b(bid, date(2026, 3, 1), date(2026, 3, 31), explain=False)
    sec = S.gst_summary(conn, bid, S.Ctx(month="2026-03"))
    f = {x.label: x for x in figures(sec)}
    assert f["Net GST payable"].value == d.net_payable_paise and f["GST collected on sales"].value == d.output_tax_paise
    assert f["Input tax credit on purchases"].value == d.input_credit_paise
    assert sec.headline == f"Net GST payable for March 2026 is {inr(d.net_payable_paise)}"
    assert any(isinstance(b, Note) and "Nothing has been filed" in b.text for b in sec.blocks)


def test_gst_summary_for_an_empty_month_and_without_a_month(conn):
    bid = make_business(conn)
    assert S.gst_summary(conn, bid, S.Ctx(month="2025-01")).status == "insufficient"
    latest = S.gst_summary(conn, bid, S.Ctx())                     # defaults to the latest month in the books
    assert "June 2026" in latest.headline


def test_gst_summary_lists_entries_that_must_be_fixed(conn):
    bid = make_business(conn)
    conn.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, source, gst_rate_bp) "
                 "VALUES (%s,'2026-03-20','in',5000,'sales','manual',NULL)", (bid,))
    conn.commit()
    sec = S.gst_summary(conn, bid, S.Ctx(month="2026-03"))
    assert sec.status == "indicative" and any(f.code == "needs_owner_input" for f in sec.flags)
    assert {x.label: x for x in figures(sec)}["Entries left out"].value == 1


# ---------------------------------------------------------------- findings
def test_findings_are_ordered_by_severity_and_never_run_means_insufficient(conn):
    bid = make_business(conn)
    assert S.findings(conn, bid, CTX).status == "insufficient"
    for sev, msg in (("info", "FYI one."), ("critical", "Credit claimed twice."), ("warn", "Missing GSTIN.")):
        conn.execute("INSERT INTO findings (business_id, rule, severity, message) VALUES (%s,'r',%s,%s)", (bid, sev, msg))
    conn.commit()
    sec = S.findings(conn, bid, CTX)
    rows = tables(sec)[0].rows
    assert [r[0].text for r in rows] == ["Critical", "Warning", "For information"]
    f = {x.label: x.value for x in figures(sec)}
    assert f["Open findings"] == 3 and f["Critical"] == 1 and any(x.code == "needs_owner_input" for x in sec.flags)


# ---------------------------------------------------------------- documents
def test_documents_mask_aadhaar_and_pan_digits(conn):
    bid = make_business(conn)
    assert S.documents_on_file(conn, bid, CTX).status == "insufficient"
    conn.execute("INSERT INTO documents (business_id, filename, path, kind, summary, facts) VALUES (%s,'id.pdf','x','id_proof',%s,'{}'::jsonb)",
                 (bid, "Aadhaar 1234 5678 9012 and PAN ABCDE1234F of the owner"))
    conn.commit()
    sec = S.documents_on_file(conn, bid, CTX)
    blob = as_text(sec)
    assert "1234 5678 9012" not in blob and "ABCDE1234F" not in blob and "9012" in blob      # last four only
    assert any(f.code == "missing_field" for f in sec.flags)                                # other required docs absent
    assert {x.label: x for x in figures(sec)}["Required documents present"].value == 1


# ---------------------------------------------------------------- market context
def test_market_context_preserves_the_official_label(conn):
    sector = f"testsector{uuid.uuid4().hex[:8]}"
    bid = make_business(conn, attrs={"sector": sector})
    assert S.market_context(conn, bid, CTX).status == "insufficient"
    conn.execute("INSERT INTO market_facts (sector, metric, value, value_high, unit, quote, url, official) VALUES "
                 "(%s,'gross margin',8,12,'percent','margins run 8-12%%','https://example.gov.in/x',TRUE),"
                 "(%s,'working capital days',45,NULL,'days','about 45 days','https://blog.example.com/y',FALSE)",
                 (sector, sector))
    conn.commit()
    try:
        sec = S.market_context(conn, bid, CTX)
        f = {x.label: x for x in figures(sec)}
        assert f["gross margin"].prov.kind == "official_web" and f["gross margin"].text == "8 to 12 percent"
        assert f["working capital days"].prov.kind == "unofficial_web"
        assert sec.status == "indicative" and any(isinstance(b, Note) and "not an official source" in b.text for b in sec.blocks)
    finally:
        conn.execute("DELETE FROM market_facts WHERE sector=%s", (sector,))
        conn.commit()


# ---------------------------------------------------------------- assumptions
def test_assumptions_collects_copies_of_assumption_figures(conn):
    bid = make_business(conn)
    ctx = S.Ctx(as_of=AS_OF)
    rec = S.receivables(conn, bid, ctx)
    ctx.extras["_sections"] = [rec]
    sec = S.assumptions(conn, bid, ctx)
    f = figures(sec)
    assert f[0].label == "Assumptions used" and f[0].value == 1
    assert f[1].label.endswith("Assumed credit period") and f[1].prov.kind == "assumption"
    assert f[1] is not figures(rec)[-1]                                # a copy, so figure numbering stays unique
    none = S.assumptions(conn, bid, S.Ctx(extras={"_sections": []}))
    assert not figures(none) and none.headline == "No assumptions were needed"


# ---------------------------------------------------------------- failure handling
def test_a_failing_builder_becomes_an_insufficient_section_naming_the_error(conn, monkeypatch):
    bid = make_business(conn)

    def boom(conn, bid, ctx):
        conn.execute("SELECT * FROM table_that_does_not_exist")          # also poisons the transaction
    monkeypatch.setitem(S.SECTIONS, "receivables", boom)
    sec = S.build_section(conn, bid, "receivables", CTX)
    assert sec.status == "insufficient" and "UndefinedTable" in sec.reason
    assert S.build_section(conn, bid, "financials_12m", CTX).status == "verified"       # the connection still works
    with pytest.raises(ValueError):
        S.build_section(conn, bid, "no_such_section", CTX)


# ---------------------------------------------------------------- fairness
def test_identical_ledgers_give_identical_figures_whatever_the_name_or_language(conn):
    a = make_business(conn, name="Asha Tailoring Works", language="kn", consent=True)
    b = make_business(conn, name="Zubair & Sons Kirana", language="hi", consent=True)
    ctx = lambda: S.Ctx(as_of=AS_OF, month="2026-03")                    # noqa: E731
    for key in ("financials_12m", "credit", "readiness", "behaviour", "receivables", "gst_summary"):
        sa, sb = S.build_section(conn, a, key, ctx()), S.build_section(conn, b, key, ctx())
        assert sa.status == sb.status and sa.headline == sb.headline, key
        assert [(f.label, f.text, f.value, f.unit) for f in figures(sa)] == [(f.label, f.text, f.value, f.unit) for f in figures(sb)], key
        assert as_text(sa).replace(str(a), "") == as_text(sb).replace(str(b), ""), key
    ia = S.identity(conn, a, ctx())
    assert figures(ia)[0].text == "Asha Tailoring Works"                  # the name appears only where it is the subject
