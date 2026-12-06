# What stops the assistant from doing something wrong

SaralcreditAI uses language models to read and to write, and plain code to decide. This page lists every control, where it lives, and what it cannot do. Each one is enforced in code or in the database, not in a prompt.

## 1. Models never touch numbers, rules or filings

| Thing | Who does it | Where |
|---|---|---|
| GST amounts | Integer arithmetic in paise | `backend/agents/compliance.py` |
| Books errors (duplicates, ITC mismatch, future dates) | Twelve fixed rule ids | `backend/agents/auditor.py` |
| Scheme rules and limits | Verbatim official text, cited by clause id | `backend/agents/scheme.py`, `backend/kb/` |
| Which scheme a question is about | Keyword router, no model | `backend/router.py` |
| Progress on the loan-readiness plan | Fixed checks over saved data | `backend/agents/journey.py` |
| What the assistant remembers | Patterns and counters, no model | `backend/agents/memory.py` |
| Formulas in Insights | A model may propose; a parser, unit check and backtest decide | `backend/analytics/` |

The model's job is to phrase an answer from clauses it is handed, and to read messy text.

## 2. Every claim passes the Verifier before the owner sees it

`backend/agents/verifier.py` checks, in code:

1. **Citation** — a claim tagged as needing a source must cite at least one real clause.
2. **Rule version** — each cited clause must be current (not superseded).
3. **Consent** — a claim that used financial data must have active consent.
4. **No filing** — the claim text must not assert that something was filed/submitted without a receipt.
5. **Number grounding** — an analysis may quote only numbers the code computed.
6. **Faithfulness** (`backend/agents/faithfulness.py`) — a scheme answer may say only what the clauses it cites say. Fixed rules (no model) check every substantive sentence against the cited clause text for: numbers not in any clause, enterprise categories the clauses never mention, unsupported negations ("does not provide X"), scheme names belonging to uncited schemes, and low word overlap. Sentences that hedge about the clauses ("the clauses do not state this") are skipped. On the 60-question real-answer audit (40 retrieval-bench + 20 hand-written), the checker flags 13 of 58 cited answers (22%); manual review confirms about 6 are true positives (the model fabricated a number, a time requirement, or a scheme detail), giving an estimated false-positive rate of ~12% and a true-positive detection rate that catches the clearest overreach.

A clause id the model invents is dropped before the check, so it cannot become a citation.

### Credit scorecard: fair by construction, explainable by default, not falsely calibrated

`backend/agents/credit.py` turns ledger cash flow into an affordability score for a bank or the owner. Three things are enforced, not just claimed:

- **Fair across gender and region, because it cannot see them.** `CreditAgent.assess()` reads only `ledger_entries` (dates, amounts, direction). The `businesses` table has no gender, caste, religion or region column at all (`schema.sql`) — there is nothing for the scorer to read even by accident. `eval/test_credit_fairness.py` proves this in code: two synthetic businesses with identical cash flow but different language and name get a byte-identical score, band and factor list.
- **Explainable by default.** Every point in the score carries a plain-language reason (`CreditView.factors`), and `credit.to_dict()` ships the full breakdown — not just the band and score — to whoever reads it (owner, banker, or the `/sim/readiness` response). `eval/test_credit.py::test_every_score_point_has_a_reason` guards this.
- **Never claims calibration it hasn't earned.** `CreditView.calibrated` is hard-coded `False` and `fairness_note`/`limitation` say plainly that this is a transparent scorecard, not a trained risk model calibrated against real repayment outcomes — because no such data exists yet. A real deployment would need that calibration before relying on the score; this build says so instead of hiding it.

### Business Personal Intelligence (BPI): a unified profile, never a model-written one

`GET /sim/intelligence` answers "what do you understand about this business, and what should it do next" by pulling existing agent outputs and new ledger-derived signals into one page — **it is a container, not a 7th scoring agent**: it never emits a top-level score of its own, only the sub-scores already produced and governed elsewhere.

- **Behavioural signals** (`backend/agents/behaviour.py`) read only `ledger_entries` and compute customer concentration (Shannon entropy, Herfindahl index, Gini coefficient), repeat-customer share (Beta-Binomial posterior, so a thin sample shows a wide interval instead of a false-precise percentage), category mix, entry cadence, source mix, seasonality, structural breaks in monthly inflow/margin, and a Benford's Law check on amounts. Every signal in `backend/analytics/quant.py` is a well-known small-sample-valid technique (information theory, bootstrap, Beta-Binomial, exact BIC-penalised changepoint detection, Benford, Simpson's paradox) chosen specifically because 12 months of 30-100 ledger rows is too thin for anything resembling GARCH, Kalman filters or other high-frequency methods — using those would be dishonest at this sample size. Below each technique's sample-size floor, the function returns `{"status": "insufficient"}` and computes nothing rather than guessing (`eval/test_quant.py`, 18 tests validate every primitive against a textbook case: HHI/Gini hand-computed values, a planted changepoint, a classic Simpson's-paradox example, bootstrap CI width shrinking with more data).
- **The unified profile** (`backend/agents/profile.py`) calls `CreditAgent`, `ReadinessAgent`, `memory.view`, auditor findings, and the behavioural signals above, and reads market facts already fetched during month-close (it never makes its own web calls). Every section carries its own status/calibration note; nothing is upgraded to look more certain than its source agent already claims.
- **Recommendations** (`backend/agents/recommendations.py`) are fixed rules, not a model — the same `auditor.py` philosophy applied to advice: each one names the exact signal that fired it (`fires_on`), carries a `reason` and, where applicable, a `gain`. `eval/test_recommendations.py::test_recommendation_numbers_are_grounded_in_the_profile` asserts every number quoted in a recommendation's reason text traces back to a number the profile actually computed, the same grounding discipline the Verifier enforces for the Scheme agent.
- **Fairness**: identical to the Credit scorecard's argument, proven the same way. `eval/test_bpi_fairness.py` builds two businesses with byte-identical ledgers but different name and language, and asserts the assembled profile and the fired recommendation keys are identical except for the `identity` section (which reports the name/language, never uses them to score anything). A second test asserts `businesses` has no gender/caste/religion/region column for any future signal to leak.
- **Delivery is pull, not push**: the profile is computed when the owner opens the Intelligence screen (or the endpoint is called); there is no background notifier and no unsolicited WhatsApp message. This was a deliberate scope decision, not an oversight — a push channel would need its own consent and rate-limiting discipline that hasn't been built.

