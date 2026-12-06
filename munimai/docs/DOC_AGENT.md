# The DocAgent: documents on request, built only from what the agents already computed

A business owner asks for a document in plain words ("a receivables report for SBI in Hindi", "my scheme eligibility as a Word file", "a note on my GST position"). The DocAgent builds it separately from the chat flow, using only the outputs of the existing agents, puts a source on every figure, checks the result in code, saves it as a **draft** the owner reviews, and logs what happened so the models can be scored later.

## 1. What it is, and what it is not

| It is | It is not |
|---|---|
| An assembler: sections from existing agents, in a recipe order, rendered to PDF, DOCX, XLSX or JSON | A new source of numbers. It never re-implements an agent's logic |
| A drafting aid: every document starts as `draft` and only the owner can mark it `reviewed` | A bank decision, an approval, a filing, or legal or tax advice |
| Deterministic where it matters: figures, headlines, flags, checks are code | A place where a model writes a number. A model may phrase one summary paragraph and nothing else |
| Honest about gaps: a section with too little data says so, with the reason, and nothing is guessed | A silent degrader. Missing consent or data produces a visible `insufficient` section, not a quietly smaller document |

## 2. The model: sections, recipes, skills

| Idea | What it is | Where |
|---|---|---|
| Document model (IR) | One structured form every output is rendered from: `Doc` > `Section` > `Para`, `FigureRow`, `Table`, `Note`. Serialises to JSON, so a stored document re-renders without recomputing | `backend/docgen/ir.py` |
| Section | A reusable block built by one function `fn(conn, business_id, ctx) -> Section` | `backend/docgen/sections.py` (`SECTIONS`) |
| Figure | A number with its text, raw value (integer paise for money), unit and a `Provenance` (kind, human-readable reference, method) | `ir.py` |
| Recipe | An ordered list of section keys, stored in a skill file | `backend/agents/doc_skills/<kind>/SKILL.md` |
| Skill | One `SKILL.md` per document kind: recipe, audience, formats, accepted context, planner triggers, and the plain-language writing guidance for the summary | `backend/agents/doc_skills/` (loader in `__init__.py`) |
| Planner | Free text to a request, by rules (no model) | `backend/docgen/plan.py` |
| Validation and scoring | Flags, grounding of model text, template summary, metrics | `backend/docgen/validate.py` |
| Rendering | PDF, DOCX, XLSX, JSON from the IR | `backend/docgen/render.py` |
| Storage, audit | `generated_documents` table and `logs/docgen_audit.jsonl` | `backend/docgen/store.py` |
| Facade | What the gateway calls | `backend/agents/doc_agent.py` (`DocAgent`) |

### Sections

Each section reads one existing agent and nothing else. The headline is stated by code from the data.

| Key | Reads | Consent | Notes |
|---|---|---|---|
| `identity` | `businesses`, `memory.view`, `documents` | no | GSTIN and Udyam are shown as read from a document when one matches, else as stated by the owner; a missing one is flagged `missing_field` |
| `financials_12m` | `dossier.monthly_rows` | no | Integer paise. Table with a total row (`sum_col`). Fewer than 3 months (`dpr.MIN_MONTHS`): the months are listed, no average is computed, section is `insufficient` |
| `credit` | `CreditAgent.assess` | **yes** | Without active consent: `insufficient`, flag `no_consent`, no score anywhere. With consent: status `indicative` (the scorecard says it is not calibrated); every factor has its reason |
| `readiness` | `ReadinessAgent.assess` | **yes** | Same gating. Points table adds up to the score |
| `behaviour` | `behaviour.all_signals` | no | Concentration, repeat customers, cadence, books integrity. Each signal's own status is kept in the figure's provenance; a signal with too little data is listed as such |
| `recommendations` | `profile.assemble`, `recommendations.suggest` | partly | Without consent the rules that quote the credit band or readiness gain are held back and flagged |
| `schemes_fit` | `FitAgent.evaluate` with `businesses.attrs` | no | Quotes only what `fit.to_dict` returns, with the official clause per condition. No profile answers: `insufficient`, flag `needs_owner_input` |
| `compliance_checklist` | `ComplianceCheckAgent.assess` | no | Never `verified` (general rules); `needs_info` items become a `needs_owner_input` flag |
| `receivables` | `ReceivablesAgent.assess` | no | Aging table, overdue, days to collect with its interval. A 30-day assumed credit period is a Figure of kind `assumption` |
| `gst_summary` | `ComplianceAgent.prepare_gstr3b` for the month | no | Amounts exactly as the agent gives them. Entries left out are listed. Always labelled "nothing has been filed" |
| `findings` | `findings` table (open rows) | no | By severity. Never run: `insufficient` |
| `documents_on_file` | `docstore.list_docs` | no | Aadhaar and PAN digits masked (`docstore.mask_ids`); proof checklist; missing required documents flagged |
| `market_context` | `market_facts` | no | Each fact carries `official_web` or `unofficial_web`; never used in a tax or loan figure |
| `assumptions` | Figures of kind `assumption` from the other sections | no | Built last. Added automatically when a document has an assumption but its recipe omits the section |

