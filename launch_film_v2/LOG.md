# SaralcreditAI Launch Film v2 — Build Log

## Phase 0 — Read & Plan (started 2026-12-06)

### Environment reconnaissance

**Live and working:**
- **Database:** PostgreSQL reachable at `100.86.188.31:5433` (db `munimai`, user `admin`) over Tailscale. `ps-boss-os` peer is up.
- **LLM:** Qwen2.5-7B-Instruct-AWQ live on vLLM at `http://100.86.188.31:8077/v1` (max_model_len 8192). Boss model responding.
- **Service on `:8000`** at the supercomputer is open (likely embed-service).
- **Chrome:** `C:/Program Files (x86)/Google/Chrome/Application/chrome.exe`
- **Playwright:** 1.65.2, chromium-1255 installed, plus bundled ffmpeg-1013.
- **ffmpeg:** bundled via imageio_ffmpeg at
  `C:/Users/saivikas/AppData/Roaming/Python/Python314/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe`
  (ffprobe sibling present). Not on PATH — call by full path.
- **Node** v24.15.0, **npm** 11.12.1, **Python** 3.14.4.

### Real product numbers (verified from live DB, 2026-12-06)
- **Live scheme clauses:** `1283` (`SELECT count(*) FROM scheme_clauses WHERE superseded_at IS NULL`).
  The old "492" is wrong, as the spec warned.
- **Distinct schemes:** `24`.
- **Tests:** `827` test functions collected by pytest from `munimai/eval`
  (must run from the `munimai/` dir so `backend` imports). The spec's "601" is outdated.
  Real *pass* count still to be captured from a full run in Phase 1.
- **Models:** 4 configured (Qwen2.5-7B boss, Gemma 3 4B worker, Gemma 3n maths, OLMoE-1B-7B).
- **Languages:** 3 (Kannada, Hindi, English).

### Blockers / decisions needed before building
1. **Reference videos missing.** `launch_film_v2/refs/` is empty — the spec says the user will
   place four refs there. Without them I can only work from the spec's text descriptions for
   pacing/typography/camera language.
2. **Tesseract not installed.** Required for the automated contrast QA (`qa_contrast.py` uses OCR).
   Needs a separate install (winget/choco/manual) — not a pip-only dependency.
3. **No stock API key.** `.env` has no `PEXELS_API_KEY`/`PIXABAY_API_KEY`. Pexels & Pixabay APIs
   need keys; Mixkit direct download worked before but rate-limits (429).
4. **App not currently running.** Gateway (`:8088`) and STT (`:8094`) are down. `start_munimai.ps1`
   starts them locally; recording needs the app window visible for ffmpeg gdigrab capture.
5. **No "Kavitha Tailors" demo business.** DB has "Anita Tailors" (id 369, full attrs) and test
   units, but no Kavitha with 6–12 months of ledger + Tally export + bills + missing Udyam.
   Creating it **writes to the live production DB** on the supercomputer.
6. **MVP freeze.** Today (6 Dec) is the freeze day; nothing should touch product code. Creating
   demo data is data not code, but it still writes to the live DB — flag before doing it.

### STOP 1 decisions (user)
- Reference videos: proceed on the spec's text descriptions (refs not provided).
- Cadence: run Phases 1–4 autonomously, stop at STOP 5 (style-test approval).
- Demo business: reuse existing **Anita Tailors** (id 369), no DB writes.
- Tesseract: install (done, v5.4.0).

## Phase 1 — Run the app (done)
- `start_munimai.ps1` brought up gateway (:8088) + STT (:8094). `/sim/status`: boss, worker,
  stt, math, embed all OK. UI returns 200.
- **Real test pass count:** `840 passed` in 22:53 (`pytest eval`, from `munimai/`, excluding
  one standalone-import file). This is the on-screen stat.
- Anita Tailors data is thin (9 ledger rows, 0 insights/findings). The data-rich businesses are
  all named "Lakshmi" (forbidden) or wrong type (general store/food). Decision: record against
  Anita; its blank Udyam fits the journey-tracker "missing Udyam" scene. Richer flows will be
  driven live in-app. NOTE: app shows "Anita Tailors" while the story VO says "Kavitha" — story
  beats stay Kavitha (stock), app segments narrated feature-first. Confirm at STOP 5.

