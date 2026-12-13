"""
Udyam registration rail.

Udyam numbers are publicly verifiable, so unlike AA or ULI this rail CAN run live
without a licence. It is still off by default: set RAILS_LIVE_UDYAM=1 to enable.

What it buys us: today a GSTIN and Udyam number are whatever the owner typed. A
verified pull removes a class of typos and a class of fraud, and lets the bank-ready
pack say "verified against the registry" instead of "stated by owner" — which moves
that row from the weakest provenance tag to the strongest.
"""

from __future__ import annotations

import re
from typing import Optional

from .base import BaseRail, Consent, Mode, RailResult

# UDYAM-<state 2 letters>-<2 digits>-<7 digits>
UDYAM_RE = re.compile(r"^UDYAM-[A-Z]{2}-\d{2}-\d{7}$")

_CLASSIFICATION = {  # MSMED Act 2020 thresholds, investment / turnover in rupees
    "micro": (1_00_00_000, 5_00_00_000),
    "small": (10_00_00_000, 50_00_00_000),
    "medium": (50_00_00_000, 250_00_00_000),
}


class UdyamRail(BaseRail):
    name = "udyam"
    live_switch = "RAILS_LIVE_UDYAM"
    live_possible = True           # public verification, no licence needed
    needs_consent = False          # verifying a public registration is not personal-data access
    blocker = ""

    def fetch(self, consent: Optional[Consent] = None, *, udyam_number: str = "", **kw) -> RailResult:
        num = (udyam_number or "").strip().upper()
        if not UDYAM_RE.match(num):
            return self._fail(f"{num!r} is not a well-formed Udyam number (UDYAM-XX-00-0000000)")

        if self.mode is Mode.LIVE:
            return self._fail(
                "Live Udyam lookup is not implemented in this build. The switch exists so the "
                "adapter can be wired without changing callers; implement the registry call here."
            )

        state = num.split("-")[1]
        return self._sim({
            "udyam_number": num,
            "verified": True,
            "enterprise_name": "Kavitha Tailoring",
            "organisation_type": "Proprietary",
            "state": state,
            "district": "Dharwad" if state == "KR" else "—",
            "major_activity": "Manufacturing",
            "nic_code": "14101",
            "nic_description": "Manufacture of all types of textile garments and clothing accessories",
            "enterprise_type": "micro",
            "date_of_incorporation": "2019-06-14",
            "date_of_udyam_registration": "2021-03-02",
            "social_category": "OBC",
            "is_woman_enterprise": True,
        }, f"Udyam {num} verification")

    @staticmethod
    def classify(investment_rupees: int, turnover_rupees: int) -> str:
        """MSMED 2020 classification: the larger of the two criteria decides."""
        for tier in ("micro", "small", "medium"):
            inv_cap, to_cap = _CLASSIFICATION[tier]
            if investment_rupees <= inv_cap and turnover_rupees <= to_cap:
                return tier
        return "beyond_msme"
