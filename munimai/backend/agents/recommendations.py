"""
Layer C of Business Personal Intelligence: deterministic recommendations.

Every recommendation is produced by a fixed rule (same spirit as auditor.py),
carries a reason the owner can act on, a `gain` (expected uplift where
applicable), and names the signal that fired it. No LLM, no narrative.

Rules intentionally never read a protected attribute. A recommendation NEVER
makes a numerical claim beyond re-quoting a signal already in the profile --
this preserves the grounding discipline enforced elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

import psycopg

from .profile import BusinessProfile
from .readiness import CONSENT_PURPOSE


@dataclass
class Recommendation:
    key: str
    title: str
    reason: str
    severity: str           # 'info' | 'warn' | 'critical'
    gain: int = 0           # readiness-point gain where applicable
    action: str = ""        # imperative, e.g. "upload Udyam"
    fires_on: str = ""      # which profile signal triggered this


def _consent_active_for(conn: psycopg.Connection, bid: int, purpose: str) -> bool:
    try:
        row = conn.execute(
            "SELECT 1 FROM consents WHERE business_id=%s AND purpose=%s "
            " AND (expires_at IS NULL OR expires_at > now()) LIMIT 1",
            (bid, purpose),
        ).fetchone()
        return bool(row)
    except Exception:
        return False


def suggest(conn: psycopg.Connection, bid: int, profile: BusinessProfile) -> list[Recommendation]:
    """All rules in one function so the full set is scannable in one place."""
    recs: list[Recommendation] = []

    # Rule 1 - forward the readiness agent's top actions unchanged (they already have reason + gain)
    books = profile.books_quality or {}
    for factor in (books.get("factors") or [])[:10]:
        g = factor.get("gain") or 0
        if g > 0 and factor.get("action"):
            recs.append(Recommendation(
                key=f"readiness_{factor['key']}", title=factor.get("label") or factor["key"],
                reason=factor.get("reason") or "", gain=int(g), action=factor["action"],
                severity="info", fires_on=f"books_quality.factors.{factor['key']}",
            ))

    # Rule 2 - customer concentration risk
    cc = (profile.behaviour or {}).get("customer_concentration", {})
    if cc.get("status") == "verified" and cc.get("flag_concentrated"):
        v = cc.get("value", {})
        recs.append(Recommendation(
            key="customer_concentration_risk",
            title="One buyer is too much of your income",
            reason=f"HHI {v.get('hhi')} ({v.get('hhi_level')}); top buyer is "
                   f"{int(v.get('top1_share',0)*100)}% of inflow. Banks look at buyer concentration "
                   "when sizing working-capital limits.",
            severity="warn", action="try to add one or two more regular buyers",
            fires_on="behaviour.customer_concentration",
        ))

    # Rule 3 - books gap (cadence)
    ec = (profile.behaviour or {}).get("entry_cadence", {})
    if ec.get("status") == "verified" and ec.get("flag_books_gap"):
        longest = (ec.get("value") or {}).get("longest_gap_days", 0)
        recs.append(Recommendation(
            key="books_gap",
            title="Books went quiet for a while",
            reason=f"Longest stretch with no entries was {int(longest)} days. "
                   "A banker reading this file wants to see continuous records.",
            severity="warn", action="use the voice-note shortcut to catch up",
            fires_on="behaviour.entry_cadence",
        ))

    # Rule 4 - consent missing for credit assessment (gates everything loan-related)
    if profile.scheme_interests and not _consent_active_for(conn, bid, CONSENT_PURPOSE):
        recs.append(Recommendation(
            key="consent_missing_for_credit",
            title="Turn on consent to check loan affordability",
            reason="You asked about schemes but SaralCredit AI can't compute your affordability "
                   "or build a dossier without consent to read your books.",
            severity="info", action="switch on 'Let SaralCredit AI read my books' in the side panel",
            fires_on="scheme_interests + consents",
        ))

    # Rule 5 - scheme eligibility unchecked
    if (isinstance(profile.identity, dict) and profile.identity.get("sector")
            and profile.identity.get("state") and not profile.scheme_interests):
        recs.append(Recommendation(
            key="scheme_eligibility_unchecked",
            title="You haven't checked which schemes you qualify for",
            reason=f"You're a {profile.identity['sector']} in {profile.identity['state']}; "
                   "several central and state schemes may apply.",
            severity="info", action="open the Scheme fit panel",
            fires_on="identity.sector + identity.state",
        ))

    # Rule 6 - dossier ready
    fin = profile.financial_health or {}
    band = fin.get("band"); r_band = books.get("band")
    if (band in ("strong", "fair") and r_band in ("ready", "getting_there")
            and profile.scheme_interests):
        recs.append(Recommendation(
            key="dossier_ready",
            title="You're ready to generate a bank file",
            reason=f"Credit band: {band}; books band: {r_band}; "
                   f"interested in {', '.join(profile.scheme_interests[:3])}. "
                   "The dossier will be a draft for your review.",
            severity="info", action="click Generate dossier",
            fires_on="financial_health.band + books_quality.band + scheme_interests",
        ))

    # Rule 7 - structural break in margin (quant signal, honestly stated)
    sb = (profile.behaviour or {}).get("structural_breaks", {})
    margin_breaks = (sb.get("value") or {}).get("margin_breaks", []) if sb.get("status") == "verified" else []
    if margin_breaks:
        latest = margin_breaks[-1]
        before = latest.get("before_mean", 0); after = latest.get("after_mean", 0)
        direction = "improved" if after > before else "fell"
        recs.append(Recommendation(
            key="margin_structural_break",
            title=f"Your margin {direction} structurally recently",
            reason=f"Changepoint analysis found the margin genuinely shifted (not just noise): "
                   f"before={before:.1%}, after={after:.1%}, p={latest.get('p_value', 1):.3f}. "
                   "Worth understanding why.",
            severity="info", action="open Insights to see which months and categories shifted",
            fires_on="behaviour.structural_breaks.margin_breaks",
        ))

    # Rule 8 - books integrity caveat (NEVER a fraud accusation)
    bi = (profile.behaviour or {}).get("books_integrity", {})
    if bi.get("status") == "verified" and (bi.get("value") or {}).get("verdict") == "anomalous":
        recs.append(Recommendation(
            key="books_integrity_check",
            title="Leading-digit distribution is unusual",
            reason="Benford's Law chi-square flagged your inflow amounts as anomalous "
                   "(p<0.01). This is a QUALITY signal, not a fraud detector -- books "
                   "with a narrow natural amount range (e.g. one standard product) "
                   "often fail Benford. Worth double-checking that nothing was mis-keyed.",
            severity="info", action="scan recent entries for typos",
            fires_on="behaviour.books_integrity",
        ))

    return recs


def to_list(recs: list[Recommendation]) -> list[dict]:
    return [asdict(r) for r in recs]