No protected attribute is read anywhere. A section depends only on the inputs of the agent behind it, so two businesses with identical ledgers get identical figures whatever their name or language (`eval/test_docgen_sections.py::test_identical_ledgers_give_identical_figures_whatever_the_name_or_language`).

### Document kinds

| Kind | Audience | Recipe or delegate | Formats |
|---|---|---|---|
| `business_profile` | owner | identity, financials_12m, credit, readiness, behaviour, receivables, documents_on_file, assumptions | pdf, docx, xlsx, json |
| `credit_summary` | bank | identity, financials_12m, credit, readiness, behaviour, assumptions | all four |
| `scheme_eligibility` | owner | identity, schemes_fit, documents_on_file | all four |
| `compliance_checklist` | owner | identity, compliance_checklist, documents_on_file | all four |
| `receivables_report` | owner | identity, receivables, assumptions | all four |
| `gst_summary` | owner | identity, gst_summary, findings, assumptions | all four |
| `monthly_report` | owner | identity, financials_12m, receivables, gst_summary, findings, behaviour, assumptions | all four |
| `bank_ready_pack` | bank | delegates to `DossierAgent.build` | pdf |
| `loan_application` | bank | delegates to `ApplicationAgent.build` (needs bank, amount, purpose) | pdf |
| `dpr` | bank | delegates to `DprAgent.build` | pdf |
| `custom` | owner | the sections the request names, in a fixed order | all four |

## 3. Request to document

1. **Plan** (`plan.plan(text)`, no model). Each skill lists `triggers`. A kind's score is the word count of its longest matching trigger; the highest unique score wins. A tie or no match returns `Clarify(message, options=[kind titles])`; nothing is guessed. A request that names sections ("just the receivables and my GST") becomes `custom`. Context is read by rules: bank and scheme from `application.BANKS` and `SCHEMES`, language words and script (`voice.detect_language`), format words, month names, amounts (rupees, lakh, crore), tenure. Only keys the chosen kind declares in `context:` are kept. The result carries an `echo` line for the UI to confirm: `Preparing: Receivables report for State Bank of India, in Hindi, as PDF`.
2. **Generate** (`DocAgent.generate`). Load the skill, build each section (a builder that raises yields an `insufficient` section whose reason names the error class and the transaction is rolled back; one bad section never kills the document), assemble the `Doc`, number the figures F1..Fn.
3. **Summary.** With a model: one call (`temperature` 0, `max_tokens` 220) given the skill's writing guidance and a numbered fact list `F3: Average monthly money in: Rs 3,150.00`, told to cite `[F#]` and add no other number. The text is accepted only if it cites at least one real fact, passes `validate.check_model_text`, and uses none of the banned words (approval, guarantee, sanction, "filed", "legal advice" and similar). On any problem, a model error, or no model, `validate.template_summary` is used. The reason is stored in metrics (`summary_fallback`).
4. **Validate and score.** `validate.check`, `validate.score`, then `validate.review_required` (cut-offs in `backend/docgen/thresholds.json`, frozen, not tuned).
5. **Translate** (only when `language` is `hi` or `kn` and a translator was given). See section 6.
6. **Render** (`render.render`), **save** as a draft, **write the audit line**, emit trace events (`agent_start`, `agent_end` with the model tag).
7. **Review.** The owner reads it. `DocAgent.review` is the only route to `reviewed`. `DocAgent.render_stored` gives the same stored document in another format with no recomputation (a JSON re-render is byte-identical to the original).

