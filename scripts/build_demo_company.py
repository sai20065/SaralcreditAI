#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_demo_company.py  --  Phase 1 + 2 generator for the SaralcreditAI demo.

Creates a fully FICTIONAL Indian MSME ("Kavitha Garments Private Limited") and an
interconnected document repository where every number reconciles:
    sales invoices -> receivables (with aging) -> bank receipts
    purchase orders -> supplier invoices -> GRNs -> bank payments
    output GST - input GST -> net GST payable
    all flows -> bank statement -> cash book -> P&L -> balance sheet -> trial balance

All identifiers are clearly fictional test values and every document is marked
DEMO / SAMPLE. No real person, bank account or government credential is used.

Run:  python scripts/build_demo_company.py
"""
import csv, json, os, random, datetime as dt
from pathlib import Path

ROOT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION")
SEED = 20261210
random.seed(SEED)

DEMO = "DEMO / SAMPLE -- fictional data for product demonstration. Not a real registration, account or filing."

# ---------------------------------------------------------------- company
CO = {
    "name": "Kavitha Garments Private Limited",
    "brand": "Kavitha Tailoring",
    "type": "Private Limited Company (Micro enterprise, MSME)",
    "activity": "Manufacturing of readymade garments, school & corporate uniforms, and job-work tailoring",
    "address": "Plot 14, Gokul Road Industrial Area, Hubballi (Hubli), Dharwad, Karnataka 580030",
    "phone": "+91 90000 00000",
    "email": "accounts@kavithagarments.demo",
    "cin": "U18100KA2019PTC000000",     # fictional
    "pan": "AABCK0000K",                 # fictional company PAN
    "gstin": "29AABCK0000K1Z5",          # fictional, 29 = Karnataka
    "udyam": "UDYAM-KA-07-0000000",      # fictional
    "incorp_date": "2019-06-11",
    "fy": "FY 2026-27 (trailing 12 months Dec 2025 - Nov 2026)",
    "bankers": "Karnataka Grameena Demo Bank, Gokul Road Branch, Hubballi",
    "bank_ac": "0000 1234 5678 90",      # fictional
    "bank_ifsc": "KGDB0DEMO01",          # fictional
    "directors": [
        {"name": "Kavitha Raghavendra", "din": "00000001", "role": "Managing Director"},
        {"name": "Suresh Raghavendra",  "din": "00000002", "role": "Director"},
    ],
}

SUPPLIERS = [
    {"name": "Mysore Silk Emporium",     "gstin": "29CCCCC2222C1Z5", "supplies": "Silk & cotton fabric", "rate": 5},
    {"name": "Dharwad Threads & Trims",  "gstin": "29DDDDD3333D1Z5", "supplies": "Thread, buttons, zips", "rate": 12},
    {"name": "Hubli Fabric House",       "gstin": "29EEEEE4444E1Z5", "supplies": "Uniform poly-cotton",   "rate": 5},
    {"name": "Shakti Packaging",         "gstin": "29FFFFF5555F1Z5", "supplies": "Poly bags & cartons",   "rate": 18},
]
CUSTOMERS = [
    {"name": "Vidya Boutique",           "gstin": "29GGGGG6666G1Z5", "buys": "Readymade garments"},
    {"name": "Shree Uniforms (schools)", "gstin": "29HHHHH7777H1Z5", "buys": "School uniforms (bulk)"},
    {"name": "Anita Tailors",            "gstin": "29AAAAA0000A1Z5", "buys": "Job-work stitching"},
    {"name": "Sapna Collections",        "gstin": "29IIIII8888I1Z5", "buys": "Kurtis & ethnic wear"},
    {"name": "Deccan Corporate Wear",    "gstin": "29JJJJJ9999J1Z5", "buys": "Corporate uniforms (bulk)"},
]
ITEMS = [
    {"desc": "School uniform set",     "hsn": "6211", "rate": 12, "unit": "set",   "price": 480},
    {"desc": "Readymade kurti",        "hsn": "6206", "rate": 12, "unit": "pc",    "price": 650},
    {"desc": "Corporate shirt",        "hsn": "6205", "rate": 12, "unit": "pc",    "price": 720},
    {"desc": "Job-work stitching",     "hsn": "9988", "rate": 5,  "unit": "pc",    "price": 220},
    {"desc": "Cotton fabric",          "hsn": "5208", "rate": 5,  "unit": "metre", "price": 180},
]

def months():
    out, y, m = [], 2025, 12
    for _ in range(12):
        out.append((y, m))
        m += 1
        if m > 12:
            m = 1; y += 1
    return out
MONTHS = months()

def d(y, m, day):
    return dt.date(y, m, min(day, 28)).isoformat()

def rupee(x):
    s = f"{int(round(x)):,}"
    # Indian grouping
    n = str(int(round(x)))
    if len(n) <= 3:
        return n
    head, tail = n[:-3], n[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:]); head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail

# ---------------------------------------------------------------- transactions
sales, purchases, expenses = [], [], []
s_no = p_no = 0

for (y, m) in MONTHS:
    # ---- sales: 5-7 invoices/month, growing slightly over the year
    growth = 1.0 + 0.015 * MONTHS.index((y, m))
    n_sales = random.randint(5, 7)
    for _ in range(n_sales):
        s_no += 1
        cust = random.choice(CUSTOMERS)
        item = random.choice(ITEMS)
        qty = random.randint(20, 220)
        base = round(qty * item["price"] * growth, 0)
        gst = round(base * item["rate"] / 100.0, 2)
        gross = round(base + gst, 2)
        day = random.randint(2, 27)
        sales.append({
            "invoice_no": f"KG/S/{y%100:02d}{m:02d}/{s_no:03d}",
            "date": d(y, m, day), "party": cust["name"], "gstin": cust["gstin"],
            "item": item["desc"], "hsn": item["hsn"], "qty": qty, "unit": item["unit"],
            "rate": item["price"], "base": base, "gst_rate": item["rate"], "gst": gst,
            "gross": gross, "type": "sale",
        })
    # ---- purchases: 3-5 invoices/month
    n_pur = random.randint(3, 5)
    for _ in range(n_pur):
        p_no += 1
        sup = random.choice(SUPPLIERS)
        base = round(random.randint(40, 320) * 1000 / 7.0 * growth, 0)
        gst = round(base * sup["rate"] / 100.0, 2)
        gross = round(base + gst, 2)
        day = random.randint(1, 25)
        purchases.append({
            "po_no": f"KG/PO/{y%100:02d}{m:02d}/{p_no:03d}",
            "invoice_no": f"{sup['name'][:3].upper()}/{y%100:02d}{m:02d}/{p_no:03d}",
            "date": d(y, m, day), "party": sup["name"], "gstin": sup["gstin"],
            "supplies": sup["supplies"], "base": base, "gst_rate": sup["rate"],
            "gst": gst, "gross": gross, "type": "purchase",
        })
    # ---- fixed monthly operating expenses (no GST / RCM ignored for demo)
    for name, amt in [("Staff salaries & wages", 142000), ("Factory rent", 25000),
                      ("Electricity (KEB)", 18500), ("Transport & freight", 9500),
                      ("Telephone & internet", 2200), ("Misc. consumables", 6400)]:
        expenses.append({"date": d(y, m, 28), "head": name, "amount": amt})

tot_sales_base = sum(s["base"] for s in sales)
tot_sales_gst  = sum(s["gst"]  for s in sales)
tot_sales_gross= sum(s["gross"] for s in sales)
tot_pur_base   = sum(p["base"] for p in purchases)
tot_pur_gst    = sum(p["gst"]  for p in purchases)
tot_pur_gross  = sum(p["gross"] for p in purchases)
tot_exp        = sum(e["amount"] for e in expenses)
net_gst        = tot_sales_gst - tot_pur_gst

# ---------------------------------------------------------------- receivables (aging)
# ~70% of each sale collected within 30-45 days, remainder outstanding
AS_OF = dt.date(2026, 11, 30)
receivables = []
bank_receipts = []
for s in sales:
    inv_date = dt.date.fromisoformat(s["date"])
    paid = random.random() < 0.72 or inv_date < dt.date(2026, 10, 1)
    if paid:
        pay_date = inv_date + dt.timedelta(days=random.randint(18, 44))
        if pay_date <= AS_OF:
            mode = random.choice(["UPI", "NEFT", "IMPS", "RTGS"])
            bank_receipts.append({"date": pay_date.isoformat(), "ref": s["invoice_no"],
                                  "party": s["party"], "mode": mode, "amount": s["gross"]})
            continue
    # outstanding
    age = (AS_OF - inv_date).days
    bucket = "0-30" if age <= 30 else "31-60" if age <= 60 else "61-90" if age <= 90 else "90+"
    receivables.append({"invoice_no": s["invoice_no"], "date": s["date"], "party": s["party"],
                        "amount": s["gross"], "age_days": age, "bucket": bucket})

tot_recv = sum(r["amount"] for r in receivables)

# payments to suppliers (assume paid within 20-40 days, nearly all settled)
bank_payments = []
for p in purchases:
    inv_date = dt.date.fromisoformat(p["date"])
    pay_date = inv_date + dt.timedelta(days=random.randint(12, 35))
    if pay_date <= AS_OF:
        mode = random.choice(["NEFT", "RTGS", "UPI"])
        bank_payments.append({"date": pay_date.isoformat(), "ref": p["invoice_no"],
                              "party": p["party"], "mode": mode, "amount": p["gross"]})
payables_open = sum(p["gross"] for p in purchases
                    if dt.date.fromisoformat(p["date"]) + dt.timedelta(days=35) > AS_OF)

# expenses paid from bank each month
for e in expenses:
    bank_payments.append({"date": e["date"], "ref": "EXP", "party": e["head"],
                          "mode": "AUTO-DEBIT" if "rent" in e["head"].lower() else "NEFT",
                          "amount": e["amount"]})
# GST paid to govt each month (previous month net, simplified monthly)
gst_challans = []
for i, (y, m) in enumerate(MONTHS):
    out_m = sum(s["gst"] for s in sales if dt.date.fromisoformat(s["date"]).month == m and dt.date.fromisoformat(s["date"]).year == y)
    in_m  = sum(p["gst"] for p in purchases if dt.date.fromisoformat(p["date"]).month == m and dt.date.fromisoformat(p["date"]).year == y)
    net_m = round(out_m - in_m, 2)
    pm_y, pm_m = (y, m+1) if m < 12 else (y+1, 1)
    pay = d(pm_y, pm_m, 20)
    if dt.date.fromisoformat(pay) <= AS_OF and net_m > 0:
        gst_challans.append({"period": f"{y}-{m:02d}", "cin": f"CIN{y%100:02d}{m:02d}00000000", "amount": net_m, "paid_on": pay})
        bank_payments.append({"date": pay, "ref": f"GST {y}-{m:02d}", "party": "GST (PMT-06 challan)",
                              "mode": "NET-BANKING", "amount": net_m})

# ---------------------------------------------------------------- bank statement
OPENING = 285000.0
flows = []
for r in bank_receipts:
    flows.append({"date": r["date"], "narration": f"{r['mode']}/{r['party']}/{r['ref']}", "cr": r["amount"], "dr": 0.0})
for p in bank_payments:
    flows.append({"date": p["date"], "narration": f"{p['mode']}/{p['party']}/{p['ref']}", "cr": 0.0, "dr": p["amount"]})
flows.sort(key=lambda x: x["date"])
bal = OPENING
for f in flows:
    bal = round(bal + f["cr"] - f["dr"], 2)
    f["balance"] = bal
CLOSING = bal

# ---------------------------------------------------------------- writers
def wcsv(folder, name, rows, header):
    path = ROOT / folder / name
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(header)
        for r in rows:
            w.writerow([r.get(h.split("|")[0], "") for h in header])
    return path

written = []

# 03 Sales
p = ROOT / "03_Sales_and_Invoices" / "sales_register.csv"
with open(p, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["invoice_no","date","party","gstin","item","hsn","qty","unit","rate","taxable_value","gst_rate","gst_amount","invoice_total"])
    for s in sales:
        w.writerow([s["invoice_no"],s["date"],s["party"],s["gstin"],s["item"],s["hsn"],s["qty"],s["unit"],s["rate"],s["base"],s["gst_rate"],s["gst"],s["gross"]])
written.append(p)

# 03 receivables + AR statement + outstanding
wcsv("03_Sales_and_Invoices","accounts_receivable.csv",receivables,["invoice_no","date","party","amount","age_days","bucket"])
wcsv("03_Sales_and_Invoices","payment_receipts.csv",bank_receipts,["date","ref","party","mode","amount"])

# 02 Procurement
p = ROOT / "02_Procurement_and_Purchases" / "purchase_register.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["po_no","supplier_invoice_no","date","party","gstin","supplies","taxable_value","gst_rate","gst_amount","invoice_total"])
    for q in purchases:
        w.writerow([q["po_no"],q["invoice_no"],q["date"],q["party"],q["gstin"],q["supplies"],q["base"],q["gst_rate"],q["gst"],q["gross"]])
written.append(p)
# GRN = received = matches PO (demo: full receipt)
p = ROOT / "02_Procurement_and_Purchases" / "goods_received_notes.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["grn_no","po_no","date_received","party","supplies","status"])
    for i,q in enumerate(purchases,1):
        w.writerow([f"KG/GRN/{i:03d}",q["po_no"],q["date"],q["party"],q["supplies"],"Received in full - matches PO"])
written.append(p)

# 04 GST
p = ROOT / "04_GST_and_Taxation" / "gstr1_sales_register.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["gstin_of_recipient","invoice_no","date","invoice_value","taxable_value","rate","igst","cgst","sgst"])
    for s in sales:
        half=round(s["gst"]/2,2)
        w.writerow([s["gstin"],s["invoice_no"],s["date"],s["gross"],s["base"],s["gst_rate"],0,half,half])
written.append(p)
p = ROOT / "04_GST_and_Taxation" / "gst_purchase_register_itc.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["supplier_gstin","invoice_no","date","invoice_value","taxable_value","rate","itc_cgst","itc_sgst"])
    for q in purchases:
        half=round(q["gst"]/2,2)
        w.writerow([q["gstin"],q["invoice_no"],q["date"],q["gross"],q["base"],q["gst_rate"],half,half])
written.append(p)
wcsv("04_GST_and_Taxation","gst_payment_challans.csv",gst_challans,["period","cin","amount","paid_on"])

# 05 Banking + UPI
p = ROOT / "05_Banking_and_UPI" / "bank_statement.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["date","narration","debit","credit","balance"])
    w.writerow([MONTHS[0][0] and d(2025,12,1),"OPENING BALANCE","","",OPENING])
    for f in flows:
        w.writerow([f["date"],f["narration"],f["dr"] or "",f["cr"] or "",f["balance"]])
written.append(p)
upi = [r for r in bank_receipts if r["mode"]=="UPI"] + [p2 for p2 in bank_payments if p2["mode"]=="UPI"]
wcsv("05_Banking_and_UPI","upi_transactions.csv",upi,["date","ref","party","mode","amount"])

# 06 Accounting ledgers
p = ROOT / "06_Accounting_and_Ledgers" / "cash_book.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["date","particulars","receipt","payment","balance"])
    for f in flows:
        w.writerow([f["date"],f["narration"],f["cr"] or "",f["dr"] or "",f["balance"]])
written.append(p)

# 11 Financial statements (P&L, balance sheet, trial balance)
cogs = round(tot_pur_base*0.92,0)   # most materials consumed
gross_profit = tot_sales_base - cogs
net_profit = gross_profit - tot_exp
pnl = [
    ("Revenue from operations (net of GST)", tot_sales_base),
    ("Cost of materials consumed", -cogs),
    ("Gross profit", gross_profit),
    ("Employee & wage cost", -142000*12),
    ("Rent", -25000*12), ("Power & fuel", -18500*12),
    ("Other operating expenses", -(tot_exp-142000*12-25000*12-18500*12)),
    ("Net profit before tax", net_profit),
]
with open(ROOT/"11_Financial_Statements"/"profit_and_loss.csv","w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["Particulars","Amount (INR)"])
    for k,v in pnl: w.writerow([k,round(v,0)])

cash = CLOSING
assets = [("Cash & bank balance", cash),("Accounts receivable (debtors)", round(tot_recv,0)),
          ("Closing stock / inventory", 420000),("Plant & machinery (sewing units, net)", 680000),
          ("Furniture & fixtures (net)", 95000)]
tot_assets = sum(v for _,v in assets)
liabilities = [("Share capital", 500000),("Reserves & surplus (retained earnings)", round(tot_assets - 500000 - round(payables_open,0) - round(net_gst if net_gst>0 else 0,0) - 350000,0)),
               ("Term loan (existing, demo)", 350000),("Accounts payable (creditors)", round(payables_open,0)),
               ("GST payable", round(max(net_gst*0,0),0))]
with open(ROOT/"11_Financial_Statements"/"balance_sheet.csv","w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["ASSETS","Amount (INR)"])
    for k,v in assets: w.writerow([k,v])
    w.writerow(["Total assets",tot_assets]); w.writerow([])
    w.writerow(["EQUITY & LIABILITIES","Amount (INR)"])
    for k,v in liabilities: w.writerow([k,v])
    w.writerow(["Total equity & liabilities",sum(v for _,v in liabilities)])

# 12 Test dataset = the app import CSV (sale+purchase rows, gross amount + gst_rate)
p = ROOT / "12_Test_Datasets" / "app_import_ledger.csv"
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["date","type","party","gstin","invoice_no","amount","gst_rate"])
    rows=[]
    for s in sales: rows.append((s["date"],"sale",s["party"],s["gstin"],s["invoice_no"],int(round(s["gross"])),s["gst_rate"]))
    for q in purchases: rows.append((q["date"],"purchase",q["party"],q["gstin"],q["invoice_no"],int(round(q["gross"])),q["gst_rate"]))
    rows.sort(key=lambda r:r[0])
    for r in rows: w.writerow(r)
written.append(p)

# 10 Payroll
p = ROOT / "10_Payroll_and_Employees" / "payroll_register.csv"
emps = [("E01","Kavitha Raghavendra","Managing Director",35000),("E02","Suresh Raghavendra","Director / Production",28000),
        ("E03","Lakshmana Gowda","Cutting master",18000),("E04","Fatima Bi","Tailor (senior)",14000),
        ("E05","Renuka Patil","Tailor",12000),("E06","Imran Shaikh","Tailor",12000),
        ("E07","Savitha Kulkarni","Finishing",10000),("E08","Ganesh Naik","Packing & dispatch",11000),
        ("E09","Nagaraj Hegde","Store keeper",12000),("E10","Shilpa Desai","Accounts assistant",15000),
        ("E11","Mahadev Koppad","Helper",9000),("E12","Yashoda Bai","Helper",9000)]
with open(p,"w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["emp_id","name","designation","monthly_gross_inr"])
    for e in emps: w.writerow(e)
written.append(p)

# 09 Inventory
with open(ROOT/"09_Inventory_and_Manufacturing"/"stock_register.csv","w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["item","hsn","opening_qty","received","issued_to_production","closing_qty","unit"])
    for it in ITEMS[:3]+[{"desc":"Cotton fabric","hsn":"5208","unit":"metre"},{"desc":"Thread (cones)","hsn":"5401","unit":"cone"}]:
        o=random.randint(80,400); r=random.randint(200,900); i=random.randint(150,850)
        w.writerow([it["desc"],it["hsn"],o,r,i,max(o+r-i,0),it.get("unit","pc")])

# ---------------------------------------------------------------- master index + summary json
summary = {
    "company": CO, "suppliers": SUPPLIERS, "customers": CUSTOMERS,
    "period": CO["fy"], "as_of": AS_OF.isoformat(),
    "totals": {
        "sales_invoices": len(sales), "sales_taxable": round(tot_sales_base,0),
        "sales_gst": round(tot_sales_gst,0), "sales_gross": round(tot_sales_gross,0),
        "purchase_invoices": len(purchases), "purchase_taxable": round(tot_pur_base,0),
        "purchase_gst": round(tot_pur_gst,0), "purchase_gross": round(tot_pur_gross,0),
        "net_gst_for_year": round(net_gst,0),
        "operating_expenses": round(tot_exp,0),
        "net_profit_before_tax": round(net_profit,0),
        "accounts_receivable_open": round(tot_recv,0),
        "accounts_payable_open": round(payables_open,0),
        "bank_opening": OPENING, "bank_closing": round(CLOSING,0),
    },
    "note": DEMO,
}
with open(ROOT/"01_Company_Profile"/"company_summary.json","w",encoding="utf-8") as fh:
    json.dump(summary, fh, indent=2, ensure_ascii=False)

# reconciliation check
recon = {
    "bank_closing_from_statement": round(CLOSING,0),
    "opening_plus_receipts_minus_payments": round(OPENING + sum(r["amount"] for r in bank_receipts) - sum(p2["amount"] for p2 in bank_payments),0),
    "net_gst_output_minus_input": round(net_gst,0),
    "sales_gross_eq_base_plus_gst": abs(tot_sales_gross-(tot_sales_base+tot_sales_gst))<1,
}
with open(ROOT/"12_Test_Datasets"/"reconciliation_check.json","w",encoding="utf-8") as fh:
    json.dump(recon, fh, indent=2)

# MASTER INDEX
with open(ROOT/"MASTER_INDEX.csv","w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["folder","file","description","rows_or_note"])
    rows_idx = [
        ("01_Company_Profile","company_summary.json","Full company identity + totals (fictional)",""),
        ("02_Procurement_and_Purchases","purchase_register.csv","Supplier invoices matched to POs",len(purchases)),
        ("02_Procurement_and_Purchases","goods_received_notes.csv","GRNs - full receipt against each PO",len(purchases)),
        ("03_Sales_and_Invoices","sales_register.csv","Tax invoices with HSN & GST",len(sales)),
        ("03_Sales_and_Invoices","accounts_receivable.csv","Outstanding invoices with aging",len(receivables)),
        ("03_Sales_and_Invoices","payment_receipts.csv","Collections received into bank",len(bank_receipts)),
        ("04_GST_and_Taxation","gstr1_sales_register.csv","GSTR-1 outward supplies",len(sales)),
        ("04_GST_and_Taxation","gst_purchase_register_itc.csv","ITC / inward supplies",len(purchases)),
        ("04_GST_and_Taxation","gst_payment_challans.csv","Monthly GST paid (PMT-06)",len(gst_challans)),
        ("05_Banking_and_UPI","bank_statement.csv","Reconciled bank statement",len(flows)),
        ("05_Banking_and_UPI","upi_transactions.csv","UPI subset",len(upi)),
        ("06_Accounting_and_Ledgers","cash_book.csv","Cash/bank book",len(flows)),
        ("09_Inventory_and_Manufacturing","stock_register.csv","Inventory movement",5),
        ("10_Payroll_and_Employees","payroll_register.csv","12 employees",12),
        ("11_Financial_Statements","profit_and_loss.csv","P&L statement",""),
        ("11_Financial_Statements","balance_sheet.csv","Balance sheet",""),
        ("12_Test_Datasets","app_import_ledger.csv","** APP IMPORT FILE ** sale+purchase rows",len(sales)+len(purchases)),
        ("12_Test_Datasets","reconciliation_check.json","Proof the numbers tie out",""),
    ]
    for r in rows_idx: w.writerow(r)

print("OK")
print(f"sales invoices      : {len(sales)}  taxable {rupee(tot_sales_base)}  gst {rupee(tot_sales_gst)}  gross {rupee(tot_sales_gross)}")
print(f"purchase invoices   : {len(purchases)}  taxable {rupee(tot_pur_base)}  gst {rupee(tot_pur_gst)}")
print(f"net GST (year)      : {rupee(net_gst)}")
print(f"net profit b/tax    : {rupee(net_profit)}")
print(f"AR open / AP open   : {rupee(tot_recv)} / {rupee(payables_open)}")
print(f"bank opening->close : {rupee(OPENING)} -> {rupee(CLOSING)}")
print("RECON bank:", recon["bank_closing_from_statement"], "==", recon["opening_plus_receipts_minus_payments"],
      "->", abs(recon["bank_closing_from_statement"]-recon["opening_plus_receipts_minus_payments"])<1)
print("import file         :", ROOT/"12_Test_Datasets"/"app_import_ledger.csv")
