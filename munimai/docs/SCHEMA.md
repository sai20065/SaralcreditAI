# Database schema

PostgreSQL with the `vector` (pgvector) extension. 32 tables, defined in eight places (the count comes from `information_schema.tables`, schema `public`):

| Source | Tables | How it is applied |
|---|---|---|
| `schema.sql` | 9 | Run once by hand (see [SETUP.md](SETUP.md)). Starts with `CREATE EXTENSION IF NOT EXISTS vector`. |
| `backend/schema_ext.py` `ensure()` and `_autonomy()` | 14 | Idempotent. Runs at gateway start (`backend/gateway.py`) and from the test fixtures. |
| `backend/agents/memory.py` `ensure()` | 1 | Called by `schema_ext.ensure()`. |
| `backend/agents/journey.py` `ensure()` | 3 | Called by `schema_ext.ensure()`. |
| `backend/docgen/store.py` `ensure()` | 1 | Called by `schema_ext.ensure()`. |
| `backend/bank_view.py` `ensure()` | 2 | Called by `schema_ext.ensure()`. |
| `backend/docgen/passport.py` `ensure()` | 1 | Called by `schema_ext.ensure()`; also called lazily by `passport.issue()`. |
| `backend/docstore.py` `ensure_table()` | 1 | Called by the gateway at start, before `schema_ext.ensure()`. |

`schema_ext.ensure()` also alters existing tables: it adds `businesses.attrs`, `ledger_entries.invoice_no`, `counterparty_gstin`, `external_ref`, `market_facts.value_high` and `insights.notes`, and (through `agents/receivables.py` `ensure()`) `ledger_entries.payment_status`, `due_date` and `settled_on`, and widens two CHECK constraints (`consents.granted_via` gains `web_click`; `ledger_entries.source` gains `tally` and `csv`). The tables below show the resulting columns.

Table creation order matters: `docstore.ensure_table` and every `ensure()` reference `businesses`, so `schema.sql` must be applied first. Applying `schema.sql` is not done by any Python file in the repo (verified by search); the gateway only runs the extensions.

Writers and readers below were found by searching `backend/` and `scripts/` for the table name. 

## Relationship overview

```mermaid
erDiagram
    businesses ||--o{ ledger_entries : has
    businesses ||--o{ consents : grants
    businesses ||--o{ claims : receives
    businesses ||--o{ messages : exchanges
    businesses ||--o{ documents : uploads
    businesses ||--o| business_memory : remembers
    businesses ||--o{ goals : tracks
    goals ||--o{ goal_steps : contains
    businesses ||--o{ application_progress : reports
    businesses ||--o{ generated_documents : drafts
    businesses ||--o{ seals : seals
    businesses ||--o{ bank_links : shares
    bank_links ||--o{ bank_link_visits : logs
    businesses ||--o{ tasks : runs
    tasks ||--o{ findings : produces
    tasks ||--o{ snapshots : freezes
    snapshots ||--o{ approval_codes : unlocks
    snapshots ||--o{ approvals : approved_by
    approvals ||--o{ filing_attempts : filed_as
    businesses ||--o{ gstr2b_lines : imports
    businesses ||--o| autonomy_state : kill_switch
    businesses ||--o{ formulas : proposes
    businesses ||--o{ insights : writes
    businesses ||--o{ business_intelligence : snapshots
    claims ||--o{ claim_citations : cites
    scheme_clauses ||--o{ claim_citations : cited_in
```

`trace_events.business_id` is a nullable reference to `businesses` (ON DELETE SET NULL) and is left out of the diagram. `market_facts`, `library_chunks` and `agent_specs` have no foreign keys.

## DB-enforced guarantees

These hold even if application code is wrong. Each has a test.

