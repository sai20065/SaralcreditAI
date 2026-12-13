"""
Account Aggregator (DEPA) rail.

Why this one matters most: today the weakest input in the whole system is the
owner-uploaded bank statement. It is unverifiable, easy to fake and often missing
months. AA replaces it with consented, bank-sourced transaction data.

Why it is SANDBOX and will stay so here: under RBI's NBFC-AA directions a Financial
Information User must itself be regulated by RBI, SEBI, IRDAI or PFRDA. A software
company cannot be an FIU. The lawful route is to be the Technology Service Provider
for a regulated partner, who holds the FIU role. Until that partner exists, this
adapter simulates the consent handshake and the FI data pull.

The simulation is deliberately realistic in SHAPE, not in content: the transaction
records carry the fields an FIP actually returns, so backend.analytics can be tested
against AA-shaped data now and we find out which statistics survive real bank data
before a lender does.
"""

from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from .base import BaseRail, Consent, Mode, RailResult

# FI types an AA can carry; we only consume DEPOSIT today.
FI_DEPOSIT = "DEPOSIT"

# A sandbox profile loosely resembling a small tailoring business: steady small
# credits, a few large supplier debits, one salary-like monthly outflow.
_CATEGORIES = [
    ("UPI-IN", "in", 400_00, 6_500_00, 0.52),
    ("CASH-DEP", "in", 2_000_00, 25_000_00, 0.10),
    ("UPI-OUT", "out", 200_00, 4_000_00, 0.22),
    ("SUPPLIER", "out", 8_000_00, 45_000_00, 0.09),
    ("UTIL", "out", 800_00, 3_500_00, 0.07),
]


class AccountAggregatorRail(BaseRail):
    name = "aa"
    live_switch = "RAILS_LIVE_AA"
    live_possible = False          # cannot be an FIU without a financial-sector licence
    needs_consent = True
    blocker = ("FIU role requires a regulated entity (RBI/SEBI/IRDAI/PFRDA). "
               "Route: act as TSP for a partner NBFC who holds the FIU licence.")

    def consent(self, business_id: int, purpose: str = "loan_eligibility_assessment",
                ttl_days: int = 30) -> Consent:
        """Mint a consent artefact shaped like a DEPA one.

        A real AA consent also carries fiTypes, frequency, dataLife and a signed
        artefact from the AA. We keep the fields that change our behaviour.
        """
        return super().consent(business_id, purpose, ttl_days)

    def fetch(self, consent: Optional[Consent] = None, *, months: int = 12,
              seed: Optional[int] = None, **kw) -> RailResult:
        """Return AA-shaped deposit-account data for the consented business."""
        self._require(consent)
        assert consent is not None

        if self.mode is Mode.LIVE:                      # unreachable: live_possible is False
            return self._fail("AA live pull needs a partner FIU licence; none is configured.")

        rng = random.Random(seed if seed is not None else consent.business_id)
        txns = _simulate(rng, months)
        opening = 18_500_00
        running = opening
        for t in txns:
            running += t["amount_paise"] if t["direction"] == "in" else -t["amount_paise"]
            t["balance_paise"] = running

        total_in = sum(t["amount_paise"] for t in txns if t["direction"] == "in")
        total_out = sum(t["amount_paise"] for t in txns if t["direction"] == "out")

        data = {
            "fi_type": FI_DEPOSIT,
            "consent_handle": consent.handle,
            "account": {
                # masked exactly as an FIP returns it — never a full number
                "masked_acc_number": "XXXXXX" + f"{rng.randint(1000, 9999)}",
                "ifsc": "SBIN0001234",
                "account_type": "CURRENT",
                "fip_name": "Sandbox Bank (simulated)",
            },
            "period": {"from": txns[0]["value_date"], "to": txns[-1]["value_date"], "months": months},
            "summary": {
                "opening_balance_paise": opening,
                "closing_balance_paise": running,
                "total_credit_paise": total_in,
                "total_debit_paise": total_out,
                "txn_count": len(txns),
            },
            "transactions": txns,
        }
        return self._sim(data, f"{len(txns)} AA-shaped transactions over {months} months")

    # -- helpers the analytics layer can use directly ------------------------------------

    @staticmethod
    def to_ledger_shape(result: RailResult) -> list[dict]:
        """Flatten an AA pull into the shape backend.connectors.base.ImportedEntry expects,
        so AA data can enter the ledger through the SAME idempotent path as Tally and CSV."""
        if not result.ok:
            return []
        out = []
        for t in result.data.get("transactions", []):
            out.append({
                "entry_date": t["value_date"],
                "direction": t["direction"],
                "amount_paise": t["amount_paise"],
                "category": t["narration_category"],
                "counterparty": t["counterparty"],
                "gst_rate_bp": None,                       # a bank line never states GST
                "invoice_no": "",
                "external_ref": t["txn_id"],               # idempotency key
            })
        return out


def _simulate(rng: random.Random, months: int) -> list[dict]:
    """Deterministic, AA-shaped transactions. Seeded, so tests and demos are stable."""
    today = date.today().replace(day=1)
    start = today - timedelta(days=31 * months)
    txns: list[dict] = []
    day = start
    while day < today:
        # a small shop transacts most days, more on weekends
        n = rng.choices([0, 1, 2, 3, 4, 5], weights=[8, 18, 24, 22, 16, 12])[0]
        if day.weekday() >= 5:
            n += rng.randint(0, 2)
        for _ in range(n):
            cat, direction, lo, hi, _w = rng.choices(
                _CATEGORIES, weights=[c[4] for c in _CATEGORIES])[0]
            amt = rng.randint(lo, hi)
            raw = f"{day.isoformat()}|{cat}|{amt}|{len(txns)}"
            txns.append({
                "txn_id": "SIM-" + hashlib.sha256(raw.encode()).hexdigest()[:18].upper(),
                "value_date": day.isoformat(),
                "direction": direction,
                "amount_paise": amt,
                "mode": "UPI" if cat.startswith("UPI") else ("CASH" if cat == "CASH-DEP" else "TRANSFER"),
                "narration_category": cat,
                "counterparty": _counterparty(rng, cat),
                "narration": f"{cat}/{rng.randint(10**9, 10**10 - 1)}",
            })
        day += timedelta(days=1)
    return txns


_BUYERS = ["Shanthi R", "Meena K", "Lakshmana Stores", "Nagaraj T", "Bhavani Silks",
           "Ravi Kumar", "Anitha D", "Vinay P"]
_SUPPLIERS = ["Hubli Textiles", "SR Threads", "Karnataka Fabrics", "Machine Spares Co"]
_UTILS = ["HESCOM", "BSNL", "Shop Rent"]


def _counterparty(rng: random.Random, cat: str) -> str:
    if cat == "SUPPLIER":
        return rng.choice(_SUPPLIERS)
    if cat == "UTIL":
        return rng.choice(_UTILS)
    if cat == "CASH-DEP":
        return "Cash deposit"
    return rng.choice(_BUYERS)
