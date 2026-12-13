"""Tests for the trust-layer inspectors, the Assurance aggregator, and the
Certificate of Assurance (hard-gate-plus-caveats policy)."""

from backend.agents import inspectors as I
from backend.agents import assurance as A
from backend.agents import graphs


def _gstin(prefix14="29ABCDE1234F1Z"):
    return prefix14 + I.gstin_check_char(prefix14)


VALID_GSTIN = _gstin()


def _bill(ok=True, inv="INV-001"):
    base, rate = 10000, 18
    b = {"id": inv, "party": "Silk House", "invoice_no": inv, "date": "2026-10-03",
         "items": [{"desc": "fabric", "qty": 100, "rate": 100}],
         "base": base, "gst_rate": rate, "gst": base * rate / 100, "total": base + base * rate / 100,
         "gstin": VALID_GSTIN}
    if not ok:
        b["gst"] = 999  # wrong GST -> arithmetic fails
    return b


def strong_file():
    return {
        "id": "T-STRONG", "trust": "verified", "expiryDays": 71,
        "figures": [
            {"k": "Avg monthly inflow", "v": "₹1,84,000"},
            {"k": "Avg monthly margin", "v": "22%"},
            {"k": "Existing EMIs", "v": "₹6,200/mo"},
            {"k": "GST filed, last 4 qtrs", "v": "On time"},
        ],
        "evidence": {
            "identity": {"udyam": "UDYAM-KR-03-0012345", "pan": "ABCDE1234F", "gstin": VALID_GSTIN},
            "bills": [_bill(inv="INV-001"), _bill(inv="INV-002")],
            "aa": {"avg_monthly_inflow": 184000, "emi_debits_monthly": 6200},
            "ledger": {"avg_monthly_inflow": 184000, "avg_monthly_margin_pct": 22},
            "gst": {"last4_on_time": True, "late_filings": 0},
            "bureau": {"score": 742},
        },
    }


# ---- GSTIN checksum --------------------------------------------------------

def test_gstin_checksum():
    assert I.gstin_valid(VALID_GSTIN)
    assert not I.gstin_valid(VALID_GSTIN[:14] + ("0" if VALID_GSTIN[14] != "0" else "1"))
    assert not I.gstin_valid("29ABXXX1234F1Z5")  # placeholder, fails format/checksum


def test_pan_and_udyam_format():
    assert I.pan_valid("ABCDE1234F") and not I.pan_valid("ABCDE1234")
    assert I.udyam_valid("UDYAM-KR-03-0012345") and not I.udyam_valid("UDYAM-XYZ")


# ---- inspectors ------------------------------------------------------------

def test_bill_inspector_passes_clean_bills_and_catches_bad_arithmetic():
    assert I.bill_inspector(strong_file())["ok"]
    f = strong_file()
    f["evidence"]["bills"] = [_bill(ok=False)]
    r = I.bill_inspector(f)
    assert not r["ok"] and any("GST" in x for b in r["bills"] for x in b["reasons"])


def test_bill_inspector_catches_duplicates():
    f = strong_file()
    f["evidence"]["bills"] = [_bill(inv="INV-9"), _bill(inv="INV-9")]  # same gstin+invoice
    r = I.bill_inspector(f)
    assert not r["ok"] and any("duplicate" in x for b in r["bills"] for x in b["reasons"])


def test_financial_inspector_matches_sources():
    r = I.financial_inspector(strong_file())
    assert r["ok"] and r["checked"] >= 3


def test_financial_inspector_flags_mismatch():
    f = strong_file()
    f["figures"][0]["v"] = "₹5,00,000"  # claim inflow 5L, source says 1.84L
    r = I.financial_inspector(f)
    assert not r["ok"] and any(c["status"] == "mismatch" for c in r["claims"])


def test_identity_inspector_requires_valid_ids():
    assert I.identity_inspector(strong_file())["ok"]
    f = strong_file()
    f["evidence"]["identity"]["gstin"] = "29ABXXX1234F1Z5"
    assert not I.identity_inspector(f)["ok"]


# ---- assurance + certificate ----------------------------------------------

def test_strong_file_is_fully_assured_and_gets_a_certificate():
    a = A.assure(strong_file())
    assert a["ready_to_seal"] and a["grade"] == A.GRADE_FULL
    assert a["blockers"] == []
    assert a["certificate"] and a["certificate"]["id"].startswith("SCAI-")
    assert a["certificate"]["content_hash"].startswith("sha256:")
    # every claim has a proof row with a source and a verified value
    assert a["proof_table"] and all("source" in r and "verified_as" in r for r in a["proof_table"])


def test_thin_bureau_file_seals_with_a_caveat():
    f = strong_file()
    f["evidence"].pop("bureau")
    f["figures"] = [x for x in f["figures"] if "EMI" not in x["k"]]
    f["evidence"]["aa"]["emi_debits_monthly"] = 0
    a = A.assure(f)
    assert a["ready_to_seal"] and a["grade"] == A.GRADE_CAVEAT
    assert a["caveats"] and a["certificate"]["caveats"]


def test_bad_arithmetic_blocks_sealing_and_issues_no_certificate():
    f = strong_file()
    f["evidence"]["bills"] = [_bill(ok=False)]
    a = A.assure(f)
    assert not a["ready_to_seal"] and a["grade"] == A.GRADE_NOT_READY
    assert a["blockers"] and a["certificate"] is None


def test_mismatch_blocks_sealing():
    f = strong_file()
    f["figures"][1]["v"] = "95%"  # margin claim 95% vs source 22%
    a = A.assure(f)
    assert not a["ready_to_seal"] and any("margin" in b.lower() for b in a["blockers"])


def test_inspectors_never_raise_on_empty():
    a = A.assure({})
    assert a["ready_to_seal"] is False and a["certificate"] is None


def test_trust_layer_registered_in_graphs():
    for did in ("bill_inspector", "financial_inspector", "identity_inspector", "consistency", "assurance"):
        assert graphs.graph_of(did) == "shared"
