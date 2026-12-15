# SaralcreditAI

> Looking for the plain-language overview with diagrams? See the [project README](../README.md). This file is the technical reference.

An assistant that helps small Indian business owners with loans, government schemes, their books and GST. The owner speaks or types in Kannada, Hindi or English, sends bills, and gets cited answers and a bank-ready file. The owner reviews and decides everything. The code lives in a folder called `munimai/` (the project's earlier name).

**Who it is for.** Owners of micro enterprises (a tailoring unit, a grocery shop, a street stall) who may qualify for government credit schemes but find the rules scattered, in English, and unclear about what a bank wants. A bank officer or reviewer can read what the assistant prepared and check it was not altered.

**One-line design.** Language models read messy text and phrase answers. Plain code does the arithmetic, applies the rules, and decides what the owner is shown. See [docs/agent_governance.md](docs/agent_governance.md) for what stops it doing something wrong.

## What it does

| Feature | Where it lives |
|---|---|
| Chat by text or voice in Kannada, Hindi and English; replies in the same language, spoken for Hindi and Kannada | `backend/gateway.py` (`POST /sim/chat`), `backend/voice.py`, `stt/stt_service.py` |
| Scheme answers with the exact official clause cited, from a library of 21 scheme and state-policy source files | `backend/agents/scheme.py`, `backend/kb/` |
| "What would make me eligible?" with every condition shown as met, not met or unknown | `backend/agents/fit.py` |
| Bills (photo or PDF) become ledger entries in integer paise; unsure fields are flagged for the owner | `backend/agents/ledger.py`, `backend/ocr.py` |
| Import books from Tally XML, CSV or a supplier file | `backend/connectors/` |
| Month-close: GST draft, self-audit with fixed rules, verification, then stop at "ready for review" | `backend/agents/coordinator.py`, `backend/agents/auditor.py`, `backend/agents/compliance.py` |
| Owner approves with a one-time code; filing goes to a sandbox and receipts are labelled SIMULATED | `backend/filing/` |
| Books-and-GST readiness score with the action and gain for each lost point | `backend/agents/readiness.py` |
| Affordability scorecard with a reason for every point | `backend/agents/credit.py` |
| Loan-readiness plan that re-checks itself | `backend/agents/journey.py` |
| Sealed bank file (PDF with QR) and a revocable bank link that logs visits | `backend/proof.py`, `backend/bank_view.py`, `backend/agents/dossier.py` |
| Loan application draft and covering letter | `backend/agents/application.py` |
| Detailed project report draft for PMEGP-type applications; anything the owner has not given stays a visible blank | `backend/agents/dpr.py` |
| Who owes the business money: aging buckets, typical days to be paid, concentration. The owner marks sales paid or unpaid; nothing is assumed overdue | `backend/agents/receivables.py` |
| Which registrations and licences may apply (FSSAI, Factories Act, shops and establishments and others), each with its source or "verify with your CA" | `backend/agents/compliance_check.py` |
| Raising cash against unpaid invoices (TReDS): conditions from the RBI Directions shown as met, not met or unknown | `backend/agents/fit.py`, `backend/kb/treds.json` |
| After you apply: owner-reported milestones (submitted, acknowledged, bank asked for more, sanctioned, disbursed) with what to do at each; no waiting time is promised | `backend/agents/journey.py` |
| Made-up test businesses with 57 documents (certificates, GST bills, handwritten ledgers, UPI statements) and books | `testdata/synthetic_msmes/`, `scripts/seed_synthetic_msmes.py` |
| Any document on request, from the owner's own records: 10 kinds as PDF, Word, Excel or JSON; every figure shows its source; code checks it; the owner reviews it. Every file the app generates passes a security check and carries a QR code that opens a verify page | `backend/agents/doc_agent.py`, `backend/docgen/`, [docs/DOC_AGENT.md](docs/DOC_AGENT.md) |
| Insights: formulas proposed by a model, accepted only if code validates and backtests them | `backend/agents/math_agent.py`, `backend/analytics/` |
| Quick start with no sign-in: company name and GST number create the profile (unverified demo; every other detail is optional and can be added later). English by default | `backend/accounts.py` (`quick_start`), `POST /auth/start`, `backend/migrations/006_quick_start.sql` |
| Documents helper: asks about the papers banks usually want, one at a time, skip-friendly; "I have it" opens camera or gallery upload, also inside chat | `backend/agents/doc_checklist.py`, `backend/kb/loan_documents.json`, [docs/DOCUMENT_HELPER.md](docs/DOCUMENT_HELPER.md), `sim_ui_v2/docshelper.js` |
| Business Personal Intelligence page and PDF report | `backend/agents/profile.py`, `backend/agents/recommendations.py`, `backend/reports/` |
| Questions about the owner's own documents and books answered from their data | `backend/agents/docqa.py`, `backend/own_answers.py` |
| Screen guide Chrome extension that reads field labels on government and bank pages and says which stored detail belongs where; it never clicks or types | `browser_extension/`, `backend/guide.py` |
| The owner can read and erase what the assistant remembers | `GET` and `DELETE /sim/memory`, `backend/agents/memory.py` |
| A trace of every step in every turn | `backend/trace.py`, `GET /sim/trace/{id}` |
| Opt-in Lyzr-hosted agents behind the same local checks | `backend/agents/lyzr_*.py` |

## Honest limits

- **It is not a bank, a chartered accountant or a lawyer.** It prepares drafts and files for review. Statutory references in findings are pointers for the owner's CA to confirm.
- **It never files or submits anything.** Approval needs a one-time code. The only filing adapter is a sandbox that sends nothing to the GST portal, and its receipts say SIMULATED. Real filing is not built (`backend/filing/sandbox.py`).
- **The credit score is an uncalibrated scorecard.** It is transparent and cannot see gender, caste, religion or region, but it has not been checked against real repayment outcomes, and the code sets `calibrated = False`. A lender would need to validate it before relying on it.
- **A 7B model can still misread a clause.** The faithfulness checker narrows the gap, it does not close it. Retrieval is imperfect; measured figures are in [docs/agent_governance.md](docs/agent_governance.md) section 8.
- **Many state policies are not loaded**, because no current, reachable official text was found (`backend/kb/SOURCES.md`).
- **The WhatsApp channel is paused.** The webhook code exists; the browser app is the working surface (per [docs/system_flowchart.html](docs/system_flowchart.html)).
- **The HTTP API has no authentication.** A browser id selects the business. Do not expose the gateway to the open internet ([docs/API.md](docs/API.md)).
- **A sealed file proves it matches the books at sealing time, not that the books are true.** The notary is this server; an outside timestamp authority is not built.
- **Server-written plan and finding text is English only.**
- **It depends on a lab box** (models, embeddings, OCR) that is not provisioned from this repo ([docs/SETUP.md](docs/SETUP.md)).
- **Tests:** 756 are collected across 54 files. The 727 that existed on 2026-12-03 (all but `test_ui_smoke.py`) passed in about 19 minutes against the lab database; the tests added since were run and pass, but the whole suite has not been re-run ([docs/TESTING.md](docs/TESTING.md)).
- **Documents are drafts.** The document system flags missing or unsupported figures instead of filling them in, and a draft becomes "reviewed" only when the owner says so. Hindi and Kannada wording on the new screens was written by the builder and needs a native speaker's review.

## Quickstart

Full steps and every environment variable: [docs/SETUP.md](docs/SETUP.md). In short, with Postgres reachable, `.env` filled in at `D:\param shavak\project KS\.env`, and `schema.sql` applied:

```powershell
cd "D:\param shavak\project KS"
python -m pip install -r requirements.txt numpy lyzr python-multipart
cd munimai
python -m backend.kb.loader                  # load the scheme library
.\start.ps1                                  # gateway on port 8088, plus the Whisper service if its venv exists
```

Open `http://127.0.0.1:8088/sim/`. The models run on a separate lab box; without it the app starts but cannot answer model questions. Run the tests with `python -m pytest eval -q` from `munimai/`.

## Architecture

```mermaid
flowchart LR
    OWN["Owner: text, voice, bill photo"] --> GW["Gateway: FastAPI and SSE"]
    GW --> LANG["Language: translate, speech"]
    LANG --> RT["Router: keyword intent"]
    RT --> AG["Agents: code and models"]
    AG --> VF["Verifier gate"]
    VF --> OUT["Reply, voice, sealed PDF, bank link"]
    VF -. "rejected once, then verbatim clause" .-> AG
    AG --- DB[("Postgres plus pgvector")]
    AG --- LAB["Lab box: Qwen boss, Gemma worker, embeddings, OCR"]
    AG -. "opt in" .-> LZ["Lyzr agents"]
    LZ -. "same gate" .-> VF
```

Layers, the model split, the month-close state machine and the bank-view flow are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Agents

36 modules in `backend/agents/`. "Model" says whether the module itself calls or hands work to a language model (verified by search; detail in [docs/AGENTS.md](docs/AGENTS.md)).

| Agent | One line | Model |
|---|---|---|
| `scheme` | Answers scheme questions from retrieved official clauses | Yes (boss) |
| `ledger` | Turns bill text into one ledger entry | Yes (worker) |
| `consensus` | Reads a bill several times and arbitrates the fields | Yes (worker) |
| `docqa` | Answers from the owner's own documents | Yes (boss) |
| `general` | Documents, then web, then labelled general knowledge | Yes (boss) |
| `application` | Drafts the loan application and covering letter | Yes (boss, one paragraph) |
| `dossier` | Builds the bank-ready PDF | Indirect (through `scheme`) |
| `compliance` | Computes the GSTR-3B-style draft in paise | Optional (explanation only) |
| `math_agent` | Proposes formulas; code validates them | Yes (boss, optional second model) |
| `verifier` | The gate every claim passes | No |
| `faithfulness` | Checks an answer against the clauses it cites | No |
| `auditor` | Fixed-rule findings over the ledger | No |
| `coordinator` | Month-close state machine | No |
| `credit` | Affordability scorecard | No |
| `readiness` | Books and GST readiness score | No |
| `fit` | Scheme conditions met or not | No |
| `journey` | Loan-readiness plan | No |
| `memory` | What the owner has told it, erasable | No |
| `behaviour` | Behavioural signals from the ledger | No |
| `profile` | Assembles the intelligence profile | No |
| `recommendations` | Fixed-rule next steps | No |
| `bus` | Per-request shared signals | No |
| `document` | Assembles the lender file and lists gaps | No |
| `receivables` | Money owed to the business, aging and typical days to be paid | No |
| `compliance_check` | Registrations and licences that may apply | No |
| `dpr` | Drafts a detailed project report | Yes (boss, two short paragraphs, guarded) |
| `doc_agent` | Builds any requested document from the other agents and checks it | Optional (one cited summary) |
| `lyzr_client`, `lyzr_chat`, `lyzr_team` | Lyzr studio, chat entry point, manager and specialists | Hosted on Lyzr (opt in) |
| `lyzr_tools`, `lyzr_kb`, `lyzr_books` | Local read-only tools and knowledge base for Lyzr agents | Tools are code; the SQL is written by a Lyzr agent |
| `lyzr_bank`, `lyzr_guide`, `lyzr_docwriter` | Optional bank-view note, page explainer and document-summary writer | Hosted on Lyzr (opt in) |

## Repo map

| Path | Contents |
|---|---|
| `backend/gateway.py` | The FastAPI app: all HTTP routes ([docs/API.md](docs/API.md)) |
| `backend/agents/` | The agents above; document recipes in `backend/agents/doc_skills/<kind>/SKILL.md` |
| `backend/docgen/` | The document system: typed document, section builders, checks, renderers, store, feedback report |
| `backend/kb/` | Verbatim official scheme clauses (JSON), fetch and load tools, `SOURCES.md` |
| `backend/filing/` | Approval and filing gate, sandbox adapter |
| `backend/analytics/` | Formula language, backtests, number grounding, series, statistics |
| `backend/connectors/` | Tally, CSV and supplier-file importers |
| `backend/reports/` | PDF report builders |
| `backend/autonomy/` | Optional timer that runs month-close |
| `backend/orchestrator/` | One-shot run script for a single question |
| `backend/config.py`, `llm.py`, `trace.py`, `router.py`, `proof.py`, `bank_view.py`, `docstore.py` | Settings, model adapter, trace, intent router, seals, bank view, document store |
| `schema.sql`, `backend/schema_ext.py` | Database schema ([docs/SCHEMA.md](docs/SCHEMA.md)) |
| `sim_ui/` | Browser app: plain JavaScript, no build step |
| `browser_extension/` | Chrome screen-guide extension |
| `stt/` | Local Whisper speech service (own venv) |
| `eval/` | Tests and benchmarks ([docs/TESTING.md](docs/TESTING.md)) |
| `testdata/` | Three made-up MSMEs with documents and books for testing ([README](testdata/synthetic_msmes/README.md)) |
| `scripts/` | Embedding service, Lyzr setup, benchmark and training scripts |
| `selfloop/` | Self-improvement loop that runs on the lab box |
| `uitest/` | Scripted user-task audit of the browser app |
| `docs/` | Documentation, below |
| `start.ps1` | Starts the gateway and the Whisper service |
| `uploads/`, `traces/` (one level up), `seeds_pending.jsonl`, `webhook_raw.jsonl` | Runtime files, not source |

## Documentation

| File | What it answers |
|---|---|
| [docs/agent_governance.md](docs/agent_governance.md) | What stops the assistant doing something wrong, where each control lives, and its limits |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Layers, model split, data layer, and four diagrams: system, chat turn, month-close, bank view |
| [docs/API.md](docs/API.md) | Every HTTP endpoint, headers, bodies, responses, streaming events |
| [docs/SCHEMA.md](docs/SCHEMA.md) | Every table, constraint, writer and reader, and the guarantees the database enforces |
| [docs/AGENTS.md](docs/AGENTS.md) | Inventory of every agent module: model use, inputs, outputs, tests |
| [docs/DOC_AGENT.md](docs/DOC_AGENT.md) | The document system: kinds, requests, checks, how to add a kind |
| [docs/SETUP.md](docs/SETUP.md) | Environment, variables, database, services, and what could not be verified |
| [docs/TESTING.md](docs/TESTING.md) | Running the suite, what needs what, conventions, adding a test |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | Plain-language terms: schemes, GST, and the system's own vocabulary |
| [docs/ux_audit.md](docs/ux_audit.md) | How the browser app was audited and what changed |
| [docs/system_flowchart.html](docs/system_flowchart.html) | The builder's system map (open in a browser) |
| `docs/samples/`, `docs/img/` | Sample PDFs and screenshots |
| `backend/kb/SOURCES.md` | Which official sources are loaded and which were left out, with reasons |
