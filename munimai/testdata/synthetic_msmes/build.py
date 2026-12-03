"""
Builds three made-up MSMEs with about 57 documents for testing (certificates, GST bills, handwritten ledger pages,
UPI statements and screenshots, bank statements, a GSTR-3B acknowledgement) and the books that match them.

Everything is synthetic. Every document carries a banner saying so, the ID numbers are invented (they follow the real
formats so the app's pattern checks run, but they belong to no one), and the Aadhaar-like number used nowhere. Nothing here
is a government or bank document.

Deterministic: the same files and figures every run.
Run (from munimai/):  python -m testdata.synthetic_msmes.build
Output: testdata/synthetic_msmes/<unit>/... , each with manifest.json (what every file should yield) and books.json.
"""

from __future__ import annotations

import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from backend.pdfdoc import html_to_pdf, inr, pdf_first_page_png

ROOT = Path(__file__).resolve().parent
INK = "C:/Windows/Fonts/Inkfree.ttf"                  # a handwriting-style font, read only to draw the pages
BANNER = "SYNTHETIC TEST DOCUMENT - made up for software testing. Not issued by any authority or bank."
MONTHS = [(2025, 12)] + [(2026, m) for m in range(1, 12)]            # Dec 2025 .. Nov 2026

UNITS = [
    dict(slug="lakshmi-tailoring", name="Lakshmi Tailoring and Boutique", owner="Lakshmi Devi", city="Mysuru", pin="570001",
         state="Karnataka", st="KA", code="29", pan="QZLTB4821K", udyam="UDYAM-KA-18-0048213", lang="kn", activity="service",
         kind="Stitching and alterations", extra=("prof_tax", "Professional Tax Enrolment Certificate"), bank="Test Bank of Mysuru",
         ifsc="TEST0001018", acct="5010001234567", base=70000, rate=500, hsn="9988", unit_word="stitching",
         customers=["Mysore Silk Emporium", "Kavitha Reddy", "Sunanda Rao", "Hotel Ananda Residency", "Girija Nayak", "Padma Bhat"],
         big="Mysore Silk Emporium", suppliers=[("Shree Fabrics Mysuru", True, 500), ("Kamakshi Threads and Trims", True, 1200),
                                                ("Raju Button Centre", False, None)], sup_gst=0.55),
    dict(slug="sri-ganesh-stores", name="Sri Ganesh General Stores", owner="Manjunath Hegde", city="Hubballi", pin="580020",
         state="Karnataka", st="KA", code="29", pan="QZSGS7316M", udyam="UDYAM-KA-16-0031977", lang="kn", activity="trading",
         kind="Retail grocery and provisions", extra=("fssai", "FSSAI Registration Certificate"), bank="Test Bank of Dharwad",
         ifsc="TEST0002064", acct="3340009876543", base=290000, rate=500, hsn="1006", unit_word="provisions",
         customers=["Walk-in cash sales", "Hubballi Mess and Tiffins", "Sai Hostel Canteen", "Anand Caterers", "Village Co-op Society"],
         big="Hubballi Mess and Tiffins", suppliers=[("Dharwad Wholesale Traders", True, 500), ("Karnataka Oil Mills", True, 500),
                                                     ("Bhatkal Spices Agency", True, 1200), ("Local Dairy Collection", False, None)], sup_gst=0.8),
    dict(slug="annapurna-home-foods", name="Annapurna Home Foods", owner="Savitha Kulkarni", city="Belagavi", pin="590001",
         state="Karnataka", st="KA", code="29", pan="QZAHF2954R", udyam="UDYAM-KA-02-0027745", lang="kn", activity="manufacturing",
         kind="Pickles, chutney powders and snacks", extra=("fssai", "FSSAI Licence (State)"), bank="Test Bank of Belagavi",
         ifsc="TEST0003112", acct="7720004567890", base=150000, rate=1200, hsn="2001", unit_word="packed foods",
         customers=["Belagavi Super Bazaar", "Namma Organic Store", "Kittur Gift Shop", "Online orders (UPI)", "Temple Prasada Committee"],
         big="Belagavi Super Bazaar", suppliers=[("Belagavi Farm Produce", False, None), ("Sri Packaging Industries", True, 1800),
                                                 ("Mahalaxmi Spices", True, 500), ("Gokak Oil Traders", True, 500)], sup_gst=0.7),
]


