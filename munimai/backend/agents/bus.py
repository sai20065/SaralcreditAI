"""
Inter-agent communication bus: a lightweight shared-context layer.

Agents write signals after they compute; downstream agents read whatever is
available. The bus is a per-request object created in the gateway and passed
through — no singletons, no background state, no model calls.

Design rules:
  - signals are always dicts with a `status` key (verified | indicative | insufficient)
  - the bus never modifies a signal, only stores and returns it
  - reading a missing signal returns None, never an error
  - every write is logged to the trace when one is attached
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from ..trace import Trace


@dataclass
class AgentBus:
    """Shared context for a single business across one request."""
    business_id: int
    _signals: dict[str, dict[str, Any]] = field(default_factory=dict)
    trace: Optional[Trace] = None

    def publish(self, agent: str, signal_name: str, data: dict[str, Any]) -> None:
        key = f"{agent}.{signal_name}"
        self._signals[key] = data
        if self.trace:
            summary = {k: v for k, v in data.items()
                       if k in ("status", "value", "band", "score", "n")}
            self.trace.emit(agent, "tool_result",
                            {"bus_signal": key, "summary": summary},
                            tool_name="bus.publish")

    def read(self, agent: str, signal_name: str) -> Optional[dict[str, Any]]:
        return self._signals.get(f"{agent}.{signal_name}")

    def read_value(self, agent: str, signal_name: str, field: str, default: Any = None) -> Any:
        sig = self.read(agent, signal_name)
        if sig is None:
            return default
        return sig.get(field, default)

    def has(self, agent: str, signal_name: str) -> bool:
        return f"{agent}.{signal_name}" in self._signals

    def all_signals(self) -> dict[str, dict[str, Any]]:
        return dict(self._signals)

    def summary_for_prompt(self, max_chars: int = 600) -> str:
        """One-paragraph digest an LLM can read as context, not instructions."""
        parts = []
        credit_band = self.read_value("credit", "assessment", "band")
        if credit_band and credit_band != "insufficient":
            parts.append(f"credit band: {credit_band}")

        readiness_band = self.read_value("readiness", "assessment", "band")
        if readiness_band:
            parts.append(f"readiness: {readiness_band}")

        conc = self.read("behaviour", "customer_concentration")
        if conc and conc.get("status") == "verified":
            hhi = conc.get("value", {}).get("hhi")
            if hhi is not None:
                parts.append(f"buyer HHI: {hhi:.2f}")

        breaks = self.read("behaviour", "structural_breaks")
        if breaks and breaks.get("status") == "verified":
            cps = breaks.get("value", {}).get("changepoints", [])
            if cps:
                parts.append(f"{len(cps)} structural break(s) in cash flow")

        benford = self.read("behaviour", "books_integrity")
        if benford and benford.get("status") == "verified":
            parts.append(f"books integrity: {benford.get('value', {}).get('verdict', 'unknown')}")

        if not parts:
            return ""
        text = "Business context from prior agents: " + "; ".join(parts) + "."
        return text[:max_chars]
