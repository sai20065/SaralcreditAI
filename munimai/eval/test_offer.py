"""Unit tests for the Offer agent's pure composer (backend/agents/offer.build_offer).

No DB, no model: these exercise the outcome-card logic that turns Fit + Credit +
identity into "how much, which scheme, the one blocker, the next step".
"""
from backend.agents.offer import build_offer

_MUDRA = {"code": "MUDRA_GENERAL", "name": "MUDRA", "status": "eligible", "blockers": []}
_MUDRA_ALMOST = {"code": "MUDRA_GENERAL", "name": "MUDRA", "status": "almost",
                 "blockers": [{"label": "Business age not known", "fix": "Add when you started."}]}
_PMEGP = {"code": "PMEGP", "name": "PMEGP", "status": "almost",
          "blockers": [{"label": "VIII standard pass not known", "fix": "Add your education."}]}
_CREDIT_FAIR = {"band": "fair", "score": 62, "suggested_emi_rupees": 13200}
_CREDIT_THIN = {"band": "insufficient", "score": 10, "suggested_emi_rupees": 0}


def test_consent_first_hides_the_amount():
    card = build_offer([_MUDRA], _CREDIT_FAIR, {"udyam": "U", "gstin": "29X"}, consent=False)
    assert card["amount_text"] is None
    assert "consent" in card["headline"].lower()


def test_eligible_collateral_free_scheme_leads_with_amount():
    card = build_offer([_MUDRA, _PMEGP], _CREDIT_FAIR, {"udyam": "U", "gstin": "29X"}, consent=True)
    assert card["collateral_free"] is True
    assert card["scheme"]["code"] == "MUDRA_GENERAL"
    assert card["amount_text"] and "lakh" in card["amount_text"]
    # amount is capped by the MUDRA ceiling and never exceeds it
    assert card["amount_high_rupees"] <= 20 * 100_000


def test_missing_udyam_becomes_the_first_step():
    card = build_offer([_MUDRA_ALMOST], _CREDIT_FAIR, {"udyam": None, "gstin": "29X"}, consent=True)
    assert "udyam" in card["blocker"].lower()
    assert card["next_step"].lower().startswith("step 1")


def test_thin_file_does_not_invent_an_amount():
    card = build_offer([_MUDRA_ALMOST], _CREDIT_THIN, {"udyam": "U", "gstin": "29X"}, consent=True)
    assert card["amount_text"] is None
    assert card["new_to_credit"] is True


def test_no_gstin_shows_informal_path():
    card = build_offer([_MUDRA], _CREDIT_FAIR, {"udyam": "U", "gstin": None}, consent=True)
    assert "note_informal" in card


def test_reassurance_and_psl_note_always_present():
    card = build_offer([_MUDRA], _CREDIT_FAIR, {"udyam": "U"}, consent=True)
    assert "not a tax tool" in card["reassurance"].lower()
    assert "priority sector" in card["psl_note"].lower()
