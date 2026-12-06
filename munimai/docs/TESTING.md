# Testing

The suite lives in `eval/` and runs with pytest. Test files are named `eval/test_*.py`. There is no `conftest.py`, no `pytest.ini` and no `pyproject.toml`; every file carries its own fixtures.

## Running

From `D:\param shavak\project KS\munimai`:

```powershell
python -m pytest eval -q                       # everything
python -m pytest eval/test_verifier.py -v      # one file
python -m pytest eval -q -k "fairness"         # by name
python -m pytest eval --collect-only -q        # list tests without running them
```

Run from `munimai/` with `python -m pytest` (not bare `pytest`). Some files import `eval.test_verifier` (for example `eval/test_lyzr_team.py`) and others import `backend.*`; `python -m` puts the current folder on the path so both resolve.

### Counts

Counted with `python -m pytest eval --collect-only -q` on 2026-12-05:

| Measure | Value |
|---|---|
| Test files | 57 |
| Tests collected | 845 (836 without `test_ui_smoke.py`, which needs a running gateway) |
| Verified pass count | 727 of 727 (everything except `test_ui_smoke.py`) on 2026-12-03, before the synthetic-data work. After the document passport was added, on 2026-12-05, these were re-run and all passed: the 17 passport tests, the 322 tests in the 13 other document, report, gateway, project-report, innovations, synthetic-data and post-application files (`test_doc_agent`, `test_docgen_*`, `test_gateway_gap_agents`, `test_reports`, `test_lyzr_docwriter`, `test_dpr`, `test_innovations`, `test_synthetic_msmes`, `test_post_application`), and the 7 `test_bank_view` tests. `test_ui_smoke.py` was skipped (no gateway running). After the infographic enhancer and the Lyzr chart-picker and reviewer were added (also 2026-12-05), the 72 tests in `test_infographic.py` and `test_lyzr_review_charts.py` passed, and so did the document, report, passport and Lyzr skill files they touch (`test_doc_agent`, `test_document_passport`, `test_docgen_render`, `test_reports`, `test_lyzr_skills`, `test_lyzr_documentation`, `test_lyzr_docwriter`). The whole suite has not been re-run since the passport was added. |

The full run is slow because many files use the remote Postgres and the knowledge base; files marked "none" in the Needs column run in seconds.

## What the tests need

| Needs | Meaning | How a missing dependency shows |
|---|---|---|
| none | Pure Python. Safe on any machine. | Always runs. |
| Postgres | A reachable database with `schema.sql` applied and `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` set. Fixtures read `os.environ[...]` directly, so a missing variable is a `KeyError`, not a skip. | Error at fixture setup. |
| KB | Postgres plus the scheme library loaded (`python -m backend.kb.loader`). | Some tests skip (`no business in DB`, `Karnataka clauses are not loaded`); others fail on an empty `scheme_clauses`. |
| Model | The boss model server reachable. | `eval/test_ledger.py` skips when `LLM().health()` is false. |
| Gateway | A gateway already running on port 8088. | `eval/test_ui_smoke.py` skips the whole module if it is down; the speech test also skips if the Whisper service is down. |
| Demo business | The made-up demo business and agents from `scripts/lyzr_stage4_setup.py`. | Tests in `test_lyzr_team.py` and `test_lyzr_books.py` expect it (their docstrings say so). |

No test spends Lyzr credits: the Lyzr call is faked in the gate, team, bank and guide tests. `scripts/lyzr_stage1_smoke.py` and `scripts/lyzr_stage2_smoke.py` do spend credits and are run by hand, not by pytest.

## Test files by area

Counts are tests collected per file.

