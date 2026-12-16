# HTTP API

Every endpoint is declared in `backend/gateway.py` (64 route decorators counted, plus a static mount at `/ui`). This page lists what the code does, grouped by feature. Response bodies are described by their top-level keys; follow the named function for the full shape.

## Conventions

| Topic | Behaviour (source) |
|---|---|
| Base URL | `http://127.0.0.1:8088` when started as in [SETUP.md](SETUP.md) |
| Identity | Header `X-Munim-Id`. The browser generates a UUID once and stores it in `localStorage` (`sim_ui/app.js`). The gateway keeps only `[A-Za-z0-9-]`, truncated to 64 characters, and maps it to a `businesses` row with `whatsapp_phone = "web:<id>"` (`_sim_business` in `backend/gateway.py`). |
| No header | Falls back to one shared synthetic demo business (phone key in `_SIM_PHONE`). Used by tests and old clients. |
| Authentication | None. `backend/gateway.py` has no auth dependency, no CORS middleware, and no rate limit. The id is an address, not a credential: anyone who knows it can read that business. |
| Errors | Most handlers return HTTP 200 with `{"error": "..."}`. A few return 404 (expired file, unavailable bank link, 403 on webhook verification). A handler that raises returns FastAPI's default 500. |
| Money | Ledger amounts are integer paise in the database. Responses in `/sim/books` and `/sim/close` convert to rupees (`amount`, floats); `*_paise` keys stay integers. |
| Files | PDFs and images are held in a 40-entry in-memory dictionary (`_FILES`) and fetched through `GET /sim/file/{token}`. A restart or 40 newer files expire a token. |
| Languages | `en`, `hi`, `kn`. `auto` is accepted by the chat routes and resolved by `detect_language` (`backend/voice.py`). |

## 1. Chat and voice

### `POST /sim/chat` (server-sent events)

The main chat route. `multipart/form-data` fields:

| Field | Default | Meaning |
|---|---|---|
| `text` | `""` | The message. Ignored if `file` carries audio. |
| `language` | `auto` | `en`, `hi`, `kn` or `auto`. |
| `speak` | `"1"` | `"1"` returns spoken clips for Hindi and Kannada replies. |
| `file` | none | A recording. English goes to the local Whisper service first, then Bhashini; Hindi and Kannada go to Bhashini. |

Empty text and no audio returns `{"error": "empty"}`. Otherwise the response is `text/event-stream` (`Cache-Control: no-cache`, `X-Accel-Buffering: no`). Each frame is `event: <name>` then `data: <json>` (`_sse` in `backend/gateway.py`).

| Event | Payload | When |
|---|---|---|
| `start` | `{trace_id}` | First frame. The id reads back through `GET /sim/trace/{trace_id}`. |
| `stage` | `{id, label}` | A pipeline step began. Ids seen in code: `hearing`, `understanding`, `thinking`, `translating`, `speaking`, `dossier`, `fit`, `readiness`. |
| `heard` | `{text}` | Transcript of a recording. |
| `understood` | `{text, language}` | The English text used for reasoning. |
| `reply` | `{text, text_en, language}` | The answer, in the owner's language and in English. |
| `card` | `{kind, data}` | Structured result. `kind` is `fit`, `readiness` or `document` (for `document`, `data` is the same object as `POST /sim/docgen` returns, so the screen can show the review list). |
| `action` | `{name}` | A UI hint: `open_fit`, `ask_consent`, `open_application`, `open_dpr`. |
| `file` | `{url, name, verify?, passport?}` | A PDF or image is ready at `url` (`/sim/file/{token}`). `verify` is the seal page path for bank files. `passport` is the document passport object (below). |
| `clip` | `{i, b64}` | One spoken audio clip (base64), in order. |
| `done` | `{}` | Stream complete. |
| `fail` | `{message, detail?}` | The turn could not complete. |

Routing: `classify` in `backend/router.py` picks an intent. `dossier`, `application`, `export`, `fit` and `readiness` take the deliverable path (`_special`); everything else goes through `_handle_question`, which applies the Verifier gate ([agent_governance.md](agent_governance.md)). A completed turn is written to `business_memory` (`memory.record_turn`) and kept for "save this as a PDF".

### `POST /sim/text`

JSON `{text, language?, speak?}`. Non-streaming version of the same pipeline. Returns `{reply, reply_en, language, understood, audio, trace_id}`. Empty text returns `{"reply": "(empty message)"}`.

