# Architecture

SaralcreditAI is one FastAPI process (`backend/gateway.py`) in front of Postgres, three local model servers on a lab box, a local speech service, and an optional Lyzr track. Language models read and write text. Code computes numbers, applies rules and decides what is shown. This page describes the layers, the model split, the data layer and four flows. The control list itself is in [agent_governance.md](agent_governance.md) and is not repeated here.

Facts here are drawn from the code and from [system_flowchart.html](system_flowchart.html) (the builder's map dated 2026-12-03). Where the two disagree, this page follows the code and says so.

## 1. Layers

| Layer | What it holds | Where |
|---|---|---|
| Channels | Browser app (Chat, Close the month, Insights, Intelligence tabs); Chrome side-panel extension "SaralCredit Guide"; WhatsApp webhook (code present, channel paused per the system map) | `sim_ui/`, `browser_extension/`, `backend/gateway.py` (`/webhook`) |
| Language | Detect language, translate to English, translate the reply back, speak Hindi and Kannada. English speech goes to local Whisper first, Bhashini is the fallback. | `backend/voice.py`, `backend/bhashini_client.py`, `backend/stt.py`, `stt/stt_service.py` |
| Router | Keyword and regex intent classifier. No model. | `backend/router.py` |
| Agents | Local LLM-calling, deterministic, and Lyzr-hosted agents. | `backend/agents/` ([AGENTS.md](AGENTS.md)) |
| Verifier gate | Citation, rule version, consent, no-filing, number grounding, faithfulness. | `backend/agents/verifier.py`, `backend/agents/faithfulness.py` |
| Document passport | Security check on every generated file (identity numbers, secrets, internal details, other businesses' identifiers, active content), then a QR code and code stamped on it and recorded; a failed check blocks delivery. | `backend/docgen/security.py`, `backend/docgen/passport.py` |
| Outputs | Text, spoken clips, PDF or PNG answers, sealed bank file, loan application draft, share link for a bank | `backend/proof.py`, `backend/bank_view.py`, `backend/export.py`, `backend/reports/` |
| Data | Postgres with pgvector; trace files; uploaded originals | [SCHEMA.md](SCHEMA.md) |
| Autonomy | Month-close coordinator, approval and filing gate (sandbox), optional timer | `backend/agents/coordinator.py`, `backend/filing/`, `backend/autonomy/scheduler.py` |

Not every path goes through every layer. Deterministic answers (saved GSTIN, money in and out, the loan-readiness plan, scheme fit) are computed by code and do not touch a model. Deliverables (bank file, application, export) take a separate branch before the general question path (`_special` in `backend/gateway.py`).

## 2. System diagram

```mermaid
flowchart LR
    subgraph CH["Channels"]
        UI["Browser app sim_ui"]
        EXT["Guide extension"]
        WA["WhatsApp webhook"]
    end
    subgraph GW["Gateway: backend/gateway.py"]
        LANG["Language: translate, STT, TTS"]
        RT["Router: keyword intent"]
    end
    subgraph AG["Agents"]
        LOC["Local LLM agents: scheme, ledger, docqa, general, application, math"]
        DET["Deterministic agents: fit, readiness, credit, auditor, coordinator, journey"]
        LZ["Lyzr agents, opt in"]
    end
    VF["Verifier gate"]
    subgraph OUT["Outputs"]
        TXT["Reply text and voice"]
        PDF["Sealed PDFs with QR and security check"]
        BL["Bank link"]
    end
    subgraph DATA["Data"]
        PG[("Postgres plus pgvector")]
        TR["Trace files"]
    end
    subgraph LAB["Lab box"]
        BOSS["Boss: Qwen2.5-7B, GPU"]
        WORK["Worker: Gemma 3 4B, CPU"]
        MATH["Math: Gemma 3n, RAM"]
        EMB["Embeddings: BGE-M3, CPU"]
        OCR["OCR: EasyOCR"]
    end
    STT["Whisper, local"]
    BH["Bhashini"]
    UI --> LANG
    EXT --> GW
    WA --> GW
    LANG --> RT --> AG
    LANG --- STT
    LANG --- BH
    LOC --- BOSS
    LOC --- WORK
    LOC --- MATH
    LOC --- EMB
    LOC --- OCR
    AG --> VF --> OUT
    VF -. "blocked claim" .-> AG
    AG --- PG
    VF --- PG
    GW --- TR
    LZ -. "answer returns to the gate" .-> VF
```

## 3. Model split

| Role | Model | Host | Used for | Defined in |
|---|---|---|---|---|
| boss | Qwen2.5-7B-Instruct (AWQ), served by vLLM, OpenAI-compatible | Lab box GPU | Scheme answers, general answers, document Q and A, application purpose paragraph, math proposals and insight text | `LLMSettings.from_env`, `_llm` in `backend/gateway.py` |
| worker | Gemma 3 4B-it (Q4 GGUF), llama.cpp | Lab box CPU and RAM | Bill-field extraction, document summaries | `LLMSettings.from_env_worker`, `_ledger_llm` |
| math | Gemma 3n E4B (Q4 GGUF), llama.cpp | Lab box RAM | Optional second opinion on formula proposals when `MATH_SECOND_OPINION=1` and the server answers a health check | `LLMSettings.from_env_math`, `_math_llm` |
| OLMoE candidate | OLMoE-1B-7B-0125-Instruct (Q4 GGUF) | Lab box RAM | Nothing yet. Settings exist so it can be benchmarked against the worker; no agent uses it. | `LLMSettings.from_env_olmoe` |
| embeddings | BAAI/bge-m3, 1024 dimensions | Lab box CPU | Dense retrieval over `scheme_clauses.embedding`. If the service is down, retrieval falls back to BM25. | `scripts/embed_service.py`, `backend/embed_client.py` |
| OCR | EasyOCR | Lab box, a warm service on port 8096 (GPU capped at 2.5 GB), SSH as fallback | Bill photo and scanned PDF to text; turns sideways pages | `backend/ocr.py`, `scripts/ocr_service.py` |
| speech | faster-whisper `small.en`, int8 | This machine, separate venv | English speech to text | `stt/stt_service.py` |
| Hindi, Kannada speech and translation | Bhashini (government API) | Remote | ASR, TTS and translation for `hi` and `kn` | `backend/bhashini_client.py` |

Hardware limits are enforced, not assumed: the boss owns the GPU against a 17 GiB budget (`VRAM_CAP_MIB`), and the helper models share a 30 GiB RAM cap (`WORKER_RAM_CAP_MIB`). `GET /sim/status` reports live use. See [agent_governance.md](agent_governance.md) section 7.

Retrieval note: the system map shows dense plus BM25 fusion as planned. The code does it already: `SchemeAgent.retrieve` in `backend/agents/scheme.py` fuses the two with reciprocal rank fusion whenever `embed_client.embed` answers, and records `last_method` as `hybrid` or `bm25`. The measured effect is in [agent_governance.md](agent_governance.md) section 8.

### Lyzr track

A separate, opt-in path (`LYZR_CHAT=1`) for the competition's hosted-agent requirement. The self-hosted stack is the default and is untouched when it is off.

| Piece | Behaviour | Where |
|---|---|---|
| Hosted agents | `manager`, `eligibility`, `documents`, `readiness`, `bank-note`, `guide` | `backend/agents/lyzr_agents.json` (names only), [AGENTS.md](AGENTS.md) |
| Tools | Run on this machine over a database login that can read `scheme_clauses` only; the books tool reads one monthly summary view, no ledger table | `backend/agents/lyzr_tools.py`, `lyzr_books.py` |
| Gate | A hosted answer is shown only if every cited clause came from the retrieval tool and it passes the same Verifier. Otherwise the local agent answers. | `backend/agents/lyzr_chat.py` |
| Data boundary | Only the made-up demo business is sent (`lyzr_team.is_demo`); Aadhaar and PAN are masked first | `backend/agents/lyzr_team.py`, `lyzr_chat.py` |
| Cost control | Opt-in per run; "explain this page" is capped at 20 per business per day | `backend/gateway.py` |


### Offline improvement loop

`selfloop/` runs on the lab box: the worker generates scenario variety, code supplies every number and label, a candidate Qwen adapter is fine-tuned, and it is promoted only if it scores strictly better on held-out scenarios (`selfloop/loop.py`). The gateway forwards real inputs to it as fire-and-forget seeds (`backend/seeds.py`); undelivered seeds are kept in `seeds_pending.jsonl`. This loop does not run inside a request.

## 4. Data layer

A Postgres schema with pgvector, 31 tables, no ORM (plain `psycopg` SQL). Table-by-table detail, writers, readers and the database-enforced guarantees are in [SCHEMA.md](SCHEMA.md). Three properties shape the design:

- The `businesses` table has no gender, caste, religion or region column, so scoring code cannot read one.
- Snapshots, approvals and filing attempts are chained by composite foreign keys on a SHA-256 hash, and a trigger blocks edits to snapshots.
- Official clauses are append-only: a re-fetch marks older rows `superseded_at` and keeps them, so old citations still resolve.

Outside the database: `traces/` (one JSONL file per turn), `uploads/` (original documents), `seeds_pending.jsonl`, `webhook_raw.jsonl`. The knowledge base source files are 21 JSON files in `backend/kb/` (one per scheme or state policy; `treds.json` is the RBI TReDS Directions, 2026), with rejected sources listed in `backend/kb/SOURCES.md`.

## 5. Trust controls, summarised

Each is enforced in code or in the database. The full list, with limits, is in [agent_governance.md](agent_governance.md).

| Control | Mechanism |
|---|---|
| Models do not do arithmetic, rules or filings | Integer paise in code; fixed rule engines; keyword router |
| Claims are checked before the owner sees them | Verifier: citation, rule version, consent, no-filing, number grounding, faithfulness; one revision, then verbatim clause or "I can't confirm that yet" |
| Only official text is cited | Domain allowlist at load time (`backend/config.py`, `backend/kb/loader.py`) |
| Nothing is filed without a person | One-time code, immutable hashed snapshot, database foreign keys, sandbox adapter with SIMULATED receipts |
| Bounded autonomy | Step budget, deadline, per-business kill switch, state saved after every step |
| Owner controls memory | `GET` and `DELETE /sim/memory` |

## 6. One chat turn

Sequence for `POST /sim/chat` with a typed Hindi question about a scheme (`_chat_stream` and `_handle_question` in `backend/gateway.py`).

```mermaid
sequenceDiagram
    participant O as Owner
    participant B as Browser
    participant G as Gateway
    participant L as Bhashini
    participant R as Router
    participant S as Scheme agent
    participant M as Boss model
    participant V as Verifier
    participant D as Postgres
    O->>B: types question
    B->>G: POST /sim/chat with X-Munim-Id
    G-->>B: event start with trace id
    G->>L: translate Hindi to English
    G-->>B: event understood
    G->>R: classify English text
    R-->>G: intent eligibility
    G-->>B: event stage thinking
    G->>S: answer question
    S->>D: retrieve current clauses
    S->>M: clauses plus question
    M-->>S: answer and cited clause ids
    S->>S: drop ids not retrieved
    S-->>G: answer and claim
    G->>V: check claim
    V->>D: clauses current, consent, record claim
    alt passed
        V-->>G: passed with valid ids
    else rejected
        V-->>G: reasons
        G->>S: answer again with reasons, once
        G->>V: check again
    end
    G->>D: record turn in business memory
    G->>L: translate reply to Hindi
    G-->>B: event reply
    G-->>B: events clip, then done
```

Two stages decide where a turn goes, both in `backend/gateway.py`.

1. **Deliverables first** (`_chat_stream`). After translation to English, `classify` runs. If the intent is `dossier`, `application`, `dpr`, `document`, `export`, `fit` or `readiness`, `_special` handles it and the stream ends there. `dpr` opens the project-report form (`action: open_dpr`). `document` hands the words to the document system (below), then sends the reply, a `file` event and a `card` event of kind `document` with the review list.
2. **Questions** (`_handle_question`), in order: canned replies for greeting, thanks, capability and documents; `receivables` and `compliance_check`, answered from code over the owner's books and profile with no model; answers from the owner's saved details (`own_answers.detail`); the Lyzr answer if enabled; answers about money in the books (`own_answers.books`); behaviour signals loaded onto the per-request bus; then fit, readiness and journey intents; then non-eligibility questions to the general chain (own documents, then web, then labelled general knowledge). If the second Verifier check fails and the failure is "unfaithful", the gateway returns the cited clause text verbatim; any other failure returns "I can't confirm that yet".

Routing notes (`backend/router.py`, tested in `eval/test_router_new_intents.py`): a question about raising cash against unpaid invoices (TReDS, factoring, discounting, "cash against my bills") goes to `eligibility`, the cited scheme path, and is checked before the receivables patterns, because it contains words like "unpaid invoices" but is a financing question. "Who owes me money" stays with `receivables`.

### Document system

Any document a person asks for, built from their own records, checked in code, and rendered as PDF, Word, Excel or JSON. Full design, document kinds and how to add one: [DOC_AGENT.md](DOC_AGENT.md).

```mermaid
flowchart LR
    Q["Request in words<br/>or an explicit kind"] --> P["plan.py<br/>(regex and recipe triggers, no model)"]
    P -->|unclear| C["Question with choices<br/>never a guess"]
    P -->|clear| S["sections.py<br/>builders over the existing agents"]
    S --> D["Typed document (ir.py)<br/>every figure carries its source"]
    D --> V["validate.py<br/>code-only checks and flags"]
    V --> M["One summary paragraph<br/>(optional model, cites numbered facts)"]
    M -->|fails the check| T["Fixed template"]
    M --> R["render.py<br/>PDF, Word, Excel, JSON"]
    T --> R
    R --> ST["store.py<br/>draft, rating, audit log"]
    ST -->|owner action only| RV["reviewed"]
```

The model never writes a figure. Documents that already have their own builder (`bank_ready_pack`, `loan_application`, `dpr`) delegate to the dossier, application and DPR agents and are PDF only.

## 7. Month-close state machine

From `backend/agents/coordinator.py` and `backend/filing/gate.py`. The coordinator stops at `ready_for_review`; only the gate can move a task further, and only with the owner's code.

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> preparing: step
    preparing --> self_audit: GST draft computed
    self_audit --> verifier: findings saved
    verifier --> ready_for_review: Verifier passes, snapshot created
    verifier --> blocked: Verifier fails
    ready_for_review --> approved: owner code accepted
    approved --> filed: sandbox receipt, books unchanged
    queued --> blocked: kill switch off
    preparing --> blocked: kill switch off
    self_audit --> blocked: kill switch off
    verifier --> blocked: kill switch off
    queued --> escalated: step or time budget exceeded
    preparing --> escalated: budget exceeded
    self_audit --> escalated: budget exceeded
    verifier --> escalated: budget exceeded
    ready_for_review --> queued: reopen
    blocked --> queued: reopen
    escalated --> queued: reopen
    filed --> [*]
```

- **Steps.** `preparing` computes the GSTR-3B-style draft with `explain=False`. `self_audit` runs the Auditor and, when the gateway supplies one, the Math agent as an optional analyser; an analyser failure never blocks the close. `verifier` checks a short claim, then writes an immutable snapshot with a SHA-256 hash.
- **Approval.** `POST /sim/code` issues a six-digit code (valid 10 minutes, stored as a hash). `POST /sim/approve` refuses while critical findings are open, consumes the code once, and inserts an `approvals` row whose hash must match the snapshot.
- **Filing.** `POST /sim/file` re-derives the return from the live ledger. If the hash differs it raises `StaleApproval`. Otherwise the sandbox adapter returns a receipt labelled SIMULATED. A second call returns the same receipt. The real adapter is a stub that stays disabled (`backend/filing/sandbox.py`).
- **Rails.** The kill switch (`autonomy_state`) and the budget (`max_steps` 12 by default, `deadline_at`) are checked before each step. `POST /sim/close` calls `reopen` first, which returns an unfinished or stopped task to `queued` for a fresh run; a task already `approved` or `filed` is not reopened.
- **Timer.** If `AUTONOMY_TICK_S` is set, `backend/autonomy/scheduler.py` creates and runs each business's close for the last full month in the background. It is off by default.

## 8. Bank-view flow

A frozen, revocable view for a lender (`backend/bank_view.py`, `backend/proof.py`, routes in `backend/gateway.py`).

```mermaid
flowchart TD
    A["Owner: POST /sim/bank-link"] --> B{"Reviewed ledger entries exist?"}
    B -- "no" --> X["Error: add entries first"]
    B -- "yes" --> C["Build bank file PDF: dossier agent"]
    C --> D["Create seal: SHA-256 hash chain over entries and document hashes"]
    D --> E["Build frozen report: books by month, sources, schemes, readiness, credit if consent"]
    E --> F{"LYZR_CHAT on, demo business, consent?"}
    F -- "yes" --> G["Lyzr note, gated, appended inside the seal"]
    F -- "no" --> H["Stamp QR and root on the PDF"]
    G --> H
    H --> I["Store PDF hash, insert bank_links row, valid 7 days"]
    I --> J["Owner shares the link"]
    J --> K["Officer: GET /bank/token"]
    K --> L{"Not revoked and not expired?"}
    L -- "no" --> M["404: link not available"]
    L -- "yes" --> N["Log visit: IP, agent, page or pdf"]
    N --> O["Render frozen report with seal status"]
    O --> P["Officer scans QR: GET /verify/token"]
    P --> Q["Recompute chain, compare with live books"]
    Q --> R["Optional: upload PDF to POST /verify/token/check, must be byte-identical"]
```

Limits stated by the code: the notary is this server, so an operator could rewrite history (`backend/proof.py` says an outside timestamp authority would be needed); the credit band is shown only with active consent and is not calibrated; the owner can revoke at any time (`POST /sim/bank-link/{id}/revoke`).

## 9. What is not built

- Real GST filing or loan submission. The sandbox adapter is the only one that runs.
- Push notifications. Intelligence and readiness are pulled when the owner opens them.
- Authentication on the HTTP API ([API.md](API.md)).
- Outside timestamping of seals.
- A server-side unit that survives a laptop restart: the gateway and Whisper service start from `start.ps1` and are not installed as services (`start_munimai.ps1` in the parent folder says the same).
