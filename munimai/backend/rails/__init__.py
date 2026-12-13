"""
India Stack rails.

Every external credit rail behind one adapter shape, so a regulated partner's
licence becomes a configuration change rather than a rewrite.

    from backend import rails
    rails.status()                      # what is live, what is blocked, and why
    aa = rails.get("aa")
    c  = aa.consent(business_id=1, purpose="loan_eligibility_assessment")
    r  = aa.fetch(c, months=12)         # AA-shaped transactions, SIMULATED
    rows = aa.to_ledger_shape(r)        # into the same idempotent path as Tally/CSV

SANDBOX is the default everywhere. For four of six rails it is also the only lawful
state until a licensed partner exists — see each module's `blocker`.
"""

from .base import (BaseRail, Consent, ConsentMissing, Mode, Rail, RailNotEnabled,
                   RailResult, get, registry, status)

__all__ = ["BaseRail", "Consent", "ConsentMissing", "Mode", "Rail", "RailNotEnabled",
           "RailResult", "get", "registry", "status"]
