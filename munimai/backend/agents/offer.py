"""The Offer agent: the owner's real question, answered in one card.

An owner does not want a readiness score. She wants: *will I get the money, how
much, and by when?* This agent turns the facts the other agents already computed
-- Fit (eligibility, the blocker and its clause), Credit (affordability) and the
owner's identity -- into one plain outcome card.

Design rules, so this stays honest:
  * It composes. Every number comes from code upstream (Credit's affordability,
    the scheme's published ceiling). This agent invents nothing.
  * It never promises a sanction. The amount is an *indicative* band; the bank
    decides. The card says so.
  * It leads with collateral-free schemes for thin-file / new-to-credit owners,
    because that is who banks otherwise reject.
  * It is consent-first. Without a live consent, it shows the path, not a figure.

`build_offer` is a pure function (no DB, no model), so it is cheap to test.
`gather` is the thin wrapper the gateway uses to feed it from the live agents.
"""
from __future__ import annotations

from typing import Any, Optional

LAKH = 100_000

# Published loan ceilings (rupees), matched by a substring of the scheme code.
# Used only to CAP an affordability-derived amount -- never to inflate it.
_SCHEME_CAP = {
    "MUDRA": 20 * LAKH,
    "CGTMSE": 500 * LAKH,
    "SVANIDHI": 50_000,
    "STANDUP": 100 * LAKH,
    "PMEGP": 50 * LAKH,
}
# Schemes where no collateral / third-party guarantee is required from the owner.
_COLLATERAL_FREE = ("MUDRA", "CGTMSE", "SVANIDHI", "STANDUP")

_REASSURANCE = ("This is not a tax tool. Nothing is filed or reported to any "
                "government portal. Your books stay yours and are used only with "
                "your consent.")
_PSL_NOTE = ("For the branch: a loan like this counts toward its Priority Sector "
             "Lending (MSME) target, with a file where every figure is verified.")
_CAVEAT = "Indicative only. The bank makes the final decision."


def _cap_for(code: str) -> Optional[int]:
    code = (code or "").upper()
    for key, cap in _SCHEME_CAP.items():
        if key in code:
            return cap
    return None


def _is_collateral_free(code: str) -> bool:
    code = (code or "").upper()
    return any(key in code for key in _COLLATERAL_FREE)


def _principal_from_emi(emi_paise: int, annual_rate_pct: float = 12.0, months: int = 36) -> int:
    """The principal whose EMI is `emi_paise` at this rate and tenure (whole paise)."""
    r = annual_rate_pct / 1200.0
    if emi_paise <= 0:
        return 0
    if r <= 0:
        return emi_paise * months
    f = (1 + r) ** months
    return int(emi_paise * (f - 1) / (r * f))


