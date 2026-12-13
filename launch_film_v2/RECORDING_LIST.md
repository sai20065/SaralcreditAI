# Recording List — mapped to script rows (spec §7)

## Real app recordings (Set 2 & 3) — Playwright-driven, ffmpeg gdigrab @60fps
Each flow → one file in `recordings/<flow>.mp4` + `<flow>.actions.json` (cursor path) + contact sheet.

| Flow file | Script rows | Shows |
|---|---|---|
| `chat_kannada_voice` | 2:25–2:45 | Kannada question in chat, English subtitle |
| `bill_upload_to_ledger` | 2:25–2:45 | Bill photo → ledger row (zoom on new row) |
| `close_the_month` | 2:45–3:00 | Import Tally → auditor flags → OTP approve → SIMULATED receipt |
| `readiness_score` | 3:00–3:20 | Readiness gauge (real value) |
| `scheme_fit` | 3:00–3:20 | Conditions met / not met / unknown |
| `scheme_answer_cited` | 3:00–3:20 | Scheme answer with clause chip |
| `verifier_blocked` | 3:00–3:20 | Uncited claim → BLOCKED in verifier trace |
| `insights` | 3:20–3:35 | Margin trend + uncertainty band + recommendation cards |
| `dossier_generate` | 3:35–3:55 | Generate bank dossier (real PDF) |
| `verify_page_ok` | 3:35–3:55 | QR scan → verify page: unchanged |
| `verify_page_tampered` | 3:35–3:55 | One digit edited → seal breaks (red) |
| `journey_tracker` | 4:20–4:40 | Gap: Udyam missing → guide → step fills |
| `loan_application_draft` | 3:55 stat / outcome | Loan application draft PDF |

## PDFs to export (300 dpi, PyMuPDF/pdftoppm) → `pdfs/`
Bank dossier, intelligence report, loan application draft, infographic; plus a tampered copy
(one figure changed) run through the real verify page.

## Stock footage (Pexels/Pixabay/Mixkit only, logged in CREDITS.md)
Set 1: startup celebration, stock-market screen, sewing-machine needle, shoebox of bills,
Indian tailor + women at machines + street, office queue, calendar tear, counting rupee notes,
paperwork + rubber stamp, empty dim workshop. Set 3: woman entering a bank + officer at desk,
new sewing machines + women working (warm, slow-mo), India map context.

## Synthetic demo business
"Kavitha Tailors, Hubli" — `is_synthetic = true`, 6–12 months tailoring ledger, Tally export,
sample bills, one deliberately missing Udyam certificate (for journey_tracker).

## Scratch voiceover (edge-tts, labelled SCRATCH)
en-IN-NeerjaExpressiveNeural (English), kn-IN-SapnaNeural (Kannada), hi-IN-SwaraNeural (Hindi).
~130 wpm, warm, 1–2s silence after emotional lines.
