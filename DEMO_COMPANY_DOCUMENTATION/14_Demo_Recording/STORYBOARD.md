# SaralcreditAI — Application Demo Storyboard

**Subject company:** Kavitha Garments Private Limited (demo-kavitha-2026)
**App:** http://127.0.0.1:8088/ui/ · dark theme · 1920×1080 · Qwen boss + Gemma workers live
**Workflow order:** Setup → Books (import already done) → Chat/OCR → Scheme answers (cited) →
Close-the-Month (Virtual CA) → Insights → Intelligence (quant) → Documents/PDF generation →
Bank-ready sealed file → Verify.

All features below were **verified against the live API** before storyboarding
(routes, 11 docgen kinds, consent gating, 3 languages, STT + Bhashini up).

| # | Module / Tab | Feature shown | Input | Expected output | PDF to capture | ~sec | Voice-over (Indian English) |
|---|---|---|---|---|---|---|---|
| S1 | Title card | Brand open | — | Logo, tagline | — | 8 | "This is SaralcreditAI — credit access that speaks your language. Let me show you how it helps a real small business." |
| S2 | Business header | Company identity | profile | "Kavitha Garments Private Limited" | — | 10 | "Meet Kavitha Garments, a small garment unit in Hubballi. Twelve months of books are already loaded." |
| S3 | Books panel | Imported ledger | 118 rows | Categorised sales/purchases, GST | — | 14 | "Every sale and purchase is read, categorised, and tagged with its GST rate — automatically." |
| S4 | Chat + attach | **Bill photo → OCR** | supplier bill image | Extracted ledger row | — | 22 | "She photographs a supplier bill. The model reads it — three times — and keeps only what all three reads agree on." |
| S5 | Chat (Kannada) | Multilingual Q&A | "ಮುದ್ರಾ ಸಾಲ?" | Answer **with cited clause** | — | 24 | "She asks about the MUDRA loan in Kannada. The answer names the exact government clause it rests on." |
| S6 | Chat | **Verifier gate** | uncited claim attempt | blocked / grounded only | — | 16 | "No clause, no claim. If the model cannot cite a source, the answer does not ship." |
| S7 | Close-the-Month | **Virtual CA** audit | run close | findings, severity, OTP gate | monthly_report | 26 | "Close the month like a chartered accountant would. It finds duplicates and mismatches — but never approves. That needs the owner's one-time code." |
| S8 | Insights | Cash-flow, receivables | books | charts, aged debtors | receivables_report | 18 | "Insights show the cash position and who owes her money, by age." |
| S9 | Intelligence | **Quant layer** | books | Benford, entropy, CI, changepoint | intelligence report | 22 | "The same mathematics used to measure risk on Wall Street — Benford's Law, entropy, confidence intervals — applied to a tailor's ledger." |
| S10 | Side panel | Scheme fit / readiness | fit | eligible/near/not, with clause | scheme_eligibility | 18 | "It tells her which schemes she already qualifies for, with the official clause for each." |
| S11 | Documents | **Generate + download PDF** | docgen | business_profile PDF | business_profile | 16 | "One tap turns her books into a lender-ready document — every figure computed in code, never written by the model." |
| S12 | Bank file | **Sealed bank pack + hash** | bank_ready_pack | PDF + SHA-256 + provenance | bank_ready_pack | 22 | "The bank gets a sealed file. Each number says where it came from, and a cryptographic hash proves nothing was changed." |
| S13 | Verify | QR / token verify | verify token | VERIFIED · UNCHANGED | — | 14 | "The bank scans the code and the file verifies as unchanged — trust, built in." |
| S14 | Closing | Recap + team | — | end card | — | 10 | "Nine features, one bridge between a small business and formal credit. SaralcreditAI." |

## PDF capture procedure (mandatory, per brief Phase 4)
For every PDF: trigger in app → wait → download to `13_Generated_PDF_Reports/` → open the
real PDF → scroll slowly through every page on camera → return to app.

## Recording outputs
- Per-scene clips → `14_Demo_Recording/clips/`
- Downloaded PDFs → `13_Generated_PDF_Reports/`
- Raw assembled (no VO) → `15_Final_Video/demo_raw.mp4`
- Final with VO + subtitles → `15_Final_Video/SaralcreditAI_Demo.mp4`

## Honesty rules enforced
- Only this fictional company's data is used; synthetic data stays labelled on screen.
- No feature is shown working unless it actually returns a real result from the live models.
- Any feature that cannot be demonstrated is logged as a limitation, not faked.