If the Verifier rejects an answer, the reasons go back to the model **once** for a revised answer (`backend/gateway.py`, visible in the trace as a second verifier event). A second rejection behaves differently depending on the kind of failure: if the answer is **unfaithful** (the citations are real but the summary overshoots them), the gateway returns the cited clause text verbatim — the official words, not the model's summary. Otherwise it returns "I can't confirm that yet". There is no third try.

### Bill reading can be cross-checked (off by default)

With `LEDGER_CONSENSUS_N` set above 1, `backend/agents/consensus.py` reads the same bill several times. If the amount differs between any two reads, or there are too few numeric reads to compare (fewer than 4), the entry is marked for the owner's review. Differing seller or buyer names are flagged too. The amount kept is always one that was actually read, never an average. This is the only place that asks a model for varied output (temperature 0.4); every other call stays at 0.

What it cannot do: reads that agree can still all be wrong, for example when the text taken from the photo is itself wrong. It costs several model calls per bill. The default is 1 (a single read).

## 3. Only official text can be cited

`backend/kb/loader.py` refuses any clause whose source domain is not in `CITATION_ALLOWLIST` (`backend/config.py`), so a non-official page is never stored. Every clause carries its source URL and fetch time. When a page is re-fetched, older clauses are marked superseded and kept, never deleted, so old citations still resolve.

Before a policy is loaded, its stated validity period is read. Expired or conflicting documents are left out and listed with the reason in `backend/kb/SOURCES.md`.

## 3b. Every file that leaves the app is checked and carries a QR code

No generated file is delivered before `passport.issue()` (`backend/docgen/passport.py`) has run the security check in `backend/docgen/security.py`: unmasked Aadhaar or PAN, keys or passwords (including this machine's own secret values), file paths and server addresses, another business's identifiers, and anything in the file that can run or phone home. A failure blocks delivery and is logged by check name only. A passing file is stamped with a QR code and a short code, and recorded in `document_seals`; the owner can withdraw it. The check is made of patterns and does not judge whether the figures are true. See [DOC_AGENT.md](DOC_AGENT.md) section 11 for the full list and its limits.

## 4. Nothing is filed without a person

- The coordinator and the journey agent stop at "ready for review". They have no code path to approve or file.
- Approval needs a one-time six-digit code, valid ten minutes, stored only as a hash.
- The owner approves an immutable snapshot (a database trigger refuses updates). A filing row cannot exist unless an approval row matches the snapshot's hash (database constraint). If the books change after approval, the hash no longer matches and the filing is refused.
- Filing goes to a sandbox adapter and every receipt is labelled SIMULATED. Real filing is roadmap.

## 5. Limits on autonomous work

- Each task has a step budget and a deadline. A task that runs over is escalated to a person.
- A per-business kill switch is checked before every step. When it is off, the month-close task and the loan-readiness plan both freeze.
- State is saved after every step, so a restart resumes instead of repeating.
- Every step is written to the trace (which agent, which tool, which model).

## 6. The owner controls what is remembered

`GET /sim/memory` shows exactly what is stored (sector, state, headcount, a loan amount you named, schemes you asked about, your last few questions). `DELETE /sim/memory` erases it. Remembered facts reach a model only as "stated by the owner, not verified" and are never a source for a scheme rule. Ledger entries and documents are separate and are not touched by "forget".

## 7. Hardware limits are enforced, not hoped for

The Qwen model owns the GPU (about 9 GB used of a 17 GB budget). Helper models and the embedding model run on system memory only (`CUDA_VISIBLE_DEVICES` is empty for them) under systemd memory caps. The Trace tab shows live use against both budgets (`GET /sim/status`).

## 8. Known limits

- A 7B model can still misread a clause. The faithfulness checker (check 6, below) narrows the gap but cannot prove an answer is a correct paraphrase. The Scheme prompt forbids claiming a scheme "does not offer" something merely because the retrieved clauses do not mention it, but this is a prompt rule, not a proof.
- Retrieval is imperfect: on the 135-question benchmark (`eval/benchmark/retrieval_bench.py`, 1,263 clauses) the gold clause is in the top 12 for about 43% of questions, against 27% with keyword search alone. The figure fell from 48% when the library had 888 clauses: more sources means more near-matches. Roman-script Hindi ("Hinglish") is no better than keyword search.
- One citation host is not a .gov.in site (`investkarnataka.co.in`, hosting the Karnataka Government's own incentive guidelines). It is a named exception in `backend/config.py`.
- Many state policies are not loaded because no current, reachable, official text was found (see `backend/kb/SOURCES.md`).
- Findings and plan text from the server are in English only.
- The Credit scorecard (above) is fair by construction and fully explained, but it is not calibrated against real repayment outcomes — none exist yet. A lender adopting the score would need to validate it against actual loan performance first.
