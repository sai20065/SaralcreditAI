# Agent inventory

`backend/agents/` holds 36 modules (excluding `__init__.py`). Each is classified by what the code does, found by searching for `llm.chat`, `json_call` and the Lyzr client in the file. How the agents fit together is in [ARCHITECTURE.md](ARCHITECTURE.md); what constrains them is in [agent_governance.md](agent_governance.md).

| Group | Count | Rule applied |
|---|---|---|
| Local LLM-calling | 11 | The module sends a prompt to the boss, worker or math model, or passes a model to code that does. |
| Deterministic | 16 | No model call anywhere in the module. |
| Lyzr-hosted | 8 | The module drives, feeds or gates an agent hosted on Lyzr. |

The document system also has a package of its own, `backend/docgen/`, listed under "Modules outside `agents/`" below; `doc_agent.py` is its facade.

Models, as wired in `backend/gateway.py`:

| Name | Model | Where | Role |
|---|---|---|---|
| boss | Qwen2.5-7B-Instruct (AWQ) via vLLM | lab box GPU | Reasoning, scheme answers, general answers, drafting text. |
| worker | Gemma 3 4B-it via llama.cpp | lab box CPU and RAM | Bill-field extraction and document summaries. |
| math | Gemma 3n E4B | lab box RAM | Optional second opinion on formula proposals (`MATH_SECOND_OPINION=1`). |
| OLMoE candidate | OLMoE-1B-7B-0125-Instruct | lab box RAM | Defined in `LLMSettings.from_env_olmoe` (`backend/config.py`) but not used by any agent. |

## 1. Local LLM-calling agents

| Module | Purpose | Inputs | Outputs | Model use | Key public API | Tests |
|---|---|---|---|---|---|---|
| `scheme.py` | Answers scheme and eligibility questions from retrieved official clauses. Hybrid retrieval (BM25 plus dense vectors, reciprocal rank fusion) when the embedding service answers; BM25 alone otherwise. Clause ids the model invents are dropped. | Question, business id, optional memory text, optional `revise` reasons | `SchemeAnswer` and a `Claim` for the Verifier | Boss, one `json_call` | `SchemeAgent.retrieve`, `SchemeAgent.answer`, `rank_clauses` | `test_hybrid_retrieval.py`, `test_scheme_revise.py` |
| `ledger.py` | Turns OCR text of a bill into one ledger entry in integer paise. Unsure fields set `needs_review`. | Business id, image path or raw text | `LedgerEntry`, row in `ledger_entries` | Worker, `json_call`; several reads when `LEDGER_CONSENSUS_N` is above 1 | `LedgerAgent.from_image`, `from_text` | `test_ledger.py` (needs live model), `test_ledger_consensus.py` |
| `consensus.py` | Reads one bill several times and arbitrates the fields. Disagreement or too few numeric reads flags the entry; the kept amount is always one actually read. | LLM, prompts, sample count | `FieldArbitration` per field | Calls `json_call` at temperature 0.4 (the only varied-output call) | `sample_and_arbitrate` | `test_consensus.py`, `test_ledger_consensus.py` |
| `docqa.py` | Answers a question from the owner's own uploaded documents. Returns nothing when the excerpts do not contain the answer. | Question, business id | Answer text and file names, or `None` | Boss, `json_call` | `answer` | None dedicated |
| `general.py` | The answer chain for non-eligibility questions: own documents, then web (untrusted, official hosts first), then the model's own knowledge labelled "please verify". Never cites clauses or asserts eligibility. | Question, memory text | `(reply_text, source)` with source `documents`, `web` or `general` | Boss, through `docqa` and `websearch` prompts | `answer` | None dedicated |
| `application.py` | Drafts a covering letter, loan application, repayment illustration and checklist as a PDF. Missing facts stay as visible blanks. | Business id, `AppRequest` (bank, scheme, amount, purpose, tenure) | PDF bytes | Boss writes one short purpose paragraph; falls back to fixed text on failure. Numbers come from code. | `ApplicationAgent.build`, `emi` | None dedicated |
| `dossier.py` | Assembles the bank-ready evidence PDF: books, GST summary, proofs on file, matched scheme, gaps. | Business id | PDF bytes | Indirect: calls the Scheme agent with the boss model; GST summary is computed with `explain=False` | `DossierAgent.build`, `monthly_rows` | None dedicated (covered by `test_bank_view.py` via the bank link) |
| `compliance.py` | Prepares a GSTR-3B-style draft from the ledger in integer paise: output tax, input credit, net payable, carry forward, issues. | Business id, period | `GSTDraft` | Optional. With `explain=True` (the default) the boss writes a 3 to 4 sentence note from the computed figures. The coordinator, filing gate, readiness agent and dossier all pass `explain=False` or no model. | `ComplianceAgent.prepare_gstr3b` | `test_compliance.py` |
| `math_agent.py` | Proposes formulas over monthly series, then lets code parse, unit-check and backtest them; writes insights whose numbers must be ones code computed. | Business id, month, optional sector | Rows in `formulas` and `insights` | Boss proposes formulas (plus one repair round); optional Gemma 3n second opinion; the same model extracts market facts from fetched web pages (`analytics/market.py`) | `MathAgent.propose`, `evaluate`, `run`, `write_insights` | `test_math_agent.py` (36 tests) |
| `dpr.py` | Drafts a Detailed Project Report (cost of project, means of finance, projected revenue and break-even, repayment schedule) as a PDF. Anything the owner has not given stays a visible blank and is listed as "still needed". Growth and interest are only the owner's own assumption and are labelled so. | Business id, `DprRequest` (scheme, activity, project cost, own contribution, loan, employees, tenure, rate, growth) | PDF bytes; `missing()` lists the blanks | Boss writes two short paragraphs (project description, market opportunity) from facts the code supplies; a guard rejects any invented number or claim word and the fixed text is used instead. Every figure is computed in code. | `DprAgent.build`, `missing`, `DprRequest` | `test_dpr.py` |
| `doc_agent.py` | Facade of the document system: turns a request into a plan, builds a typed document from the other agents, checks it in code, and renders PDF, Word, Excel or JSON. Drafts are stored and become "reviewed" only by the owner's action. See [DOC_AGENT.md](DOC_AGENT.md). | Business id, document kind, context (bank, scheme, month, language ...), format | `GeneratedDoc`; row in `generated_documents` | Optional. The model writes one executive summary from a numbered fact list and every sentence must cite a fact (`[F3]`); if it does not, a fixed template is used. Never writes figures. Hindi and Kannada go through Bhashini. | `DocAgent.kinds`, `plan`, `generate`, `render_stored`, `review`, `feedback` | `test_doc_agent.py`, `test_docgen_*.py`, `test_gateway_gap_agents.py` |