### `POST /sim/image`

`multipart/form-data`, field `file` (photo, PNG, JPEG or PDF). OCR runs on the lab box (`backend/ocr.py`); digital PDFs use their text layer. The upload is stored (`docstore.save_upload`). Invoices and UPI payment screenshots go to the Ledger agent (typed invoices and receipts are read exactly, without a model; a file with several invoices gives several entries; the same money is never recorded twice). Other kinds (Udyam certificate, ID proof, account book page and so on) are saved as documents only. Returns `{reply, trace_id, ocr_text}` (OCR text truncated to 500 characters).

### `POST /sim/voice`

`multipart/form-data`: `file`, `language` (default `hi`). Bhashini speech to text, then the same path as text. Returns the `/sim/text` shape plus `transcript`. Without Bhashini keys it returns `{"reply": "Bhashini isn't configured; ..."}`.

### `POST /sim/stt`

`multipart/form-data`: `file`, `language` (default `en`). Speech to text only. English tries the local Whisper service (`backend/stt.py`), then Bhashini. Returns `{text, engine}` where `engine` is `whisper`, `bhashini` or `null`; `{error}` is added on failure.

## 2. Owner profile, memory and plan

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/sim/profile` | Name, GSTIN and Udyam number for this browser's business. Creates the row on first call. | header | `{name, gstin, udyam, is_new}` |
| POST | `/sim/profile` | Set the business name and optional GSTIN. | JSON `{name, gstin?}`; name max 80 chars | `{name, gstin}` or `{error}` |
| GET | `/sim/memory` | Exactly what the assistant remembers (`agents/memory.py`). | header | `{profile, recent, turns}` |
| DELETE | `/sim/memory` | Erase that memory. Ledger and documents are untouched. | header | `{ok: true}` |
| GET | `/sim/goal` | The loan-readiness plan, re-checked now. No model call (`agents/journey.py`). | header | plan object: `done`, `total`, `next`, `steps`, and `after`: the five steps after applying (`submitted`, `acknowledged`, `queried`, `sanctioned`, `disbursed`), each `{key, title, status, detail, action, reported_on}` |
| POST | `/sim/goal/progress` | The owner reports a step after applying, or takes a report back. Nothing here talks to a bank; it records what the owner says. Refuses an unknown step, a future date, a skipped step, dates out of order, and removing a step that a later one stands on. | JSON `{stage, date?: "YYYY-MM-DD", note?, undo?: bool}`; date defaults to today | `{ok, stage, reported_on, plan}` (the refreshed plan) or `{error}` |

## 3. Books

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/sim/books` | Latest 60 ledger entries. | header | `{entries: [{date, direction, amount, category, counterparty, gst_pct, review, id}]}` |
| POST | `/sim/import` | Bring books in. Read-only on the source. | JSON `{kind, text}`; `kind` is `tally` (voucher XML), `csv` (books) or `gstr2b` (supplier file) | tally/csv: parser info plus `{added, skipped_duplicates, flagged_for_review}`. gstr2b: `{gstr2b_lines, note}`. Bad input: `{error}`. |
| GET | `/sim/template.csv` | Download the CSV template (`date,type,party,gstin,invoice_no,amount,gst_rate`). | none | `text/plain` attachment |
| GET | `/sim/series` | Monthly series for sparklines. | query `months` (clamped 2 to 24, default 12) | `{months, sales, purchases, gross_profit, margin_pct}` (rupees; margin is a percentage or `null`) |
| POST | `/sim/entries/{entry_id}/confirm` | Clear `needs_review` on one entry of this business. | path id | `{ok}` |
| DELETE | `/sim/entries/{entry_id}` | Remove one entry (for example a duplicate). Written to the trace. | path id | `{ok}` |
| GET | `/sim/receivables` | Money owed to the business (`agents/receivables.py`): totals, aging buckets, who owes most, typical days to pay with a range, assumptions, plus the 40 latest sales with their payment status. No model call. | header | `ReceivablesView` keys (`status` is `verified`, `indicative` or `insufficient`; `total_pending_paise`, `overdue_paise`, `aging_buckets`, `top_overdue`, `dso`, `assumptions`), `reply`, and `recent_sales: [{id, date, paise, customer, status, due_date, settled_on}]` |
| POST | `/sim/receivables/{entry_id}/payment` | Mark one sale of this business unpaid (`pending`) or `paid`. A sale never marked stays unknown and is never counted as overdue. | JSON `{status, due_date?, settled_on?}` (dates `YYYY-MM-DD`) | `{ok, entry_id, payment_status, due_date, settled_on}` or `{error}` |

