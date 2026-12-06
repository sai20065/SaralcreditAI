# Glossary

Plain-language definitions of terms used in this project's code and documents. Scheme descriptions are deliberately generic and carry no figures; where an official figure matters, the app reads it from the verbatim clauses in `backend/kb/` and cites the clause. Where a term has a specific meaning in this codebase, the file is named.

## Business and government terms

| Term | Meaning |
|---|---|
| MSME | Micro, small and medium enterprise. The owners this project serves are mostly micro enterprises: a tailoring unit, a grocery shop, a street vendor. |
| Udyam | The government's online registration for MSMEs. It gives the business a Udyam registration number, which several schemes ask for. The app reads the number from an uploaded certificate (`backend/docstore.py`) and can fill it into forms the owner is viewing (`backend/guide.py`). |
| MUDRA | A government-backed loan scheme for small non-farm businesses, in three size tiers called Shishu, Kishore and Tarun (smallest to largest). The tier limits are in the clauses `loan_amount.*` in `backend/kb/mudra.json`. |
| PMEGP | Prime Minister's Employment Generation Programme. A subsidy-linked loan scheme for setting up new units, run through the Ministry of MSME. The Fit agent checks conditions such as age and whether the project is new (`backend/agents/fit.py`). |
| CGTMSE | Credit Guarantee Fund Trust for Micro and Small Enterprises. It offers lenders a guarantee so they can lend to small borrowers without asking for collateral. The owner applies to a bank, not to CGTMSE directly. |
| PM SVANidhi | A small working-capital loan scheme for street vendors. |
| PM Vishwakarma | A scheme for artisans and craftspeople in traditional trades. |
| Stand-Up India | A bank-loan scheme for new enterprises led by women or by SC or ST entrepreneurs. |
| Startup India | The government's startup recognition and support programme, with its own eligibility conditions for companies, partnerships and LLPs. |
| SIDBI, NSIC, Jan Samarth | Institutions and portals whose official pages are in the knowledge base: the Small Industries Development Bank of India, the National Small Industries Corporation, and the government's linked-credit portal. |
| Collateral-free | A loan the lender gives without asking for property or assets as security. Whether a particular loan is collateral-free is a clause-level fact; the app cites it rather than stating it from memory. |
| Bank file (dossier) | The PDF the app prepares for a bank: books, GST summary, proofs on file, matched schemes and what is still missing (`backend/agents/dossier.py`). It is a prepared file, not an application the app submits. |
| DPR | Detailed Project Report. A document describing a proposed project, its costs and expected returns, which lenders commonly ask for with larger project loans. |
| TReDS | Trade Receivables Discounting System. RBI-regulated electronic platforms where a small seller can sell an invoice owed by a large buyer to a financier and receive cash earlier. |
| DSO | Days Sales Outstanding. The average number of days it takes a business to be paid after it makes a sale. A higher number means money is tied up longer. |
| Receivable | Money a customer owes the business for goods or services already supplied. |
| Working capital | Money a business needs to run day to day: buy stock, pay wages, bridge the gap until customers pay. |
| Tally | Widely used accounting software. The app can read a Tally voucher export (`backend/connectors/tally.py`); it never writes back to Tally. |

## GST terms

| Term | Meaning |
|---|---|
| GST | Goods and Services Tax. |
| GSTIN | The 15-character GST identification number of a registered business. |
| GSTR-3B | The monthly summary return of sales, tax credit and tax payable. The app prepares a simplified GSTR-3B-style draft from the ledger (`backend/agents/compliance.py`). It is a draft for review and is never filed by the app. |
| GSTR-2B | An auto-generated statement of the input credit available from suppliers' filings. In this build it is a file the owner imports in a fixed column layout (`POST /sim/import`, kind `gstr2b`); nothing is fetched from the GST portal. |
| ITC | Input tax credit. GST a business paid on its purchases that it can set against the GST it collected on sales. The Auditor flags credit claimed without a valid invoice number or without a matching supplier record (`backend/agents/auditor.py`). |
| Basis points (`gst_rate_bp`) | Hundredths of a percent. 1800 basis points is 18 percent. Stored this way so rates are whole numbers (`schema.sql`). |
| Paise | One hundredth of a rupee. All money in the database and in calculations is whole paise, never floating-point rupees. |

## How the system describes itself

