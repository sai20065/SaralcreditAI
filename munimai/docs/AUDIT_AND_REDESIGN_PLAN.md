# SaralcreditAI — Audit findings and UI/UX redesign plan

Prepared 2026-12-07. Evidence: code read, live app run, Playwright screenshots (`uitest/baseline_v1/`), existing UX audit.
Status: **plan only. No product code has been changed.**

## 1. What was tested, and what is still pending

| Check | Result |
|---|---|
| Full test suite (`pytest eval`, from `munimai/`) | **840 passed on 2026-12-06** (22:53). A fresh re-run started 2026-12-07 is still in progress; its result goes in section 6. |
| First re-run attempt | Stopped by my own `-x` flag at 1 error: `test_bank_view` setup hit a Postgres **DeadlockDetected** (see B4). Treat as a real intermittent bug, not noise. |
| Live app | Gateway :8088 and STT up. `/sim/status`: boss, worker, stt, math, embed all OK. |
| UI, 4 screens x 2 themes x desktop/phone | 0 console errors, 0 px sideways scroll. 2 undersized touch targets on chat, 1 on Close. Layout bugs below. |
| Secrets | None hard-coded; `.env` is git-ignored. |

Not done: a full XSS audit (a quick grep found no unescaped interpolation, `esc()` is used), load testing, a real-device phone test, native-speaker review of Hindi/Kannada.

## 2. Findings

Severity: **H** fix before judges see it, **M** fix soon, **L** note.

### UX / UI (screenshots in `uitest/baseline_v1/`)
| # | Sev | Finding | Cause |
|---|---|---|---|
| U1 | H | The headline feature, the cited answer, is a wall of text: a garbled verbatim dump of the source PDF ("Page 28 of 107 S. N o. Scheme Name & Nodal Ministry…") plus a raw ID `startup_schemes_play.page_28.80`. No verdict, amount or next step. | Faithfulness fallback returns clause text word for word; UI prints the `(Sources: …)` tail as plain text. |
| U2 | H | Insights empty state: the buttons' icons render ~140 px wide and are clipped. | `.empty-state svg{width:140px}` also matches the lucide icons inside buttons. |
| U3 | M | Phone chat: input dock plus two option rows use ~45% of the screen; the conversation area is small. | Options rows are always visible and stack tall. |
| U4 | M | First screen is a generic gradient hero + 3 cards, and the side panel opens full of empty cards ("Money owed to you", "Nothing here yet"). Looks like a template, not a product. | No empty-state strategy; side panel always open on desktop. |
| U5 | H | Icons and fonts load from `unpkg.com` and `fonts.googleapis.com` at runtime. On bad venue Wi-Fi every icon disappears. | CDN links in `index.html`. |
| U6 | M | Hindi/Kannada UI strings are unreviewed by a native speaker; server messages (findings) are English only. | Known limit in `docs/ux_audit.md`. |

### Backend, security, reliability
| # | Sev | Finding | Evidence |
|---|---|---|---|
| B1 | H | No upload size limit. A large file is read fully into memory. | 5 sites `await file.read()` in `gateway.py` (lines 736, 795, 976, 1621, 1774); no 413/size guard found. |
| B2 | H | Identity is only a client-sent header `X-Munim-Id`. With **no** header the API falls back to one shared demo business, readable and writable by anyone. No login, no session signing. The fallback business is named "Lakshmi Tailoring Unit", a name you said never to use. | `gateway.py:512-539` |
| B3 | M | A new TCP connection to the remote Postgres (over Tailscale) is opened on every request; no pool. | 59 `_get_conn()` call sites |
| B4 | M | Table-creating DDL runs from 9 modules (42 CREATE/ALTER sites). Two processes starting together deadlocked in a test fixture. | test log: `DeadlockDetected` in `proof.create_seal` setup |
| B5 | M | Tests run against the **same live database as the demo** (host 100.86.188.31). Tests write rows there. | `conn` fixture error shows the host |
| B6 | M | Citations are a text protocol, `(Sources: …)`, built in 6 places and parsed by `indexOf('(Sources:')` in the UI. The SSE `reply` event carries no structured citations although `clause_ref` and `source_url` exist in the DB. | `gateway.py:955-956`, `app.js:170` |
| B7 | L | `gateway.py` is 1,893 lines with 67 routes. 99 broad `except`/`pass` sites across 38 files can hide failures. | grep counts |
| B8 | L | `_LAST` dict grows by one entry per browser, never pruned. (`_FILES` is capped at 40 and tokens are `uuid4`, fine.) | `gateway.py:130-141` |

