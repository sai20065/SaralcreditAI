"""Tests for the market-demand pattern-recognition agent (backend/analytics/demand.py
and the bank-side demand note). Deterministic; no DB or network needed."""

from datetime import date

import numpy as np
import pytest

from backend.analytics import demand as D
from backend.agents import bank_market as bm


def _series(vals):
    months = [(2025, (i % 12) + 1) for i in range(len(vals))]
    return months, {"sales": np.array(vals, dtype=float),
                    "sales_count": np.zeros(len(vals)),
                    "net_cash": np.zeros(len(vals))}


@pytest.mark.parametrize("vals,label", [
    ([100, 110, 125, 140, 160, 185, 210, 240], "growing"),
    ([240, 210, 185, 160, 140, 125, 110, 100], "declining"),
    ([150, 152, 149, 151, 150, 153, 149, 150], "steady"),
    ([50, 300, 60, 280, 40, 310, 70, 290], "volatile"),
])
def test_labels(vals, label):
    assert D.classify(*_series(vals))["label"] == label


def test_insufficient_below_floor():
    out = D.classify(*_series([100, 120]))
    assert out["status"] == "insufficient" and out["label"] == "insufficient"


def test_indicative_between_floors():
    out = D.classify(*_series([100, 115, 132, 150]))  # 4 months: rising but short
    assert out["status"] == "indicative"


def test_one_flat_year_is_not_seasonal():
    flat = [100, 102, 99, 101, 100, 103, 99, 100, 101, 100, 102, 99]
    assert D.classify(*_series(flat))["label"] == "steady"


def test_seasonal_needs_two_years_that_repeat():
    year = [100, 90, 95, 100, 105, 100, 95, 100, 130, 180, 200, 120]
    assert D.classify(*_series(year + year))["label"] == "seasonal"
    assert D.classify(*_series(year))["label"] != "seasonal"


def test_load_skips_the_unfinished_month_and_the_empty_tail(monkeypatch):
    def fake(conn, bid, end, n_months=12):
        assert end == (2026, 11)                      # December is not over, so it is not read
        months = [(2026, m) for m in range(7, 12)]
        counts = np.array([5.0, 5, 5, 0, 0])          # nothing entered after September
        return months, {"sales": counts * 100, "sales_count": counts, "purchase_count": counts * 0}
    monkeypatch.setattr(D.S, "load", fake)
    months, s = D.load(None, 1, date(2026, 12, 14))
    assert months[-1] == (2026, 9) and len(s["sales"]) == 3


def test_reading_numbers_are_whitelisted():
    internal = D.classify(*_series([100, 110, 125, 140, 160, 185, 210, 240]))
    facts = [{"metric": "market CAGR", "value": 12.0, "value_high": None,
              "unit": "%", "label": "official", "url": "http://x"}]
    r = D.reading(internal, facts)
    assert r["label"] == "growing"
    assert 12.0 in r["allowed_numbers"]           # the market figure is declared
    assert "never changes the loan" in r["note"]  # context-only discipline stated


def test_reading_handles_no_market_facts():
    r = D.reading(D.classify(*_series([100] * 8)), [])
    assert r["owner_text"] and r["bank_line"]
    assert r["market"] == []


def test_bank_demand_note_is_context_not_strength():
    f = {"id": "X", "trust": "verified",
         "sources": [{"name": "Udyam", "tag": "ver"}, {"name": "PAN", "tag": "ver"},
                     {"name": "AA", "tag": "ver"}],
         "figures": [{"k": "margin", "v": "22%"}, {"k": "EMI", "v": "None"}, {"k": "GST", "v": "On time"}],
         "need": 300000, "schemes": ["MUDRA"],
         "demand": {"label": "growing", "market": "+9% CAGR", "source": "official"}}
    note = bm.lender_note(f)
    assert note["demand"]["label"] == "growing"
    # demand must NOT be folded into strengths/watch (it is valuation context, not a lendability driver)
    blob = " ".join(note["strengths"] + note["watch_items"]).lower()
    assert "demand" not in blob
    # a file with no demand block returns None, never raises
    assert bm.lender_note({"id": "Y", "sources": []})["demand"] is None