## 2. Deterministic agents

| Module | Purpose | Inputs | Outputs | Key public API | Tests |
|---|---|---|---|---|---|
| `verifier.py` | The gate. Checks citation, rule version, consent, no-filing, number grounding and faithfulness; records each claim in `claims` and `claim_citations`. | `Claim` | `Verdict` (passed, reasons, valid clause ids, unfaithful flag) | `Verifier.check` | `test_verifier.py`, `test_faithfulness_gate.py` |
| `faithfulness.py` | Fixed rules that test whether a scheme answer says more than the clauses it cites (numbers, enterprise categories, negations, scheme names, word overlap). | Answer text, cited clause texts | `FaithResult` | `check` | `test_faithfulness.py` |
| `auditor.py` | Rule engine over the ledger. Emits findings with rule id, severity (`info`, `warn`, `critical`), entry ids and a statutory pointer. Rule ids in code: `awaiting_review`, `duplicate_invoice`, `possible_duplicate`, `itc_no_invoice_no`, `itc_no_gstin`, `itc_not_in_2b`, `itc_amount_mismatch`, `in_2b_not_in_books`, `no_2b_loaded`, `rate_inconsistency`, `future_dated`, `outlier_amount`. | Business id, period; `gstr2b_lines` | Rows in `findings` | `Auditor.run`, `audit_rows` | `test_virtual_ca_offline.py` (gold list of injected errors) |
| `coordinator.py` | Month-close state machine: `queued`, `preparing`, `self_audit`, `verifier`, `ready_for_review`; `blocked` or `escalated` on a rail breach. Cannot approve or file. Accepts an optional analyser hook (the gateway passes the Math agent). | Business id, period | `tasks` row and status | `ensure_task`, `reopen`, `run_task`, `task_status`, `consultant_brief`, `month_bounds`, `previous_month` | `test_filing_gate.py` |
| `credit.py` | Affordability scorecard from ledger cash flow. Every point carries a reason; `calibrated` is hard-coded `False`. Needs consent (the Verifier enforces it). | Business id | `CreditView`, `Claim` | `CreditAgent.assess`, `to_dict` | `test_credit.py`, `test_credit_fairness.py` |
| `readiness.py` | Books and GST discipline score out of 100, with the action and point gain for each lost point. Does not know whether returns were filed on time. | Business id | `Readiness`, `Claim` | `ReadinessAgent.assess`, `to_dict`, `reply_text` | `test_innovations.py`, `test_profile.py`, `test_bpi_fairness.py` |
| `fit.py` | Per scheme and per condition: met, not met or unknown, with the clause it comes from and what would change a no. Schemes in code: TReDS, MUDRA, PMEGP, Stand-Up India, PM SVANidhi, PM Vishwakarma, Startup India, CGTMSE. The TReDS rules are bound to the RBI TReDS Directions, 2026 (`TREDS` clauses); whether the owner has unpaid invoices comes from the books and needs consent. | Business id, owner's answers (`businesses.attrs`) | `list[SchemeFit]` | `FitAgent.evaluate`, `to_dict`, `reply_text`, `FIELDS` | `test_innovations.py` |
| `journey.py` | Persistent loan-readiness plan (profile, identity, documents, books, audit, schemes, consent). Re-checked on each call; frozen by the kill switch; cannot approve or file. After the bank file it also tracks, from what the owner reports, submitted, acknowledged, bank asked for more, sanctioned and money received (`report`, `undo`, `tracker`; table `application_progress`). It cannot see any bank system, quotes no decision time and promises no outcome. | Business id | Rows in `goals` and `goal_steps`; owner reports in `application_progress` | `ensure`, `advance`, `reply_text`, `report`, `undo`, `tracker` | `test_journey.py`, `test_post_application.py` |
| `memory.py` | What the assistant remembers: facts the owner stated (by pattern) and the last few exchanges. Owner can read and erase it. Also resolves short follow-ups. | Text of each turn | Row in `business_memory` | `record_turn`, `view`, `forget`, `context`, `augment_query`, `extract_facts` | `test_memory.py` |
| `behaviour.py` | Behavioural signals from the ledger: customer concentration, repeat share, category mix, cadence, source mix, seasonality, structural breaks, Benford check. Returns `{"status": "insufficient"}` below each technique's sample floor. | Business id | Signal dicts | `all_signals` and one function per signal | `test_behaviour.py`, `test_quant.py` |
| `profile.py` | Assembles the Business Personal Intelligence profile from other agents' outputs. Container, not a scorer. | Business id, optional bus | `BusinessProfile`; row in `business_intelligence` | `assemble`, `to_dict` | `test_profile.py`, `test_bpi_fairness.py` |
| `recommendations.py` | Fixed-rule recommendations, each naming the signal that fired it and quoting only numbers already in the profile. | Business id, profile | `list[Recommendation]` | `suggest`, `to_list` | `test_recommendations.py` |
| `bus.py` | Per-request shared context where agents publish signals (`verified`, `indicative`, `insufficient`) for others to read. | Signals | Signals | `AgentBus.publish`, `read`, `all_signals`, `summary_for_prompt` | `test_bus.py` |
| `document.py` | Assembles the lender-ready loan file object and lists what a bank would still need. Used by the dossier and report builders. | Business id | `LoanFile` | `DocumentAgent.assemble`, `render` | None dedicated |
| `receivables.py` | Money owed to the business: total owed, aging buckets (0-30, 31-60, 61-90, 90+ days), who owes most, typical days to be paid with a bootstrap range, and concentration. The owner marks a sale unpaid or paid; a sale never marked is "unknown" and is never counted as overdue. Adds three nullable columns to `ledger_entries` (`payment_status`, `due_date`, `settled_on`). | Business id, optional as-of date | `ReceivablesView` (status `verified`, `indicative` or `insufficient`) | `ReceivablesAgent.assess`, `to_dict`, `reply_text`, `mark_payment`, `ensure` | `test_receivables.py`, `test_gateway_gap_agents.py` |
| `compliance_check.py` | Which registrations and licences may apply (FSSAI, Factories Act, Shops and Establishments, pollution consent, EPF, ESI, professional tax, trade licence ...), from sector, state and staff numbers. Each item says why, where to ask, and its source: a knowledge-base clause id or "general requirement, verify with your CA or the official portal". Never "verified", only `indicative` or `insufficient`. | Business id | `ComplianceCheckView` | `ComplianceCheckAgent.assess`, `to_dict`, `reply_text`, `RULES`, `evaluate` | `test_compliance_check.py`, `test_gateway_gap_agents.py` |

