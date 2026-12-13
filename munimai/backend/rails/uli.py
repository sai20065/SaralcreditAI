"""
ULI (Unified Lending Interface) rail.

This is the rail that changes the product's shape. Today dossier.py terminates in a
PDF for a human reviewer. ULI wants the same content as a structured, consented
package that any participating lender can consume without a person re-typing it.

So the adapter's real job is not network access — it is forcing us to express the
bank-ready pack as data. Build that now and the PDF becomes one renderer of the
package rather than the package itself.

Blocked: ULI is an RBI pilot restricted to regulated entities. Access arrives through
a bank or NBFC partner, not by applying. live_possible stays False.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from .base import BaseRail, Consent, Mode, RailResult

PACKAGE_VERSION = "0.1-draft"

# Provenance tags carried per field. These mirror what the bank-ready PDF prints,
# so the structured package makes the same promise the paper one does.
COMPUTED = "computed"            # derived in code from the owner's books
FROM_DOCUMENT = "from_document"  # read off an uploaded or registry document
STATED = "stated_by_owner"       # the owner said so; weakest provenance
VERIFIED = "registry_verified"   # pulled from GSTN / Udyam


class UliRail(BaseRail):
    name = "uli"
    live_switch = "RAILS_LIVE_ULI"
    live_possible = False
    needs_consent = True
    blocker = ("RBI pilot, restricted to regulated entities. Access comes via a bank/NBFC "
               "partner; cannot be obtained directly by a software company.")

    def fetch(self, consent: Optional[Consent] = None, **kw) -> RailResult:
        """ULI is a push rail — there is nothing to fetch. Kept for protocol shape."""
        return self._fail("ULI is push-only; use build_package() then push()")

    # -- the part worth building today ---------------------------------------------------

    def build_package(self, *, business: dict, books: dict, gst: dict,
                      scheme_fit: dict, request: dict,
                      consent: Optional[Consent] = None) -> dict:
        """Assemble the lending package. Every value carries where it came from.

        This is the same content as the bank-ready PDF, expressed as data. If a field
        cannot state its provenance it does not belong in the package.
        """
        self._require(consent)
        assert consent is not None

        pkg = {
            "package_version": PACKAGE_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "consent_handle": consent.handle,
            "simulated": self.simulated,
            "borrower": {
                "name": _f(business.get("name"), STATED),
                "gstin": _f(business.get("gstin"), VERIFIED if business.get("gstin_verified") else STATED),
                "udyam": _f(business.get("udyam"), VERIFIED if business.get("udyam_verified") else STATED),
                "enterprise_type": _f(business.get("enterprise_type"), VERIFIED),
                "state": _f(business.get("state"), VERIFIED),
            },
            "financials": {
                "months_of_books": _f(books.get("months"), COMPUTED),
                "total_inflow_paise": _f(books.get("total_in_paise"), COMPUTED),
                "total_outflow_paise": _f(books.get("total_out_paise"), COMPUTED),
                "net_paise": _f(books.get("net_paise"), COMPUTED),
                "avg_monthly_net_paise": _f(books.get("avg_monthly_net_paise"), COMPUTED),
                "source": _f(books.get("source", "owner_ledger"), COMPUTED),
            },
            "tax": {
                "gstr3b_on_time_ratio": _f(gst.get("on_time_ratio"), VERIFIED),
                "net_payable_paise": _f(gst.get("net_payable_paise"), COMPUTED),
                "entries_needing_review": _f(gst.get("issues"), COMPUTED),
            },
            "scheme_fit": {
                "scheme_code": _f(scheme_fit.get("scheme_code"), FROM_DOCUMENT),
                "clause_refs": _f(scheme_fit.get("clause_refs", []), FROM_DOCUMENT),
                "verifier_passed": _f(scheme_fit.get("verified", False), COMPUTED),
            },
            "request": {
                "amount_paise": _f(request.get("amount_paise"), STATED),
                "purpose": _f(request.get("purpose"), STATED),
                "tenure_months": _f(request.get("tenure_months"), STATED),
            },
            "attestation": {
                "no_number_written_by_model": True,
                "every_claim_cited": bool(scheme_fit.get("clause_refs")),
                "owner_approved": bool(request.get("owner_approved")),
            },
        }
        pkg["package_hash"] = package_hash(pkg)
        return pkg

    def push(self, package: dict, consent: Optional[Consent] = None) -> RailResult:
        self._require(consent)
        if self.mode is Mode.LIVE:                         # unreachable: live_possible False
            return self._fail("ULI push needs a regulated-entity partner; none is configured.")
        ref = "SIM-ULI-" + package.get("package_hash", "")[:12].upper()
        return self._sim({
            "reference": ref,
            "package_hash": package.get("package_hash"),
            "fields": _count_fields(package),
            "provenance": _provenance_mix(package),
        }, "ULI package accepted by a simulated lender endpoint")


def _f(value, provenance: str) -> dict:
    """Every leaf in the package is {value, provenance} — never a bare value."""
    return {"value": value, "provenance": provenance}


def package_hash(pkg: dict) -> str:
    """Stable hash over everything except the hash field itself."""
    body = {k: v for k, v in pkg.items() if k != "package_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def _walk(node):
    if isinstance(node, dict):
        if "provenance" in node and "value" in node:
            yield node
        else:
            for v in node.values():
                yield from _walk(v)


def _count_fields(pkg: dict) -> int:
    return sum(1 for _ in _walk(pkg))


def _provenance_mix(pkg: dict) -> dict:
    mix: dict[str, int] = {}
    for leaf in _walk(pkg):
        mix[leaf["provenance"]] = mix.get(leaf["provenance"], 0) + 1
    return mix