### Trust spine: Verifier, faithfulness, schema, gate

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_verifier.py` | 8 | KB | Uncited, fabricated, superseded and no-consent claims are blocked; filing claims blocked; blocked claims are recorded with a reason. |
| `test_faithfulness.py` | 12 | none | Supported answers pass; each kind of unsupported sentence is caught; hedges are left alone. |
| `test_faithfulness_gate.py` | 4 | KB | The faithfulness rule inside the Verifier blocks overreach and leaves other claims alone. |
| `test_schema_guarantees.py` | 11 | Postgres | Database CHECKs, consent function, unique keys behave as the promises require. |
| `test_filing_gate.py` | 14 | Postgres | Filing refused without approval or with a wrong hash; snapshots immutable; one-time code; stale approval; kill switch; budget; restart resume. |
| `test_kb_sources.py` | 8 | none | Every fetch source host is allowlisted; trusted hosts are `.gov.in`, `.nic.in` or a named exception; state questions reach the Scheme agent. |

### Fairness and honesty

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_credit_fairness.py` | 2 | Postgres | Identical cash flow gives a byte-identical score regardless of name and language. |
| `test_bpi_fairness.py` | 3 | Postgres | Same for the assembled profile and recommendations; `businesses` has no demographic column. |
| `test_credit.py` | 5 | Postgres | Every score point has a reason; the scorecard is not marked calibrated. |

### Retrieval and answers

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_hybrid_retrieval.py` | 4 | none | BM25 plus dense rank fusion in `rank_clauses`. |
| `test_scheme_revise.py` | 2 | Postgres, KB | The checker's reasons reach the prompt on revision; invented clause ids are dropped. |
| `test_own_answers.py` | 3 | none | Answers about saved identifiers and money in and out come from code. |
| `test_voice_refs.py` | 3 | none | Clause references never reach the translator. |

### Books, GST and the virtual CA

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_ledger.py` | 3 | Model, Postgres | Bills become integer paise; unreadable amounts are flagged, not guessed. |
| `test_ledger_consensus.py` | 3 | Postgres | With `LEDGER_CONSENSUS_N` above 1, disagreement flags the entry; default is one call. |
| `test_consensus.py` | 7 | none | Sampling and arbitration of fields. |
| `test_compliance.py` | 6 | Postgres | GST draft arithmetic in paise, issues for unreviewed or unrated entries. |
| `test_virtual_ca_offline.py` | 7 | none | Tally and CSV import mapping; auditor finds a gold list of injected errors. |
| `test_innovations.py` | 23 | Postgres | Sealed bank files, scheme fit and readiness. |
| `test_journey.py` | 12 | Postgres | Plan starts incomplete, each step flips on its own data, kill switch freezes it. |
| `test_memory.py` | 7 | Postgres | What is extracted and stored, follow-up resolution, erasure. |