## 3. Lyzr-hosted agents and their local support

Lyzr agents run on Lyzr's service and spend credits. They are opt-in (`LYZR_CHAT=1`), and every answer passes the same local Verifier before it is shown; if the call or the gate fails, the local agent answers instead. Only the made-up demo business is ever sent (`lyzr_team.is_demo`). Staging and credit notes: [lyzr_stages.md](lyzr_stages.md).

Hosted agents, by name in `backend/agents/lyzr_agents.json` (IDs are not reproduced here):

| Name | Role | Used by |
|---|---|---|
| `manager` | Names one route (`eligibility`, `documents` or `readiness`); code runs the specialist. | `lyzr_team.py` |
| `eligibility` | Scheme and eligibility answers, only from clauses returned by the local retrieval tool. | `lyzr_chat.py`, `lyzr_team.py` |
| `documents` | Which papers and proofs the owner needs. | `lyzr_team.py` |
| `readiness` | Plain-language answer about the owner's books, using a local read-only tool. | `lyzr_team.py` |
| `bank-note` | Short cover note and per-scheme meaning for the bank view. | `lyzr_bank.py` |
| `guide` | Explains the page the owner is on, from scheme clauses. | `lyzr_guide.py` |
| `doc-writer` | Writes the summary paragraph of a generated document from numbered facts. | `lyzr_docwriter.py` |

