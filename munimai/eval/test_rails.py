"""Rails: adapter shape, consent gating, sandbox labelling, and that the quant layer
survives AA-shaped data. No network, no database."""

import pytest

from backend import rails
from backend.rails import Consent, ConsentMissing, Mode, RailNotEnabled
from backend.rails.aa import AccountAggregatorRail
from backend.rails.bhashini import BhashiniRail
from backend.rails.gstn import GstnRail
from backend.rails.ocen import OcenRail
from backend.rails.udyam import UdyamRail
from backend.rails.uli import UliRail

ALL = ["aa", "bhashini", "gstn", "ocen", "udyam", "uli"]


# ---------------------------------------------------------------- registry / status

def test_every_rail_resolves():
    assert sorted(rails.registry()) == ALL


def test_status_reports_mode_and_blocker():
    rows = {r["rail"]: r for r in rails.status()}
    assert sorted(rows) == ALL
    # default is sandbox everywhere, nothing silently live
    assert all(r["mode"] == "sandbox" and r["simulated"] for r in rows.values())
    # the four that cannot go live must say why
    for name in ("aa", "ocen", "uli"):
        assert rows[name]["live_possible"] is False
        assert rows[name]["blocker"]
    # the ones that legally can
    assert rows["udyam"]["live_possible"] is True
    assert rows["bhashini"]["live_possible"] is True
    assert rows["gstn"]["live_possible"] is True


def test_unknown_rail_raises():
    with pytest.raises(KeyError):
        rails.get("npci")


def test_live_refused_when_not_possible():
    with pytest.raises(RailNotEnabled):
        AccountAggregatorRail(mode=Mode.LIVE)


def test_live_refused_without_switch(monkeypatch):
    monkeypatch.delenv("RAILS_LIVE_UDYAM", raising=False)
    with pytest.raises(RailNotEnabled):
        UdyamRail(mode=Mode.LIVE)


# ---------------------------------------------------------------- consent

def test_consent_is_required_and_scoped():
    aa = AccountAggregatorRail()
    with pytest.raises(ConsentMissing):
        aa.fetch(None)
    wrong = GstnRail().consent(1, "x")          # consent for a different rail
    with pytest.raises(ConsentMissing):
        aa.fetch(wrong)


def test_expired_consent_rejected():
    from datetime import datetime, timedelta, timezone
    past = datetime.now(timezone.utc) - timedelta(days=40)
    dead = Consent(business_id=1, rail="aa", purpose="p",
                   granted_at=past, expires_at=past + timedelta(days=1), handle="H")
    assert not dead.active()
    with pytest.raises(ConsentMissing):
        AccountAggregatorRail().fetch(dead)


def test_sandbox_consent_handles_are_marked():
    c = AccountAggregatorRail().consent(7, "loan_eligibility_assessment")
    assert c.simulated and c.handle.startswith("SIM-") and c.active()


# ---------------------------------------------------------------- AA

def test_aa_pull_is_labelled_and_shaped():
    aa = AccountAggregatorRail()
    r = aa.fetch(aa.consent(1, "loan_eligibility_assessment"), months=6)
    assert r.ok and r.simulated and "SIMULATED" in r.label
    d = r.data
    assert d["fi_type"] == "DEPOSIT"
    assert d["account"]["masked_acc_number"].startswith("XXXXXX")   # never a full number
    assert d["summary"]["txn_count"] == len(d["transactions"]) > 0
    t = d["transactions"][0]
    assert set(t) >= {"txn_id", "value_date", "direction", "amount_paise",
                      "mode", "counterparty", "balance_paise"}
    assert all(x["direction"] in ("in", "out") for x in d["transactions"])
    assert all(isinstance(x["amount_paise"], int) for x in d["transactions"])


def test_aa_is_deterministic_per_business():
    aa = AccountAggregatorRail()
    a = aa.fetch(aa.consent(42, "p"), months=4, seed=42).data["summary"]
    b = aa.fetch(aa.consent(42, "p"), months=4, seed=42).data["summary"]
    assert a == b


