"""
Generate a realistic *synthetic* test corpus for SaralcreditAI.

Creates 5 fake MSMEs and 5 fake lenders under test_fixtures/, each with a full
document folder: images (the bulk), certificates, PDFs, CSVs and a JSON profile.

Everything here is invented. No real business, person or financial institution is
represented, and every artifact is stamped SYNTHETIC so it can never be mistaken
for a genuine record. Run:  python scripts/make_test_fixtures.py
"""
from __future__ import annotations

import csv
import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas

random.seed(20261212)                       # reproducible corpus
ROOT = Path(__file__).resolve().parents[1] / "test_fixtures"
STAMP = "SYNTHETIC DEMO DATA - NOT A REAL BUSINESS OR INSTITUTION"

# ---------------------------------------------------------------- fonts
def _font(size: int, bold: bool = False):
    for p in (r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
              else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()

# ---------------------------------------------------------------- image helpers
def _grain(img: Image.Image, amount: int = 9) -> Image.Image:
    """A little sensor noise so renders read as photographs, not screenshots."""
    px = img.load()
    w, h = img.size
    for _ in range((w * h) // 18):
        x, y = random.randrange(w), random.randrange(h)
        r, g, b = px[x, y][:3]
        d = random.randint(-amount, amount)
        px[x, y] = (max(0, min(255, r + d)), max(0, min(255, g + d)), max(0, min(255, b + d)))
    return img


def _vignette(img: Image.Image) -> Image.Image:
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([-w * 0.25, -h * 0.25, w * 1.25, h * 1.25], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(w * 0.12))
    dark = Image.new("RGB", (w, h), (0, 0, 0))
    return Image.composite(img, dark, mask)


def _stamp(d: ImageDraw.ImageDraw, w: int, h: int, text: str = STAMP):
    f = _font(max(11, w // 62))
    tw = d.textlength(text, font=f)
    d.rectangle([0, h - int(h * 0.055), w, h], fill=(18, 18, 18))
    d.text(((w - tw) / 2, h - int(h * 0.046)), text, font=f, fill=(255, 196, 60))


def _bg(w: int, h: int, top: tuple, bot: tuple) -> Image.Image:
    img = Image.new("RGB", (w, h), top)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)],
               fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    return img


def shopfront(path: Path, name: str, trade: str, palette: tuple):
    """A photo-like shopfront: signboard, shutter, street."""
    w, h = 1280, 860
    img = _bg(w, h, (188, 206, 214), (150, 170, 180))          # sky
    d = ImageDraw.Draw(img)
    d.rectangle([0, int(h * 0.62), w, h], fill=(122, 118, 112))  # street
    d.rectangle([60, int(h * 0.16), w - 60, int(h * 0.66)], fill=palette[0])   # building
    d.rectangle([90, int(h * 0.20), w - 90, int(h * 0.34)], fill=palette[1])   # signboard
    f1, f2 = _font(60, True), _font(28)
    d.text((120, int(h * 0.225)), name[:26], font=f1, fill=(255, 255, 255))
    d.text((122, int(h * 0.295)), trade.upper(), font=f2, fill=(238, 232, 214))
    # shutter slats + doorway
    d.rectangle([150, int(h * 0.38), w - 150, int(h * 0.64)], fill=(176, 180, 182))
    for y in range(int(h * 0.38), int(h * 0.64), 14):
        d.line([(150, y), (w - 150, y)], fill=(150, 154, 158), width=3)
    d.rectangle([int(w * 0.44), int(h * 0.44), int(w * 0.56), int(h * 0.64)], fill=(58, 52, 46))
    _grain(img)
    img = _vignette(img)
    _stamp(ImageDraw.Draw(img), w, h)
    img.save(path, quality=86)


def interior(path: Path, name: str, caption: str, palette: tuple):
    w, h = 1280, 860
    img = _bg(w, h, (236, 228, 214), (196, 184, 166))
    d = ImageDraw.Draw(img)
    d.rectangle([0, int(h * 0.70), w, h], fill=(142, 118, 92))      # floor
    # work table + stock blocks
    d.rectangle([120, int(h * 0.46), w - 120, int(h * 0.72)], fill=palette[0])
    for i in range(7):
        x = 150 + i * 150
        hh = random.randint(70, 180)
        d.rectangle([x, int(h * 0.46) - hh, x + 110, int(h * 0.46)],
                    fill=tuple(max(0, c - random.randint(0, 46)) for c in palette[1]))
    d.text((60, 50), caption, font=_font(34, True), fill=(52, 44, 36))
    d.text((60, 96), name, font=_font(24), fill=(96, 84, 72))
    _grain(img)
    img = _vignette(img)
    _stamp(ImageDraw.Draw(img), w, h)
    img.save(path, quality=86)


def product_shot(path: Path, label: str, palette: tuple, i: int):
    w, h = 900, 900
    img = _bg(w, h, (248, 244, 236), (222, 214, 200))
    d = ImageDraw.Draw(img)
    cx, cy = w // 2, int(h * 0.52)
    d.ellipse([cx - 290, cy + 170, cx + 290, cy + 250], fill=(206, 198, 184))   # shadow
    if i % 3 == 0:
        d.rectangle([cx - 200, cy - 190, cx + 200, cy + 190], fill=palette[0])
        d.rectangle([cx - 150, cy - 140, cx + 150, cy + 140], outline=palette[1], width=10)
    elif i % 3 == 1:
        d.ellipse([cx - 210, cy - 200, cx + 210, cy + 200], fill=palette[1])
        d.ellipse([cx - 110, cy - 100, cx + 110, cy + 100], fill=palette[0])
    else:
        for k in range(5):
            d.rectangle([cx - 210 + k * 18, cy - 180 + k * 22, cx + 210 - k * 18, cy + 190],
                        fill=tuple(max(0, c - k * 16) for c in palette[0]))
    d.text((40, 40), label, font=_font(34, True), fill=(60, 52, 44))
    _grain(img, 6)
    _stamp(ImageDraw.Draw(img), w, h)
    img.save(path, quality=88)


def bill_photo(path: Path, biz: str, gstin: str, inv: str, date: str, rows: list, base: int, gst: int):
    """A photographed supplier invoice, slightly rotated like a phone capture."""
    w, h = 1000, 1340
    img = Image.new("RGB", (w, h), (252, 250, 244))
    d = ImageDraw.Draw(img)
    fb, fm, fs = _font(40, True), _font(26), _font(22)
    d.rectangle([0, 0, w, 130], fill=(22, 74, 72))
    d.text((44, 34), "TAX INVOICE", font=fb, fill=(255, 255, 255))
    d.text((44, 86), "SYNTHETIC - demo document", font=fs, fill=(170, 220, 214))
    y = 170
    for k, v in (("Supplier", "Supplier Co (synthetic)"), ("Buyer", biz),
                 ("GSTIN", gstin), ("Invoice No", inv), ("Date", date)):
        d.text((44, y), f"{k}", font=fs, fill=(130, 126, 118))
        d.text((300, y), f"{v}", font=fm, fill=(28, 28, 28)); y += 48
    y += 14
    d.line([(44, y), (w - 44, y)], fill=(206, 200, 190), width=2); y += 22
    d.text((44, y), "Description", font=fs, fill=(130, 126, 118))
    d.text((560, y), "Qty", font=fs, fill=(130, 126, 118))
    d.text((680, y), "Rate", font=fs, fill=(130, 126, 118))
    d.text((830, y), "Amount", font=fs, fill=(130, 126, 118)); y += 40
    for desc, qty, rate in rows:
        d.text((44, y), desc, font=fm, fill=(28, 28, 28))
        d.text((560, y), str(qty), font=fm, fill=(28, 28, 28))
        d.text((680, y), f"Rs.{rate}", font=fm, fill=(28, 28, 28))
        d.text((830, y), f"Rs.{qty * rate:,}", font=fm, fill=(28, 28, 28)); y += 44
    y += 16
    d.line([(560, y), (w - 44, y)], fill=(206, 200, 190), width=2); y += 20
    for k, v in (("Taxable value", base), ("GST @18%", gst), ("Total", base + gst)):
        d.text((560, y), k, font=fm, fill=(80, 76, 70))
        d.text((830, y), f"Rs.{v:,}", font=_font(26, True), fill=(20, 20, 20)); y += 46
    d.text((44, h - 150), "Computer-generated synthetic invoice.", font=fs, fill=(140, 136, 128))
    _stamp(d, w, h)
    img = img.rotate(random.uniform(-2.2, 2.2), expand=True, fillcolor=(228, 224, 216))
    img = _grain(img, 7)
    img.save(path, quality=84)


def certificate_img(path: Path, title: str, holder: str, number: str, issuer: str, accent: tuple):
    """A certificate rendered as an image (what an owner actually photographs)."""
    w, h = 1400, 990
    img = _bg(w, h, (255, 253, 247), (244, 238, 224))
    d = ImageDraw.Draw(img)
    d.rectangle([24, 24, w - 24, h - 24], outline=accent, width=8)
    d.rectangle([44, 44, w - 44, h - 44], outline=(214, 196, 150), width=2)
    d.rectangle([0, 0, w, 20], fill=accent)
    d.text((70, 92), "GOVERNMENT OF INDIA (SIMULATED)", font=_font(24, True), fill=(150, 120, 50))
    d.text((70, 140), title, font=_font(58, True), fill=accent)
    y = 260
    for k, v in (("Issued to", holder), ("Registration No", number),
                 ("Issuing authority", issuer), ("Valid from", "01-04-2026"),
                 ("Status", "ACTIVE")):
        d.text((70, y), k, font=_font(24), fill=(130, 124, 112))
        d.text((460, y), v, font=_font(30, True), fill=(34, 34, 34)); y += 66
    # seal
    cx, cy = w - 220, h - 300
    d.ellipse([cx - 95, cy - 95, cx + 95, cy + 95], outline=accent, width=6)
    d.ellipse([cx - 72, cy - 72, cx + 72, cy + 72], outline=accent, width=2)
    d.text((cx - 54, cy - 16), "SIMULATED", font=_font(20, True), fill=accent)
    # fake QR-ish block (visual only)
    bx, by = 76, h - 300
    for r in range(11):
        for c in range(11):
            if (r * 7 + c * 3 + (r * c) % 5) % 3 == 0:
                d.rectangle([bx + c * 15, by + r * 15, bx + c * 15 + 13, by + r * 15 + 13], fill=(30, 30, 30))
    d.text((bx, by + 180), "Scan code is decorative only", font=_font(18), fill=(150, 144, 132))
    _stamp(d, w, h)
    img.save(path)


# ---------------------------------------------------------------- PDF helper
def make_pdf(path: Path, title: str, subtitle: str, sections: list, accent=(0.04, 0.33, 0.32)):
    c = pdfcanvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    c.setFillColorRGB(*accent)
    c.rect(0, H - 34 * mm, W, 34 * mm, stroke=0, fill=1)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 20); c.drawString(18 * mm, H - 18 * mm, title)
    c.setFont("Helvetica", 10); c.drawString(18 * mm, H - 26 * mm, subtitle)
    y = H - 48 * mm
    for head, lines in sections:
        if y < 40 * mm:
            c.showPage(); y = H - 25 * mm
        c.setFillColorRGB(*accent); c.setFont("Helvetica-Bold", 12)
        c.drawString(18 * mm, y, head); y -= 7 * mm
        c.setFillColorRGB(0.1, 0.1, 0.1); c.setFont("Helvetica", 10)
        for ln in lines:
            if y < 25 * mm:
                c.showPage(); y = H - 25 * mm
            c.drawString(22 * mm, y, ln[:105]); y -= 5.6 * mm
        y -= 5 * mm
    c.setFillColorRGB(0.45, 0.42, 0.38); c.setFont("Helvetica-Oblique", 8)
    c.drawString(18 * mm, 12 * mm, STAMP)
    c.save()


def write_csv(path: Path, header: list, rows: list):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(rows)


# ---------------------------------------------------------------- the cast
MSMES = [
    dict(fid="KA-BLR-0412", owner="Kavitha Tailoring", person="Kavitha R.", trade="Tailoring",
         area="Chickpet", district="Bengaluru", udyam="UDYAM-KR-03-0012345", pan="ABCDE1234F",
         gstin="29ABCDE1234F1ZW", need=300000, need_for="working capital", inflow=184000,
         margin=22, emi=6200, score=742, pal=((28, 92, 112), (214, 142, 40)),
         products=["Blouse set", "School uniform", "Saree fall & pico"]),
    dict(fid="KA-BLR-0388", owner="Ravi Provisions", person="Ravi K.", trade="Kirana store",
         area="Yelahanka", district="Bengaluru", udyam="UDYAM-KR-03-0022345", pan="CDEFG5678G",
         gstin="29CDEFG5678G1ZS", need=500000, need_for="inventory + cold storage", inflow=410000,
         margin=11, emi=0, score=701, pal=((126, 54, 38), (232, 178, 62)),
         products=["Rice 25kg", "Cooking oil tin", "Packaged staples"]),
    dict(fid="KA-BLR-0401", owner="Meena Chaats", person="Meena S.", trade="Food cart",
         area="Jayanagar", district="Bengaluru", udyam="UDYAM-KR-03-0032345", pan="EFGHI9012H",
         gstin="29EFGHI9012H1ZS", need=90000, need_for="equipment", inflow=96000,
         margin=31, emi=0, score=None, pal=((164, 62, 40), (246, 196, 72)),
         products=["Chaat counter", "Steel griddle", "Serving ware"]),
    dict(fid="KA-BLR-0377", owner="Anand Woodworks", person="Anand P.", trade="Carpentry",
         area="Peenya", district="Bengaluru", udyam="UDYAM-KR-03-0042345", pan="GHIJK3456J",
         gstin="29GHIJK3456J1Z4", need=800000, need_for="machinery", inflow=620000,
         margin=18, emi=14500, score=718, pal=((92, 62, 34), (198, 150, 76)),
         products=["Office desk", "Ply wardrobe", "Door frame"]),
    dict(fid="KA-MYS-0520", owner="Saraswati Handlooms", person="Saraswati D.", trade="Handloom",
         area="Nazarbad", district="Mysuru", udyam="UDYAM-KR-09-0052345", pan="IJKLM7890K",
         gstin="29IJKLM7890K1Z9", need=250000, need_for="yarn + loom repair", inflow=152000,
         margin=26, emi=3100, score=688, pal=((46, 86, 64), (206, 160, 70)),
         products=["Silk saree", "Cotton stole", "Dhoti set"]),
]

BANKS = [
    dict(bid="BNK-HMP-01", name="Hampi Commercial Bank", kind="Scheduled commercial bank (fictional)",
         appetite="1-10L", trades="tailoring, kirana, services", rate="11.5-14.0%",
         ticket_min=100000, ticket_max=1000000, turnaround="7 working days", pal=(26, 78, 96)),
    dict(bid="BNK-SHY-02", name="Sahyadri Co-operative Bank", kind="Urban co-operative bank (fictional)",
         appetite="<1L", trades="food, street vending, micro-retail", rate="13.0-16.5%",
         ticket_min=25000, ticket_max=200000, turnaround="4 working days", pal=(112, 58, 44)),
    dict(bid="BNK-NIL-03", name="Nilgiri Small Finance Bank", kind="Small finance bank (fictional)",
         appetite="1-10L", trades="manufacturing, carpentry, handloom", rate="12.0-15.0%",
         ticket_min=100000, ticket_max=2500000, turnaround="10 working days", pal=(40, 86, 62)),
    dict(bid="BNK-KDM-04", name="Kadamba Gramin Bank", kind="Regional rural bank (fictional)",
         appetite="<1L", trades="handloom, agri-allied, rural retail", rate="10.5-13.5%",
         ticket_min=20000, ticket_max=500000, turnaround="12 working days", pal=(74, 72, 120)),
    dict(bid="BNK-VAY-05", name="Vaayu Capital NBFC", kind="Non-banking finance company (fictional)",
         appetite="1-10L", trades="any trade with 12m AA history", rate="15.0-19.0%",
         ticket_min=50000, ticket_max=1500000, turnaround="2 working days", pal=(120, 60, 96)),
]

MONTHS = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06",
          "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]


def build_msme(m: dict) -> dict:
    slug = m["owner"].lower().replace(" ", "_").replace("'", "")
    base = ROOT / "msmes" / f"{m['fid']}_{slug}"
    for sub in ("images", "images/bills", "certificates", "documents", "data"):
        (base / sub).mkdir(parents=True, exist_ok=True)

    # ---- images (the bulk of the folder) ----
    shopfront(base / "images" / "01_shopfront.jpg", m["owner"], m["trade"], m["pal"])
    interior(base / "images" / "02_workspace.jpg", m["owner"], "Workspace", m["pal"])
    interior(base / "images" / "03_stock.jpg", m["owner"], "Stock on hand", m["pal"])
    for i, p in enumerate(m["products"]):
        product_shot(base / "images" / f"0{4+i}_product_{i+1}.jpg", p, m["pal"], i)

    bills = []
    for i in range(4):
        inv = f"{m['fid'].split('-')[-1]}-INV-{1001 + i}"
        qty, rate = random.choice([(100, 100), (50, 200), (80, 125), (40, 250)])
        bse = qty * rate
        gst = round(bse * 0.18)
        bill_photo(base / "images" / "bills" / f"{inv}.jpg", m["owner"], m["gstin"], inv,
                   f"0{i+3}-10-2026", [(f"{m['products'][i % len(m['products'])]} stock", qty, rate)], bse, gst)
        bills.append((inv, f"0{i+3}-10-2026", bse, gst, bse + gst))

    # ---- certificates (images + PDF) ----
    certificate_img(base / "certificates" / "udyam_registration.png", "UDYAM REGISTRATION",
                    m["owner"], m["udyam"], "Ministry of MSME (simulated)", (16, 86, 84))
    certificate_img(base / "certificates" / "gst_registration.png", "GST REGISTRATION",
                    m["owner"], m["gstin"], "GST Network (simulated)", (124, 78, 16))
    certificate_img(base / "certificates" / "shop_establishment.png", "SHOP & ESTABLISHMENT",
                    m["owner"], f"SE/{m['district'][:3].upper()}/{m['fid'][-4:]}",
                    "Dept. of Labour (simulated)", (86, 40, 96))
    make_pdf(base / "certificates" / "udyam_certificate.pdf", "Udyam Registration Certificate",
             f"{m['owner']} - simulated record",
             [("Registration", [f"Udyam number : {m['udyam']}", f"Enterprise    : {m['owner']}",
                                f"Type          : Micro enterprise",
                                f"Activity      : {m['trade']}",
                                f"Location      : {m['area']}, {m['district']}"]),
              ("Declaration", ["This is a simulated certificate generated for product testing.",
                               "It confers no legal status and represents no real enterprise."])])

    # ---- documents ----
    make_pdf(base / "documents" / "business_profile.pdf", "Business Profile",
             f"{m['owner']} - {m['fid']}",
             [("Promoter", [f"Proprietor : {m['person']}", f"Trade      : {m['trade']}",
                            f"Location   : {m['area']}, {m['district']}", "Vintage    : 6 years"]),
              ("Operations", [f"Average monthly inflow : Rs.{m['inflow']:,}",
                              f"Average margin         : {m['margin']}%",
                              f"Existing EMI           : Rs.{m['emi']:,}/month" if m["emi"] else
                              "Existing EMI           : none",
                              f"Credit bureau score    : {m['score'] or 'thin file - no score'}"]),
              ("Ask", [f"Amount : Rs.{m['need']:,}", f"Purpose: {m['need_for']}"])])
    make_pdf(base / "documents" / "bank_dossier.pdf", "Bank Dossier (sealed file)",
             f"{m['owner']} - every figure shows its source",
             [("Authoritative sources", ["Udyam registration        VERIFIED",
                                         "PAN + GSTIN               VERIFIED",
                                         "Bank statement (AA)       VERIFIED",
                                         f"Credit bureau             {'VERIFIED' if m['score'] else 'THIN FILE'}"]),
              ("Key figures", [f"Avg monthly inflow  Rs.{m['inflow']:,}   COMPUTED",
                               f"Avg monthly margin  {m['margin']}%            COMPUTED",
                               "GST filed, last 4q  On time        FROM DOCUMENT",
                               f"Existing EMIs       Rs.{m['emi']:,}         FROM DOCUMENT"]),
              ("Process note", ["SaralcreditAI certifies the process, not the credit decision.",
                                "Underwriting remains with the lender."])])
    make_pdf(base / "documents" / "detailed_project_report.pdf", "Detailed Project Report",
             f"{m['owner']} - Rs.{m['need']:,} for {m['need_for']}",
             [("Use of funds", [f"Total ask            Rs.{m['need']:,}",
                                f"Equipment / stock    Rs.{int(m['need']*0.7):,}",
                                f"Working capital      Rs.{int(m['need']*0.3):,}"]),
              ("Projections", [f"Year 1 revenue  Rs.{m['inflow']*12:,}",
                               f"Year 2 revenue  Rs.{int(m['inflow']*12*1.18):,}",
                               f"Year 3 revenue  Rs.{int(m['inflow']*12*1.35):,}",
                               f"Steady margin   {m['margin']}%"]),
              ("Repayment", [f"Proposed tenure 36 months",
                             f"Indicative EMI  Rs.{int(m['need']/36*1.12):,}/month",
                             "Coverage from existing surplus, before growth."])])
    make_pdf(base / "documents" / "loan_application.pdf", "Loan Application (pre-filled)",
             f"{m['owner']} - built from consented data",
             [("Applicant", [f"Name   : {m['person']}", f"Firm   : {m['owner']}",
                             f"PAN    : {m['pan']}", f"GSTIN  : {m['gstin']}"]),
              ("Facility sought", [f"Amount : Rs.{m['need']:,}", f"Purpose: {m['need_for']}",
                                   "Security: nil - collateral-free scheme sought"]),
              ("Consent", ["Owner consented to share this file with lenders on the marketplace.",
                           "Consent is time-boxed and revocable."])])

    # ---- data ----
    led, sales, gstrows, stmt = [], [], [], []
    bal = 48000
    for i, mo in enumerate(MONTHS):
        inflow = int(m["inflow"] * random.uniform(0.86, 1.16))
        cogs = int(inflow * (1 - m["margin"] / 100) * random.uniform(0.95, 1.05))
        led.append([mo, inflow, cogs, inflow - cogs, round((inflow - cogs) / inflow * 100, 1)])
        for k in range(3):
            sales.append([f"{mo}-{8+k*9:02d}", f"TXN{i:02d}{k}", random.choice(m["products"]),
                          random.randint(1, 6), random.randint(250, 3200), random.choice(["cash", "upi", "card"])])
        gstrows.append([mo, "GSTR-3B", f"{mo}-20", "FILED", "On time", int(inflow * 0.05)])
        bal += (inflow - cogs) - m["emi"]
        stmt.append([f"{mo}-28", "Net business activity", inflow, cogs + m["emi"], bal])
    write_csv(base / "data" / "ledger_monthly.csv",
              ["month", "inflow_inr", "cogs_inr", "gross_profit_inr", "margin_pct"], led)
    write_csv(base / "data" / "sales_transactions.csv",
              ["date", "txn_id", "item", "qty", "amount_inr", "mode"], sales)
    write_csv(base / "data" / "gst_filings.csv",
              ["period", "return_type", "filed_on", "status", "timeliness", "tax_paid_inr"], gstrows)
    write_csv(base / "data" / "bank_statement_aa.csv",
              ["date", "narration", "credit_inr", "debit_inr", "balance_inr"], stmt)
    write_csv(base / "data" / "bills_index.csv",
              ["invoice_no", "date", "taxable_inr", "gst_inr", "total_inr"], bills)

    profile = dict(
        file_id=m["fid"], owner=m["owner"], proprietor=m["person"], trade=m["trade"],
        area=m["area"], district=m["district"], synthetic=True,
        identity=dict(udyam=m["udyam"], pan=m["pan"], gstin=m["gstin"]),
        ask=dict(amount_inr=m["need"], purpose=m["need_for"]),
        financials=dict(avg_monthly_inflow_inr=m["inflow"], avg_margin_pct=m["margin"],
                        existing_emi_inr=m["emi"], bureau_score=m["score"]),
        notice=STAMP,
    )
    (base / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    n = sum(1 for _ in base.rglob("*") if _.is_file())
    return {"path": base, "files": n}


def build_bank(b: dict) -> dict:
    slug = b["name"].lower().replace(" ", "_")
    base = ROOT / "banks" / f"{b['bid']}_{slug}"
    for sub in ("images", "documents", "data"):
        (base / sub).mkdir(parents=True, exist_ok=True)

    shopfront(base / "images" / "01_branch.jpg", b["name"], b["kind"].split("(")[0].strip(), (b["pal"], (220, 200, 150)))
    interior(base / "images" / "02_branch_desk.jpg", b["name"], "Credit desk", (b["pal"], (200, 190, 175)))
    certificate_img(base / "images" / "03_licence.png", "BANKING LICENCE",
                    b["name"], b["bid"], "Reserve Bank (simulated)", b["pal"])
    certificate_img(base / "images" / "04_empanelment.png", "MSME EMPANELMENT",
                    b["name"], f"EMP/{b['bid']}", "SaralcreditAI marketplace (simulated)", (16, 86, 84))

    make_pdf(base / "documents" / "credit_policy.pdf", "MSME Credit Policy",
             f"{b['name']} - {b['kind']}",
             [("Appetite", [f"Preferred ticket band : {b['appetite']}",
                            f"Ticket range          : Rs.{b['ticket_min']:,} - Rs.{b['ticket_max']:,}",
                            f"Preferred trades      : {b['trades']}",
                            f"Indicative rate       : {b['rate']}",
                            f"Turnaround            : {b['turnaround']}"]),
              ("Minimum file standard", ["Udyam registration verified",
                                         "PAN and GSTIN checksum-valid",
                                         "12 months bank statement via Account Aggregator",
                                         "GST filed on time for the last 4 quarters",
                                         "Bureau score 650+ OR a guarantee scheme"]),
              ("Note", ["Fictional policy for product testing. Not a real credit policy."])],
             accent=tuple(c / 255 for c in b["pal"]))
    make_pdf(base / "documents" / "sanction_letter_template.pdf", "Sanction Letter (template)",
             f"{b['name']} - template only",
             [("Facility", ["Borrower  : <borrower>", "Amount    : Rs.<amount>",
                            "Tenure    : <months> months", f"Rate      : {b['rate']}",
                            "Security  : as per scheme"]),
              ("Conditions", ["Disbursal against verified end-use.",
                              "Owner consent on file via the marketplace.",
                              "Template is simulated and non-binding."])],
             accent=tuple(c / 255 for c in b["pal"]))

    write_csv(base / "data" / "lending_criteria.csv",
              ["criterion", "value"],
              [["ticket_min_inr", b["ticket_min"]], ["ticket_max_inr", b["ticket_max"]],
               ["preferred_band", b["appetite"]], ["preferred_trades", b["trades"]],
               ["rate_band", b["rate"]], ["min_bureau_score", 650],
               ["requires_gst_on_time", "yes"], ["turnaround", b["turnaround"]]])
    write_csv(base / "data" / "rate_card.csv", ["tenure_months", "rate_pct", "processing_fee_pct"],
              [[12, 12.5, 1.0], [24, 13.25, 1.0], [36, 14.0, 1.25], [60, 15.0, 1.5]])
    port = []
    for i in range(12):
        port.append([f"LN-{b['bid'][-2:]}-{200+i}", random.choice([t.strip() for t in b["trades"].split(",")]),
                     random.randrange(b["ticket_min"], b["ticket_max"], 25000),
                     random.choice(["current", "current", "current", "watch", "npa"]),
                     random.choice(MONTHS)])
    write_csv(base / "data" / "portfolio_sample.csv",
              ["loan_id", "trade", "sanctioned_inr", "status", "disbursed_month"], port)

    (base / "profile.json").write_text(json.dumps(dict(
        bank_id=b["bid"], name=b["name"], kind=b["kind"], synthetic=True, fictional_institution=True,
        appetite=dict(band=b["appetite"], ticket_min_inr=b["ticket_min"], ticket_max_inr=b["ticket_max"],
                      trades=[t.strip() for t in b["trades"].split(",")], rate_band=b["rate"],
                      turnaround=b["turnaround"], min_bureau_score=650),
        notice=STAMP), indent=2), encoding="utf-8")
    n = sum(1 for _ in base.rglob("*") if _.is_file())
    return {"path": base, "files": n}


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    tot = 0
    print("MSMEs")
    for m in MSMES:
        r = build_msme(m); tot += r["files"]
        print(f"  {m['fid']:<12} {m['owner']:<22} {r['files']:>3} files  {r['path'].name}")
    print("Banks")
    for b in BANKS:
        r = build_bank(b); tot += r["files"]
        print(f"  {b['bid']:<12} {b['name']:<30} {r['files']:>3} files  {r['path'].name}")
    (ROOT / "README.md").write_text(
        "# SaralcreditAI test fixtures\n\n"
        f"{STAMP}\n\n"
        "5 fictional MSMEs (`msmes/`) and 5 fictional lenders (`banks/`), generated by\n"
        "`scripts/make_test_fixtures.py` (seeded, so re-running reproduces the corpus).\n\n"
        "Trade/shop/branch images are REAL, freely-licensed photographs from Wikimedia\n"
        "Commons (fetched by `scripts/fetch_real_photos.py`), credited in each folder's\n"
        "`CREDITS.md`; they are generic stock illustrating the trade, not the named business.\n"
        "Certificates, bills, ledgers and PDFs are synthetic (real records can't be used).\n\n"
        "Each MSME folder holds:\n"
        "- `images/` real photographs of the trade (shop, workspace, products)\n"
        "- `images/bills/` photographed supplier invoices (arithmetically consistent, 18% GST)\n"
        "- `certificates/` Udyam, GST and Shop & Establishment as images, plus a PDF certificate\n"
        "- `documents/` business profile, bank dossier, DPR and pre-filled loan application (PDF)\n"
        "- `data/` monthly ledger, sales transactions, GST filings, AA bank statement, bills index (CSV)\n"
        "- `profile.json` the machine-readable summary\n\n"
        "Each bank folder holds branch/licence images, a credit policy and sanction-letter\n"
        "template (PDF), and lending criteria, rate card and a sample portfolio (CSV).\n\n"
        "No real business, person or financial institution is represented. Every artifact is\n"
        "stamped synthetic; certificates are explicitly marked SIMULATED and confer nothing.\n",
        encoding="utf-8")
    print(f"\nTotal files: {tot}  ->  {ROOT}")


if __name__ == "__main__":
    main()
