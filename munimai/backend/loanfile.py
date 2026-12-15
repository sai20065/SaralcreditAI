"""Build an account owner's loan file from database records only.

Nothing here comes from the browser, and nothing is called verified unless a source outside the owner confirmed it.
Today no such source is connected, so every account file is "indicative".
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import psycopg

from .accounts import SECTORS, clean
from .analytics import demand as _demand

FILE_PREFIX = "KA-OWN-"


def file_id(bid: int) -> str:
    return f"{FILE_PREFIX}{bid}"


def business_of(fid: str) -> Optional[int]:
    tail = fid[len(FILE_PREFIX):] if fid.startswith(FILE_PREFIX) else ""
    return int(tail) if tail.isdigit() and len(tail) < 12 else None


def _inr(n: float) -> str:
    s = str(int(round(abs(n))))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        head, tail = head[:-2], head[-2:] + "," + tail
    return ("-" if n < 0 else "") + "₹" + (head + "," if head else "") + tail


def monthly(conn: psycopg.Connection, bid: int) -> list[tuple]:
    """(month, money in, money out, entries) for up to 24 months, in rupees. Future-dated rows are ignored."""
    return [(r[0], r[1] / 100, r[2] / 100, r[3]) for r in conn.execute(
        "SELECT date_trunc('month', entry_date)::date,"
        " coalesce(sum(amount_paise) FILTER (WHERE direction='in'),0)::float,"
        " coalesce(sum(amount_paise) FILTER (WHERE direction='out'),0)::float, count(*)"
        " FROM ledger_entries WHERE business_id=%s AND entry_date <= current_date"
        " AND entry_date >= (date_trunc('month', current_date) - interval '23 months')"
        " GROUP BY 1 ORDER BY 1", (bid,))]


def build(conn: psycopg.Connection, bid: int) -> dict:
    r = conn.execute("SELECT display_name, gstin, udyam_number, attrs FROM businesses WHERE id=%s", (bid,)).fetchone()
    # other routes can write these columns unchecked, so everything read here is cleaned again
    name, gstin, udyam, attrs = clean(r[0]), clean(r[1], 15), clean(r[2], 19), dict(r[3] or {})
    for key, limit in (("pan", 10), ("area", 60), ("district", 20), ("loan_purpose", 120), ("sector_key", 30)):
        attrs[key] = clean(attrs.get(key), limit)
    try:
        need = max(0, int(float(attrs.get("loan_amount") or 0)))
    except (ValueError, TypeError, OverflowError):
        need = 0
    images = {k: f"/media/business/{bid}/{k}?v={s[:8]}" for k, s in
              conn.execute("SELECT kind, sha256 FROM business_images WHERE business_id=%s", (bid,))}
    trade, trade_key = SECTORS.get(attrs.get("sector_key"), ("Business", "services"))

    rows = monthly(conn, bid)
    this_month = date.today().replace(day=1)
    full = [m for m in rows if m[0] != this_month] or rows
    recent = full[-12:]
    inflow = sum(m[1] for m in recent) / len(recent) if recent else 0
    outflow = sum(m[2] for m in recent) / len(recent) if recent else 0
    entries = sum(m[3] for m in rows)

    figures = []
    if recent:
        figures.append({"k": "Avg monthly inflow", "v": _inr(inflow), "st": "comp"})
        if inflow > 0:
            figures.append({"k": "Avg monthly margin", "v": f"{round((inflow - outflow) / inflow * 100)}%", "st": "comp"})
        figures.append({"k": "Months of books", "v": str(len(recent)), "st": "comp"})
    reading = _demand.classify(*_demand.load(conn, bid, date.today()))
    demand = None
    if reading["label"] != "insufficient":
        demand = {"label": reading["label"], "own": reading["reason"], "source": "own books"}
        figures.append({"k": "Demand pattern", "v": reading["label"].title(), "st": "comp"})
    if attrs.get("loan_purpose"):
        figures.append({"k": "Intended use", "v": attrs["loan_purpose"], "st": "own"})

    sources = []
    if udyam:
        sources.append({"name": "Udyam registration", "mu": f"{udyam} · typed by owner, not checked with the registry", "tag": "ind", "icon": "badge-check"})
    if gstin:
        sources.append({"name": "GSTIN", "mu": f"{gstin} · typed by owner, not checked with the GST portal", "tag": "ind", "icon": "file-check"})
    sources.append({"name": "Books", "mu": f"{entries} entries from bills, chat and imports", "tag": "ind", "icon": "book-open"})

    checks = [("Business name", bool(name) and name != "My business"), ("Udyam number", bool(udyam)), ("GSTIN", bool(gstin)),
              ("PAN", bool(attrs.get("pan"))), ("Business photo", "photo" in images), ("Loan amount", bool(need)),
              ("At least 3 months of books", len(recent) >= 3), ("Bank statement through an Account Aggregator", False)]
    identity = {k: v for k, v in (("udyam", udyam), ("pan", attrs.get("pan")), ("gstin", gstin)) if v}
    return {
        "id": file_id(bid), "owner": name, "trade": trade, "tradeKey": trade_key,
        "district": attrs.get("district") or "Other", "area": attrs.get("area") or "-",
        "need": need, "needLabel": attrs.get("loan_purpose") or "purpose not stated",
        "ticket": "<1L" if need < 100_000 else "1-10L" if need <= 1_000_000 else ">10L",
        "trust": "indicative", "expiryDays": 30, "demand": demand, "sources": sources, "figures": figures,
        "schemes": [], "images": images, "account": True,
        "checklist": [{"label": k, "done": v} for k, v in checks],
        "evidence": {"identity": identity, "bills": [],
                     "ledger": ({"avg_monthly_inflow": round(inflow),
                                 "avg_monthly_margin_pct": round((inflow - outflow) / inflow * 100) if inflow else 0} if recent else {})},
    }


def summary(full: dict) -> dict:
    """What a bank sees before unlocking: no registration numbers, no figures."""
    keep = ("id", "owner", "trade", "tradeKey", "district", "area", "need", "needLabel", "ticket", "trust", "expiryDays",
            "demand", "images", "account", "schemes")
    out = {k: full[k] for k in keep}
    out["sources"] = [{"name": s["name"], "tag": s["tag"], "icon": s["icon"], "mu": ""} for s in full["sources"]]
    out["figures"] = []
    return out