| Guarantee | Mechanism | Test |
|---|---|---|
| A blocked claim always records a reason | `claims` CHECK `verdict = 'passed' OR blocked_reason IS NOT NULL` | `eval/test_schema_guarantees.py::test_blocked_claim_must_say_why` |
| Money is integer and non-negative | `ledger_entries.amount_paise BIGINT CHECK (>= 0)` | `test_money_is_integer_paise_and_never_negative` |
| GST rate is basis points, 0 to 10000 | `ledger_entries.gst_rate_bp CHECK BETWEEN 0 AND 10000` | `test_gst_rate_is_basis_points_in_range` |
| Expired or revoked consent is not active | `has_active_consent()` requires `revoked_at IS NULL AND expires_at > now()` | `test_expired_consent_is_not_active`, `test_revoked_consent_is_not_active`, `test_valid_consent_is_active` |
| A clause has a source and a fetch time | `scheme_clauses.source_url`, `source_domain`, `fetched_at` are NOT NULL; `UNIQUE (scheme_code, clause_ref, fetched_at)` | `test_scheme_clause_requires_source_and_fetch_time` |
| A generated agent spec cannot be promoted without passing all its evals | `agent_specs` CHECK `NOT promoted OR (eval_total > 0 AND eval_passed = eval_total)` | `test_generated_agent_cannot_be_promoted_without_passing_evals` |
| Generated-agent recursion is capped | `agent_specs.depth CHECK (depth <= 2)` | `test_generated_agent_recursion_depth_is_capped` |
| One trace sequence number per run | `trace_events UNIQUE (trace_id, seq)` | `test_trace_sequence_is_unique_per_run` |
| A webhook retry is not processed twice | `messages.wa_message_id UNIQUE` plus `ON CONFLICT DO NOTHING` in the gateway | `test_whatsapp_message_id_dedupes_webhook_retries` |
| Snapshots are immutable | Trigger `snapshots_no_update` (BEFORE UPDATE) raises `snapshots are immutable` | `eval/test_filing_gate.py::test_db_refuses_editing_a_snapshot` |
| An approval must match its snapshot's hash | `approvals` FOREIGN KEY `(snapshot_id, snapshot_hash)` references `snapshots (id, sha256)`; `snapshots UNIQUE (id, sha256)` | `test_db_refuses_an_approval_with_the_wrong_hash` |
| A filing cannot exist without a matching approval | `filing_attempts` FOREIGN KEY `(approval_id, snapshot_hash)` references `approvals (id, snapshot_hash)`; `approvals UNIQUE (id, snapshot_hash)` | `test_db_refuses_filing_without_an_approval` |
| Sandbox receipts are always simulated | `filing_attempts` CHECK `adapter <> 'sandbox' OR simulated` | `test_db_labels_sandbox_receipts_simulated` |
| At most one successful filing per approval | Partial unique index `one_filing_per_approval` on `filing_attempts (approval_id) WHERE status = 'filed'` | `test_happy_path_prepare_approve_file` checks that a second `file_return` leaves one row; the gate returns early, so the index itself is not exercised directly (unverified) |
| Task state is one of nine values | `tasks.state` CHECK list | `eval/test_filing_gate.py` (state flow tests) |
| An imported ledger row is not inserted twice | Partial unique index `ledger_external_ref_idx` on `(business_id, external_ref) WHERE external_ref IS NOT NULL` | `eval/test_virtual_ca_offline.py::test_csv_import_and_bad_rows` covers parsing only; the index itself is not directly tested (unverified) |

What the database cannot express and the gate in `backend/filing/gate.py` checks instead: the one-time code, open critical findings, the kill switch, and that the live ledger still produces the approved return.

## Core tables (`schema.sql`)

### `businesses`

One row per owner or demo business.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `whatsapp_phone` | TEXT NOT NULL UNIQUE | Identity key. `web:<munim id>` for browser users; `+<number>` for WhatsApp. |
| `display_name` | TEXT NOT NULL | |
| `language` | TEXT NOT NULL DEFAULT `kn` | CHECK in `hi`, `kn`, `en` |
| `udyam_number`, `gstin` | TEXT | Auto-filled from an uploaded certificate when empty (`docstore.save_upload`). |
| `is_synthetic` | BOOLEAN NOT NULL DEFAULT TRUE | Demo data is always flagged. |
| `created_at` | TIMESTAMPTZ | |
| `attrs` | JSONB NOT NULL DEFAULT `{}` | Added by `schema_ext`. Scheme-fit answers. |

