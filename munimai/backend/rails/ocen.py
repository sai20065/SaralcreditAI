"""
OCEN rail — the Loan Service Provider side.

The protocol is open, so unlike AA and ULI nothing forbids us from implementing it.
What stops it working is simpler: an LSP with no lender on the other end does
nothing. live_possible stays False until a lender agreement exists, at which point
this adapter and a base URL are most of the work.

Business-model note, since it is the reason this rail is on the list at all: as an
LSP we stop being a document vendor and become part of the origination flow.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from .base import BaseRail, Consent, Mode, RailResult

# OCEN loan-application states we model.
STATES = ("DRAFT", "SUBMITTED", "ACKNOWLEDGED", "OFFERED", "ACCEPTED", "DISBURSED", "REJECTED")


class OcenRail(BaseRail):
    name = "ocen"
    live_switch = "RAILS_LIVE_OCEN"
    live_possible = False
    needs_consent = True
    blocker = "Protocol is open, but an LSP needs a lender agreement before it can originate."

    def fetch(self, consent: Optional[Consent] = None, *, application_id: str = "", **kw) -> RailResult:
        """Poll an application's state. Sandbox returns a deterministic ACKNOWLEDGED."""
        self._require(consent)
        if not application_id:
            return self._fail("application_id is required")
        if self.mode is Mode.LIVE:
            return self._fail("OCEN live polling needs a lender endpoint; none is configured.")
        return self._sim({
            "application_id": application_id,
            "state": "ACKNOWLEDGED",
            "lender": "Sandbox NBFC (simulated)",
            "offers": [],
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, f"state of application {application_id}")

    def submit(self, *, package: dict, lender_id: str = "sandbox-nbfc",
               consent: Optional[Consent] = None) -> RailResult:
        """Submit a ULI-shaped package as an OCEN loan application.

        Takes the same package uli.build_package() produces, so the two rails share
        one artefact and the content cannot drift between them.
        """
        self._require(consent)
        assert consent is not None

        pkg_hash = package.get("package_hash", "")
        if not pkg_hash:
            return self._fail("package has no package_hash; build it with uli.build_package()")

        amount = _leaf(package, "request", "amount_paise")
        if not amount:
            return self._fail("package carries no requested amount")

        if self.mode is Mode.LIVE:
            return self._fail("OCEN submission needs a lender agreement; none is configured.")

        app_id = "SIM-OCEN-" + hashlib.sha256(
            f"{pkg_hash}|{lender_id}|{consent.handle}".encode()).hexdigest()[:14].upper()
        return self._sim({
            "application_id": app_id,
            "state": "SUBMITTED",
            "lender_id": lender_id,
            "amount_paise": amount,
            "package_hash": pkg_hash,
            "consent_handle": consent.handle,
            "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, f"loan application for {amount} paise submitted to {lender_id}")


def _leaf(package: dict, section: str, field: str):
    """Read a {value, provenance} leaf out of a ULI package."""
    node = package.get(section, {}).get(field)
    return node.get("value") if isinstance(node, dict) else node
