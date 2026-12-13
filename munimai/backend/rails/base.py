"""
India Stack rails: one shape for every external credit rail we may plug into.

Each rail is an adapter with a mode. SANDBOX adapters never touch a network and always
label their output SIMULATED, exactly like filing.sandbox.SandboxFiler, so the whole flow
can be demonstrated and tested before any licence exists. LIVE adapters are only reachable
when their specific environment switch is set, so nothing goes real by accident.

Why the rails differ in what they can be:

  bhashini  LIVE    public ULCA APIs, no licence needed
  udyam     LIVE    public verification endpoint
  gstn      SANDBOX needs a GST Suvidha Provider licence (or ASP under one)
  aa        SANDBOX an Account Aggregator FIU must be regulated by RBI/SEBI/IRDAI/PFRDA;
                    a software company cannot be an FIU, only the TSP for one
  ocen      SANDBOX the protocol is open but an LSP without a lender does nothing
  uli       SANDBOX RBI pilot, restricted to regulated entities

So SANDBOX here is not "unfinished". For four of six it is the only lawful state until a
regulated partner brings their licence, and the adapter is what makes that partnership a
configuration change instead of a rewrite.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Protocol, runtime_checkable


class Mode(str, Enum):
    SANDBOX = "sandbox"
    LIVE = "live"


class RailNotEnabled(RuntimeError):
    """Raised when LIVE is asked for and the licence/switch is not in place."""


class ConsentMissing(RuntimeError):
    """Raised when a rail that needs owner consent is called without it."""


@dataclass(frozen=True)
class Consent:
    """An owner's permission for one rail to act, for a bounded time and purpose.

    Mirrors the shape of a DEPA consent artefact so the sandbox teaches the real thing:
    who, what, why, how long. `handle` is the id the counterparty would echo back.
    """
    business_id: int
    rail: str
    purpose: str
    granted_at: datetime
    expires_at: datetime
    handle: str = ""
    simulated: bool = True

    def active(self, at: Optional[datetime] = None) -> bool:
        now = at or datetime.now(timezone.utc)
        return self.granted_at <= now < self.expires_at

    @staticmethod
    def make(business_id: int, rail: str, purpose: str, ttl_days: int = 30,
             simulated: bool = True) -> "Consent":
        now = datetime.now(timezone.utc)
        raw = f"{business_id}|{rail}|{purpose}|{now.isoformat()}"
        return Consent(
            business_id=business_id, rail=rail, purpose=purpose,
            granted_at=now, expires_at=now.replace(microsecond=0) + _days(ttl_days),
            handle=("SIM-" if simulated else "") + hashlib.sha256(raw.encode()).hexdigest()[:16].upper(),
            simulated=simulated,
        )


def _days(n: int):
    from datetime import timedelta
    return timedelta(days=n)


@dataclass
class RailResult:
    """What a rail hands back. `simulated` is never inferred — an adapter states it."""
    rail: str
    ok: bool
    simulated: bool
    data: dict = field(default_factory=dict)
    label: str = ""
    error: str = ""
    fetched_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def as_dict(self) -> dict:
        return {"rail": self.rail, "ok": self.ok, "simulated": self.simulated,
                "data": self.data, "label": self.label, "error": self.error,
                "fetched_at": self.fetched_at}


@runtime_checkable
class Rail(Protocol):
    name: str
    mode: Mode
    #: environment variable that must equal "1" before this rail may run LIVE
    live_switch: str

    def consent(self, business_id: int, purpose: str, ttl_days: int = 30) -> Consent: ...
    def fetch(self, consent: Consent, **kw) -> RailResult: ...


class BaseRail:
    """Shared behaviour: consent minting, the live gate, and SIMULATED labelling."""

    name: str = "base"
    live_switch: str = "RAILS_LIVE_BASE"
    needs_consent: bool = True
    #: set False on rails that cannot lawfully run live from this codebase
    live_possible: bool = False

    def __init__(self, mode: Optional[Mode] = None) -> None:
        self.mode = mode or (Mode.LIVE if self._live_allowed() else Mode.SANDBOX)
        if self.mode is Mode.LIVE and not self._live_allowed():
            raise RailNotEnabled(
                f"{self.name}: LIVE requested but {self.live_switch} is not set"
                + ("" if self.live_possible else " (and this rail cannot run live without a licensed partner)")
            )

    def _live_allowed(self) -> bool:
        return self.live_possible and os.environ.get(self.live_switch) == "1"

    @property
    def simulated(self) -> bool:
        return self.mode is not Mode.LIVE

    def consent(self, business_id: int, purpose: str, ttl_days: int = 30) -> Consent:
        return Consent.make(business_id, self.name, purpose, ttl_days, simulated=self.simulated)

    def _require(self, consent: Optional[Consent]) -> None:
        if not self.needs_consent:
            return
        if consent is None or consent.rail != self.name:
            raise ConsentMissing(f"{self.name}: needs a consent for this rail")
        if not consent.active():
            raise ConsentMissing(f"{self.name}: consent {consent.handle} is not active")

    def _sim(self, data: dict, what: str) -> RailResult:
        return RailResult(rail=self.name, ok=True, simulated=True, data=data,
                          label=f"SIMULATED: {what}. Nothing was sent to or read from a live system.")

    def _fail(self, msg: str) -> RailResult:
        return RailResult(rail=self.name, ok=False, simulated=self.simulated, error=msg)


# ---------------------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------------------

def registry() -> dict[str, type]:
    """All known rails by name. Imported lazily so a missing optional dep can't break import."""
    from . import aa, bhashini, gstn, ocen, udyam, uli
    return {
        "bhashini": bhashini.BhashiniRail,
        "udyam": udyam.UdyamRail,
        "gstn": gstn.GstnRail,
        "aa": aa.AccountAggregatorRail,
        "ocen": ocen.OcenRail,
        "uli": uli.UliRail,
    }


def get(name: str, mode: Optional[Mode] = None) -> BaseRail:
    cls = registry().get(name)
    if cls is None:
        raise KeyError(f"unknown rail {name!r}; known: {', '.join(sorted(registry()))}")
    return cls(mode=mode)


def status() -> list[dict]:
    """One row per rail: what it is, whether it could ever go live from here, and its state now."""
    out = []
    for name, cls in sorted(registry().items()):
        inst = cls()
        out.append({
            "rail": name,
            "mode": inst.mode.value,
            "simulated": inst.simulated,
            "live_possible": cls.live_possible,
            "live_switch": cls.live_switch,
            "blocker": getattr(cls, "blocker", ""),
        })
    return out