def test_aa_balance_runs_consistently():
    aa = AccountAggregatorRail()
    d = aa.fetch(aa.consent(3, "p"), months=3).data
    opening = d["summary"]["opening_balance_paise"]
    running = opening
    for t in d["transactions"]:
        running += t["amount_paise"] if t["direction"] == "in" else -t["amount_paise"]
        assert t["balance_paise"] == running
    assert d["summary"]["closing_balance_paise"] == running


def test_aa_maps_into_ledger_shape():
    aa = AccountAggregatorRail()
    rows = aa.to_ledger_shape(aa.fetch(aa.consent(5, "p"), months=2))
    assert rows
    r = rows[0]
    assert set(r) >= {"entry_date", "direction", "amount_paise", "category",
                      "counterparty", "external_ref"}
    assert r["gst_rate_bp"] is None                       # a bank line never states GST
    # external_ref is the idempotency key: it must be unique
    assert len({x["external_ref"] for x in rows}) == len(rows)


def test_quant_layer_survives_aa_shaped_data():
    """The point of the sandbox: find out now which statistics hold on bank-shaped data."""
    from backend.analytics import quant
    aa = AccountAggregatorRail()
    txns = aa.fetch(aa.consent(11, "p"), months=12).data["transactions"]
    credits = [t["amount_paise"] / 100 for t in txns if t["direction"] == "in"]
    assert len(credits) > 30

    ci = quant.bootstrap_ci(credits)
    assert ci["lo"] <= ci["point"] <= ci["hi"]

    ben = quant.benford_test(credits)
    assert ben["status"] == "verified"
    assert 0.0 <= ben["p_value"] <= 1.0
    assert len(ben["observed"]) == len(ben["expected"]) == 9
    # The verdict may legitimately go either way: quant.py warns that honest
    # narrow-range ledgers fail Benford. What matters is that it runs and reports.
    assert ben["verdict"]

    shares = [sum(t["amount_paise"] for t in txns if t["counterparty"] == c)
              for c in {t["counterparty"] for t in txns}]
    ent = quant.shannon_entropy(shares)
    assert ent["status"] == "verified"
    assert 0.0 <= ent["value"] <= ent["max"]        # bits, capped at log2(n_categories)
    assert ent["n_categories"] == len(shares)


# ---------------------------------------------------------------- udyam / gstn

@pytest.mark.parametrize("num,ok", [
    ("UDYAM-KR-15-0048721", True),
    ("UDYAM-KR-15-048721", False),
    ("udyam-kr-15-0048721", True),       # normalised to upper
    ("KR-15-0048721", False),
])
def test_udyam_number_validation(num, ok):
    r = UdyamRail().fetch(udyam_number=num)
    assert r.ok is ok


def test_udyam_needs_no_consent():
    assert UdyamRail().fetch(udyam_number="UDYAM-KR-15-0048721").ok


@pytest.mark.parametrize("inv,to,tier", [
    (50_00_000, 2_00_00_000, "micro"),
    (5_00_00_000, 20_00_00_000, "small"),
    (30_00_00_000, 100_00_00_000, "medium"),
    (900_00_00_000, 900_00_00_000, "beyond_msme"),
])
def test_msmed_classification(inv, to, tier):
    assert UdyamRail.classify(inv, to) == tier


def test_gstin_validation_and_consent():
    g = GstnRail()
    c = g.consent(1, "lender_verification")
    assert g.fetch(c, gstin="29ABCDE1234F1Z5").ok
    assert not g.fetch(c, gstin="29ABCDE1234F1Z").ok
    with pytest.raises(ConsentMissing):
        g.fetch(None, gstin="29ABCDE1234F1Z5")


def test_gstn_compliance_signal_is_a_ratio_not_a_score():
    g = GstnRail()
    sig = GstnRail.compliance_signal(g.fetch(g.consent(1, "p"), gstin="29ABCDE1234F1Z5"))
    assert sig["available"] and sig["returns_due"] == 12
    assert sig["on_time_ratio"] == pytest.approx((11 - 1) / 12, abs=1e-3)
    assert "score" not in sig and "band" not in sig       # provenance stays inspectable
    assert "simulated" in sig["source"]


# ---------------------------------------------------------------- bhashini

def test_bhashini_rejects_unshipped_language():
    b = BhashiniRail()
    assert b.fetch(text="hello", source="en", target="hi").ok
    assert not b.fetch(text="hello", source="en", target="ta").ok
    assert not b.fetch(text="   ", source="en", target="hi").ok