### AI / agent design
| # | Sev | Finding |
|---|---|---|
| A1 | M | When the faithfulness checker blocks a summary, the safe fallback is the raw clause. Correct for safety, poor to read. Fix is presentation: lead with scheme name and page, show the clause as a source card. No new model needed. |
| A2 | L | Retrieval recall@12 was 0.43 on 1,263 clauses (measured 25 Nov, hybrid). OCR noise in clause text (table headers inside the clause) lowers answer quality; cleaning at ingest is roadmap, not freeze-day work. |
| A3 | L | The architecture (router, specialist agents, verifier gate, deterministic maths) matches the docs. The strongest design choice, "AI proposes, code verifies", is invisible in the UI today. Redesign should surface it. |

## 3. Design research: what is copied, and from where

I read **Linear** and **Vercel Geist** directly. The Perplexity, Anthropic and India-voice points come from secondary write-ups (linked in the chat reply), so treat them as direction, not gospel. I did not open claude.ai, ChatGPT or Perplexity themselves.

| Element | Source | How it lands in SaralcreditAI |
|---|---|---|
| Few inputs generate the whole theme (base, accent, contrast), built in LCH so light and dark feel equally weighted | Linear redesign article | Replace ~35 hand-picked colour tokens with a generated scale; light, dark and a high-contrast mode come from the same inputs. |
| Role-based 10-step scale: 100-300 backgrounds, 400-600 borders, 700-800 solid, 900-1000 text; two page backgrounds; solid greys for borders, borders drawn once | Vercel Geist | Same step roles for every surface; fixes inconsistent borders and shadows. |
| Type scale with Label/Copy names, tabular figures for numbers | Vercel Geist | Money always in tabular figures. One Label and one Copy scale for all three languages. |
| Calm chrome: fewer panels, aligned labels and icons, density hierarchy | Linear | Side panel collapsed until there is something to show. Top bar reduced to logo, tabs, language, theme. |
| Visible source chips under every answer; source panel on the side | Perplexity teardowns, NN/g on explainable AI | Turn the "official clause" promise into the signature UI: chip = scheme + page, click opens the clause card with the official link. |
| Warm, human, minimal, lots of white space, avoids "futuristic dark AI" | Anthropic site reviews | Keep the teal and gold identity, warmer neutrals, larger type, fewer gradients. |
| Streaming cursor, "thinking" state, edit/regenerate/undo | AI chat UX guides | Show stage labels the backend already sends; add copy and "ask again". |
| Voice and icons over text, local language, simple navigation | Microsoft Research on low-literacy users; Hello Ujjivan; Bhashini/NPCI | Mic is the primary action on the first screen, icon plus label everywhere, language chosen on first run, Kannada default. |

## 4. Redesign plan

**Approach: build beside, not over.** New front end in `sim_ui_v2/`, served at `/ui2` by one extra mount line. `/ui` stays the default and untouched until you approve. This keeps today's submission safe.

| Phase | Work | Touches product code? |
|---|---|---|
| 0 | Vendor Lucide and the fonts locally (removes U5) | No (new folder) |
| 1 | Design tokens: generated scale, light/dark/high-contrast, type scale, spacing, radii, motion | No |
| 2 | Shell + Chat: calm header, voice-first first screen with real value proof (1,283 clauses, 24 schemes, 840 tests), answer anatomy: verdict, key facts, source chips, next actions; compact phone composer | No |
| 3 | Structured citations: add a `citations` array to the SSE `reply` event (additive; old clients ignore it) | **Yes, small, backwards-compatible** |
| 4 | Restyle Close the month, Insights, Intelligence, side panel with the same tokens; fix empty states | No |
| 5 | Verify: Playwright screens at 3 sizes x 2 themes, axe, touch targets, overflow, before/after screenshots; full test suite | No |
| 6 | You review `/ui2`; on approval, make it the default | Switch only |