There is no gender, caste, religion or region column. This is relied on by the fairness tests ([agent_governance.md](agent_governance.md)).

Writers: `backend/gateway.py` (create, profile, fit), `backend/docstore.py` (identifiers), `backend/orchestrator/run_once.py`, setup scripts. Readers: most agents.

### `ledger_entries`

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `business_id` | BIGINT NOT NULL | FK `businesses` ON DELETE CASCADE |
| `entry_date` | DATE NOT NULL | |
| `direction` | TEXT NOT NULL | CHECK `in` or `out` |
| `amount_paise` | BIGINT NOT NULL | CHECK `>= 0`. Gross, tax-inclusive. |
| `category` | TEXT NOT NULL | |
| `counterparty` | TEXT | |
| `gst_rate_bp` | INTEGER | CHECK 0 to 10000 (1800 is 18%) |
| `source` | TEXT NOT NULL | CHECK in `bill_photo`, `voice`, `text`, `upi`, `manual`, `tally`, `csv` |
| `source_media_id` | TEXT | |
| `ocr_confidence` | REAL | CHECK 0 to 1 |
| `needs_review` | BOOLEAN NOT NULL DEFAULT FALSE | Excluded from returns and seals until confirmed. |
| `raw_extraction` | JSONB | What the model returned, for traceability. |
| `created_at` | TIMESTAMPTZ | |
| `invoice_no`, `counterparty_gstin`, `external_ref` | TEXT | Added by `schema_ext`. |
| `payment_status` | TEXT | Added by `agents/receivables.py`. CHECK `pending` or `paid`; NULL means the owner has not said, and is never treated as overdue. |
| `due_date`, `settled_on` | DATE | Added by `agents/receivables.py`. Set by the owner through `POST /sim/receivables/{id}/payment`. |

Index `ledger_business_date_idx (business_id, entry_date DESC)`. Writers: `agents/ledger.py`, `connectors/base.py` (imports), `gateway.py` (delete, confirm). Readers: auditor, compliance, credit, readiness, behaviour, `proof.py`, `filing/gate.py`, `own_answers.py`, `analytics/series.py`.

### `consents`

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `business_id` | BIGINT NOT NULL | FK ON DELETE CASCADE |
| `purpose` | TEXT NOT NULL | The app uses `loan_eligibility_assessment`. |
| `scope` | TEXT[] NOT NULL | The web toggle writes `{ledger}`. |
| `granted_at` | TIMESTAMPTZ | |
| `expires_at` | TIMESTAMPTZ NOT NULL | The web toggle sets 90 days. |
| `revoked_at` | TIMESTAMPTZ | |
| `artefact_ref` | TEXT | Reserved for an Account Aggregator artefact id. Nothing writes it. |
| `granted_via` | TEXT NOT NULL | CHECK in `whatsapp_reply`, `aa_flow`, `simulated`, `web_click` |

Function `has_active_consent(business, purpose)` is the single check used by the Verifier and agents. Partial index `consent_active_idx` where `revoked_at IS NULL`. Writer: `POST /sim/consent`.

### `scheme_clauses`

The citable knowledge base.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `scheme_code`, `clause_ref` | TEXT NOT NULL | |
| `clause_text` | TEXT NOT NULL | Verbatim official text. |
| `source_url`, `source_domain` | TEXT NOT NULL | Domain checked against `CITATION_ALLOWLIST` at load time. |
| `fetched_at` | TIMESTAMPTZ NOT NULL | The rule version. |
| `superseded_at` | TIMESTAMPTZ | Set when a newer fetch replaces it; rows are never deleted. |
| `embedding` | vector(1024) | BGE-M3 vectors from `python -m backend.kb.embed`. |

