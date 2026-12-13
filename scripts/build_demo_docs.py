#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_demo_docs.py -- formal & narrative documents for the demo company.
Reads company_summary.json (produced by build_demo_company.py) and writes
readable HTML/Markdown documents, all marked DEMO / SAMPLE."""
import json, csv
from pathlib import Path

ROOT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION")
S = json.load(open(ROOT/"01_Company_Profile"/"company_summary.json", encoding="utf-8"))
CO, T = S["company"], S["totals"]
DEMO = S["note"]

def inr(x):
    n = str(int(round(float(x))));
    if len(n) <= 3: return "Rs " + n
    head, tail = n[:-3], n[-3:]; parts=[]
    while len(head) > 2: parts.insert(0, head[-2:]); head = head[:-2]
    if head: parts.insert(0, head)
    return "Rs " + ",".join(parts) + "," + tail

CSS = """<style>
body{font-family:'Noto Sans',Arial,sans-serif;max-width:820px;margin:24px auto;padding:0 28px;color:#13262b;line-height:1.5}
.wm{position:fixed;top:40%;left:12%;font-size:72px;color:#f4a62c22;transform:rotate(-24deg);font-weight:800;pointer-events:none}
h1{font-size:24px;border-bottom:3px solid #117a78;padding-bottom:8px;margin-bottom:4px;color:#0f5f61}
h2{font-size:16px;color:#117a78;margin-top:22px}
.demo{background:#fff6e5;border:1px solid #f4a62c;color:#8a5a00;padding:8px 12px;border-radius:8px;font-size:12px;margin:12px 0}
table{border-collapse:collapse;width:100%;margin:10px 0;font-size:13px}
th,td{border:1px solid #cdd9db;padding:6px 9px;text-align:left}th{background:#eef6f5}
.muted{color:#6b7f83;font-size:12px}.r{text-align:right}
.hw{font-family:'Caveat','Comic Sans MS',cursive;font-size:21px;line-height:1.9;background:repeating-linear-gradient(#fff,#fff 33px,#bcd 34px);padding:14px 20px;border:1px solid #ccc}
</style>"""
FONT = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;600;700&family=Caveat:wght@500;600&display=swap">'

def page(title, body, hw=False):
    return f"<!doctype html><meta charset=utf-8><title>{title}</title>{FONT}{CSS}<div class=wm>DEMO</div>{body}"

def write(folder, name, html):
    (ROOT/folder/name).write_text(html, encoding="utf-8")

# ---- 01 company profile (MD + HTML) ----
prof_md = f"""# {CO['name']}
**{DEMO}**

## Identity
- **Trading as:** {CO['brand']}
- **Type:** {CO['type']}
- **Activity:** {CO['activity']}
- **Registered office:** {CO['address']}
- **Phone / email:** {CO['phone']} / {CO['email']}
- **Incorporated:** {CO['incorp_date']}

| Registration | Number (fictional) |
|---|---|
| CIN | {CO['cin']} |
| PAN | {CO['pan']} |
| GSTIN | {CO['gstin']} |
| Udyam (MSME) | {CO['udyam']} |

## Directors
""" + "\n".join(f"- {d['name']} ({d['role']}, DIN {d['din']})" for d in CO['directors']) + f"""

## Banking
- {CO['bankers']}
- A/C {CO['bank_ac']}  IFSC {CO['bank_ifsc']}

## Business snapshot ({S['period']}, as of {S['as_of']})
| Metric | Value |
|---|---|
| Sales invoices | {T['sales_invoices']} |
| Taxable sales | {inr(T['sales_taxable'])} |
| Purchases (taxable) | {inr(T['purchase_taxable'])} |
| Net GST for year | {inr(T['net_gst_for_year'])} |
| Net profit before tax | {inr(T['net_profit_before_tax'])} |
| Debtors outstanding | {inr(T['accounts_receivable_open'])} |
| Creditors outstanding | {inr(T['accounts_payable_open'])} |
| Bank balance (closing) | {inr(T['bank_closing'])} |

_All figures derived from the interconnected registers in this repository and reconcile to the bank statement._
"""
(ROOT/"01_Company_Profile"/"COMPANY_PROFILE.md").write_text(prof_md, encoding="utf-8")

body = f"<h1>{CO['name']}</h1><p class=muted>{CO['activity']}</p><div class=demo>{DEMO}</div>"
body += "<h2>Registration (fictional test identifiers)</h2><table>"
for k,v in [("CIN",CO['cin']),("PAN",CO['pan']),("GSTIN",CO['gstin']),("Udyam",CO['udyam']),
            ("Registered office",CO['address']),("Bankers",CO['bankers']),("A/C no.",CO['bank_ac']),("IFSC",CO['bank_ifsc'])]:
    body += f"<tr><th style='width:160px'>{k}</th><td>{v}</td></tr>"
body += "</table><h2>Directors</h2><ul>"+ "".join(f"<li>{d['name']} — {d['role']} (DIN {d['din']})</li>" for d in CO['directors']) +"</ul>"
body += "<h2>Twelve-month snapshot</h2><table><tr><th>Metric</th><th class=r>Value</th></tr>"
for k,v in [("Sales invoices",T['sales_invoices']),("Taxable sales",inr(T['sales_taxable'])),
            ("Purchases (taxable)",inr(T['purchase_taxable'])),("Net GST for year",inr(T['net_gst_for_year'])),
            ("Net profit before tax",inr(T['net_profit_before_tax'])),("Debtors outstanding",inr(T['accounts_receivable_open'])),
            ("Bank balance (closing)",inr(T['bank_closing']))]:
    body += f"<tr><td>{k}</td><td class=r>{v}</td></tr>"
body += "</table>"
write("01_Company_Profile","business_profile.html",page("Business profile",body))

# ---- 08 certifications ----
def cert(title, lines):
    b = f"<h1>{title}</h1><div class=demo>{DEMO}</div><table>"
    for k,v in lines: b += f"<tr><th style='width:200px'>{k}</th><td>{v}</td></tr>"
    b += "</table><p class=muted>This is a sample layout for demonstration only. It is not issued by any authority.</p>"
    return page(title, b)
write("08_Certifications_and_Compliance","udyam_registration.html",cert("Udyam Registration Certificate (SAMPLE)",
     [("Udyam Reg. No.",CO['udyam']),("Enterprise name",CO['name']),("Type","Micro"),("Major activity","Manufacturing"),
      ("NIC code","14101 — Manufacture of wearing apparel"),("Date of incorporation",CO['incorp_date']),("State",'Karnataka')]))
write("08_Certifications_and_Compliance","certificate_of_incorporation.html",cert("Certificate of Incorporation (SAMPLE)",
     [("CIN",CO['cin']),("Company",CO['name']),("Date",CO['incorp_date']),("RoC","RoC-Bangalore (sample)"),("Class","Private, limited by shares")]))
write("08_Certifications_and_Compliance","gst_registration_certificate.html",cert("GST Registration Certificate (SAMPLE)",
     [("GSTIN",CO['gstin']),("Legal name",CO['name']),("Constitution","Private Limited Company"),("State","Karnataka (29)"),("Type of registration","Regular")]))
write("08_Certifications_and_Compliance","iso_9001_certificate.html",cert("ISO 9001:2015 Certificate (SAMPLE)",
     [("Certificate no.","ISO/DEMO/9001/0000"),("Organisation",CO['name']),("Scope","Manufacture of readymade garments & uniforms"),("Valid till","2027-03-31 (sample)")]))
# compliance checklist
cc = f"<h1>Compliance checklist</h1><div class=demo>{DEMO}</div><table><tr><th>Item</th><th>Status</th></tr>"
for item,st in [("GST returns (GSTR-1 / 3B) filed","Up to date — Nov 2026"),("GST paid (PMT-06)","Paid monthly"),
                ("Udyam registration","Active"),("Income-tax PAN","Active"),("TDS on salaries","N/A (below threshold)"),
                ("Shops & Establishment licence","Renewed 2026"),("Fire & factory NOC","On file (sample)"),
                ("Books of accounts","Maintained; 12 months available")]:
    cc += f"<tr><td>{item}</td><td>{st}</td></tr>"
cc += "</table>"
write("08_Certifications_and_Compliance","compliance_checklist.html",page("Compliance checklist",cc))
# KYC
with open(ROOT/"08_Certifications_and_Compliance"/"vendor_kyc.csv","w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["vendor","gstin","pan_sample","supplies","kyc_status"])
    for v in S["suppliers"]: w.writerow([v["name"],v["gstin"],"AAAAA0000A",v["supplies"],"Verified (sample)"])
with open(ROOT/"08_Certifications_and_Compliance"/"customer_kyc.csv","w",newline="",encoding="utf-8") as fh:
    w=csv.writer(fh); w.writerow(["customer","gstin","buys","kyc_status"])
    for c in S["customers"]: w.writerow([c["name"],c["gstin"],c["buys"],"Verified (sample)"])

# ---- 03 sample tax invoices (formal) ----
sales = list(csv.DictReader(open(ROOT/"03_Sales_and_Invoices"/"sales_register.csv",encoding="utf-8")))
for s in sales[:3]:
    half = round(float(s["gst_amount"])/2,2)
    b = f"<h1>Tax Invoice</h1><div class=demo>{DEMO}</div>"
    b += f"<p><b>{CO['name']}</b><br>{CO['address']}<br>GSTIN {CO['gstin']}</p>"
    b += f"<table><tr><th>Invoice no.</th><td>{s['invoice_no']}</td><th>Date</th><td>{s['date']}</td></tr>"
    b += f"<tr><th>Buyer</th><td>{s['party']}</td><th>Buyer GSTIN</th><td>{s['gstin']}</td></tr></table>"
    b += "<table><tr><th>Description</th><th>HSN</th><th class=r>Qty</th><th class=r>Rate</th><th class=r>Taxable</th><th class=r>CGST</th><th class=r>SGST</th><th class=r>Total</th></tr>"
    b += f"<tr><td>{s['item']}</td><td>{s['hsn']}</td><td class=r>{s['qty']}</td><td class=r>{s['rate']}</td><td class=r>{inr(s['taxable_value'])}</td><td class=r>{inr(half)}</td><td class=r>{inr(half)}</td><td class=r>{inr(s['invoice_total'])}</td></tr>"
    b += f"</table><p class=r><b>Invoice total: {inr(s['invoice_total'])}</b> (incl. GST @ {s['gst_rate']}%)</p>"
    write("03_Sales_and_Invoices", f"sample_tax_invoice_{s['invoice_no'].split('/')[-1]}.html", page("Tax invoice", b))

# ---- 02 sample PO + quotation ----
pur = list(csv.DictReader(open(ROOT/"02_Procurement_and_Purchases"/"purchase_register.csv",encoding="utf-8")))
q = pur[0]
b = f"<h1>Purchase Order</h1><div class=demo>{DEMO}</div><p><b>{CO['name']}</b> to <b>{q['party']}</b></p>"
b += f"<table><tr><th>PO no.</th><td>{q['po_no']}</td><th>Date</th><td>{q['date']}</td></tr>"
b += f"<tr><th>Supplies</th><td>{q['supplies']}</td><th>Supplier GSTIN</th><td>{q['gstin']}</td></tr>"
b += f"<tr><th>Taxable</th><td>{inr(q['taxable_value'])}</td><th>GST @ {q['gst_rate']}%</th><td>{inr(q['gst_amount'])}</td></tr>"
b += f"<tr><th>Order total</th><td colspan=3><b>{inr(q['invoice_total'])}</b></td></tr></table>"
b += f"<p class=muted>Matched by GRN on receipt and by supplier invoice {q['supplier_invoice_no']}.</p>"
write("02_Procurement_and_Purchases","sample_purchase_order.html",page("Purchase order",b))

# ---- 07 handwritten-style cash book ----
rows = list(csv.DictReader(open(ROOT/"06_Accounting_and_Ledgers"/"cash_book.csv",encoding="utf-8")))[:16]
hb = f"<h1>Daily Cash Book (handwritten style)</h1><div class=demo>{DEMO}</div><div class=hw>"
hb += "<b>Kavitha Tailoring - Rojnamcha</b><br>"
for r in rows:
    amt = r["receipt"] or ("-"+r["payment"])
    hb += f"{r['date']} &nbsp; {r['particulars'][:34]} &nbsp;&nbsp; {amt}<br>"
hb += "</div><p class=muted>Rendered in a handwriting font to resemble a scanned small-business ledger page.</p>"
write("07_Handwritten_Documents","handwritten_cash_book.html",page("Handwritten cash book",hb))

print("formal docs written OK")
print("certs:", len(list((ROOT/'08_Certifications_and_Compliance').glob('*'))))
print("sample invoices:", len(list((ROOT/'03_Sales_and_Invoices').glob('sample_*'))))
