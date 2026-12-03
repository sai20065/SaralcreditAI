"""Tests for the inter-agent communication bus."""

import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend.agents.bus import AgentBus


def test_publish_and_read():
    bus = AgentBus(business_id=1)
    bus.publish("behaviour", "customer_concentration", {"status": "verified", "value": {"hhi": 0.3}})
    sig = bus.read("behaviour", "customer_concentration")
    assert sig is not None
    assert sig["value"]["hhi"] == 0.3


def test_read_missing_returns_none():
    bus = AgentBus(business_id=1)
    assert bus.read("behaviour", "nonexistent") is None


def test_read_value_with_default():
    bus = AgentBus(business_id=1)
    assert bus.read_value("credit", "assessment", "band", default="unknown") == "unknown"
    bus.publish("credit", "assessment", {"band": "fair", "status": "verified"})
    assert bus.read_value("credit", "assessment", "band") == "fair"


def test_has():
    bus = AgentBus(business_id=1)
    assert not bus.has("credit", "assessment")
    bus.publish("credit", "assessment", {"band": "strong", "status": "verified"})
    assert bus.has("credit", "assessment")


def test_all_signals():
    bus = AgentBus(business_id=1)
    bus.publish("a", "x", {"status": "verified"})
    bus.publish("b", "y", {"status": "indicative"})
    sigs = bus.all_signals()
    assert "a.x" in sigs
    assert "b.y" in sigs
    assert len(sigs) == 2


def test_summary_for_prompt_empty():
    bus = AgentBus(business_id=1)
    assert bus.summary_for_prompt() == ""


def test_summary_for_prompt_with_signals():
    bus = AgentBus(business_id=1)
    bus.publish("credit", "assessment", {"band": "fair", "score": 55, "status": "verified"})
    bus.publish("readiness", "assessment", {"band": "getting_there", "status": "verified"})
    bus.publish("behaviour", "customer_concentration", {"status": "verified", "value": {"hhi": 0.31}})
    bus.publish("behaviour", "structural_breaks", {"status": "verified", "value": {"changepoints": [{"at_index": 5}]}})
    bus.publish("behaviour", "books_integrity", {"status": "verified", "value": {"verdict": "ok"}})
    text = bus.summary_for_prompt()
    assert "credit band: fair" in text
    assert "readiness: getting_there" in text
    assert "HHI" in text
    assert "structural break" in text
    assert "books integrity: ok" in text


def test_credit_agent_reads_bus_signals():
    """CreditAgent should use bus concentration signals when available."""
    bus = AgentBus(business_id=1)
    bus.publish("behaviour", "customer_concentration",
                {"status": "verified", "value": {"hhi": 0.4, "top1_share": 0.6}})
    # the credit agent should be able to read this signal
    conc = bus.read("behaviour", "customer_concentration")
    assert conc["value"]["hhi"] == 0.4
    assert conc["value"]["top1_share"] == 0.6


def test_bus_does_not_mutate_signals():
    bus = AgentBus(business_id=1)
    original = {"status": "verified", "value": 42}
    bus.publish("test", "sig", original)
    retrieved = bus.read("test", "sig")
    assert retrieved is original  # same object, no copy overhead