`UNIQUE (scheme_code, clause_ref, fetched_at)`; partial index `clause_current_idx (scheme_code) WHERE superseded_at IS NULL`. Writers: `backend/kb/loader.py` (insert and supersede), `backend/kb/embed.py` (embedding). Readers: Scheme, Fit, Verifier, Dossier, Lyzr tools.

### `claims` and `claim_citations`

| Table | Columns | Notes |
|---|---|---|
| `claims` | `id`, `business_id` (FK CASCADE), `trace_id` UUID, `agent`, `claim_text`, `verdict` (CHECK `passed`/`blocked`), `blocked_reason`, `created_at` | One row per Verifier check. Writer: `agents/verifier.py`. |
| `claim_citations` | `claim_id` (FK `claims` CASCADE), `clause_id` (FK `scheme_clauses`), PK `(claim_id, clause_id)` | Clauses that supported a claim. Writer: `agents/verifier.py`. |

Nothing in `backend/` reads these tables; they are an audit record (read by `eval/test_verifier.py`). Note the `claims.trace_id` the Verifier writes is a fresh UUID, not the turn's trace id (`agents/verifier.py`).

### `trace_events`

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `trace_id` | UUID NOT NULL | One per inbound message. |
| `seq`, `parent_seq` | INTEGER | `UNIQUE (trace_id, seq)` |
| `business_id` | BIGINT | FK ON DELETE SET NULL |
| `agent` | TEXT NOT NULL | |
| `event_type` | TEXT NOT NULL | CHECK in `message_in`, `route`, `agent_start`, `tool_call`, `tool_result`, `llm_call`, `verifier`, `agent_end`, `message_out`, `error` |
| `tool_name` | TEXT | |
| `payload` | JSONB NOT NULL | Secret-like keys are redacted by `backend/trace.py`. |
| `latency_ms`, `tokens_in`, `tokens_out` | INTEGER | |
| `created_at` | TIMESTAMPTZ | |

Index `trace_lookup_idx (trace_id, seq)`. Writer: `backend/trace.py`, which also writes a JSONL file per trace. `GET /sim/trace/{id}` reads the file, not this table.

### `messages`

`id`, `business_id` (FK CASCADE), `trace_id`, `direction` (CHECK `in`/`out`), `channel` (default `whatsapp`), `wa_message_id` (UNIQUE), `msg_type` (CHECK `text`, `audio`, `image`, `document`), `body`, `media_path`, `language`, `created_at`. Index `messages_business_idx`. Writer: the WhatsApp path in `backend/gateway.py` only (inbound insert and outbound reply). Browser chat does not write here. No reader in `backend/`.

### `agent_specs`

`id`, `name`, `spec` JSONB, `created_by` (default `karigar`), `depth` (CHECK `<= 2`), `eval_passed`, `eval_total`, `promoted`, `created_at`. CHECK on promotion (see guarantees). No code in `backend/` or `scripts/` writes or reads it; only `eval/test_schema_guarantees.py` exercises the constraints. Treat it as reserved.

## Month-close and filing tables (`backend/schema_ext.py`)