# ----------------------------------------------------------------------------------------------------------- identifiers
def gstin(code: str, pan: str) -> str:
    """A GSTIN in the real format with the real check character (the number itself is invented)."""
    body = f"{code}{pan}1Z"
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for i, ch in enumerate(body):
        v = chars.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return body + chars[(36 - total % 36) % 36]


def _fake_pan(rng: random.Random) -> str:
    return "QZ" + "".join(rng.choice("ABCDEFGHJKLMNPRSTUVWXY") for _ in range(3)) + f"{rng.randint(1000, 9999)}" + rng.choice("ABCDEFGHJKLMNPRSTUVWXY")


# ---------------------------------------------------------------------------------------------------------------- books
def make_books(u: dict, rng: random.Random) -> list[dict]:
    """One year of entries. `gross` is tax-inclusive, like ledger_entries.amount_paise."""
    rows = []
    sup = [(n, gstin(u["code"], _fake_pan(rng)) if reg else "", r) for n, reg, r in u["suppliers"]]
    seq = {"S": 0, "P": 0}
    for (y, m) in MONTHS:
        season = 1.25 if m in (10, 11, 12) else (0.85 if m in (6, 7) else 1.0)
        n_sales = 12 + rng.randint(0, 6)
        for _ in range(n_sales):
            d = date(y, m, rng.randint(1, 27))
            cust = u["big"] if rng.random() < 0.34 else rng.choice(u["customers"])
            gross = int(u["base"] * season / n_sales * rng.uniform(0.55, 1.5) * (1.9 if cust == u["big"] else 1)) * 100
            seq["S"] += 1
            rows.append(dict(date=d.isoformat(), direction="in", gross=gross, category="sales", party=cust, rate_bp=u["rate"],
                             invoice=f"{u['st']}/{d:%y}/{seq['S']:04d}", party_gstin="", source="manual"))
        for _ in range(7 + rng.randint(0, 3)):
            d = date(y, m, rng.randint(1, 28))
            name, sg, r = rng.choice(sup)
            gross = int(u["base"] * 0.52 * season / 8 * rng.uniform(0.5, 1.5)) * 100
            seq["P"] += 1
            rows.append(dict(date=d.isoformat(), direction="out", gross=gross, category="purchases", party=name, rate_bp=r,
                             invoice=(f"{name.split()[0][:3].upper()}-{d:%y%m}-{rng.randint(100, 999)}" if sg else ""),
                             party_gstin=sg, source="manual"))
        for label, amt in (("Shop rent", 0.07), ("Electricity", 0.02), ("Wages", 0.13)):
            rows.append(dict(date=date(y, m, 5 if label != "Wages" else 28).isoformat(), direction="out",
                             gross=int(u["base"] * amt) * 100, category=label.lower(), party=label, rate_bp=None,
                             invoice="", party_gstin="", source="manual"))
    rows.sort(key=lambda r: (r["date"], r["direction"]))
    return rows


def plant_issues(u: dict, rows: list[dict]) -> list[dict]:
    """Two known problems in one unit's books, so a test can check they are found."""
    if u["slug"] != "sri-ganesh-stores":
        return []
    purchases = [r for r in rows if r["direction"] == "out" and r["invoice"]]
    dup = dict(purchases[40]); dup["date"] = (date.fromisoformat(dup["date"]) + timedelta(days=2)).isoformat()
    rows.append(dup)
    nobill = [r for r in rows if r["direction"] == "out" and r["category"] == "purchases" and r["party_gstin"]][55]
    nobill["invoice"] = ""
    rows.sort(key=lambda r: (r["date"], r["direction"]))
    return [{"kind": "duplicate_purchase_invoice", "invoice": dup["invoice"], "amount_rupees": dup["gross"] // 100,
             "auditor_rule": "duplicate_invoice", "severity": "critical"},
            {"kind": "gst_supplier_purchase_without_invoice_no", "party": nobill["party"], "amount_rupees": nobill["gross"] // 100,
             "auditor_rule": "itc_no_invoice_no", "severity": "warn"}]


