"""
GSTN rail.

Blocked by licensing, not by law: GSTN APIs are reachable through a GST Suvidha
Provider, either by becoming one or by going ASP under an existing GSP. That is
paperwork and an annual fee, not a regulatory impossibility — so live_possible is
True and the switch is real, but the live path stays unimplemented until a GSP
contract exists.

Note the division of labour with backend.filing: this rail READS (taxpayer details,
return status). Actually FILING a return goes through filing.gate with its snapshot,
owner OTP and hash check, and must never bypass it.
"""

from __future__ import annotations

import re
from typing import Optional

from .base import BaseRail, Consent, Mode, RailResult

# 2 state digits, 10-char PAN, 1 entity digit, 'Z', 1 checksum
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z]\d[Z][A-Z\d]$")

_STATE = {"29": "Karnataka", "27": "Maharashtra", "09": "Uttar Pradesh",
          "33": "Tamil Nadu", "21": "Odisha", "07": "Delhi"}


class GstnRail(BaseRail):
    name = "gstn"
    live_switch = "RAILS_LIVE_GSTN"
    live_possible = True
    needs_consent = True
    blocker = "Needs a GST Suvidha Provider licence, or ASP status under an existing GSP."

    def fetch(self, consent: Optional[Consent] = None, *, gstin: str = "", **kw) -> RailResult:
        self._require(consent)
        g = (gstin or "").strip().upper()
        if not GSTIN_RE.match(g):
            return self._fail(f"{g!r} is not a well-formed GSTIN")

        if self.mode is Mode.LIVE:
            return self._fail(
                "Live GSTN access needs a GSP contract and the taxpayer's authorisation. "
                "Wire the GSP client here once both exist."
            )

        return self._sim({
            "gstin": g,
            "verified": True,
            "legal_name": "Kavitha Tailoring",
            "trade_name": "Kavitha Tailoring",
            "state": _STATE.get(g[:2], "—"),
            "registration_date": "2021-04-01",
            "taxpayer_type": "Regular",
            "status": "Active",
            "constitution": "Proprietorship",
            "filing_status": {
                "gstr1_last_12": {"filed": 11, "due": 12, "late": 1},
                "gstr3b_last_12": {"filed": 11, "due": 12, "late": 1},
                "last_filed_period": "112026",
            },
        }, f"GSTIN {g} verification and 12-month filing history")

    @staticmethod
    def compliance_signal(result: RailResult) -> dict:
        """Turn a filing history into the one number a lender actually reads.

        Deliberately NOT a score: it reports the ratio and lets credit.py decide what
        it is worth, so the provenance stays inspectable.
        """
        if not result.ok:
            return {"available": False}
        fs = result.data.get("filing_status", {})
        r3 = fs.get("gstr3b_last_12", {})
        due, filed, late = r3.get("due", 0), r3.get("filed", 0), r3.get("late", 0)
        return {
            "available": True,
            "returns_due": due,
            "returns_filed": filed,
            "returns_late": late,
            "on_time_ratio": round((filed - late) / due, 3) if due else None,
            "source": "gstn" + (" (simulated)" if result.simulated else ""),
        }