def test_bhashini_coverage_is_single_sourced():
    cov = BhashiniRail.coverage()
    assert cov["shipped_count"] == 3 and cov["scheduled_languages"] == 22


# ---------------------------------------------------------------- uli / ocen

def _package(owner_approved=True):
    u = UliRail()
    return u, u.build_package(
        business={"name": "Kavitha Tailoring", "gstin": "29ABCDE1234F1Z5", "gstin_verified": True,
                  "udyam": "UDYAM-KR-15-0048721", "udyam_verified": True,
                  "enterprise_type": "micro", "state": "Karnataka"},
        books={"months": 11, "total_in_paise": 192_845_000, "total_out_paise": 142_210_000,
               "net_paise": 50_635_000, "avg_monthly_net_paise": 4_603_181},
        gst={"on_time_ratio": 0.833, "net_payable_paise": 2_846_000, "issues": 1},
        scheme_fit={"scheme_code": "MUDRA_KISHORE", "clause_refs": ["MUDRA_KISHORE_003"],
                    "verified": True},
        request={"amount_paise": 50_000_000, "purpose": "Two machines", "tenure_months": 36,
                 "owner_approved": owner_approved},
        consent=u.consent(1, "lending"),
    )


def test_uli_package_tags_every_field_with_provenance():
    _, pkg = _package()
    from backend.rails.uli import _walk
    leaves = list(_walk(pkg))
    assert len(leaves) >= 18
    assert all(l["provenance"] in
               {"computed", "from_document", "stated_by_owner", "registry_verified"}
               for l in leaves)
    # the owner's own claims must not masquerade as verified
    assert pkg["request"]["purpose"]["provenance"] == "stated_by_owner"
    assert pkg["financials"]["net_paise"]["provenance"] == "computed"
    assert pkg["borrower"]["gstin"]["provenance"] == "registry_verified"


def test_uli_unverified_registry_ids_fall_back_to_stated():
    u = UliRail()
    pkg = u.build_package(
        business={"name": "X", "gstin": "29ABCDE1234F1Z5", "gstin_verified": False},
        books={}, gst={}, scheme_fit={}, request={},
        consent=u.consent(1, "lending"))
    assert pkg["borrower"]["gstin"]["provenance"] == "stated_by_owner"


def test_uli_hash_is_stable_and_content_sensitive():
    from backend.rails.uli import package_hash
    _, a = _package()
    _, b = _package()
    # generated_at differs, so compare hashes of bodies with that pinned
    b["generated_at"] = a["generated_at"]
    b["consent_handle"] = a["consent_handle"]
    assert package_hash(a) == package_hash(b)
    b["request"]["amount_paise"]["value"] = 1
    assert package_hash(a) != package_hash(b)


def test_uli_push_reports_provenance_mix():
    u, pkg = _package()
    r = u.push(pkg, u.consent(1, "lending"))
    assert r.ok and r.simulated
    assert r.data["reference"].startswith("SIM-ULI-")
    assert sum(r.data["provenance"].values()) == r.data["fields"]


def test_uli_fetch_is_refused_push_only():
    u = UliRail()
    assert not u.fetch(u.consent(1, "lending")).ok


def test_ocen_submits_the_uli_package():
    _, pkg = _package()
    o = OcenRail()
    c = o.consent(1, "origination")
    r = o.submit(package=pkg, consent=c)
    assert r.ok and r.simulated
    assert r.data["state"] == "SUBMITTED"
    assert r.data["amount_paise"] == 50_000_000
    assert r.data["package_hash"] == pkg["package_hash"]


def test_ocen_rejects_unhashed_package():
    o = OcenRail()
    assert not o.submit(package={"request": {"amount_paise": {"value": 1}}},
                        consent=o.consent(1, "origination")).ok


def test_ocen_poll_requires_application_id():
    o = OcenRail()
    c = o.consent(1, "origination")
    assert not o.fetch(c).ok
    assert o.fetch(c, application_id="SIM-OCEN-ABC").data["state"] in \
        ("SUBMITTED", "ACKNOWLEDGED", "OFFERED")