| Table | Columns and constraints | Writers | Readers |
|---|---|---|---|
| `autonomy_state` | `business_id` PK (FK CASCADE), `enabled` BOOLEAN DEFAULT TRUE, `updated_at`. Absence of a row means enabled. | `filing/gate.set_autonomy` | `gate.autonomy_enabled` (coordinator, journey, scheduler) |
| `tasks` | `id` PK, `business_id` FK, `kind`, `idempotency_key` UNIQUE, `state` CHECK (`queued`, `preparing`, `self_audit`, `verifier`, `ready_for_review`, `approved`, `filed`, `blocked`, `escalated`), `period_start`, `period_end`, `max_steps` DEFAULT 12, `steps_used`, `deadline_at`, `note`, `snapshot_id`, `created_at`, `updated_at` | `agents/coordinator.py`, `filing/gate.py` | coordinator, `profile.py`, `gateway.py` |
| `findings` | `id`, `business_id` FK, `task_id` FK SET NULL, `rule`, `severity` CHECK (`info`, `warn`, `critical`), `entry_ids` BIGINT[], `message`, `rule_ref`, `status` CHECK (`open`, `acknowledged`, `resolved`), `created_at` | `agents/auditor.py` | coordinator, gate (open critical count), `gateway.py`, `profile.py` |
| `snapshots` | `id`, `business_id` FK, `task_id` FK SET NULL, `kind`, `payload` JSONB, `sha256`, `created_at`, `UNIQUE (id, sha256)`; BEFORE UPDATE trigger blocks edits | `filing/gate.create_snapshot` | gate, `gateway.py` |
| `approval_codes` | `id`, `snapshot_id` FK CASCADE, `code_hash`, `expires_at`, `used_at`. Plain code is never stored. | `gate.issue_code`, `gate.approve` (marks used) | gate |
| `approvals` | `id`, `business_id` FK, `snapshot_id`, `snapshot_hash`, `approver`, `approved_at`; composite FK to `snapshots (id, sha256)`; `UNIQUE (id, snapshot_hash)` | `gate.approve` | gate, `gateway.py` |
| `filing_attempts` | `id`, `business_id` FK, `approval_id`, `snapshot_hash`, `adapter`, `simulated` DEFAULT TRUE, `status` CHECK (`filed`, `failed`), `receipt` JSONB, `created_at`; composite FK to `approvals (id, snapshot_hash)`; CHECK `adapter <> 'sandbox' OR simulated` | `gate.file_return` | Verifier (receipt check), gate, `gateway.py` |
| `gstr2b_lines` | `id`, `business_id` FK, `supplier_gstin`, `supplier_name`, `invoice_no` NOT NULL, `invoice_date`, `taxable_paise`, `tax_paise`; `UNIQUE (business_id, supplier_gstin, invoice_no)` | `POST /sim/import` (kind `gstr2b`) | `agents/auditor.py` |

## Analytics tables (`backend/schema_ext.py`)

| Table | Columns and constraints | Writers | Readers |
|---|---|---|---|
| `formulas` | `id`, `business_id` FK (nullable), `name`, `expression`, `kind` CHECK (`predictive`, `descriptive`), `target`, `unit`, `rationale`, `source` CHECK (`seed`, `llm`), `status` CHECK (`validated`, `rejected`, `indicative`, `descriptive`), `evidence` JSONB, `created_at`; `UNIQUE (business_id, expression)` | `agents/math_agent.py` | `GET /sim/insights` |
| `insights` | `id`, `business_id` FK, `task_id` FK SET NULL, `title`, `body`, `numbers` JSONB, `grounded` BOOLEAN, `notes` JSONB, `created_at` | `agents/math_agent.py` | `GET /sim/insights` |
| `market_facts` | `id`, `sector`, `metric`, `value`, `value_high`, `unit`, `quote`, `url`, `official` BOOLEAN, `query`, `fetched_at` | `analytics/market.py` | `agents/profile.py` |
| `library_chunks` | `id`, `book`, `section`, `text`, `license`, `nc` BOOLEAN, `source_url`, `attribution`; GIN full-text index `library_fts_idx` | `analytics/library.py` (via `scripts/ingest_library.py`) | `analytics/library.py` |
| `business_intelligence` | `id`, `business_id` FK, `snapshot` JSONB, `signature` (SHA-256 of the payload), `created_at`; `UNIQUE (business_id, signature)` | `agents/profile.assemble` (idempotent on signature) | none found; history for diffing |
| `seals` | `id`, `token` UNIQUE, `business_id` FK, `kind`, `sealed_at`, `entries`, `first_date`, `last_date`, `total_in_paise`, `total_out_paise`, `ledger_head`, `docs_digest`, `root`, `snapshot` JSONB, `pdf_sha256` | `proof.create_seal`, `proof.record_pdf_hash` | `proof.verify`, `bank_view.py`, `gateway.py` |

`seals.snapshot` holds the sealed entries and document hashes, so a verify page can recompute the hash chain without trusting the live ledger. See `backend/proof.py`.

