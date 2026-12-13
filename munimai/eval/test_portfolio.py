"""Tests for the bank-side MSME portfolio analyst and peer benchmark."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.agents import portfolio as P  # noqa: E402
from backend.agents import benchmark as B  # noqa: E402


def _file():
    return {
        "id": "KA-BLR-0412", "trade": "Tailoring", "tradeKey": "tailoring", "owner": "Kavitha Tailoring",
        "area": "Chickpet", "district": "Bengaluru", "need": 300000, "needLabel": "working capital",
        "trust": "verified", "expiryDays": 71, "schemes": ["MUDRA Kishore", "PM Vishwakarma"],
        "sources": [
            {"name": "Udyam registration", "mu": "UDYAM-KR-03-0012345", "tag": "ver"},
            {"name": "PAN + GSTIN", "mu": "GSTIN 29ABCDE1234F1ZW", "tag": "ver"},
            {"name": "Bank statement (Account Aggregator)", "mu": "12 months", "tag": "ver"},
            {"name": "Credit bureau (licensed partner)", "mu": "Commercial score 742", "tag": "ver"},
        ],
        "figures": [
            {"k": "Avg monthly inflow", "v": "₹1,84,000"}, {"k": "Avg monthly margin", "v": "22%"},
            {"k": "GST filed, last 4 qtrs", "v": "On time"}, {"k": "Existing EMIs", "v": "₹6,200/mo"},
        ],
        "evidence": {
            "identity": {"udyam": "UDYAM-KR-03-0012345", "pan": "ABCDE1234F", "gstin": "29ABCDE1234F1ZW"},
            "bills": [{"id": "INV-1001", "base": 10000, "gst_rate": 18, "gst": 1800, "total": 11800,
                       "gstin": "29CDEFG5678G1ZS", "invoice_no": "INV-1001", "items": [{"desc": "x", "qty": 100, "rate": 100}]}],
            "aa": {"avg_monthly_inflow": 184000, "emi_debits_monthly": 6200},
            "ledger": {"avg_monthly_inflow": 184000, "avg_monthly_margin_pct": 22},
            "gst": {"last4_on_time": True, "late_filings": 0}, "bureau": {"score": 742},
        },
    }


def test_portfolio_has_all_sections():
    p = P.build(_file())
    for key in ("executive_summary", "financials", "affordability", "risk",
                "benchmark", "documents", "trust", "agent_trace"):
        assert key in p, key
    assert len(p["executive_summary"]["tiles"]) == 6
    assert p["financials"]["monthly_surplus"] == 34280
    assert p["affordability"]["dscr"] == 3.67


def test_portfolio_certificate_is_signed_and_proofed():
    p = P.build(_file())
    cert = p["trust"]["certificate"]
    assert cert and cert["id"].startswith("SCAI-")
    assert cert.get("signature")  # Ed25519 attestation present
    assert p["trust"]["proof_table"]


def test_portfolio_documents_index_covers_financials():
    keys = {d["key"] for d in P.build(_file())["documents"]}
    assert {"gst_summary", "aa_statement", "bills", "dpr", "loan_application"} <= keys


def test_owner_coordination_folds_in_and_traces():
    intel = {"profile": {"headline": "Seasonal tailoring unit, improving margins."},
             "recommendations": [{"title": "Smooth festive stocking", "reason": "Q3 spikes", "gain": "₹X"}],
             "signals": {"behaviour.seasonality": {"peak": "Oct"}}}
    p = P.build(_file(), owner_intel=intel)
    assert p["owner_linked"] is True
    assert p["owner_analysis"]["headline"].startswith("Seasonal")
    assert "owner_finance.behaviour.seasonality" in p["agent_trace"]
    assert "portfolio.verdict" in p["agent_trace"]
    # consulting PDFs become downloadable once linked
    docs = {d["key"]: d for d in p["documents"]}
    assert docs["bank_dossier_pro"]["status"] == "ready"
    assert docs["bank_dossier_pro"]["download"]


def test_portfolio_never_raises_on_empty():
    p = P.build({})
    assert p["executive_summary"]["tiles"]
    assert p["trust"]["certificate"] is None  # nothing to seal


def test_benchmark_positions_against_cohort():
    b = B.position(_file())
    assert b["quadrant"]["label"] in ("Star", "Build", "Steady", "Watch")
    assert all(0 <= m["percentile"] <= 99 for m in b["metrics"])
    assert "not a credit score" in b["basis"].lower()


def test_benchmark_weak_file_lands_low():
    f = _file()
    f["figures"] = [{"k": "Avg monthly inflow", "v": "₹20,000"}, {"k": "Avg monthly margin", "v": "4%"}]
    f["sources"] = [{"name": "Credit bureau", "mu": "Commercial score 610", "tag": "ind"}]
    b = B.position(f)
    assert b["quadrant"]["health"] < 50
