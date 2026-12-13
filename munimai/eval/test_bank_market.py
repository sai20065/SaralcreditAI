"""Tests for the bank-graph marketplace agent (backend/agents/bank_market.py)
and the agent-graph registry (backend/agents/graphs.py)."""

from backend.agents import bank_market as bm
from backend.agents import graphs


STRONG = {
    "id": "T-1", "trade": "Tailoring", "tradeKey": "tailoring", "district": "Bengaluru",
    "ticket": "1-10L", "trust": "verified", "need": 300000, "schemes": ["MUDRA Kishore"],
    "sources": [
        {"name": "Udyam registration", "mu": "x", "tag": "ver"},
        {"name": "PAN + GSTIN", "mu": "x", "tag": "ver"},
        {"name": "Bank statement (Account Aggregator)", "mu": "x", "tag": "ver"},
        {"name": "Credit bureau (licensed partner)", "mu": "Commercial score 742", "tag": "ver"},
    ],
    "figures": [
        {"k": "Avg monthly margin", "v": "22%", "st": "comp"},
        {"k": "GST filed, last 4 qtrs", "v": "On time", "st": "doc"},
        {"k": "Existing EMIs", "v": "None", "st": "doc"},
    ],
}

THIN = {
    "id": "T-2", "trade": "Food cart", "tradeKey": "food", "district": "Bengaluru",
    "ticket": "<1L", "trust": "indicative", "need": 90000, "schemes": ["PM SVANidhi"],
    "sources": [
        {"name": "Udyam registration", "mu": "x", "tag": "ver"},
        {"name": "PAN", "mu": "x", "tag": "ver"},
        {"name": "Credit bureau", "mu": "Thin file — no score yet", "tag": "ind"},
    ],
    "figures": [
        {"k": "Avg monthly margin", "v": "31%", "st": "comp"},
        {"k": "GST", "v": "Below threshold", "st": "doc"},
        {"k": "Existing EMIs", "v": "None", "st": "doc"},
    ],
}


def test_strong_file_is_lendable():
    n = bm.lender_note(STRONG)
    assert n["lendable"] is True
    assert n["trust"] == "verified"
    assert any("authoritative source" in s for s in n["strengths"])
    assert any("on time" in s.lower() for s in n["strengths"])
    assert any("No existing loan" in s for s in n["strengths"])
    assert n["suggested_schemes"] == ["MUDRA Kishore"]
    assert "certifies the process" in n["disclaimer"]


def test_thin_file_is_not_lendable_and_flags_watch_items():
    n = bm.lender_note(THIN)
    assert n["lendable"] is False
    assert n["trust"] == "indicative"
    assert any("thin" in w.lower() or "INDICATIVE" in w for w in n["watch_items"])


def test_late_gst_becomes_a_watch_item_not_a_strength():
    f = dict(STRONG)
    f["figures"] = [{"k": "GST filed, last 4 qtrs", "v": "1 late filing", "st": "doc"}]
    n = bm.lender_note(f)
    assert any("GST" in w for w in n["watch_items"])
    assert not any("on time" in s.lower() for s in n["strengths"])


def test_existing_emi_is_flagged():
    f = dict(STRONG)
    f["figures"] = [{"k": "Existing EMIs", "v": "₹6,200/mo", "st": "doc"}]
    n = bm.lender_note(f)
    assert any("debt service" in w.lower() for w in n["watch_items"])


def test_lender_note_never_raises_on_empty():
    n = bm.lender_note({})
    assert n["lendable"] is False
    assert isinstance(n["strengths"], list) and isinstance(n["watch_items"], list)


def test_rank_orders_strong_before_thin_and_filters():
    ranked = bm.rank_files([THIN, STRONG])
    assert [f["id"] for f in ranked] == ["T-1", "T-2"]
    assert bm.lendability_score(STRONG) > bm.lendability_score(THIN)
    only_blr_food = bm.rank_files([THIN, STRONG], {"trade": "food"})
    assert [f["id"] for f in only_blr_food] == ["T-2"]
    none_in_mysuru = bm.rank_files([THIN, STRONG], {"district": "Mysuru"})
    assert none_in_mysuru == []


