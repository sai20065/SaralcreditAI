# Production Notes — SaralcreditAI Application Demo

## Pipeline (all scripted & reproducible, in ../scripts/)
1. `build_demo_company.py` — fictional company + reconciling financial dataset + master index.
2. `build_demo_docs.py` — profile, certificates, KYC, invoices, handwritten-style books.
3. Seed the live app: profile set + `app_import_ledger.csv` imported (118 rows) under id `demo-kavitha-2026`.
4. `generate_pdfs.py` — 8 real PDFs generated **by the app** and downloaded to 13_Generated_PDF_Reports.
5. `record_demo.py` — Playwright drives the LIVE app (dark theme, 1920×1080), records one continuous tour; real model replies.
6. `make_pdf_clips.py` — slow vertical-pan clips of the real PDFs (readable scroll).
7. `generate_vo.py` — Indian-English narration (edge-tts, free, no key) + aligned subtitles.
8. `assemble_demo.py` — cuts the tour + PDF clips + cards to the narration, mixes VO + soft bed, burns subtitles.

## Honesty / integrity
- Only the fictional company's data appears; every record is DEMO/SAMPLE with fictional IDs.
- Chat answers, OCR, books, insights and all PDFs come from the live Qwen/Gemma models — nothing mocked.
- The "sealed bank file" is shown as it truly works: a verify code + 5 security checks, not a literal visible hash.
- Model latency was real (the Kannada reply took ~70s); the edit trims the wait and keeps the result, which is standard demo editing, not fabrication.

## Known limitations logged (not faked)
- Certificates & handwritten book are styled HTML, not photoreal scans.
- Close-the-Month ran via the UI button if present; its deep multi-step stepper is summarised, not shown step-by-step.
- Local English STT voice input was available but not exercised on-camera (Kannada text Q&A shown instead).
- OCR (bill photo → entry) runs EasyOCR over Tailscale SSH. It first failed (SSH re-auth needed); after re-authenticating Tailscale SSH it works end-to-end (~13s) and S4 is recorded.
- Fixed a real app bug found during capture: scheme-agent emitted an invalid trace event_type ('note') that aborted the DB transaction and failed chat turns on scheme questions. Changed to 'route' (an allowed type) in backend/agents/scheme.py.

## Deliverables
- Raw recording: 14_Demo_Recording/video/app_tour.webm (+ normalized app_tour.mp4)
- Edited, no narration: 15_Final_Video/demo_raw_no_narration.mp4
- Final with VO + subtitles: 15_Final_Video/SaralcreditAI_Demo.mp4 (+ .srt)