Shared rules for these agents live in `backend/agents/lyzr_skills/` (seven `SKILL.md` files: `cite-clauses`, `documentation`, `honest-status`, `never-operate`, `no-credit-decision`, `plain-language`, `protect-ids`), written into each agent's instructions by `lyzr_skills/__init__.py`.

The `documentation` skill and its `documentation` agent are defined and tested but **not created in Lyzr yet**: they sit in `NOT_YET_IN_LYZR`, outside `AGENT_SKILLS`, because `scripts/lyzr_sync_agents.py` needs a Lyzr agent id for every name it walks, and creating and running the agent spends credits. Its one tool, `make_plan_document_tool` in `lyzr_tools.py`, only turns a request into a document plan; it reads no business data. The documents themselves are always prepared locally.

| Module | Purpose | Key public API | Tests |
|---|---|---|---|
| `lyzr_client.py` | Builds the Lyzr studio, global context and the eligibility agent; `ask` runs one question. | `build_studio`, `ensure_global_context`, `build_eligibility_agent`, `ask`, `cited_ids` | `test_lyzr_gate.py`, `test_lyzr_skills.py` |
| `lyzr_chat.py` | Entry point from the chat. Returns a checked answer or `None` so the local agent answers. A scheme or document answer needs every cited clause to have come from the retrieval tool and to pass the Verifier; a readiness answer needs consent. Masks Aadhaar and PAN before sending. | `warm_up`, `gated_answer` | `test_lyzr_gate.py`, `test_lyzr_team.py`, `test_lyzr_books.py` |
| `lyzr_team.py` | Manager-plus-specialists routing and the demo-business boundary. | `run_team`, `parse_route`, `is_demo`, `make_readiness_tool`, `agent_ids` | `test_lyzr_team.py`, `test_lyzr_books.py` |
| `lyzr_tools.py` | Local tools the Lyzr agents call back into, over a read-only database login that can see `scheme_clauses` only. | `readonly_connection`, `make_retrieve_tool`, `make_plan_document_tool`, `current_clauses` | `test_lyzr_readonly.py`, `test_lyzr_books.py`, `test_lyzr_documentation.py` |
| `lyzr_kb.py` | Uploads current scheme clauses to a Lyzr knowledge base, one document per clause, so a hit maps back to a clause id. | `clause_documents`, `get_or_create_kb`, `upload` | None dedicated |
| `lyzr_books.py` | Plain-language questions about the demo business's books. The model writes SQL; it runs as a read-only login that sees one monthly summary view and no ledger table. | `create_view`, `check_sql`, `allowed_to_read`, `make_books_tool` | `test_lyzr_books.py` |
| `lyzr_bank.py` | Optional summary and per-scheme notes on the bank view, labelled as AI-written and checked by fixed rules. | `summarise`, `gate`, `parse`, `facts` | `test_lyzr_bank.py` |
| `lyzr_guide.py` | "Explain this page" for the browser extension. | `explain`, `prompt` | `test_guide.py` |
| `lyzr_docwriter.py` | Words the one summary paragraph of a generated document, for made-up businesses only and only with `LYZR_DOCS=1`; the DocAgent's checks decide whether it is kept, else the template is used. Falls back to the local model on an error. | `LyzrDocWriter`, `writer_for`, `may_send` | `test_lyzr_docwriter.py` |
| `lyzr_chartpicker.py` | Chooses which chart type fits each piece of data in an enhanced document. Sees only the shape of the data (section, offered chart types, point count), never a figure; its answer is gated (an unoffered type, a repeat or a caption with a digit is dropped). Lyzr with `LYZR_CHARTS=1` for made-up businesses, else the local model, else fixed rules. | `pick`, `gate`, `parse`, `describe` | `test_lyzr_review_charts.py` |
| `lyzr_reviewer.py` | Reads a draft document next to the current clauses of the schemes it names and reports problems. Can only add warning notes, never approve. Every warning must name a real section and cite a clause id it was given, quote only numbers already in the document or that clause, and avoid approval or promise wording. Only with `LYZR_REVIEW=1`, made-up businesses only. | `review`, `gate`, `apply`, `clauses_for` | `test_lyzr_review_charts.py` |