## 4. Documents

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/sim/documents` | Uploaded documents plus the bank and scheme lists used by the application form. | header | `{documents: [{id, filename, kind, summary, facts, include, created}], banks, schemes}` |
| POST | `/sim/documents/{doc_id}/include` | Tick or untick a document for the bank file. | JSON `{include: bool}` | `{ok: true}` |

Aadhaar and PAN numbers are masked before storage (`backend/docstore.py`).

## 5. Eligibility, readiness and consent

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/sim/fit` | Scheme-fit questions and current results (`agents/fit.py`). | header | `{attrs, fields: [{key, label, type, options}], results}` |
| POST | `/sim/fit` | Save the owner's facts and re-evaluate. Unknown keys and invalid values are dropped. | JSON `{attrs: {...}}` | `{attrs, results, text}` |
| GET | `/sim/readiness` | Books and GST readiness plus affordability. Needs consent, otherwise returns an `ask_consent` action. | header | `{text, data, action}`; `data` has `score`, `band`, `entries`, `gst_issues`, `factors`, `limitation`, `affordability` |
| GET | `/sim/compliance-check` | Registrations and licences that may apply, from sector, state and staff numbers (`agents/compliance_check.py`). Indicative only; each item gives why, where to ask and its source. No model call. | header | `{status, items: [{title, status, why, where, source, held, question}], applicable, needs_info, disclaimer, reason, reply}` |
| GET | `/sim/consent` | Is purpose `loan_eligibility_assessment` active? | header | `{on: bool}` |
| POST | `/sim/consent` | Grant (90 days, scope `ledger`, `granted_via = web_click`) or revoke. | JSON `{on: bool}` | `{on}` |

`results` items: `{code, name, status, summary, blockers, to_fix, criteria: [{label, status, state, why, need, clause_id, clause_ref, source_url}]}`.

## 6. Month-close and the filing gate

State machine and guarantees: [ARCHITECTURE.md](ARCHITECTURE.md) and [agent_governance.md](agent_governance.md) section 4.

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| POST | `/sim/close` | Run the month-close: prepare, self-audit, verify, snapshot. Stops at `ready_for_review`. | JSON `{month?: "YYYY-MM", analyse?: bool}`; default is last full month, `analyse` true | close view (below) |
| GET | `/sim/close/last` | Most recent month-close, so the screen survives a reload. | header | close view, or `{task: null, autonomy}` |
| POST | `/sim/code` | Issue a six-digit one-time code for a snapshot. Shown on screen in the sandbox. Valid 10 minutes, stored as a hash. | JSON `{snapshot_id}` | `{code, note}` or `{error}` |
| POST | `/sim/approve` | Approve a snapshot with the code. Refused while critical findings are open. | JSON `{snapshot_id, code, approver?}` | `{approval_id}` or `{error}` |
| POST | `/sim/file` | File an approved return through the sandbox adapter. Receipt is labelled SIMULATED. Idempotent per approval. | JSON `{approval_id}` | `{receipt}` or `{error, stale}`; `stale` is true when the books changed after approval |
| POST | `/sim/autonomy` | Read or set the per-business kill switch. | JSON `{enabled?: bool}` | `{enabled}` |

Close view (`_close_view`): `{task, findings, snapshot, entries, approval_id, receipt, autonomy, brief, note}`. `task.state` is one of `queued`, `preparing`, `self_audit`, `verifier`, `ready_for_review`, `approved`, `filed`, `blocked`, `escalated`.

