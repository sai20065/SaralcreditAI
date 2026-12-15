"""
Layer B of Business Personal Intelligence: the unified BusinessProfile.

Pulls together what the existing agents already compute into one coherent view,
plus Layer A behavioural signals, so the owner and a banker see ONE page about
the business instead of six scattered endpoints.

Design rules:
  - never emits a top-level `score` -- sub-scores stay attributed to their agent
  - never reads a protected attribute (fairness is preserved by construction)
  - every section carries its own calibration/limitation notes
  - never calls the LLM; model-written narrative is forbidden here, as is
    anything that could regress the Verifier's grounding/consent discipline
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any, Optional

import psycopg

from . import behaviour as _beh
from . import memory as _mem
from .credit import CreditAgent, FAIRNESS_NOTE
from .credit import to_dict as credit_to_dict
from .readiness import ReadinessAgent
from .readiness import to_dict as readiness_to_dict


LIMITATION = ("Computed from the ledger and prior agent runs; not a credit decision. "
              "See each section's agent for its own calibration status.")


@dataclass
class BusinessProfile:
    business_id: int
    identity: dict[str, Any] = field(default_factory=dict)
    financial_health: dict[str, Any] = field(default_factory=dict)
    books_quality: dict[str, Any] = field(default_factory=dict)
    compliance_posture: dict[str, Any] = field(default_factory=dict)
    behaviour: dict[str, Any] = field(default_factory=dict)
    market_context: list[dict] = field(default_factory=list)
    demand: dict[str, Any] = field(default_factory=dict)
    scheme_interests: list[str] = field(default_factory=list)
    fairness_note: str = FAIRNESS_NOTE
    limitation: str = LIMITATION


def _identity(conn: psycopg.Connection, bid: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT display_name, language, udyam_number, gstin, attrs, is_synthetic "
        "FROM businesses WHERE id=%s", (bid,)
    ).fetchone()
    if not row:
        return {"error": "business not found"}
    mem = _mem.view(conn, bid)
    prof = (mem or {}).get("profile") or {}
    return {
        "display_name": row[0],
        "language": row[1],
        "has_udyam": bool(row[2]),
        "has_gstin": bool(row[3]),
        "is_synthetic": bool(row[5]),
        "sector": prof.get("sector") or (row[4] or {}).get("sector") or (row[4] or {}).get("activity"),
        "state":  prof.get("state") or (row[4] or {}).get("state"),
        "employees": prof.get("employees"),
        "source": "businesses table + memory.profile (owner-stated)",
    }


def _compliance_posture(conn: psycopg.Connection, bid: int) -> dict[str, Any]:
    """Count findings by severity in the last 3 months. Detail stays on Close-the-month."""
    try:
        rows = conn.execute(
            """SELECT severity, COUNT(*) FROM findings f
                 JOIN tasks t ON f.task_id = t.id
                WHERE t.business_id = %s
                  AND t.created_at > now() - interval '3 months'
                GROUP BY severity""",
            (bid,),
        ).fetchall()
    except Exception:
        # findings or tasks table absent in dev; be forgiving
        return {"status": "insufficient", "reason": "findings table not populated"}
    counts = {r[0]: int(r[1]) for r in rows}
    return {"value": counts, "status": "verified" if counts else "verified_no_findings",
            "reason": "count of auditor findings in the last 3 months, by severity"}


def _market_context(conn: psycopg.Connection, bid: int, sector: Optional[str]) -> list[dict]:
    """Latest market_facts row per (metric). Never re-fetched here."""
    if not sector:
        return []
    try:
        rows = conn.execute(
            """SELECT DISTINCT ON (metric) metric, value, value_high, unit, quote, url, official
                 FROM market_facts WHERE sector = %s ORDER BY metric, fetched_at DESC LIMIT 20""",
            (sector,),
        ).fetchall()
    except Exception:
        return []
    return [{"metric": r[0], "value": float(r[1]) if r[1] is not None else None,
             "value_high": float(r[2]) if r[2] is not None else None,
             "unit": r[3], "quote": r[4], "url": r[5],
             "label": "official" if r[6] else "not_official"} for r in rows]


def _demand(conn: psycopg.Connection, bid: int, sector: Optional[str]) -> dict[str, Any]:
    """Market-demand trend: the owner's own demand pattern (deterministic, from the ledger series)
    read beside the sector's grounded market-demand facts. Read-only and fast — never fetches the web
    here (the month-close Math agent refreshes the stored facts). Context only; never a loan figure."""
    from ..analytics import demand as _dem
    try:
        internal = _dem.classify(*_dem.load(conn, bid, date.today()))
        growth = _dem.market_growth_facts(conn, sector)
        return _dem.reading(internal, growth)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return {}


def _scheme_interests(conn: psycopg.Connection, bid: int) -> list[str]:
    mem = _mem.view(conn, bid)
    return list(((mem or {}).get("profile") or {}).get("interests", {}).keys())


def assemble(conn: psycopg.Connection, bid: int,
             *, trace=None, persist: bool = False, bus=None) -> BusinessProfile:
    """Build the full profile. Writes a snapshot only if persist=True.
    When a bus is passed, agents share signals through it for cross-enrichment."""
    identity = _identity(conn, bid)
    sector = identity.get("sector") if isinstance(identity, dict) else None

    # behaviour first so credit can read concentration/breaks from the bus
    try:
        behaviour_signals = _beh.all_signals(conn, bid)
        if bus:
            for sig_name, sig_data in behaviour_signals.items():
                bus.publish("behaviour", sig_name, sig_data)
    except Exception as e:
        behaviour_signals = {"status": "insufficient", "reason": f"behaviour failed: {e}"}

    try:
        credit_view, _cclaim = CreditAgent(conn, bus=bus).assess(bid, trace=trace)
        financial = credit_to_dict(credit_view)
        if bus:
            bus.publish("credit", "assessment", {"band": credit_view.band, "score": credit_view.score, "status": "verified"})
    except Exception as e:
        financial = {"status": "insufficient", "reason": f"CreditAgent failed: {e}"}

    try:
        read_view, _rclaim = ReadinessAgent(conn).assess(bid, trace=trace)
        books = readiness_to_dict(read_view)
        if bus:
            bus.publish("readiness", "assessment", {"band": read_view.band, "score": read_view.score, "status": "verified"})
    except Exception as e:
        books = {"status": "insufficient", "reason": f"ReadinessAgent failed: {e}"}

    compliance = _compliance_posture(conn, bid)

    demand = _demand(conn, bid, sector)
    if bus and demand:
        bus.publish("demand", "trend", {"label": demand.get("label"), "status": demand.get("status"),
                                        "bank_line": demand.get("bank_line")})

    profile = BusinessProfile(
        business_id=bid,
        identity=identity,
        financial_health=financial,
        books_quality=books,
        compliance_posture=compliance,
        behaviour=behaviour_signals,
        market_context=_market_context(conn, bid, sector),
        demand=demand,
        scheme_interests=_scheme_interests(conn, bid),
    )

    if persist:
        _persist_snapshot(conn, profile)
    return profile


def _persist_snapshot(conn: psycopg.Connection, profile: BusinessProfile) -> Optional[int]:
    """Write one BPI snapshot. Idempotent on sha256 of the payload."""
    import hashlib, json
    from psycopg.types.json import Jsonb
    payload = asdict(profile)
    body = json.dumps(payload, sort_keys=True, default=str).encode()
    sig = hashlib.sha256(body).hexdigest()
    try:
        row = conn.execute(
            """INSERT INTO business_intelligence (business_id, snapshot, signature)
               VALUES (%s, %s, %s)
               ON CONFLICT (business_id, signature) DO UPDATE SET created_at = now()
               RETURNING id""",
            (profile.business_id, Jsonb(payload), sig),
        ).fetchone()
        conn.commit()
        return int(row[0]) if row else None
    except Exception:
        conn.rollback()
        return None


def to_dict(p: BusinessProfile) -> dict:
    return asdict(p)
