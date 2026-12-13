# Feature Coverage Checklist

| Feature (verified on live API) | Demonstrated | Scene |
|---|---|---|
| Business profile / identity | ✅ | S2 |
| Ledger import (CSV) + auto-categorisation + GST tagging | ✅ | S3 |
| Bill photo → OCR → book entry | ✅ | S4 |
| Multilingual chat (Kannada) with cited clause | ✅ | S5 |
| Grounded answers / "no clause, no claim" | ✅ | S6 |
| Close-the-Month (Virtual CA, OTP gate, nothing filed) | ✅ | S7 |
| Insights (cash flow, aged receivables) | ✅ | S8 |
| Intelligence / quant layer (Benford, entropy, CI) | ✅ | S9 |
| Scheme eligibility / fit & readiness | ✅ | S10 |
| Document generation → real PDF (business profile) | ✅ | S11 |
| Bank-ready sealed file + security passport | ✅ | S12 |
| Verify a document (code → genuine & unchanged) | ✅ | S13 |
| 11 document kinds generatable (8 generated & downloaded) | ✅ | repo 13_ |
| Hindi language / English STT voice input | ⚠️ available, not shown on camera | — |

**Note:** OCR runs EasyOCR on the supercomputer over Tailscale SSH. It initially failed because Tailscale SSH needed re-authentication; after re-auth it works end-to-end (reads the Mysore Silk bill → Rs 30,240, adds a book entry in ~13s) and S4 is recorded.