Delegating kinds call the existing agent, return its PDF, and are saved and audited the same way with `ir = NULL`. Asking for another format raises a `ValueError` the UI can show ("The Detailed project report is only available as PDF"). Missing required facts (a loan application without bank, amount or purpose) raise a `ValueError` naming them.

### Ways to ask

| Path | What happens |
|---|---|
| Chat | A message such as "give me my receivables report as a Word file" is classified `document` by `backend/router.py`, planned by `plan.plan`, generated, and answered with the reply text, a `file` event (download link) and a `card` event of kind `document` carrying the review list. An unclear message gets the planner's question with the kinds as options. A message such as "save this answer as a PDF" stays an export, because it names no document. |
| Documents panel in the browser app | Pick a kind, optionally a bank, scheme or month, choose a format, press Generate. The result shows a download chip, the flags in plain words, a Mark as reviewed button and a 1 to 5 rating. Strings are in English, Hindi and Kannada (the Hindi and Kannada wording was written by the builder and needs a native speaker's review). |
| HTTP | `GET /sim/docgen/kinds`, `POST /sim/docgen`, `GET /sim/docgen/list`, `POST /sim/docgen/{id}/render`, `/review`, `/feedback`. Shapes are in [API.md](API.md). A document id from another browser is refused with the same error as a missing one. |
| Lyzr agents | When the Lyzr path is on, the documentation skill and the tool `make_plan_document_tool` (`backend/agents/lyzr_tools.py`) let a hosted agent hand a request to the planner and return the plan; the document itself is still built locally from the owner's records. The summary-writing Lyzr agent is a different one (`doc-writer`, see below). The planning agent `documentation` is **not yet created in Lyzr** (it is listed in `NOT_YET_IN_LYZR` in `backend/agents/lyzr_skills/__init__.py`), because creating it spends credits and needs approval. The skill file works offline and is covered by tests. |

### The Lyzr summary writer

With `LYZR_DOCS=1`, the one summary paragraph of a document for a **made-up** business (the demo business or a synthetic MSME from `testdata/synthetic_msmes/`) is written by the hosted agent `saralcredit-doc-writer` (`backend/agents/lyzr_docwriter.py`) instead of the local model. It is passed as `DocAgent(summary_llm=...)`, so the delegated builders (bank pack, application, DPR) still use the local model and the checks in section 3 are unchanged: no citation, an ungrounded number or promise wording means the fixed template is used. A Lyzr error falls back to the local model, then to the template. One Lyzr call per document. Real owners' data is never sent.

### Charts and the reviewer (PDF only, both opt-in)

`context={"enhance": true}` on a PDF adds a "Visual Summary" page and, where the books show something worth flagging, a "Statistical Insights" page (`backend/docgen/infographic.py`). The enhancer finds what the data supports, a choice is made, and the charts are drawn from computed data with the 40 drawers registered in `CHART_REGISTRY` (trend, bar, proportion, comparison, statistical, metric and flow families). A chart type is offered for a piece of data only if a dry run shows it draws from that data. The choice is made by the Lyzr chart-picker (`LYZR_CHARTS=1`, made-up businesses only), else the local model, else fixed rules; the picker sees only the shape of the data, and a caption with a digit is replaced by the code-written reason. The pages are added before the security check and QR code, so an enhanced file is checked and stamped like any other.

With `LYZR_REVIEW=1` for a made-up business, the Lyzr reviewer (`backend/agents/lyzr_reviewer.py`) reads the draft next to the current clauses of the schemes it names and may add warning notes marked AI-written with the clause they rest on. It cannot approve or change anything; a warning with an unknown section, an invented clause id, an invented number or approval wording is dropped. The result is in `metrics["reviewer"]`.

## 4. Flags: decided by code, named, visible to the owner

| Flag | Meaning | Raised by |
|---|---|---|
| `missing_field` | A value the document needs is absent (shown as a blank and listed) | `sections.py` (GSTIN, Udyam, required documents); `validate.check` (expected section missing) |
| `insufficient_data` | Too little data for the section; nothing is guessed | `validate.check` for every `insufficient` section |
| `arithmetic_mismatch` | A table total is not the sum of its rows | `validate.check` |
| `ungrounded_number` | Model prose contains a number not in the figures it cites | `validate.check` |
| `uncited_claim` | Model prose cites a fact that does not exist, or cites none | `validate.check` |
| `no_consent` | The section needs consent that is not on record | `sections.py` (`credit`, `readiness`, `recommendations`) |
| `assumption_used` | A figure rests on a stated assumption | `validate.check` for provenance kind `assumption` |
| `needs_owner_input` | The owner must supply or confirm something | `sections.py` (scheme facts, GST entries to fix, critical findings, compliance questions) |

`validate.review_required(doc)` is true when any model paragraph is ungrounded, any figure lacks provenance, more than half the sections are insufficient, a table does not add up, or an expected section is missing.

## 5. Add a document kind, add a section

**A kind is one file.** Create `backend/agents/doc_skills/<kind>/SKILL.md`:

```
---
name: <kind>
title: Shown to the owner
description: One line for the picker
audience: owner            # owner | bank | advisor
sections: identity, receivables, assumptions     # ordered section keys; empty for delegated kinds
formats: pdf, docx, xlsx, json
delegate:                  # optional: dossier | application | dpr
needs_consent:             # optional: the consent purpose some sections need
context: language, bank, as_of, month, scheme, purpose
requires:                  # optional: context keys that must be present (delegated kinds)
triggers: phrase one, phrase two, a phrase in हिंदी or ಕನ್ನಡ
---
Plain-language guidance for the one summary call: tone for the audience, what to lead with,
what never to say.
```

The loader (`doc_skills.load_all`) reads the files on every request: an edit is live with no code change and no restart (`eval/test_doc_agent.py::test_editing_a_recipe_in_a_skill_file_changes_the_document`). A typo in a section key raises a `ValueError` naming the key and the file. A bad frontmatter line is reported with its file and line.

**A section is one function.** Write `fn(conn, business_id, ctx) -> Section` in `backend/docgen/sections.py`, return a `Figure` with a `Provenance` for every number, state the headline from the data, return `status="insufficient"` with a plain reason when there is no data, and register it in `SECTIONS`. Add its title and keywords to `SECTION_TITLES` and `SECTION_KEYWORDS` in `backend/docgen/plan.py` so `custom` can pick it. `eval/test_docgen_sections.py::test_every_figure_in_every_section_has_provenance` and `::test_registry_has_every_required_section` then cover it.

## 6. Translation

`DocAgent(conn, llm, translate)` takes a callable `translate(text)` (or `translate(text, lang)`). When the language is not English it is applied to section titles, headlines, reasons, note text, the summary and the disclaimer, and **never** to figure text, labels, tables or numbers. If a translation changes any digit sequence (Kannada and Devanagari digits are read as 0-9), or fails, that item keeps its English. With no translator the document is produced in English and says so in its disclaimer. Metrics record `translated_items` and `kept_english_items`. Table captions, headers and code-written paragraphs stay English. Translation is an aid for the owner; the English document is the one to submit anywhere.

## 7. Learning signal and audit log

| Where | What | Used for |
|---|---|---|
| `generated_documents` (`store.py`) | Stored document (`ir`), flags, metrics (completeness, flag counts by code, figures with provenance rate, model paragraphs grounded rate, section times, summary source and fallback reason), model used, duration, `rating` 1 to 5, `feedback` text, `status` | Scoring models offline: which summaries needed the template, which sections are often insufficient, which documents owners rate low |
| `<ROOT>/logs/docgen_audit.jsonl` (`store.audit_log`) | One JSON line per event (`generate`, `rerender`, `review`, `feedback`): ids, kind, format, SHA-256 of the rendered bytes, context **keys only**, flag codes, section statuses, metrics, timings | An audit trail that can be shared without sharing a document |
| Trace events | `agent_start` and `agent_end` with the model tag | The glass box |

The audit line never contains document text, the business name, figure values or context values. `audit_log` copies only an allow-list of fields and `_safe_metrics` drops any string that is not a short code (`eval/test_doc_agent.py::test_audit_line_has_no_business_name_no_figure_text_and_no_context_values`).

Remembering the owner's last bank, scheme, language and format as document preferences was **not** built: `backend/agents/memory.py` has no write API for owner-stated facts other than `record_turn`, which belongs to the chat path and increments turn counters. The owner's choices are still in `generated_documents.context` for a later feature.

## 8. Honest limits

- Every document is a **draft**. The owner marks it reviewed; nothing does it automatically.
- Scheme conditions, compliance items and the credit scorecard are **general rules and transparent scorecards**, not a bank decision, not legal or tax advice, and not calibrated against repayment outcomes. The sections say so in the document.
- The credit and readiness sections need the owner's consent; without it they are present but empty, flagged, and show no score.
- Translation is a **translation aid** and covers prose only (section 6).
- DOCX and PDF need the Noto fonts in `assets/fonts` for Hindi and Kannada text to render.
- Delegated kinds (`bank_ready_pack`, `loan_application`, `dpr`) are PDF only, are not validated by `validate.py`, and are not stored as a document body, so they cannot be re-rendered into another format; they are always marked as needing review.
- The planner is rules, not understanding. It asks (`Clarify`) rather than guesses, and it does not read Hindi or Kannada month names or purposes.
- The scorers behind the learning signal (`rating`, metrics) feed a report a person reads (section 9); nothing retrains a model or edits a recipe automatically.

## 9. What the feedback report says (and does not)

`python -m backend.docgen.learn` (add `--json` for JSON) reads every stored document and reports, per kind: documents, how many were reviewed, mean rating, how many carried flags and which codes, and which sections were `insufficient` and how often. A weak spot is called only with at least 3 documents: a code check that should never fire did (`ungrounded_number`, `arithmetic_mismatch`, `uncited_claim`; severity high), owners rate a kind under 3.5 on average, or a section had too little data in half or more of the documents.

- It **counts only**. No owner name, figure, note or document text appears in it, so it can be shared (`eval/test_docgen_learn.py::test_the_report_carries_no_owner_text_at_all`).
- It **never edits** a recipe or `thresholds.json`. A person reads it, changes a `SKILL.md` on purpose, and the next report shows whether the weak spot moved. This is how the document recipes improve; the summary model is not retrained from it.
- It is **not an endpoint**, because it spans every owner's documents.
- It reads whatever is in `generated_documents`. Tests that create documents delete their own business afterwards, so the report is not polluted; if you run ad-hoc experiments against a real database, delete those businesses too.

## 10. Tests

| File | Covers |
|---|---|
| `eval/test_docgen_plan.py` | 59 cases: phrasings incl. Hindi and Kannada script, ambiguity to `Clarify`, custom sections, context extraction, skill loader |
| `eval/test_docgen_sections.py` | Each builder against its agent, provenance on every figure, consent gating, fairness invariance, failure handling |
| `eval/test_docgen_validate.py` | Each flag code, the number-grounding check, the template summary, review thresholds |
| `eval/test_docgen_render.py` | PDF, Word, Excel and JSON output, Indic text, re-render fidelity |
| `eval/test_doc_agent.py` | Every kind generates, summary fallbacks, skill edits, re-render fidelity, review and feedback rules, audit log content, delegated kinds, translation, one failing section |
| `eval/test_docgen_learn.py` | Counts per kind, weak spots only with enough evidence, no owner text in the report |
| `eval/test_gateway_gap_agents.py` | The endpoints and the chat `document` intent, isolation between browsers, a dpr request for Excel refused with a pointer to PDF |
| `eval/test_lyzr_documentation.py` | The documentation skill and tool for the Lyzr path, offline |
| `eval/test_infographic.py` | All 40 chart types draw from sample data and none share a drawer; only drawable types are offered; fixed-rule and model choice; an enhanced PDF keeps its content, passes the security check and keeps its QR page |
| `eval/test_lyzr_review_charts.py` | The chart-picker and reviewer gates and fallbacks, with Lyzr faked (no credits) |
| `uitest/features.py`, `uitest/docgen_real.py` | The documents panel in a real browser (see [TESTING.md](TESTING.md)) |

Run: `python -m pytest eval/test_doc_agent.py eval/test_docgen_plan.py eval/test_docgen_sections.py eval/test_docgen_validate.py eval/test_docgen_render.py eval/test_docgen_learn.py -v` (the plan, validate and render files need only Python; the others need the Postgres in `.env`; none needs a model server).

## 11. The document passport: a security check and a QR code on every file

Every file the app hands out (every kind in section 2, in every format; the dossier, application and DPR files; the intelligence report; saved answers as PDF or PNG) goes through one door, `passport.issue()` in `backend/docgen/passport.py`. The same call is used by the DocAgent and by the gateway routes that build files outside the DocAgent (`backend/gateway.py` `_issue`).

**Step 1: the security check** (`backend/docgen/security.py`; code only, no model, no network). It reads the finished file, and the source text for images, and answers six questions. The first five are hard: if one fails, the file is not released, nothing is stored, `security_blocked` goes to the audit log (check names only, never the text), and the caller gets an error naming the failed checks.

| Check | Fails when |
|---|---|
| `identity_masked` | an unmasked Aadhaar-shaped number (12 digits starting 2 to 9; `+91` phone numbers are not matched) or a full PAN appears |
| `no_secrets` | a key, token, password or private-key pattern appears, or any secret value from this machine's own environment (a variable name containing KEY, TOKEN, PASSWORD, PASSWD or SECRET, value at least 8 characters) |
| `no_internal_details` | a file path, stack trace, `psycopg`, `localhost`, private network address, database URL or `.env` appears |
| `owner_scope` | a GSTIN or Udyam number that belongs to a different business appears |
| `active_content_free` | the file can run or phone home: PDF JavaScript, launch or open actions, embedded files, non-web links; Word macros, embedded objects, external links; Excel formulas, external links, macros |
| `figures_sourced` | (a note, not a block) the document's own flags include `ungrounded_number`, `arithmetic_mismatch` or `uncited_claim`. Not judged for files built by an older agent (dossier, application, DPR), which show as passed with a note |

**Step 2: the stamp.** PDF: a short document code on every page, a small QR on page 1 where nothing else is, and a final "Document verification" page with the QR, the code, the link and the check results. Word: the code in the header and a verification section at the end. Excel: a "Verification" sheet with the QR. JSON: a `verification` object. PNG: a strip under the image.

**Step 3: the record.** One row in `document_seals` per file (see [SCHEMA.md](SCHEMA.md)) with the SHA-256 of the stamped file, so the same document in two formats has two codes. The QR leads to `GET /verify/d/{token}`: issued by SaralcreditAI or not, when, for which business, whether the owner has reviewed or withdrawn it, the check results and the fingerprint. The page shows none of the document's content. A person can upload their copy to `/verify/d/{token}/check` to see whether it is byte-identical.

The owner can withdraw a document (`POST /sim/docgen/{doc_id}/revoke`); every file issued for it then verifies as withdrawn.

**What this does not do.**

- It does not judge whether the figures are true. A matching file proves it is the file that was issued, and that nothing leaking was found in it.
- The notary is this server. There is no outside timestamp authority and no digital signature.
- The QR resolves only where `PUBLIC_BASE_URL` is reachable. The default is `http://127.0.0.1:8088`, which is this machine; set a public HTTPS address before sending a file outside it.
- The checks are patterns. A leak in a shape they do not know is not caught, and a harmless number shaped like an Aadhaar number blocks a document (the owner sees which check failed, not the number).
- A file stamped with a QR code and re-saved by another program no longer matches its fingerprint.

Tests: `eval/test_document_passport.py` (checks, stamping per format, blocking, withdrawing, the verify routes).