## 7. Insights and reports

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/sim/insights` | Latest 3 insights and 20 formulas with status (`validated`, `descriptive`, `indicative`, `rejected`) and evidence. | header | `{insights, formulas, math_model_up}` |
| GET | `/sim/intelligence` | Business Personal Intelligence profile and rule-derived recommendations. No model call. | header | `{profile, recommendations, agent_signals}` |
| GET | `/sim/report/intelligence` | Build the Intelligence Report PDF. | header | `{url, name}` |
| GET | `/sim/report/dossier` | Build the professional Bank Dossier PDF. | header | `{url, name}` |

## 8. Deliverables

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| POST | `/sim/dossier` | Build the sealed bank file PDF. | header | `{url, name, verify}` |
| POST | `/sim/application` | Draft the covering letter and loan application, sealed. | JSON `{bank, scheme, amount, purpose, tenure?, phone?, address?, language?}`. Amount at least 1000; tenure clamped 6 to 120 months (default 36); purpose required. Hindi and Kannada translate the purpose through Bhashini. | `{url, name, verify}` or `{error}` |
| POST | `/sim/dpr` | Draft a Detailed Project Report PDF (`agents/dpr.py`). Anything not given stays a blank and is listed. A draft, never a filing. | JSON `{scheme?, activity?, product?, project_cost?, own_contribution?, loan_amount?, employees?, tenure? (6 to 120, default 60), interest_rate?, growth_pct? (-50 to 100), language?}`; amounts are numbers | `{url, name, still_needed: [..], draft: true}` or `{error}` |
| POST | `/sim/export` | Save an answer as PDF or PNG. | JSON `{question, reply, reply_en, language, fmt: "pdf"\|"png"}` | `{url, name}` |
| GET | `/sim/file/{token}` | Download a file created above. | path token | file attachment, or 404 `{error}` |

`verify` is `/verify/{seal_token}` for the latest seal of this business, or `null`.

**Document passport.** Every file this section and `/sim/docgen` return has been through the security check and carries a QR code and a document code. The response gains `passport`: `{token, code, url, path, security: {passed, checks: [{code, label, passed, hard, detail}]}, summary}`. `path` is `/verify/d/{token}`. If a hard check fails, nothing is delivered: these endpoints answer HTTP 422 with `{detail}` naming the checks (never the text that failed), and `/sim/docgen` answers `{error}`. See [DOC_AGENT.md](DOC_AGENT.md) section 11.

### Document maker

Any document a person asks for, built from their own records and checked in code. Design, document kinds and review rules: [DOC_AGENT.md](DOC_AGENT.md). A document is always a **draft**; only the owner's action changes it to `reviewed`. A request for a document that belongs to another business returns the same `{error}` as one that does not exist.

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| GET | `/sim/docgen/kinds` | The document kinds with their formats and the context each one reads. | none | `{kinds: [{kind, title, description, audience, formats, context_keys, ...}]}` |
| POST | `/sim/docgen` | Make a document. Send `text` (planned in code from the words: kind, format, bank, month, language) or an explicit `kind`. An unclear request returns a question, never a guess. | JSON `{text?}` or `{kind, fmt?, context?, sections?}`; `language` (`en`, `hi`, `kn`) is a default the words can override | `{url, name, doc_id, kind, fmt, status, review_required, flags: [{code, message, section}], metrics, echo, passport}`, or `{clarify: {message, options: [{kind, title}]}}`, or `{error}` (for example a format the kind does not offer) |
| GET | `/sim/docgen/list` | This business's documents, newest first. | header | `{documents: [{id, kind, fmt, status, rating, created_at, flags_count}]}` |
| POST | `/sim/docgen/{doc_id}/render` | The same stored document in another format, without rebuilding the facts. | JSON `{fmt}` | as `POST /sim/docgen` |
| POST | `/sim/docgen/{doc_id}/review` | The owner marks the document reviewed. The only way `status` becomes `reviewed`. | none | `{ok: true, status: "reviewed"}` or `{error}` |
| POST | `/sim/docgen/{doc_id}/revoke` | The owner withdraws a document: every file issued for it now verifies as withdrawn. | none | `{ok: true, withdrawn_files: n}` or `{error}` |
| POST | `/sim/docgen/{doc_id}/feedback` | Rating 1 to 5 and an optional note (up to 1000 characters). | JSON `{rating, note?}` | `{ok: true}` or `{error}` |

`flags[].code` is one of `missing_field`, `insufficient_data`, `arithmetic_mismatch`, `ungrounded_number`, `uncited_claim`, `no_consent`, `assumption_used`, `needs_owner_input`. The cross-owner feedback report (`backend/docgen/learn.py`) is deliberately not an endpoint.

## 9. Bank view and verification

Owner side (needs `X-Munim-Id`):

| Method | Path | Purpose | Response |
|---|---|---|---|
| GET | `/sim/bank-links` | The 10 latest share links with status (`active`, `expired`, `revoked`), visit count and last visit. | `{links}` |
| POST | `/sim/bank-link` | Seal the books, build the bank file, and create a link valid 7 days (`VALID_DAYS` in `backend/bank_view.py`). Refuses empty books. With `LYZR_CHAT=1` it adds a labelled AI-written note. | `{id, url, expires, note}` or `{error}` |
| POST | `/sim/bank-link/{link_id}/revoke` | Revoke one link of this business. | `{revoked: bool}` |

Public side (no header; the token is the credential):

| Method | Path | Purpose | Response |
|---|---|---|---|
| GET | `/bank/{token}` | The bank officer's page: figures frozen at sealing, each labelled by source. Logs the visit (IP, user agent). | HTML; 404 HTML if expired, revoked or unknown |
| GET | `/bank/{token}/file` | The sealed PDF, as an attachment. Logged. | `application/pdf`; 404 HTML as above |
| GET | `/verify/d/{token}` | Where a document's QR code leads: issued by SaralcreditAI or not, when, for which business, owner review status, withdrawn or not, the security check, the file fingerprint. Shows no document content. | HTML; "Not recognised" page for an unknown code |
| POST | `/verify/d/{token}/check` | Upload the file you were given; it must be byte-identical to the one issued. | `multipart/form-data` field `file`; HTML with the match result |
| GET | `/verify/{token}` | Seal check page: chain recomputes, totals, whether live books changed since sealing. | HTML |
| POST | `/verify/{token}/check` | Upload the PDF the officer received; it must be byte-identical to the issued file. | `multipart/form-data` field `file`; HTML with the match result |

Bank pages and document verify pages send `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex`.

## 10. Screen guide (browser extension)

Used by `browser_extension/panel.js`. Only an outline of the page (headings, field labels, button names) is sent, never typed values.

| Method | Path | Purpose | Request | Response |
|---|---|---|---|---|
| POST | `/sim/guide/read` | Which stored details belong in which labelled field. No model. | JSON `{url, title, headings, fields, buttons}` | `{allowed, fill: [{label, value, source}], type_yourself, other, buttons}`. `allowed` is false for hosts outside the allowlist in `backend/guide.py`. |
| POST | `/sim/guide/explain` | Answer a question about the page from official clauses. With `LYZR_CHAT=1` a Lyzr agent answers (20 per business per day); otherwise the local Scheme agent, gated by the Verifier. | JSON outline plus `question` (max 300 chars) | `{answer, by}` where `by` is `Lyzr`, `local model` or empty; `{error}` for no question or a disallowed site |

## 11. WhatsApp channel

| Method | Path | Purpose |
|---|---|---|
| GET | `/webhook` | Meta verification handshake. Echoes `hub.challenge` when `hub.verify_token` matches `WHATSAPP_VERIFY_TOKEN`; otherwise 403. |
| POST | `/webhook` | Receives message and status callbacks. Each raw body is appended to `webhook_raw.jsonl`. Messages are deduplicated on `wa_message_id` (`messages.wa_message_id` is UNIQUE). Text and transcribed audio go through `_handle_question`; images go to the Ledger agent. Returns `{"status": "ok"}` even if one message fails. |

Status: the system map ([system_flowchart.html](system_flowchart.html)) records the WhatsApp channel as paused; the browser app is the primary surface. The code path exists but was not exercised for this document.

## 12. Operations and static files

| Method | Path | Purpose | Response |
|---|---|---|---|
| GET | `/sim/status` | Health of each service and lab-box resource use. | `{boss, worker, stt, math, embed, resources}`; `resources` reports VRAM and RAM against the caps `VRAM_CAP_MIB` (17 GiB) and `WORKER_RAM_CAP_MIB` (30 GiB), or `{}` if the lab box does not answer |
| GET | `/sim/trace/{trace_id}` | The glass-box trace of one turn. | `{events: [...]}`; empty list if the file is missing |
| GET | `/health` | Model, WhatsApp credential and Bhashini availability. | `{model, whatsapp, bhashini}` |
| GET | `/sim/` and `/` | The browser app (`sim_ui/index.html`). | HTML |
| mount | `/ui` | Static files from `sim_ui/`. | files |

## Not covered

- Internal helpers (`_handle_question`, `_special`, `_chat_stream`) are described only where they shape a response.
- Request validation is minimal for JSON bodies (`body: dict`); malformed `snapshot_id` or `approval_id` values raise and return a 500.