## Feature tables (created by feature modules)

| Table | Columns and constraints | Writers | Readers |
|---|---|---|---|
| `business_memory` | `business_id` PK (FK CASCADE), `profile` JSONB, `recent` JSONB, `turns`, `updated_at` | `agents/memory.record_turn`, `forget` | `memory.view`, `context` |
| `goals` | `id`, `business_id` FK CASCADE, `kind`, `state` CHECK (`active`, `completed`, `blocked`), timestamps; `UNIQUE (business_id, kind)` | `agents/journey.py` | `journey.py` |
| `goal_steps` | `goal_id` FK CASCADE, `seq`, `key`, `title`, `agent`, `status` CHECK (`done`, `needs_you`, `pending`), `detail`, `action`, `updated_at`; PK `(goal_id, seq)` | `agents/journey.py` | `journey.py` |
| `application_progress` | `business_id` FK CASCADE, `stage` CHECK (`submitted`, `acknowledged`, `queried`, `sanctioned`, `disbursed`), `reported_on` DATE, `note`, `created_at`; PK `(business_id, stage)`. Only what the owner reports; nothing is inferred from a bank. | `agents/journey.report`, `undo` | `journey.tracker` |
| `generated_documents` | `id`, `business_id` FK CASCADE, `kind`, `fmt`, `context` JSONB, `ir` JSONB (the typed document; NULL for documents built by the dossier, application or DPR agents), `sha256`, `status` CHECK (`draft`, `reviewed`; only `mark_reviewed` sets `reviewed`), `flags` JSONB, `metrics` JSONB, `model_used`, `duration_ms`, `rating` 1 to 5, `feedback`, `created_at`, `reviewed_at`; index `generated_documents_business_idx` | `docgen/store.save`, `record_feedback`, `mark_reviewed` | `docgen/store.get`, `list_for`, `agents/doc_agent.render_stored`, `docgen/learn.py` |
| `documents` | `id`, `business_id` FK CASCADE, `filename`, `path`, `kind`, `text` (masked), `summary`, `facts` JSONB, `include_in_bank_file` BOOLEAN, `created_at`; index `documents_business_idx` | `backend/docstore.py` | docstore, dossier, journey, `bank_view.py`, `proof.py` |
| `document_seals` | `token` PK (20 hex characters, 80 random bits), `business_id` FK CASCADE, `doc_id` (the `generated_documents` row, set after it is stored; no FK because delegated and export files have none), `kind`, `title`, `fmt` (`pdf`, `docx`, `xlsx`, `json`, `png`), `content_sha256`, `file_sha256` (of the stamped file as delivered), `checks` JSONB (the security check result), `issued_at`, `revoked_at`; index `document_seals_doc_idx (business_id, doc_id)`. One row per file issued, so the same document in two formats has two tokens | `backend/docgen/passport.issue`, `link`, `revoke` | `passport.verify`, `file_matches`, `GET /verify/d/{token}` |
| `bank_links` | `id`, `token` UNIQUE, `business_id` FK CASCADE, `seal_token`, `report` JSONB, `pdf` BYTEA, `created_at`, `expires_at`, `revoked_at` | `backend/bank_view.py` | `bank_view.py` |
| `bank_link_visits` | `id`, `link_id` FK CASCADE, `visited_at`, `what` (`page` or `pdf`), `ip`, `agent` | `bank_view.open_link` | `bank_view.list_links` |

`documents.text` is stored with Aadhaar and PAN masked; the original file stays on disk under `uploads/<business id>/` (`UPLOAD_ROOT` in `backend/docstore.py`). `bank_links.pdf` stores the sealed PDF in the database, so a link serves the file frozen at creation.

## Not in the database

- Trace files: `traces/<trace_id>.jsonl` (`TRACE_DIR` in `backend/config.py`).
- Unsent training seeds: `seeds_pending.jsonl` (`backend/seeds.py`).
- Raw webhook bodies: `webhook_raw.jsonl` (`backend/gateway.py`).
- Uploaded originals: `uploads/`.