def test_rank_with_reasons_annotates_and_orders():
    r = bm.rank_with_reasons([THIN, STRONG])
    assert [m["id"] for m in r] == ["T-1", "T-2"]
    assert r[0]["best"] is True and r[0]["rank"] == 1 and r[0]["match_pct"] == 100
    assert r[1]["best"] is False
    assert any("verified" in x for x in r[0]["reasons"])
    assert bm.rank_with_reasons([]) == []


def test_bank_questions_answers_from_the_file():
    q = bm.bank_questions(STRONG)
    assert q["total"] >= 8 and q["answered"] >= 1
    titles = [g["title"] for g in q["groups"]]
    assert "Cash flow & repayment" in titles and "Identity & compliance" in titles
    # a strong file answers the GST question from its own figure
    gst_items = [it for g in q["groups"] for it in g["items"] if "GST" in it["q"]]
    assert gst_items and gst_items[0]["status"] == "answered"
    # never raises on empty
    assert bm.bank_questions({})["file_id"] == ""


def test_data_room_assembles_every_document():
    full = dict(STRONG)
    full["owner"] = "Kavitha Tailoring"; full["area"] = "Chickpet"; full["expiryDays"] = 71
    full["evidence"] = {"aa": {"x": 1}, "ledger": {"y": 2}, "gst": {"z": 3}, "bills": [{"b": 1}]}
    p = bm.data_room(full)
    ids = [d["id"] for d in p["documents"]]
    for need in ("business_profile", "bank_dossier", "dpr", "loan_application", "books_ledger", "gst_summary", "aa_statement", "bills"):
        assert need in ids
    assert p["ready"] >= 7 and p["total"] == len(bm._DOC_CATALOG)
    assert p["profile"]["owner"] == "Kavitha Tailoring"
    assert len(p["transfer"]) == 3
    # an empty file still returns a well-formed package and never raises
    empty = bm.data_room({})
    assert empty["total"] == len(bm._DOC_CATALOG) and isinstance(empty["documents"], list)


def test_affordability_is_computed_and_framed():
    f = {"need": 300000, "figures": [
        {"k": "Avg monthly inflow", "v": "₹1,84,000"},
        {"k": "Avg monthly margin", "v": "22%"},
        {"k": "Existing EMIs", "v": "₹6,200/mo"}]}
    a = bm.affordability(f)
    # surplus = 184000*0.22 - 6200 = 34280 ; EMI = 300000/36*1.12 = 9333 ; DSCR ~ 3.67
    assert a["monthly_surplus"] == 34280
    assert a["proposed_emi"] == 9333
    assert a["dscr"] > 3 and a["serviceable"] is True
    # a strong file surfaces serviceability as a strength
    n = bm.lender_note(f | {"trust": "verified", "sources": [{"tag": "ver"}] * 3})
    assert any("serviceability" in s.lower() for s in n["strengths"])
    # empty file never raises and reports nothing
    assert bm.affordability({})["proposed_emi"] == 0


def test_graphs_registry_is_consistent():
    # the new bank agent is present; load-bearing agents stay live (safe mode)
    assert "market" in graphs.LIVE_DISPLAY
    assert "behaviour" in graphs.LIVE_DISPLAY        # feeds credit + intelligence
    assert "dossier_pro" in graphs.LIVE_DISPLAY      # builds the pro bank dossier
    assert graphs.RETIRED_DISPLAY == frozenset()     # nothing retired in safe mode
    assert graphs.graph_of("scheme") == "owner"
    assert graphs.graph_of("behaviour") == "owner"
    assert graphs.graph_of("market") == "bank"
    assert graphs.graph_of("dossier_pro") == "bank"
    assert graphs.graph_of("verifier") == "shared"
    # owner and bank graphs are disjoint; shared sits apart from both
    assert not (graphs.OWNER_DISPLAY & graphs.BANK_DISPLAY)
    assert graphs.LIVE_DISPLAY == (graphs.OWNER_DISPLAY | graphs.BANK_DISPLAY | graphs.SHARED_DISPLAY)