def split_tax(gross: int, rate_bp) -> tuple[int, int]:
    """(taxable, tax) in paise from a tax-inclusive total."""
    if not rate_bp:
        return gross, 0
    taxable = round(gross * 10000 / (10000 + rate_bp))
    return taxable, gross - taxable


# ------------------------------------------------------------------------------------------------------------- drawing
def _page(title: str, u: dict, rows_html: str, foot: str = "") -> bytes:
    body = (f"<div class='note'><b>{BANNER}</b></div><h1>{title}</h1>"
            f"<p><b>{u['name']}</b><br>{u['city']}, {u['state']} - {u['pin']}</p>{rows_html}"
            f"<p class='muted'>{foot}</p><p class='muted'>{BANNER}</p>")
    return html_to_pdf(body)


def _kv(pairs: list[tuple[str, str]]) -> str:
    return "<table>" + "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in pairs) + "</table>"


def _txt(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf, filetype="pdf") as d:
        return "\n".join(p.get_text() for p in d)


def _photo(png: bytes, rng: random.Random, tilt: float) -> bytes:
    """Make a clean page look like a phone photo: tilted on a darker table, a little blur, noise and JPEG loss."""
    import io
    page = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = page.size
    bg = Image.new("RGB", (w + 160, h + 160), (92, 78, 66))
    bg.paste(page.rotate(tilt, expand=True, fillcolor=(92, 78, 66)).resize((w, h)), (80, 80))
    bg = bg.filter(ImageFilter.GaussianBlur(0.9))
    px = bg.load()
    for _ in range(bg.width * bg.height // 14):
        x, y = rng.randrange(bg.width), rng.randrange(bg.height)
        r, g, b = px[x, y]; n = rng.randint(-14, 14)
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    out = io.BytesIO(); bg.save(out, "JPEG", quality=62)
    return out.getvalue()


def _hand_page(title: str, lines: list[list[str]], rng: random.Random) -> tuple[bytes, str]:
    """A ruled cash-book page written in a handwriting font. Returns (jpeg, the text that was written)."""
    import io
    W, H = 1100, 1500
    img = Image.new("RGB", (W, H), (250, 244, 226)); dr = ImageDraw.Draw(img)
    for y in range(150, H - 40, 66):
        dr.line([(40, y), (W - 40, y)], fill=(170, 190, 220), width=2)
    dr.line([(150, 60), (150, H - 40)], fill=(205, 90, 90), width=3)
    dr.line([(820, 120), (820, H - 40)], fill=(205, 90, 90), width=2)
    big, small = ImageFont.truetype(INK, 46), ImageFont.truetype(INK, 36)
    dr.text((190, 50), title, font=big, fill=(25, 40, 110))
    dr.text((56, 118), "Date", font=small, fill=(25, 40, 110)); dr.text((200, 118), "Particulars", font=small, fill=(25, 40, 110))
    dr.text((640, 118), "Jama (in)", font=small, fill=(25, 40, 110)); dr.text((850, 118), "Naame (out)", font=small, fill=(25, 40, 110))
    written = [title, "Date Particulars Jama Naame"]
    for i, (d, part, jama, naame) in enumerate(lines):
        y = 160 + i * 66 + rng.randint(-3, 3)
        ink = (20 + rng.randint(0, 30), 30 + rng.randint(0, 30), 100 + rng.randint(0, 50))
        for x, s in ((56, d), (170, part[:30]), (655, jama), (860, naame)):
            if s:
                dr.text((x + rng.randint(-3, 3), y), s, font=small, fill=ink)
        written.append(" ".join(p for p in (d, part, jama, naame) if p))
    img = img.rotate(rng.uniform(-1.6, 1.6), expand=False, fillcolor=(250, 244, 226)).filter(ImageFilter.GaussianBlur(0.6))
    out = io.BytesIO(); img.save(out, "JPEG", quality=70)
    return out.getvalue(), "\n".join(written)


def _upi_shot(u: dict, party: str, rupees: int, when: date, credit: bool, utr: str) -> tuple[bytes, str]:
    import io
    img = Image.new("RGB", (720, 1280), (245, 245, 250)); dr = ImageDraw.Draw(img)
    f = lambda s, b=False: ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf" if b else "C:/Windows/Fonts/segoeui.ttf", s)  # noqa: E731
    dr.rectangle([0, 0, 720, 150], fill=(74, 40, 130))
    dr.text((40, 50), "UPI payment (synthetic screen)", font=f(34, True), fill="white")
    dr.ellipse([300, 220, 420, 340], fill=(32, 150, 84)); dr.text((338, 238), "OK", font=f(54, True), fill="white")
    verb = "Received" if credit else "Paid"
    dr.text((360, 380), f"Payment successful", font=f(36, True), fill=(32, 120, 70), anchor="mm")
    dr.text((360, 470), f"Rs {rupees:,}", font=f(80, True), fill=(30, 30, 40), anchor="mm")
    lines = [f"{verb} {'from' if credit else 'to'}: {party}", f"Date: {when:%d %b %Y}, 11:{(rupees % 50) + 10} AM", f"UTR: {utr}",
             f"Account: {u['bank']} XXXX{u['acct'][-4:]}", "Status: Completed"]
    for i, s in enumerate(lines):
        dr.text((60, 600 + i * 70), s, font=f(32), fill=(40, 40, 50))
    for k, part in enumerate(BANNER.split(" - ")):
        dr.text((60, 1180 + 30 * k), part, font=f(20), fill=(170, 40, 40))
    out = io.BytesIO(); img.save(out, "PNG")
    return out.getvalue(), "\n".join(["UPI payment successful", f"Rs {rupees}"] + lines)


# --------------------------------------------------------------------------------------------------------------- build
def build_unit(u: dict) -> dict:
    rng = random.Random(u["slug"])
    out = ROOT / u["slug"]
    if out.exists():
        shutil.rmtree(out)
    for sub in ("certificates", "bank", "invoices", "ledgers", "upi", "gst"):
        (out / sub).mkdir(parents=True)
    gst = gstin(u["code"], u["pan"])
    rows = make_books(u, rng)
    planted = plant_issues(u, rows)
    files: list[dict] = []

    def save(sub: str, name: str, data: bytes, kind: str, facts: dict, text: str | None = None) -> None:
        p = out / sub / name
        p.write_bytes(data)
        if text is not None:                                   # what OCR would read, kept beside an image for offline seeding
            p.with_suffix(p.suffix + ".txt").write_text(text, encoding="utf-8")
        files.append({"file": f"{sub}/{name}", "expect_kind": kind, "facts": facts, "has_text_layer": text is None and name.endswith(".pdf")})

    # certificates ------------------------------------------------------------------------------------------------
    since = date(2021, 4, 1) + timedelta(days=rng.randint(0, 600))
    save("certificates", "udyam_certificate.pdf", _page("UDYAM REGISTRATION CERTIFICATE", u, _kv([
        ("Udyam Registration Number", u["udyam"]), ("Name of Enterprise", u["name"]), ("Type of Enterprise", "Micro"),
        ("Major Activity", u["activity"].title()), ("Date of Incorporation", f"{since:%d/%m/%Y}"),
        ("Date of Udyam Registration", f"{since + timedelta(days=30):%d/%m/%Y}"), ("Social Category", "General (specimen)")]),
        "Registration certificate as per the format used by the Ministry of MSME (specimen layout)."), "udyam_certificate", {"udyam": u["udyam"]})
    save("certificates", "gst_registration_certificate.pdf", _page("REGISTRATION CERTIFICATE (FORM GST REG-06)", u, _kv([
        ("Registration Number (GSTIN)", gst), ("Legal Name", u["owner"]), ("Trade Name", u["name"]),
        ("Constitution of Business", "Proprietorship"), ("Date of Liability", f"{since:%d/%m/%Y}"), ("Type of Registration", "Regular"),
        ("Goods and Services Tax registration certificate", "Government of India (specimen)")])), "gst_certificate", {"gstin": gst})
    save("certificates", "pan_card_specimen.pdf", _page("INCOME TAX DEPARTMENT - PERMANENT ACCOUNT NUMBER CARD", u, _kv([
        ("Permanent Account Number", u["pan"]), ("Name", u["owner"]), ("Date of Birth", "01/01/1980 (specimen)")])),
        "id_proof", {"pan_masked": f"{u['pan'][:2]}XXX XXXX{u['pan'][-1]}"})
    save("certificates", "trade_licence.pdf", _page("TRADE LICENCE", u, _kv([
        ("Licence No.", f"TL/{u['city'][:3].upper()}/2026/{rng.randint(1000, 9999)}"), ("Business", u["kind"]),
        ("Owner", u["owner"]), ("Valid from", "01/04/2026"), ("Valid to", "31/03/2027"), ("Issued by", f"{u['city']} City Corporation (specimen)")])),
        "other", {})
    code, title = u["extra"]
    num = f"{rng.randint(10, 99)}{rng.randint(10**10, 10**11 - 1)}"[:14] if code == "fssai" else f"PT/{rng.randint(10**7, 10**8)}"
    save("certificates", f"{code}_certificate.pdf", _page(title.upper(), u, _kv([
        ("Registration / Licence No.", num), ("Business", u["kind"]), ("Owner", u["owner"]), ("Valid up to", "31/03/2027")])),
        "other", {"licence_no": num})

    # a month of cash entries by hand, for the handwritten pages -------------------------------------------------
    by_month: dict[str, list[dict]] = {}
    for r in rows:
        by_month.setdefault(r["date"][:7], []).append(r)
    hand_months = ["2026-08", "2026-09", "2026-10"]
    for hm in hand_months:
        sample = [r for r in by_month[hm] if r["category"] in ("sales", "purchases")][:13]
        lines = [[f"{date.fromisoformat(r['date']):%d/%m}", r["party"][:26], str(r["gross"] // 100) if r["direction"] == "in" else "",
                  str(r["gross"] // 100) if r["direction"] == "out" else ""] for r in sample]
        jpg, txt = _hand_page(f"Cash Book - {date.fromisoformat(hm + '-01'):%b %Y}", lines, rng)
        save("ledgers", f"handwritten_cashbook_{hm}.jpg", jpg, "other",
             {"month": hm, "rows": len(lines), "money_in_rupees": sum(r["gross"] for r in sample if r["direction"] == "in") // 100,
              "money_out_rupees": sum(r["gross"] for r in sample if r["direction"] == "out") // 100}, txt)

    # invoices: three sales, three purchases; two are photographed ------------------------------------------------
    last = [r for r in rows if r["date"] >= "2026-10-01"]
    sales = [r for r in last if r["direction"] == "in"][:3]
    buys = [r for r in last if r["direction"] == "out" and r["party_gstin"] and r["invoice"]][:3]
    for i, r in enumerate(sales + buys):
        sale = r["direction"] == "in"
        taxable, tax = split_tax(r["gross"], r["rate_bp"])
        qty = rng.randint(2, 40)
        seller, buyer = (u["name"], r["party"]) if sale else (r["party"], u["name"])
        seller_g = gst if sale else r["party_gstin"]
        inv_no = r["invoice"]
        html = (f"<div class='note'><b>{BANNER}</b></div><h1>TAX INVOICE</h1>"
                f"<p><b>{seller}</b><br>GSTIN: {seller_g}<br>Invoice No: {inv_no} &nbsp; Date: {date.fromisoformat(r['date']):%d/%m/%Y}</p>"
                f"<p><b>Bill To:</b> {buyer}{'' if not sale else ' (' + u['city'] + ')'}</p>"
                f"<table><tr><th>Description</th><th>HSN</th><th class='r'>Qty</th><th class='r'>Taxable value</th><th class='r'>GST %</th><th class='r'>GST</th></tr>"
                f"<tr><td>{u['kind'] if sale else u['unit_word'].title() + ' supplies'}</td><td>{u['hsn']}</td><td class='r'>{qty}</td>"
                f"<td class='r'>{inr(taxable)}</td><td class='r'>{(r['rate_bp'] or 0) / 100:g}</td><td class='r'>{inr(tax)}</td></tr></table>"
                f"<p><b>Grand Total: {inr(r['gross'])}</b></p><p class='muted'>Total payable includes GST. This is a computer generated test invoice.</p>")
        pdf = html_to_pdf(html)
        fact = {"invoice_no": inv_no, "gross_rupees": r["gross"] / 100, "taxable_rupees": taxable / 100, "gst_rupees": tax / 100,
                "party": r["party"], "direction_for_owner": "in" if sale else "out", "date": r["date"]}
        tag = "sales" if sale else "purchase"
        name = f"{tag}_{inv_no.replace('/', '-')}"
        if i in (1, 4):                                    # a photographed bill: needs OCR
            save("invoices", name + ".jpg", _photo(pdf_first_page_png(pdf, 110), rng, rng.uniform(-2.5, 2.5)), "invoice", fact, _txt(pdf))
        else:
            save("invoices", name + ".pdf", pdf, "invoice", fact)
        r["source"] = "bill_photo"

    # UPI: a statement for November and two payment screens ---------------------------------------------------------
    upi_rows = [r for r in rows if r["date"] >= "2026-11-01" and r["category"] in ("sales", "purchases")][:26]
    for r in upi_rows:
        r["source"] = "upi"
    tx = "".join(f"<tr><td>{date.fromisoformat(r['date']):%d %b %Y}</td><td>{'Received from' if r['direction'] == 'in' else 'Paid to'} {r['party']}</td>"
                 f"<td>T{rng.randint(10**17, 10**18 - 1)}</td><td>{'CREDIT' if r['direction'] == 'in' else 'DEBIT'}</td>"
                 f"<td class='r'>{inr(r['gross'])}</td></tr>" for r in upi_rows)
    save("upi", "phonepe_style_statement_nov2026.pdf", _page("UPI TRANSACTION HISTORY (PhonePe-style, synthetic)", u,
         f"<p>Period: 01 Nov 2026 to 30 Nov 2026 &nbsp; Account: {u['bank']} XXXX{u['acct'][-4:]}</p><table><tr><th>Date</th><th>Details</th>"
         f"<th>Transaction ID</th><th>Type</th><th class='r'>Amount</th></tr>{tx}</table>",
         f"{len(upi_rows)} transactions; credits {inr(sum(r['gross'] for r in upi_rows if r['direction'] == 'in'))}, "
         f"debits {inr(sum(r['gross'] for r in upi_rows if r['direction'] == 'out'))}."), "other",
         {"transactions": len(upi_rows), "credits_rupees": sum(r["gross"] for r in upi_rows if r["direction"] == "in") / 100,
          "debits_rupees": sum(r["gross"] for r in upi_rows if r["direction"] == "out") / 100})
    for k, r in enumerate((upi_rows[0], upi_rows[3])):
        png, txt = _upi_shot(u, r["party"], r["gross"] // 100, date.fromisoformat(r["date"]), r["direction"] == "in", str(rng.randint(10**11, 10**12 - 1)))
        save("upi", f"phonepe_style_screenshot_{k + 1}.png", png, "other", {"party": r["party"], "rupees": r["gross"] // 100}, txt)

    # bank statement for Oct-Nov ------------------------------------------------------------------------------------
    bk = [r for r in rows if r["date"] >= "2026-10-15"][:34]
    bal = 85_000_00
    lines = []
    for r in bk:
        bal += r["gross"] if r["direction"] == "in" else -r["gross"]
        lines.append(f"<tr><td>{date.fromisoformat(r['date']):%d/%m/%Y}</td><td>{'UPI/CR' if r['direction'] == 'in' else 'UPI/DR'}/{r['party'][:24]}</td>"
                     f"<td class='r'>{inr(r['gross']) if r['direction'] == 'out' else ''}</td><td class='r'>{inr(r['gross']) if r['direction'] == 'in' else ''}</td>"
                     f"<td class='r'>{inr(bal)}</td></tr>")
    save("bank", "bank_account_statement_oct_nov_2026.pdf", _page("ACCOUNT STATEMENT", u,
         f"<p>{u['bank']} (test bank) &nbsp; A/c XXXX{u['acct'][-4:]} &nbsp; IFSC {u['ifsc']}<br>Opening balance {inr(85_000_00)} &nbsp; Closing balance {inr(bal)}</p>"
         f"<table><tr><th>Date</th><th>Narration</th><th class='r'>Debit</th><th class='r'>Credit</th><th class='r'>Balance</th></tr>{''.join(lines)}</table>"),
         "bank_statement", {"ifsc": u["ifsc"], "closing_balance_rupees": bal / 100})

    # GSTR-3B acknowledgement for October (computed from the same books) ------------------------------------------
    octo = [r for r in rows if r["date"].startswith("2026-10")]
    out_t = [split_tax(r["gross"], r["rate_bp"]) for r in octo if r["direction"] == "in"]
    in_t = [split_tax(r["gross"], r["rate_bp"]) for r in octo if r["direction"] == "out" and r["party_gstin"] and r["invoice"]]
    otax, itc = sum(t for _, t in out_t), sum(t for _, t in in_t)
    save("gst", "gstr3b_acknowledgement_oct2026.pdf", _page("FORM GSTR-3B - ACKNOWLEDGEMENT", u, _kv([
        ("GSTIN", gst), ("Return period", "October 2026"), ("ARN", f"AA29{rng.randint(10**9, 10**10 - 1)}K"),
        ("Outward taxable value", inr(sum(b for b, _ in out_t))), ("Tax on outward supplies", inr(otax)),
        ("Input tax credit claimed", inr(itc)), ("Tax payable in cash", inr(max(otax - itc, 0)))])), "other",
        {"period": "2026-10", "outward_tax_rupees": otax / 100, "itc_rupees": itc / 100})

    # books and manifest --------------------------------------------------------------------------------------------
    total_in = sum(r["gross"] for r in rows if r["direction"] == "in"); total_out = sum(r["gross"] for r in rows if r["direction"] == "out")
    (out / "books.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    manifest = {"unit": u["name"], "slug": u["slug"], "owner": u["owner"], "gstin": gst, "udyam": u["udyam"], "pan_synthetic": u["pan"],
                "browser_id": f"synthetic-msme-{u['slug']}", "entries": len(rows), "books_period": "2025-12 to 2026-11",
                "money_in_rupees": total_in / 100, "money_out_rupees": total_out / 100, "planted_issues": planted,
                "documents": len(files), "files": files, "synthetic": True, "note": BANNER}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    total = 0
    for unit in UNITS:
        m = build_unit(unit)
        total += m["documents"]
        print(f"{m['unit']:<34} {m['documents']:>2} documents, {m['entries']} ledger entries, in Rs {m['money_in_rupees']:,.0f}, out Rs {m['money_out_rupees']:,.0f}")
    print("total documents:", total)