Setup scripts for the hosted agents are in `scripts/` (`lyzr_stage4_setup.py`, `lyzr_bank_setup.py`, `lyzr_guide_setup.py`, `lyzr_docwriter_setup.py`, `lyzr_chart_review_setup.py`, `lyzr_sync_agents.py`, `create_lyzr_readonly_role.py`).

## Modules outside `agents/` that act like agents

| Module | Role | Model |
|---|---|---|
| `backend/router.py` | Keyword and regex intent classifier (`classify`); canned replies for greeting, thanks, capability and documents. Intents include `dpr`, `document`, `receivables` and `compliance_check`; raising cash against unpaid invoices (TReDS, factoring, discounting) goes to `eligibility`, the cited scheme path. | None, by design. |
| `backend/own_answers.py` | Answers questions about the owner's saved GSTIN, Udyam number and money in and out from the books. | None. |
| `backend/guide.py` | Matches page field labels to stored details; refuses sensitive fields (Aadhaar, PAN, OTP, passwords). | None. |
| `backend/filing/gate.py`, `sandbox.py` | Approval and filing gate; sandbox adapter that labels receipts SIMULATED. | None. |
| `backend/analytics/` | Formula language, backtest, number grounding, series, quantitative primitives, market and library lookups. | `market.py` asks the boss to extract facts from fetched pages; the rest is code. |
| `backend/docgen/` | The document system behind `doc_agent.py`: `ir.py` (typed document with provenance on every figure), `sections.py` (builders over the existing agents), `plan.py` (request to document kind), `validate.py` and `thresholds.json` (code-only checks and the frozen review thresholds), `render.py` (PDF, Word, Excel, JSON), `store.py` (drafts, ratings, audit log), `learn.py` (feedback report). Recipes are `agents/doc_skills/<kind>/SKILL.md`. | The only model call is the optional summary in `doc_agent.py`. |
| `backend/reports/` | PDF builders for the Intelligence Report and professional Bank Dossier. | `dossier_pro.py` calls the boss through the Scheme agent. |

## Adding or changing an agent

See [TESTING.md](TESTING.md), "Adding a test for a new agent". A new agent that states anything to the owner should return a `Claim` and pass it through `Verifier.check` before output.