Backend fixes proposed **now** (small, low risk): B1 upload size cap with a clear 413 message. Everything else (B2 auth/session, B3 pooling, B4 DDL at startup, B5 test database, B7 router split) is written up as post-deadline work.

## 5. Things you should know before choosing
- The MVP selection date moved from 7 Dec to **10 Dec**. Proposed schedule: 7 Dec tokens, shell and chat; 8 Dec citations field, remaining screens, upload cap; 9 Dec checks, your review, freeze that evening; 10 Dec submission only.
- Block diagrams (current and proposed): `docs/system_design_blocks.html`.
- If `/ui2` becomes the default, the launch-film app recordings were captured on the current UI and would need re-recording.
- The live demo database is shared with the tests.

## 6. Full test re-run (7 Dec 2026)
- Full suite, run before the new code was added: **843 passed, 5 errors** in 39 min. All 5 errors are `psycopg ConnectionTimeout` in `eval/test_dpr.py` setup (the database did not answer in time while the suite was running); the same file passes **14 / 14** when re-run alone. An earlier run also hit one `DeadlockDetected` in a `test_bank_view` fixture, which is finding B4 (concurrent startup DDL) showing up as a flaky test, not as a product failure.
- New file `eval/test_live_agents_and_citations.py`: **11 passed** (agent-event mapping, no prompt or model name leaked in events, trace listener cannot break a trace, worker thread streams then returns, worker errors re-raise, citations carry the official URL and are capped at 6, 413 on an oversize upload, `/sim/facts`).
- Not re-run after the new tests were added: the full 843. Run it once more before freeze.

## 7. What was built on 7 Dec (all additive, `/ui` unchanged)
**Backend** (`backend/gateway.py`, `backend/trace.py`)
- B1 upload cap: 20 MB default (`UPLOAD_MAX_MB`), read in 1 MB chunks, clear HTTP 413 message. Checked live with a 21 MB upload.
- `agent` SSE events: the Trace now has an optional listener; the question handler runs on a worker thread and each agent start/finish is streamed to the browser. Prompts, model names and owner data are not included.
- `reply` event carries `citations[]` (scheme, clause reference, page, official URL, excerpt) and `verified`. The old `(Sources: ...)` text is still sent for old clients.
- `/sim/facts` (clause, scheme and language counts) for the first screen.
- `/ui2` serves the new interface alongside `/ui`.

**Front end** (`sim_ui_v2/`)
- Voice-first first screen with one large microphone, three starter questions, and live proof numbers (1,283 clauses, 24 schemes, 3 languages).
- The buffering dots are replaced by a **live agent strip**: Understanding the question → Business hints → Scheme agent → Verifier, each chip pulsing while it works and ticking when done. It folds into a "worked with N agents · 22s" line on the answer.
- Answer card: "Verified against an official clause" badge, plain answer, gold source chips, tap a chip for the clause text and the official link. If the verifier cannot confirm the summary, the card shows the official clause text instead of a raw dump.
- Calmer chrome: one accent colour, role-based colour tokens for light and dark, fonts and icons served locally (no CDN), the side panel is a drawer, large touch targets.
- Checked in headless Chromium at 1366 and 390 px, light and dark: no console errors, no horizontal overflow, all tappable controls at least 44 px (the kill-switch was 22 px, fixed).

**Not done yet / known**
- The "verifier blocked, show the official clause" card was written but not provoked in a live run.
- Hindi and Kannada strings in `i18n_v2.js` have not been read by a native speaker.
- Some clause excerpts still contain OCR noise from the source PDFs (motivation for the Clause Fact Extractor agent below).
- B2, B3, B4, B5, B7, B8 remain post-selection work.

## 8. Agents, logo and public mode (7 Dec 2026, later)