### Intelligence and analytics

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_quant.py` | 20 | none | Each statistical primitive against a textbook case. |
| `test_behaviour.py` | 10 | Postgres | Behavioural signals from the ledger. |
| `test_profile.py` | 4 | Postgres | The unified profile. |
| `test_recommendations.py` | 7 | Postgres | Rule-based recommendations; every number in a reason traces to the profile. |
| `test_bus.py` | 9 | none | Inter-agent bus semantics. |
| `test_math_agent.py` | 36 | none and Postgres | Formula language is locked down; backtests; invented numbers blocked. Its end-to-end part uses the database. |
| `test_reports.py` | 20 | none | PDF report components and charts render. |

### Gap-closing agents and the document system

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_receivables.py` | 10 | Postgres | Aging buckets, days sales outstanding with its interval, owner-marked payments, nothing read without consent. |
| `test_compliance_check.py` | 19 | none and Postgres | Each rule applies only to the sector, size and state it should; every rule names its source or says it is general. |
| `test_dpr.py` | 14 | Postgres | Project report figures come from code, missing facts stay blank, nothing is presented as filed. |
| `test_treds_fit.py` | 7 | Postgres, KB | TReDS rules bound to RBI clauses; the books-based rule needs consent; nothing guessed. |
| `test_post_application.py` | 11 | Postgres, KB | After-you-apply steps are owner-reported only, cite real clauses, promise no waiting time; undo works. |
| `test_router_new_intents.py` | 42 | none | New intents (`dpr`, `document`, `receivables`, `compliance_check`) and invoice-financing phrasings reach the right place. |
| `test_doc_agent.py` | 66 | Postgres | The DocAgent front door: kinds, context, delegation to existing builders, audit log. |
| `test_document_passport.py` | 17 | Postgres | The security check and QR code on every generated file: the five hard checks and the note, stamping of PDF, Word, Excel, JSON and image, a blocked document leaves no record, withdrawal, and the `/verify/d/` routes. |
| `test_infographic.py` | 50 | Postgres | Charts added to a PDF: all 40 chart types draw from sample data and no two share a drawer; only drawable types are offered; fixed-rule and model choice; an enhanced document keeps its content, passes the security check and keeps its QR page. |
| `test_docgen_plan.py` | 59 | none | Free-text requests become a plan or a clarifying question, never a guess. |
| `test_docgen_sections.py` | 27 | Postgres | Section builders: every figure carries its source. |
| `test_docgen_validate.py` | 33 | none | The code-only checks and flag codes (`ungrounded_number`, `arithmetic_mismatch`, `no_consent` and the rest). |
| `test_docgen_render.py` | 28 | none | PDF, Word, Excel and JSON output. |
| `test_docgen_learn.py` | 7 | Postgres | The feedback report counts only; no owner text appears in it. |
| `test_gateway_gap_agents.py` | 15 | Postgres | The endpoints and chat flow for the new agents and documents, including isolation between browsers and the progress endpoint. |
| `test_lyzr_documentation.py` | 6 | none | The documentation skill and the document tool for the Lyzr path (offline). |
| `test_lyzr_review_charts.py` | 22 | none | The Lyzr chart-picker and document reviewer, Lyzr faked: the chart-picker sees only data shapes, bad choices and numeric captions are dropped; the reviewer can only add warnings, and an invented clause, section or number or approval wording is dropped. |
| `test_lyzr_docwriter.py` | 6 | Postgres | The Lyzr summary writer: only made-up businesses are sent, failures fall back, identity numbers are masked, and a Lyzr summary reaches a document only through the DocAgent's checks (Lyzr faked, no credits). |
| `test_synthetic_msmes.py` | 13 | none | The made-up MSMEs in `testdata/synthetic_msmes/`: 50 to 60 documents, every PDF marked synthetic, identifiers in the real format and matching their certificates, totals equal to the books, each bill adds up, and the real auditor finds exactly the planted problems. |

### Bank view and sharing

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_bank_view.py` | 7 | Postgres | Empty books refused; figures frozen at sealing; visits logged; revoked and expired links stop working. |

### Lyzr track (all faked, no credits)

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_lyzr_skills.py` | 8 | none | Shared skill files and per-agent composition. |
| `test_lyzr_gate.py` | 12 | Postgres | A hosted answer reaches the owner only through the Verifier. |
| `test_lyzr_readonly.py` | 10 | Postgres, read-only role | The tools' login cannot write or read business data. |
| `test_lyzr_books.py` | 17 | Postgres, demo business | The books view and the checked model-written SQL path. |
| `test_lyzr_team.py` | 17 | Postgres, demo business | Routing and the demo-business data boundary. |
| `test_lyzr_bank.py` | 8 | Postgres | The gate on the bank summary. |
| `test_guide.py` | 22 | Postgres | Screen guide: allowed sites, sensitive fields never filled, masked outline. |

### Browser app and self-improvement loop

| File | Tests | Needs | What it checks |
|---|---|---|---|
| `test_ui_smoke.py` | 9 | Gateway | Front end served; three languages share keys; status; template; series; close-last; cross-business delete refused; speech. |
| `test_selfloop_skills.py` | 29 | none | Novelty filter, skill ledger, hallucination check, thermal constants in `selfloop/`. |

### Browser scripts (not collected by pytest)

Real-browser checks drive Edge through Playwright against a gateway you start yourself, on a separate port so it does not disturb a running one:

