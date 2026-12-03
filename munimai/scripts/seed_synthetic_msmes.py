"""
Load the three made-up MSMEs from testdata/synthetic_msmes/ into the app's database: the business with its identifiers, a year of
ledger entries, consent for the loan assessment, a few sales marked unpaid, what the owner "said" in chat, and every document.

Each unit is an ordinary business that is flagged synthetic. To use one in the browser app, set its browser id (the value is in the unit's
manifest.json, e.g. `synthetic-msme-lakshmi-tailoring`) in the browser's local storage, or send it as the X-Munim-Id header.

Images are stored with the text that was drawn on them (the .txt file beside each), because the lab box's OCR is not needed to seed.
To test real OCR, upload the image through the app instead.

Run from munimai/:  python -m scripts.seed_synthetic_msmes            # add what is missing; safe to repeat
                    python -m scripts.seed_synthetic_msmes --reset    # delete these three businesses and their data, then add again
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import psycopg
import pymupdf

from backend import schema_ext
from backend.agents import memory, receivables
from backend.agents.readiness import CONSENT_PURPOSE
from backend.config import DBSettings
from backend.docstore import list_docs, save_upload

DATA = Path(__file__).resolve().parent.parent / "testdata" / "synthetic_msmes"
SAID = {  # what each owner told the assistant, in the words the memory module reads
    "lakshmi-tailoring": "I run a tailoring shop in Karnataka with 4 employees and I want a MUDRA loan of 5 lakh.",
    "sri-ganesh-stores": "I run a kirana grocery shop in Karnataka with 6 employees and I want a MUDRA loan of 10 lakh.",
    "annapurna-home-foods": "I run a pickle making unit in Karnataka with 9 employees and I want a PMEGP loan of 8 lakh.",
}
ATTRS = {
    "lakshmi-tailoring": dict(activity="service", loan_amount=500000, age=44, gender="female", new_business=False, msme_category="micro",
                              artisan_trade=True, loan_last_5y=False, govt_service=False, street_vendor=False, entity_type="proprietorship"),
    "sri-ganesh-stores": dict(activity="trading", loan_amount=1000000, age=47, gender="male", new_business=False, msme_category="micro",
                              artisan_trade=False, loan_last_5y=False, govt_service=False, street_vendor=False, entity_type="proprietorship"),
    "annapurna-home-foods": dict(activity="manufacturing", loan_amount=800000, age=41, gender="female", new_business=False, msme_category="micro",
                                 artisan_trade=False, loan_last_5y=False, govt_service=False, street_vendor=False, entity_type="proprietorship"),
}


def phone(slug: str) -> str:
    return f"web:synthetic-msme-{slug}"


def _text(path: Path) -> str:
    side = path.with_suffix(path.suffix + ".txt")
    if side.exists():
        return side.read_text(encoding="utf-8")
    if path.suffix == ".pdf":
        with pymupdf.open(path) as d:
            return "\n".join(p.get_text() for p in d)
    return ""


def seed_unit(conn: psycopg.Connection, slug: str) -> dict:
    folder = DATA / slug
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, language, is_synthetic, attrs) VALUES (%s,%s,'kn',TRUE,%s) "
        "ON CONFLICT (whatsapp_phone) DO UPDATE SET is_synthetic = TRUE RETURNING id",
        (phone(slug), m["unit"], json.dumps(ATTRS[slug]))).fetchone()[0]
    out = {"business_id": bid, "unit": m["unit"], "browser_id": m["browser_id"], "ledger_added": 0, "documents_added": 0}

    if not conn.execute("SELECT 1 FROM ledger_entries WHERE business_id=%s LIMIT 1", (bid,)).fetchone():
        for r in json.loads((folder / "books.json").read_text(encoding="utf-8")):
            conn.execute(
                "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, gst_rate_bp, source, "
                "invoice_no, counterparty_gstin) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (bid, r["date"], r["direction"], r["gross"], r["category"], r["party"], r["rate_bp"], r["source"],
                 r["invoice"] or None, r["party_gstin"] or None))
            out["ledger_added"] += 1
        conn.commit()
        big = conn.execute("SELECT counterparty FROM ledger_entries WHERE business_id=%s AND direction='in' AND category='sales' "
                           "GROUP BY counterparty ORDER BY sum(amount_paise) DESC LIMIT 1", (bid,)).fetchone()[0]
        recent = conn.execute("SELECT id, counterparty, entry_date FROM ledger_entries WHERE business_id=%s AND direction='in' "
                              "AND category='sales' AND entry_date >= %s ORDER BY entry_date", (bid, date(2026, 8, 1))).fetchall()
        for eid, who, when in recent:      # the biggest buyer pays late; everyone else paid; older sales stay unmarked (unknown)
            if who == big:
                receivables.mark_payment(conn, bid, eid, "pending", due_date=when + timedelta(days=30))
            else:
                receivables.mark_payment(conn, bid, eid, "paid", settled_on=when)

    if not conn.execute("SELECT has_active_consent(%s,%s)", (bid, CONSENT_PURPOSE)).fetchone()[0]:
        conn.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) "
                     "VALUES (%s,%s,%s, now() + interval '90 days', 'simulated')", (bid, CONSENT_PURPOSE, ["ledger"]))
        conn.commit()
    if not memory.view(conn, bid)["profile"].get("sector"):
        memory.record_turn(conn, bid, SAID[slug], "", "eligibility", "en")

    have = {d["filename"] for d in list_docs(conn, bid)}
    for f in m["files"]:
        p = folder / f["file"]
        if p.name in have:
            continue
        save_upload(conn, bid, p.name, p.read_bytes(), _text(p))
        out["documents_added"] += 1
    return out


def main() -> None:
    slugs = [json.loads((d / "manifest.json").read_text(encoding="utf-8"))["slug"] for d in sorted(DATA.iterdir()) if (d / "manifest.json").exists()]
    if not slugs:
        sys.exit("No testdata found. Run: python -m testdata.synthetic_msmes.build")
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        schema_ext.ensure(conn)
        if "--reset" in sys.argv:
            for s in slugs:
                conn.execute("DELETE FROM businesses WHERE whatsapp_phone=%s AND is_synthetic", (phone(s),))
            conn.commit()
            print("removed", len(slugs), "synthetic businesses")
        for s in slugs:
            r = seed_unit(conn, s)
            print(f"{r['unit']:<32} business {r['business_id']}  browser id {r['browser_id']}  "
                  f"+{r['ledger_added']} entries, +{r['documents_added']} documents")


if __name__ == "__main__":
    main()
