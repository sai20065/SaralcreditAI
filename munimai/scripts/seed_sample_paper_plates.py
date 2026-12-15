"""
Create (once) the made-up sample business used to show and test the loan pack: Kavitha Paper Plates, Peenya, Bengaluru.

Twelve complete months of books with a festival season, one large buyer, a few documents and consent on record.
Everything is invented. Marked is_synthetic so no real-data rule ever applies to it. Safe to run again: it does nothing if the business exists.
    python scripts/seed_sample_paper_plates.py
"""

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from backend.config import DBSettings  # noqa: E402

PHONE = "sample:kavitha-paper-plates"
SEASON = [0.85, 0.90, 1.10, 1.15, 1.00, 0.90, 0.85, 0.90, 1.00, 1.25, 1.30, 0.95]     # festival peaks in Oct-Nov and Mar-Apr
BUYERS = [("Sri Venkateshwara Caterers", 0.32), ("Bengaluru Sweets Mart", 0.24), ("Annapurna Mess", 0.18),
          ("Green Leaf Events", 0.12), ("Ganesh Tiffin Centre", 0.08), ("Roopa Hotel", 0.06)]
COSTS = [("raw material", "Suguna Pulp & Paper", 0.58), ("wages", "Workers", 0.14), ("rent", "Peenya Estates", 0.04),
         ("power", "BESCOM", 0.04), ("transport", "Local transport", 0.05), ("other", "Misc expenses", 0.05)]
BASE_SALES = 420_000


def months_before(today: date, n: int) -> list[date]:
    first = today.replace(day=1)
    out = []
    for _ in range(n):
        first = (first - timedelta(days=1)).replace(day=1)
        out.append(first)
    return list(reversed(out))


def main() -> None:
    with psycopg.connect(DBSettings.from_env().conninfo) as c:   # one transaction: a failure leaves nothing behind
        row = c.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (PHONE,)).fetchone()
        if row:
            print("already exists:", row[0])
            return
        bid = c.execute(
            "INSERT INTO businesses (whatsapp_phone, display_name, language, udyam_number, is_synthetic, attrs) "
            "VALUES (%s,%s,'en','UDYAM-KR-03-0054321',TRUE, %s) RETURNING id",
            (PHONE, "Kavitha Paper Plates", psycopg.types.json.Jsonb({"sector": "paper products", "state": "Karnataka", "employees": 9,
                                                                       "activity": "paper plate manufacturing, Peenya Industrial Area, Bengaluru"}))).fetchone()[0]
        today = date.today()
        for i, mo in enumerate(months_before(today, 12)):
            sales = BASE_SALES * SEASON[i]
            for k, (buyer, share) in enumerate(BUYERS):
                amt = int(round(sales * share / 100.0)) * 100 * 100          # whole hundreds of rupees, in paise
                c.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, source, needs_review) "
                          "VALUES (%s,%s,'in',%s,'sales',%s,'csv',FALSE)", (bid, mo.replace(day=4 + 4 * k), amt, buyer))
            for k, (cat, who, share) in enumerate(COSTS):
                amt = int(round(sales * 0.90 * share / 0.90 / 100.0)) * 100 * 100 if cat != "other" else int(round(sales * 0.05 / 100.0)) * 100 * 100
                c.execute("INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, source, needs_review) "
                          "VALUES (%s,%s,'out',%s,%s,%s,'csv',FALSE)", (bid, mo.replace(day=3 + 4 * k), amt, cat, who))
        c.execute("INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via) VALUES (%s,'loan_eligibility_assessment',ARRAY['sample business'],now() + interval '365 days','simulated')", (bid,))
        docs = [("udyam_certificate.pdf", "UDYAM REGISTRATION CERTIFICATE Udyam Registration Number UDYAM-KR-03-0054321 Kavitha Paper Plates, Peenya Industrial Area, Bengaluru"),
                ("electricity_bill_peenya.pdf", "BESCOM electricity bill. Consumer: Kavitha Paper Plates, Plot 21, Peenya Industrial Area, Bengaluru 560058"),
                ("bank_statement_6m.pdf", "Account statement of Kavitha Paper Plates. IFSC SAMP0000123. Statement period six months.")]
        for name, text in docs:
            c.execute("INSERT INTO documents (business_id, filename, path, kind, text) VALUES (%s,%s,%s,'other',%s)", (bid, name, "", text))
        print("created sample business", bid)


if __name__ == "__main__":
    main()