```powershell
python -m uvicorn backend.gateway:app --host 127.0.0.1 --port 8099
python uitest/features.py        # receivables, compliance, document panel (canned data)
python uitest/docgen_real.py     # real backend: generate, download, rate, review; chip overhang check
python uitest/after_apply.py     # the after-you-apply tracker
```

Restart the gateway after any backend edit; it does not reload. Each script prints failures and exits non-zero if any occur. They are slower than pytest and use a real browser profile.

### Not tests

`eval/benchmark/` holds benchmark scripts and result JSON (retrieval, faithfulness, Lyzr RAG, skills baselines, scenarios). They are run by hand and are not collected by pytest. `uitest/` holds a scripted user-task audit (`uitest/audit.py`, `uitest/tasks.py`) described in [ux_audit.md](ux_audit.md).

## Conventions

- **Connection fixture.** Each database test file defines its own `conn` fixture: `psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], ...)`, `load_dotenv()` at the top, `rollback()` and `close()` at teardown. Files that need the extension tables also call `schema_ext.ensure(c)` in the fixture. `eval/test_lyzr_team.py` reuses `conn` and `business` by importing them from `eval/test_verifier.py`.
- **Throwaway businesses.** A `business` or `bid` fixture inserts a row with a random phone (`+9199` plus digits from `uuid4`) so tests never collide with each other or with real data. Rows are committed and are flagged synthetic by default; the suite does not delete them. Expect them to accumulate in a test database.
- **Hand-built ledgers.** Tests insert `ledger_entries` directly with explicit paise, `gst_rate_bp` and `source = 'manual'`, then call the agent. Money is always integer paise.
- **Fakes, not mocks.** Models are replaced by small classes with the same method names the agent calls: `json_call(system, user, **kw)` returning a dict, and `chat(...)` returning an object with `.text`. Examples: `FakeLLM` in `eval/test_scheme_revise.py`, `_FakeLLM` in `eval/test_ledger_consensus.py`. Lyzr calls are replaced the same way.
- **Guarantee tests assert refusals.** Tests such as `eval/test_filing_gate.py` check that something the product must never do raises or is rejected by the database (`pytest.raises(psycopg.errors...)`, `GateError`, `StaleApproval`), then check the happy path.
- **Skips are explicit.** Tests that need a server call `pytest.skip(...)` with a reason or use a module-level `skipif`. Do not add silent early returns.
- **Fairness tests build twin businesses.** Two businesses with identical ledgers and different name and language must produce identical output (`test_credit_fairness.py`, `test_bpi_fairness.py`).
- **Docstring header.** Each file starts with a docstring saying what it proves, what it needs, and the command to run it from `munimai/`. Keep that format.

## Adding a test for a new agent

1. **Create `eval/test_<agent>.py`.** Start with a docstring: what the agent must always do or never do, what it needs (Postgres, KB, model), and `Run (from munimai/):  python -m pytest eval/test_<agent>.py -v`.
2. **Test the deterministic part first, with no database if you can.** If the agent has a pure function (like `audit_rows` or `rank_clauses`), call it with plain dicts and lists. These tests run anywhere.
3. **For database behaviour, copy the `conn` and `business` fixtures** from `eval/test_verifier.py` (or import them as `eval/test_lyzr_team.py` does). Insert only what the test needs, using integer paise.
4. **Replace the model with a fake.** Write a class exposing the methods your agent calls. Make it return both a good answer and a bad one (an invented clause id, a number the code did not compute) and assert the agent or the Verifier rejects the bad one.
5. **Assert the limits, not only the output.** If the agent reads financial data, include a test that its claim is blocked without active consent. If it writes to the owner, include a test that a claim asserting something was filed or submitted is blocked.
6. **If it scores or advises, add a fairness twin.** Two businesses, same ledger, different name and language, identical result.
7. **Mark the real-model path as optional.** If you also want a test against the live model, follow `eval/test_ledger.py`: a module-scoped fixture that skips when `LLM().health()` is false.
8. **Run the file alone, then the whole suite**, and update the table above with the new file, its test count and what it needs.