## Phase 4 — Motion system + 20s style test (done, for STOP 5)
- Fresh Remotion project at `launch_film_v2/remotion/` — 1920×1080 / **60fps**.
- Fonts bundled locally via @fontsource; `ensureFonts()` blocks render on `document.fonts.ready`
  (fixes the last attempt's silent Google-Fonts fallback).
- Component library built: text (KineticHeadline, GradientWord, ScrimText, ChapterWord,
  LowerThird, IllustrativeTag, SimulatedRibbon), counters (CounterUp, StatSlam), bg/transitions
  (Aurora, FilmGrain [footage-only], Vignette, LightLeak, WhipPan, MaskWipe), app (BrowserFrame,
  AppClip, Cursor, ClickRipple, ZoomTo, Spotlight, Callout, SelectionBox), graphics (DotField,
  IndiaMap, AgentDiagram, Gauge, HashChain, SealBreak, QRScan, PdfFan3D).
- Palette + type scale per spec §8; custom bezier easings (no linear motion).
- **One real app recording** captured via Playwright high-DPI screenshot sequence → 60fps mp4
  (`recordings/chat_tour.mp4`): dark theme, SaralcreditAI, Anita Tailors, Kannada UI, close-month
  stepper — glyphs render correctly.
- Scratch VO (edge-tts, en-IN-NeerjaExpressiveNeural) for the style-test lines.
- **20s style test rendered** at 1920×1080/60fps → `out/style_test.mp4`:
  Seg1 (kinetic type over graded sewing footage, teal→amber "DECK"),
  Seg2 (real app in browser frame + cursor + zoom + callout + scrim caption),
  Seg3 (stat slam: 840 tests / 1,283 clauses / 4 models · 3 languages).
- Fixes during QA: kinetic word-gap (em resolved against parent default — now px from size),
  stat overflow (auto-shrink long strings), headline contrast over bright footage (darkened
  footage + radial scrim), caption scrim near-solid (0.92).
- **Contrast QA: PASS** — 0 overlay failures; all overlay text ≥32px clears 7:1. The app's own
  small UI text inside the recording is scoped as footage (spec: grade/measure footage layers
  only). Report: `qa/style_test.contrast.md`.

### STOP 5: approved ("yes you can go with") with one fix required — audio & visuals must sync.

## Phase 5 — Full 3×2:00 build (IN PROGRESS, paused 2026-12-07 at user's request)

VO-driven sync is now the spine of the build (addresses the STOP-5 note):
- `src/data/timing.ts` — `layoutFit(scenes, target)` lays scenes end-to-end, then distributes
  the remaining frames to hit exactly 7200 **proportional to each scene's raw length** (short
  beats stay tight, footage beats breathe). Each scene's VO Audio is placed at its absolute
  `voStart`, and visual beats are keyed to `p.lead` (= VO start) so narration lands on the reveal.
- `src/compositions/SetKit.tsx` — shared `Footage` (graded/darkened + radial scrim, keeps
  overlays ≥7:1), `Caption` (body text on scrim, lang-aware), `FadeEdges`, and `renderSet()`
  (Series of scenes + absolute-placed VO track).
- `src/compositions/Set1Pain.tsx` — 9 scenes (s1_01–09): ceremony → Kavitha → ₹3.5 lakh →
  8 crore scale → TIME/MONEY/REJECTED chapters → 3 failing channels → "a file a bank can trust".
  IllustrativeTag on every Kavitha beat.
- `src/compositions/Set2Product.tsx` — 7 scenes (s2_01–07): wordmark → AgentDiagram → real
  `chat_q.mp4` (Kannada Q→cited answer) → close-the-month (`chat_tour.mp4`) + SIMULATED ribbon →
  readiness Gauge + schemes + BLOCKED gate → intelligence → sealed file (PdfFan3D→HashChain→
  QRScan→SealBreak).
- `src/compositions/Set3Outcome.tsx` — 6 scenes (s3_01–06): "not a story, proof" → checklist →
  payoff (2 machines/3 jobs) → thesis triad → Karnataka pilot of 100 → end card + closing line.
- `src/compositions/Master.tsx` — joins the three sets into the 6:00 film.
- `src/Root.tsx` — registers StyleTest, Set1Pain, Set2Product, Set3Outcome, Master (7200f each,
  Master 21600f, all 1920×1080/60fps).
- **Typecheck:** `npx tsc --noEmit` passes (exit 0).
- **Validation stills:** Set2 frames 1800/4000/6500 render clean. Frame 100 hit
  `inputRange [337,337]` from `FadeEdges outFrames={0}` — **fixed** (guarded zero-width ranges in
  SetKit); re-render of that still not yet re-run.

### PAUSED here on user instruction ("stop video generation, store the file and the plan").
### TODO when resumed (Phase 5→6):
1. Re-render the Set2 frame-100 still to confirm the FadeEdges fix; render spot stills across
   Set1 & Set3 for runtime errors.
2. Build `manifest/motion_elements.json` (≥160 entries) + `scripts/count_elements.py`
   (fail build if <150).
3. Phase 3 music/SFX (Pixabay, logged in CREDITS.md).
4. Update CREDITS.md: add `chat_q.mp4` recording + the newly-copied stock
   (bank_queue, cash_counting, rejected_stamp, empty_shop, india_aerial, kirana_store,
   street_food, phone_app).
5. Render Set1/Set2/Set3 → out/*.mp4 (H.264 CRF 16), normalise audio to −14 LUFS / −1 dBTP,
   join to out/SaralcreditAI_Launch_Film.mp4.
6. Contrast QA on the full sets → QA_REPORT.md.
7. Final VO is still scratch (edge-tts); flagged for replacement.