**Four new hosted Lyzr agents** (`backend/agents/lyzr_advisors.py`, created with `scripts/lyzr_advisors_setup.py`, ids in `lyzr_agents.json`). The model may order, word and choose. Code decides, computes and gates. Switch: `LYZR_ADVISORS=1` (`start.ps1 -Lyzr` sets it); daily cap `LYZR_ADVISORS_DAILY_CAP` (default 150). With the switch off, or on any failure, the local answer is returned. Only made-up businesses are ever sent, and only computed figures, never what a visitor typed.
| Agent | Chat trigger | What code owns | Gate on the model's output |
|---|---|---|---|
| Scheme matcher | "which scheme suits me" | the Fit agent's per-scheme status, blockers and clause ids | scheme and clause ids must be given ones; never a `not_eligible` scheme; a worse status cannot outrank a better one; numbers must be in the facts or clause text; no "you qualify / approved" wording |
| Document coach | "what documents do I need for PMEGP" | which papers are "on file" (from uploaded kinds) | each paper must be named in the cited clause (60% of its words); catch-alls like "any other document" dropped; filler reasons blanked |
| Bank-question reviewer | "what will the bank ask me" | the facts, from the computed business profile | every question cites real fact numbers, ends with "?", numbers grounded, no decision wording; fact tags removed from the text |
| Repayment planner | "what will my EMI be for 3 lakh over 2 years at 11%" | EMI in whole paise, average net, months below EMI; the rate is flagged "assumed" when the owner gave none | every number must be a code-computed one; "affordable / comfortable / can repay" wording refused |
Live check on the made-up demo business: repayment planner, bank questions and document coach passed their gates on the first live run; the scheme matcher passed after I stopped counting the model's own `[clause 7]` markers as numbers (it still falls back to the code answer on some runs, by design). Four skills and role prompts were added to `lyzr_skills/__init__.py` and synced with `scripts.lyzr_sync_agents`.

**Two new local agents** (no new models, no paid API)
- *Clause Fact Extractor* (`agents/clause_facts.py`, Gemma worker): resumable batch into `clause_facts`. Every value must be a word-for-word quote from its clause and must look like its label (a "3 years" cannot be filed as a limit). Output now shows as a "Key facts" strip on clause cards. 0.3 s per clause; the full 1,280 clauses take about 6 minutes.
- *Translation Checker* (`agents/translation_check.py`): numbers must survive (Devanagari and Kannada digits and "5 lakh" are understood) and BGE-M3 similarity to the English must clear 0.66. Calibrated on 24 real Bhashini translations: correct pairs scored at least 0.707; 528 wrong pairings peaked at 0.678. It never edits the translation; a failure adds a "read the English line too" note. A live Kannada question scored 0.854 and passed.

**Logo.** A bridge arch with a gold coin at its apex and a voice-wave under the deck: the owner on one bank, the lender on the other, with "Saral" (simple) as the name. Files in `sim_ui_v2/brand/`: `logo-mark.svg`, `logo-full.svg`, `logo-full-dark.svg`, favicons, app icons and the social-share image. Used in the header, tab icon and link previews of `/ui2`.

**Public mode** (`backend/public_guard.py`, `PUBLIC_MODE=1`, scripts `start_public.ps1` and `stop_public.ps1`). Free hosting is a Cloudflare quick tunnel to the laptop: no account, no card, the link changes on every restart, and the laptop must stay on and online.
- Closed: API docs, `/ui` (old console), the WhatsApp webhook, `/sim/code`, the shared-demo fallback. `/sim/status` returns only up/down booleans (it used to show lab addresses and memory use). `/sim/trace/<id>` only accepts well-formed ids.
- Each visitor gets a private sample business (`synthetic-msme-<hash of the browser id>`), flagged synthetic, with the demo ledger copied in. Banner on every screen: "Public demo with made-up business data. Please do not enter real details."
- Per-IP limits (120 requests a minute; 12 a minute and 150 a day for endpoints that run models), 5 MB upload limit, CSP and the usual security headers. Limits are in memory and reset when the gateway restarts.
- Tests: `eval/test_public_guard.py` (21), `eval/test_lyzr_advisors.py` (35), `eval/test_local_agents.py` (38), `eval/test_live_agents_and_citations.py` (11).
- Known gaps: public visitors write to the same Postgres as the tests (finding B5 still open); sample businesses are not auto-deleted; the daily limit is per IP, so many IPs can add up; the laptop is a single point of failure.
