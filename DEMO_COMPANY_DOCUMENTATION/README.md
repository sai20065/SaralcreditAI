# DEMO_COMPANY_DOCUMENTATION

Interconnected, **fully fictional** business records for **Kavitha Garments Private Limited**
(trading as *Kavitha Tailoring*), a micro garment-manufacturing MSME in Hubballi, Karnataka.
Built to demonstrate every feature of the SaralcreditAI application.

> **DEMO / SAMPLE** — every identifier (CIN, PAN, GSTIN, Udyam, bank account, IFSC) is a
> fictional test value. No real person, bank account, or government credential appears here.

## How the data ties together
- Supplier invoices match purchase orders; GRNs confirm full receipt.
- Sales invoices feed receivables (with aging) and bank receipts.
- Output GST − input GST = net GST paid via monthly challans.
- All receipts/payments appear on the bank statement, which **reconciles** to the
  cash book (`reconciliation_check.json` proves it).
- P&L and balance sheet are built from the same underlying entries.

## Key files
- `MASTER_INDEX.csv` — every generated file, with row counts.
- `01_Company_Profile/company_summary.json` — identity + all totals.
- `12_Test_Datasets/app_import_ledger.csv` — **the file loaded into the app** (sale+purchase rows).
- `12_Test_Datasets/reconciliation_check.json` — proof the figures tie out.

## Regenerate
```
python ../scripts/build_demo_company.py   # financial data + registers + index
python ../scripts/build_demo_docs.py      # profile, certificates, KYC, invoices, handwritten
```