| Term | Meaning |
|---|---|
| Agent | A module with one job, for example reading a bill, checking scheme conditions or auditing the books. Some call a language model; many are plain code. See [AGENTS.md](AGENTS.md). |
| Verifier | The gate in `backend/agents/verifier.py` that every claim to the owner passes. It checks, in code, that a claim cites a real current clause, had consent if it used financial data, does not say something was filed, quotes only numbers the code computed, and is faithful to the clauses it cites. |
| Claim | What an agent wants to tell the owner, packaged with its citations and the facts the Verifier needs. Each check is recorded in the `claims` table. |
| Clause | One verbatim paragraph of official scheme text with its source URL and fetch time, stored in `scheme_clauses`. Answers cite clauses by id and reference. |
| Superseded | A clause that a newer fetch has replaced. It is kept, not deleted, so older citations still resolve, but the Verifier rejects a claim that relies on it. |
| Allowlist (`CITATION_ALLOWLIST`) | The list of official domains a clause may come from, in `backend/config.py`. A clause from any other domain is refused at load time. |
| Faithfulness | The property that an answer says only what the clauses it cites say. Checked by fixed rules in `backend/agents/faithfulness.py`. It narrows the gap but cannot prove a paraphrase correct. |
| Boss model | The main language model: Qwen2.5-7B-Instruct on the lab box GPU. Writes scheme answers, general answers and document answers. |
| Worker model | A smaller model, Gemma 3 4B, on CPU and RAM. Extracts fields from bills and summarises uploads. |
| Math model | A second Gemma (3n E4B) used only as an optional second opinion when proposing formulas. |
| OLMoE candidate | A mixture-of-experts model whose settings exist as a possible replacement for the worker. No agent uses it. |
| Lab box | The remote machine, reached over Tailscale, that hosts the models, the embedding service and OCR. |
| Lyzr | A hosted agent platform. The project has an opt-in track that uses Lyzr agents, always behind the same local Verifier and only for the made-up demo business. |
| Hybrid retrieval | Finding clauses by combining keyword ranking (BM25) with meaning-based ranking (embedding vectors), merged by reciprocal rank fusion (`backend/agents/scheme.py`). If the embedding service is down, keyword ranking alone is used. |
| Bhashini | The Government of India's language service. Used here for Hindi and Kannada speech recognition, speech output and translation. |
| Consent | The owner's switch that lets the app read their books for a stated purpose (`loan_eligibility_assessment`). It is stored with an expiry, can be revoked, and is checked by the Verifier and by `has_active_consent()` in the database. |
| Ledger entry | One row of the owner's books: date, in or out, amount in paise, category, counterparty, GST rate. Entries flagged `needs_review` are held out of returns and seals until confirmed. |
| Finding | A problem the Auditor reports against specific ledger entries, with a rule id and a severity (info, warn or critical). A critical finding blocks approval. |
| Month-close | The autonomous routine that prepares a month's GST draft, audits the books, verifies, and stops at "ready for review" (`backend/agents/coordinator.py`). |
| Snapshot | An immutable, hashed copy of the prepared return. Approval and filing refer to it by hash; a database trigger refuses edits. |
| Approval code | A one-time six-digit code, valid ten minutes and stored only as a hash, that the owner enters to approve a snapshot. |
| Kill switch | A per-business setting (`autonomy_state`) that freezes the month-close and the loan-readiness plan when off. |
| Sandbox filing | The only filing adapter that runs. It returns a receipt labelled SIMULATED and sends nothing to the GST portal. |
| Seal | A tamper-evident record of the books at one moment: every ledger entry and the proofs on file are hashed into a chain, and the result (the root) is printed on the PDF with a QR code (`backend/proof.py`). Anyone with the link can check that the PDF matches and whether the books changed since. |
| Document passport | The security check and QR code every generated file gets before it is delivered (`backend/docgen/passport.py`, `backend/docgen/security.py`). The QR opens `/verify/d/{token}`, which shows whether SaralcreditAI issued that exact file, with no document content. Separate from the books seal above. |
| Root | The final hash of a seal, derived from the ledger chain, the document digest, the business and the time. |
| Bank view | A revocable, expiring, logged web page that shows a bank officer the sealed report (`backend/bank_view.py`). |
| BPI (Business Personal Intelligence) | The page that answers "what do you understand about this business and what should it do next". It is a container that assembles outputs other agents already produced, never a score of its own (`backend/agents/profile.py`). |
| Readiness score | A score out of 100 for how complete and tidy the books and GST records look to a lender. It does not know whether returns were filed on time. |
| Affordability (credit) score | A transparent scorecard of cash flow with a reason for every point. It is not calibrated against real repayment outcomes and says so (`calibrated` is `False`). |
| Scheme fit | For each scheme, each condition shown as met, not met or unknown, with the clause it comes from and what would change a no (`backend/agents/fit.py`). |
| Loan-readiness plan (journey) | A persistent checklist (profile, identity, documents, books, audit, schemes, consent) re-checked by code each time it is opened (`backend/agents/journey.py`). |
| Trace (glass box) | The record of every step in a turn: which agent, which tool, which model, what the Verifier decided. Written to a JSONL file and to `trace_events`. |
| Munim id (`X-Munim-Id`) | The identifier the browser generates and sends with each request so the server can find that owner's business. It is not a login. |
| Synthetic business | A made-up demo business flagged in the database (`is_synthetic`). The Lyzr track may send only this one. |
| Faithfulness audit, retrieval benchmark | Hand-run measurement scripts in `eval/benchmark/`. Their results are quoted, with limits, in [agent_governance.md](agent_governance.md) section 8. |
| Draft and reviewed | Every generated document starts as a draft. It becomes "reviewed" only when the owner presses the button; no code path does it for them (`backend/docgen/store.py`). |
| Flag (document) | A named note on a generated document, decided by code: `missing_field`, `insufficient_data`, `arithmetic_mismatch`, `ungrounded_number`, `uncited_claim`, `no_consent`, `assumption_used`, `needs_owner_input`. See [DOC_AGENT.md](DOC_AGENT.md). |
| Provenance | The source attached to a figure in a generated document: read from an uploaded document, stated by the owner, computed from the books, or an assumption. A figure without one is a defect. |
| Document kind and recipe | A kind is a type of document (receivables report, project report and so on). Its recipe is the ordered list of sections in `backend/agents/doc_skills/<kind>/SKILL.md`; editing the file changes the document with no code change. |
| Aging (receivables) | Grouping unpaid sales by how long they have been outstanding: 0-30, 31-60, 61-90 and over 90 days. A sale the owner has not marked paid or unpaid is "unknown", never counted as overdue (`backend/agents/receivables.py`). |
