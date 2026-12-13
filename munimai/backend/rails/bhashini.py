"""
Bhashini / ULCA rail.

The one rail that is genuinely live today: the national language stack is a public
API, no licence, no partner. We already call it from backend.bhashini_client; this
adapter puts that behind the same Rail shape as everything else so callers do not
need to know which rails are real.

Set RAILS_LIVE_BHASHINI=1 to pass calls through to the live client. Default is
SANDBOX so tests and demos never depend on the network.
"""

from __future__ import annotations

import os
from typing import Optional

from .base import BaseRail, Consent, Mode, RailResult

# The three we ship. The architecture takes all 22 scheduled languages; the limit
# is our knowledge base and testing, not Bhashini.
SHIPPED = ("en", "hi", "kn")


class BhashiniRail(BaseRail):
    name = "bhashini"
    live_switch = "RAILS_LIVE_BHASHINI"
    live_possible = True
    needs_consent = False          # translating the owner's own text needs no FI consent
    blocker = ""

    def fetch(self, consent: Optional[Consent] = None, *, text: str = "",
              source: str = "en", target: str = "hi", task: str = "translate", **kw) -> RailResult:
        if target not in SHIPPED or source not in SHIPPED:
            return self._fail(f"{source}->{target} is outside the shipped set {SHIPPED}")
        if not text.strip():
            return self._fail("no text given")

        if self.mode is Mode.LIVE:
            return self._live(text, source, target, task)

        return self._sim({
            "task": task, "source": source, "target": target,
            "input": text,
            "output": f"[{target}] {text}",
            "pipeline": "simulated",
        }, f"{task} {source}->{target}")

    def _live(self, text: str, source: str, target: str, task: str) -> RailResult:
        try:
            from ..bhashini_client import BhashiniClient
        except Exception as e:                                  # pragma: no cover
            return self._fail(f"bhashini client unavailable: {e}")
        if not os.environ.get("BHASHINI_API_KEY"):
            return self._fail("BHASHINI_API_KEY is not set")
        try:
            client = BhashiniClient()
            out = client.translate(text, source_language=source, target_language=target)
            return RailResult(rail=self.name, ok=True, simulated=False,
                              data={"task": task, "source": source, "target": target,
                                    "input": text, "output": out, "pipeline": "ulca"},
                              label="Live Bhashini (ULCA) response")
        except Exception as e:
            return self._fail(f"bhashini call failed: {e}")

    @staticmethod
    def coverage() -> dict:
        """What the film and the pitch both quote — kept in one place so they cannot drift."""
        return {"shipped": list(SHIPPED), "shipped_count": len(SHIPPED),
                "scheduled_languages": 22,
                "note": "Scheduled languages under the Eighth Schedule of the Constitution."}