def _round_to(paise: int, step_rupees: int = 10_000) -> int:
    step = step_rupees * 100
    return (paise // step) * step


def _rs(paise: int) -> str:
    rupees = paise / 100
    if rupees >= LAKH:
        return f"Rs {rupees / LAKH:g} lakh"
    return f"Rs {rupees:,.0f}"


def _blocker_text(blocker: Any) -> tuple[str, str]:
    """A blocker may be a dict (various key names) or a plain string. Return (what, fix)."""
    if isinstance(blocker, dict):
        what = str(blocker.get("label") or blocker.get("need") or blocker.get("what") or "").strip()
        fix = str(blocker.get("fix") or blocker.get("action") or blocker.get("how") or "").strip()
        return what, fix
    return str(blocker or "").strip(), ""


def _pick_scheme(fits: list[dict]) -> Optional[dict]:
    """Best scheme to lead with: eligible before almost; collateral-free first;
    then the fewest blockers. `fits` are Fit.to_dict() rows."""
    if not fits:
        return None
    rank_status = {"eligible": 0, "almost": 1, "not_eligible": 3, "unverified": 2}

    def key(f: dict) -> tuple:
        return (
            rank_status.get(f.get("status"), 4),
            0 if _is_collateral_free(f.get("code", "")) else 1,
            len(f.get("blockers") or []),
        )

    best = sorted(fits, key=key)[0]
    # Only lead with something the owner can actually pursue.
    return best if best.get("status") in ("eligible", "almost") else None


def build_offer(fits: list[dict], credit: dict, identity: dict, consent: bool) -> dict:
    """Compose the outcome card. Pure: no DB, no model, no side effects."""
    identity = identity or {}
    credit = credit or {}
    has_udyam = bool(identity.get("udyam"))
    has_gstin = bool(identity.get("gstin"))
    band = (credit.get("band") or "insufficient").lower()
    new_to_credit = band in ("thin", "insufficient")

    card: dict[str, Any] = {
        "reassurance": _REASSURANCE,
        "psl_note": _PSL_NOTE,
        "caveat": _CAVEAT,
        "new_to_credit": new_to_credit,
        "collateral_free": False,
    }

    # Consent-first: without it, show the path, not a figure.
    if not consent:
        card.update(
            headline="Give consent to see your indicative loan amount",
            amount_text=None,
            scheme=None,
            blocker="A one-time consent to use your books for a loan check.",
            fix="Tap 'Give consent' — it is purpose-bound and you can withdraw it.",
            next_step="Give consent, then come back here.",
        )
        return card

    scheme = _pick_scheme(fits)

    # Amount: from affordability, capped by the scheme ceiling, shown as a band.
    emi = int(credit.get("suggested_emi_paise") or round(float(credit.get("suggested_emi_rupees") or 0) * 100))
    principal = _principal_from_emi(emi)
    cap = _cap_for(scheme["code"]) if scheme else None
    if cap is not None:
        principal = min(principal, cap * 100)
    low = _round_to(int(principal * 0.7))
    high = _round_to(principal)

    if scheme is None:
        card.update(
            headline="Let's get you to a first scheme",
            amount_text=None,
            scheme=None,
            blocker="No scheme matches your facts yet.",
            fix="Add your Udyam number and a few months of books; most doors open then.",
            next_step=("Step 1: register on Udyam (free, about 5 minutes)."
                       if not has_udyam else "Add a little more to your books and check again."),
        )
        return card

    card["collateral_free"] = _is_collateral_free(scheme["code"])
    scheme_label = scheme.get("name") or scheme.get("code")

    if high <= 0 or new_to_credit and band == "insufficient":
        amount_text = None
        headline = f"You're on track for {scheme_label}"
    else:
        amount_text = (f"about {_rs(low)}" if low == high or low <= 0
                       else f"about {_rs(low)} to {_rs(high)}")
        free = " (collateral-free)" if card["collateral_free"] else ""
        headline = f"You could seek {amount_text} under {scheme_label}{free}"

    # The one blocker to clear, with its fix. Udyam comes first when it is missing.
    blockers = scheme.get("blockers") or []
    what, fix = (_blocker_text(blockers[0]) if blockers else ("", ""))
    if not has_udyam:
        what = "You do not have a Udyam number yet."
        fix = "Register on the Udyam portal — it is free, takes about 5 minutes, and unlocks most schemes."

    # Next physical step -- an owner wants to know where to walk in.
    if not has_udyam:
        next_step = "Step 1: get your free Udyam number. Then prepare the file here."
    elif band == "insufficient":
        next_step = "Keep recording bills for a few more weeks, then your file is ready to take to a branch."
    else:
        next_step = ("Prepare your sealed bank file here, then take it to a bank mitra or your "
                     "branch. You do not have to fill the forms alone.")

    card.update(
        headline=headline,
        amount_text=amount_text,
        amount_low_rupees=(low // 100) if amount_text else None,
        amount_high_rupees=(high // 100) if amount_text else None,
        scheme={"code": scheme["code"], "name": scheme_label, "status": scheme.get("status")},
        blocker=what or "Nothing major is blocking you.",
        fix=fix,
        next_step=next_step,
    )
    if not has_gstin:
        card["note_informal"] = ("No GST number needed to start: your UPI and cash flow are enough "
                                 "for the books and for collateral-free schemes.")
    return card


def gather(conn, business_id: int, *, fits: Optional[list[dict]] = None,
           credit: Optional[dict] = None, identity: Optional[dict] = None,
           consent: Optional[bool] = None) -> dict:
    """Thin wrapper for the gateway: fill any piece not passed in from the live agents,
    then build the card. Kept out of `build_offer` so the composer stays pure/testable."""
    from . import fit as _fit
    from . import credit as _credit

    if fits is None:
        attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (business_id,)).fetchone()[0] or {}
        fits = [_fit.to_dict(f) for f in _fit.FitAgent(conn).evaluate(business_id, attrs)] if attrs else []
    if credit is None:
        view, _claim = _credit.CreditAgent(conn).assess(business_id)
        credit = _credit.to_dict(view)
    if identity is None:
        row = conn.execute(
            "SELECT display_name, gstin, udyam_number FROM businesses WHERE id=%s",
            (business_id,)).fetchone()
        identity = {"name": row[0], "gstin": row[1], "udyam": row[2]} if row else {}
    if consent is None:
        row = conn.execute(
            "SELECT has_active_consent(%s, 'loan_eligibility_assessment')", (business_id,)).fetchone()
        consent = bool(row and row[0])
    return build_offer(fits, credit, identity, consent)
