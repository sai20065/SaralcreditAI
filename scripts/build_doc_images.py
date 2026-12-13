#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render realistic DOCUMENT IMAGES (PNG) for every document type so OCR reading
can be shown clearly on camera. Renders existing HTML docs + builds new
printed-style images from the reconciling dataset. All marked DEMO / SAMPLE."""
import json, csv, glob
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION")
S = json.load(open(ROOT/"01_Company_Profile"/"company_summary.json", encoding="utf-8"))
CO, T = S["company"], S["totals"]
DEMO = "DEMO / SAMPLE"

def inr(x):
    n=str(int(round(float(str(x).replace(',','') or 0))));
    if len(n)<=3: return "Rs "+n
    h,t=n[:-3],n[-3:]; p=[]
    while len(h)>2: p.insert(0,h[-2:]); h=h[:-2]
    if h: p.insert(0,h)
    return "Rs "+",".join(p)+","+t

FONT='<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;600;700&family=Caveat:wght@500;600;700&family=Courier+Prime&display=swap">'
DOCCSS="""<style>
*{box-sizing:border-box}body{margin:0;background:#fff;color:#141414;font-family:'Noto Sans',Arial,sans-serif;width:900px}
.pg{padding:40px 46px;position:relative}
.wm{position:absolute;top:44%;left:20%;font-size:84px;color:#f4a62c18;transform:rotate(-22deg);font-weight:800;pointer-events:none;letter-spacing:4px}
.hd{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #0f5f61;padding-bottom:12px}
.co{font-size:26px;font-weight:800;color:#0f5f61}.sub{font-size:12px;color:#555;margin-top:3px}
.badge{font-size:11px;color:#b45309;border:1px solid #f59e0b;background:#fff7ed;padding:4px 9px;border-radius:6px;font-weight:600}
h2{font-size:19px;margin:18px 0 10px;color:#13343a;letter-spacing:.5px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}
th,td{border:1px solid #c9d6d8;padding:7px 10px}th{background:#eef6f5;text-align:left}
.r{text-align:right}.muted{color:#6b7f83;font-size:11px;margin-top:14px}
.kv td{border:none;padding:3px 0}.kv td:first-child{color:#555;width:150px}
.tot{font-size:15px;font-weight:700}
.stamp{position:absolute;right:60px;bottom:70px;border:3px solid #b23b3b;color:#b23b3b;border-radius:10px;padding:8px 14px;transform:rotate(-12deg);font-weight:800;font-size:16px;opacity:.72}
.hw{font-family:'Caveat';font-size:23px;line-height:46px;background:repeating-linear-gradient(#fff,#fff 45px,#c3d4e0 46px);padding:12px 22px;border:1px solid #bbb;color:#1a2b4a}
.mono{font-family:'Courier Prime',monospace}
</style>"""

def doc(inner, w=900):
    return f"<!doctype html><meta charset=utf-8>{FONT}{DOCCSS}<body style='width:{w}px'><div class=pg><div class=wm>DEMO</div>{inner}</div></body>"

def head(title):
    return (f"<div class=hd><div><div class=co>{CO['name']}</div>"
            f"<div class=sub>{CO['activity']}<br>{CO['address']}<br>GSTIN {CO['gstin']} · CIN {CO['cin']}</div></div>"
            f"<div style='text-align:right'><div class=badge>{DEMO}</div><div class=sub style='margin-top:8px'><b>{title}</b></div></div></div>")

# load data
sales=list(csv.DictReader(open(ROOT/"03_Sales_and_Invoices"/"sales_register.csv",encoding="utf-8")))
pur=list(csv.DictReader(open(ROOT/"02_Procurement_and_Purchases"/"purchase_register.csv",encoding="utf-8")))
bank=list(csv.DictReader(open(ROOT/"05_Banking_and_UPI"/"bank_statement.csv",encoding="utf-8")))
upi=list(csv.DictReader(open(ROOT/"05_Banking_and_UPI"/"upi_transactions.csv",encoding="utf-8")))
recv=list(csv.DictReader(open(ROOT/"03_Sales_and_Invoices"/"accounts_receivable.csv",encoding="utf-8")))
pay=list(csv.DictReader(open(ROOT/"10_Payroll_and_Employees"/"payroll_register.csv",encoding="utf-8")))

PAGES=[]   # (folder, filename, html)

# ---- A. Sales tax invoices (3) ----
for s in sales[:3]:
    half=round(float(s['gst_amount'])/2,2)
    inner=head("TAX INVOICE")+f"""
    <table class=kv><tr><td>Invoice No.</td><td><b>{s['invoice_no']}</b></td></tr>
    <tr><td>Date</td><td>{s['date']}</td></tr><tr><td>Buyer</td><td>{s['party']} (GSTIN {s['gstin']})</td></tr></table>
    <table><tr><th>Description</th><th>HSN</th><th class=r>Qty</th><th class=r>Rate</th><th class=r>Taxable</th><th class=r>CGST</th><th class=r>SGST</th><th class=r>Total</th></tr>
    <tr><td>{s['item']}</td><td>{s['hsn']}</td><td class=r>{s['qty']}</td><td class=r>{s['rate']}</td><td class=r>{inr(s['taxable_value'])}</td><td class=r>{inr(half)}</td><td class=r>{inr(half)}</td><td class=r>{inr(s['invoice_total'])}</td></tr></table>
    <p class='r tot'>Invoice total: {inr(s['invoice_total'])} &nbsp;(incl. GST @ {s['gst_rate']}%)</p>
    <div class=stamp>PAID</div><p class=muted>E.&amp;O.E. Goods once sold are taken back only as per policy.</p>"""
    PAGES.append(("03_Sales_and_Invoices", f"IMG_tax_invoice_{s['invoice_no'].split('/')[-1]}.png", doc(inner)))

# ---- B. Supplier bills (3) ----
for q in pur[:3]:
    half=round(float(q['gst_amount'])/2,2)
    inner=f"""<div class=hd><div><div class=co>{q['party']}</div><div class=sub>Supplier · GSTIN {q['gstin']}</div></div>
    <div style='text-align:right'><div class=badge>{DEMO}</div><div class=sub style='margin-top:8px'><b>SUPPLIER TAX INVOICE</b></div></div></div>
    <table class=kv><tr><td>Invoice No.</td><td><b>{q['supplier_invoice_no']}</b></td></tr><tr><td>Date</td><td>{q['date']}</td></tr>
    <tr><td>Against PO</td><td>{q['po_no']}</td></tr><tr><td>Buyer</td><td>{CO['name']} (GSTIN {CO['gstin']})</td></tr></table>
    <table><tr><th>Supplies</th><th class=r>Taxable</th><th class=r>CGST</th><th class=r>SGST</th><th class=r>Total</th></tr>
    <tr><td>{q['supplies']}</td><td class=r>{inr(q['taxable_value'])}</td><td class=r>{inr(half)}</td><td class=r>{inr(half)}</td><td class=r>{inr(q['invoice_total'])}</td></tr></table>
    <p class='r tot'>Bill total: {inr(q['invoice_total'])} (GST @ {q['gst_rate']}%)</p>"""
    PAGES.append(("02_Procurement_and_Purchases", f"IMG_supplier_bill_{q['po_no'].split('/')[-1]}.png", doc(inner)))

# ---- C. Purchase order ----
q=pur[0]
inner=head("PURCHASE ORDER")+f"""<table class=kv><tr><td>PO No.</td><td><b>{q['po_no']}</b></td></tr><tr><td>Date</td><td>{q['date']}</td></tr>
<tr><td>Supplier</td><td>{q['party']} (GSTIN {q['gstin']})</td></tr></table>
<table><tr><th>Item / Supplies</th><th class=r>Taxable</th><th class=r>GST {q['gst_rate']}%</th><th class=r>Order total</th></tr>
<tr><td>{q['supplies']}</td><td class=r>{inr(q['taxable_value'])}</td><td class=r>{inr(q['gst_amount'])}</td><td class=r>{inr(q['invoice_total'])}</td></tr></table>
<p class=muted>Please supply against this order. Payment: 30 days from GRN.</p>"""
PAGES.append(("02_Procurement_and_Purchases","IMG_purchase_order.png",doc(inner)))

# ---- D. Bank statement page ----
rows="".join(f"<tr><td>{b['date']}</td><td class=mono style='font-size:11px'>{b['narration'][:54]}</td><td class=r>{b['debit']}</td><td class=r>{b['credit']}</td><td class=r>{b['balance']}</td></tr>" for b in bank[:22])
inner=f"""<div class=hd><div><div class=co>Karnataka Grameena Demo Bank</div><div class=sub>Gokul Road Branch, Hubballi · IFSC {CO['bank_ifsc']}</div></div>
<div style='text-align:right'><div class=badge>{DEMO}</div><div class=sub style='margin-top:8px'><b>STATEMENT OF ACCOUNT</b></div></div></div>
<table class=kv><tr><td>Account holder</td><td>{CO['name']}</td></tr><tr><td>Account no.</td><td class=mono>{CO['bank_ac']}</td></tr></table>
<table><tr><th>Date</th><th>Narration</th><th class=r>Debit</th><th class=r>Credit</th><th class=r>Balance</th></tr>{rows}</table>
<p class=muted>Computer generated statement. Continued…</p>"""
PAGES.append(("05_Banking_and_UPI","IMG_bank_statement_p1.png",doc(inner)))

# ---- E. UPI transaction statement ----
rows="".join(f"<tr><td>{u['date']}</td><td class=mono>{u.get('ref','')}</td><td>{u['party']}</td><td>UPI</td><td class=r>{inr(u['amount'])}</td></tr>" for u in upi[:16])
inner=head("UPI TRANSACTION HISTORY")+f"<table><tr><th>Date</th><th>Ref</th><th>Party</th><th>Mode</th><th class=r>Amount</th></tr>{rows}</table><p class=muted>VPA: kavithagarments@demoupi</p>"
PAGES.append(("05_Banking_and_UPI","IMG_upi_statement.png",doc(inner)))

# ---- F. Payment receipt ----
r=recv[0] if recv else {"invoice_no":sales[0]['invoice_no'],"party":sales[0]['party'],"amount":sales[0]['invoice_total']}
inner=head("PAYMENT RECEIPT")+f"""<table class=kv><tr><td>Receipt No.</td><td><b>KG/RCPT/0001</b></td></tr><tr><td>Received from</td><td>{r['party']}</td></tr>
<tr><td>Against invoice</td><td>{r['invoice_no']}</td></tr><tr><td>Mode</td><td>NEFT / UPI</td></tr></table>
<p class=tot>Amount received: {inr(r['amount'])}</p><div class=stamp>RECEIVED</div>"""
PAGES.append(("03_Sales_and_Invoices","IMG_payment_receipt.png",doc(inner)))

# ---- G. GST summary doc ----
inner=head("GST SUMMARY (12 MONTHS)")+f"""<table><tr><th>Head</th><th class=r>Amount</th></tr>
<tr><td>Output GST (on sales)</td><td class=r>{inr(T['sales_gst'])}</td></tr>
<tr><td>Input Tax Credit (on purchases)</td><td class=r>{inr(T['purchase_gst'])}</td></tr>
<tr class=tot><td>Net GST payable</td><td class=r>{inr(T['net_gst_for_year'])}</td></tr></table>
<p class=muted>Filed via GSTR-1 and GSTR-3B. Paid monthly through PMT-06 challans.</p>"""
PAGES.append(("04_GST_and_Taxation","IMG_gst_summary.png",doc(inner)))

# ---- H. Salary slip ----
e=list(pay)[3]
gross=int(e['monthly_gross_inr']); pf=round(gross*0.12); net=gross-pf
inner=head("SALARY SLIP — "+ "Nov 2026")+f"""<table class=kv><tr><td>Employee</td><td>{e['name']} ({e['emp_id']})</td></tr><tr><td>Designation</td><td>{e['designation']}</td></tr></table>
<table><tr><th>Earnings</th><th class=r>Amount</th><th>Deductions</th><th class=r>Amount</th></tr>
<tr><td>Basic + allowances</td><td class=r>{inr(gross)}</td><td>Provident Fund</td><td class=r>{inr(pf)}</td></tr>
<tr class=tot><td>Gross</td><td class=r>{inr(gross)}</td><td>Net pay</td><td class=r>{inr(net)}</td></tr></table>"""
PAGES.append(("10_Payroll_and_Employees","IMG_salary_slip.png",doc(inner)))

# ---- I. GRN / delivery challan ----
g=pur[1]
inner=head("GOODS RECEIVED NOTE")+f"""<table class=kv><tr><td>GRN No.</td><td><b>KG/GRN/002</b></td></tr><tr><td>Against PO</td><td>{g['po_no']}</td></tr>
<tr><td>Supplier</td><td>{g['party']}</td></tr><tr><td>Date received</td><td>{g['date']}</td></tr></table>
<table><tr><th>Supplies</th><th>Status</th></tr><tr><td>{g['supplies']}</td><td>Received in full — matches PO</td></tr></table><div class=stamp>RECEIVED</div>"""
PAGES.append(("09_Inventory_and_Manufacturing","IMG_goods_received_note.png",doc(inner)))

# ---- J. Handwritten ledger (image, handwriting font) ----
cash=list(csv.DictReader(open(ROOT/"06_Accounting_and_Ledgers"/"cash_book.csv",encoding="utf-8")))[:12]
lines="".join(f"{c['date']} &nbsp; {c['particulars'][:30]} &nbsp;&nbsp; {c['receipt'] or ('-'+c['payment'])}<br>" for c in cash)
inner=f"<div class=badge style='margin-bottom:10px'>{DEMO}</div><h2>Kavitha Tailoring — Rojnamcha (daily cash book)</h2><div class=hw><b>Nov 2026</b><br>{lines}</div><p class=muted>Handwritten-style ledger page for OCR demonstration.</p>"
PAGES.append(("07_Handwritten_Documents","IMG_handwritten_ledger.png",doc(inner)))

# ---- render existing HTML docs too (certificates, profile, compliance) ----
HTML_DOCS=[]
for folder in ["08_Certifications_and_Compliance","01_Company_Profile"]:
    for h in glob.glob(str(ROOT/folder/"*.html")):
        HTML_DOCS.append((folder, Path(h)))

def run():
    made=0
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True)
        c=b.new_context(viewport={"width":900,"height":1200},device_scale_factor=2)
        for folder,fn,html in PAGES:
            pg=c.new_page(); pg.set_content(html); pg.wait_for_timeout(500)
            (ROOT/folder).mkdir(exist_ok=True)
            pg.screenshot(path=str(ROOT/folder/fn), full_page=True); pg.close(); made+=1
        for folder,hp in HTML_DOCS:
            pg=c.new_page(); pg.goto(hp.as_uri()); pg.wait_for_timeout(500)
            out=ROOT/folder/(hp.stem+".png")
            pg.screenshot(path=str(out), full_page=True); pg.close(); made+=1
        c.close(); b.close()
    print(f"rendered {made} document images")
    for folder in sorted(set(f for f,_,_ in PAGES)|set(f for f,_ in HTML_DOCS)):
        n=len(list((ROOT/folder).glob("*.png")))
        print(f"  {folder}: {n} png")

if __name__=="__main__":
    run()
