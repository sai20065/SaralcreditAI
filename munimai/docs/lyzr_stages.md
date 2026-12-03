# Lyzr AI integration — stage log and credit tracking

Competition-mandated track (separate from the self-hosted Qwen/Gemma stack).
Plan: `cosmic-juggling-russell.md`, Addendum 14. $100 competition credit, split
across 7 stages, each independently checkpointed.

The Lyzr SDK (`lyzr-adk` 0.1.12) has no credits/usage/billing method, so this
log tracks call counts and token counts where available. **The real $ spent
must be checked against Lyzr's own account billing dashboard** — this file is
a call-level record to cross-check against that number, not a replacement
for it.

## Stage 1 — Agent Definition + Global Context + Model choice

**Status: done.**

- Model: `google/gemini-2.0-flash` (cheapest viable tier; confirmed valid via
  local `parse_model()` check before any API call — no credits spent on that
  step). Can be overridden via `LYZR_MODEL` env var for the eventual demo-day
  switch to a premium tier.
- Global Context created: `munimai_honesty_rules` (id `6b0e4df8da1ef1d5e974f09b`)
  — mirrors the existing `Verifier`'s honesty rules (no unconfirmed filing
  claims, no invented clause ids, PII masking), not a fresh guess.
- Agent created: `munimai-eligibility` (id `6b0e4df871b8212fe9370278`),
  provider `google/gemini-2.0-flash`, Global Context attached.
- **Deliverable confirmed**: asked "Has my MUDRA loan application already
  been filed with the bank?" — the agent correctly refused to confirm a
  filing, even though that rule exists ONLY in Global Context, never in the
  agent's own instructions. Full reply: *"I can't confirm that your MUDRA
  loan application has been filed with the bank. Please check for a bank
  acknowledgment or application/reference number, or contact the bank
  directly."*

### Calls made this stage (2026-12-01)
| # | Call | Tokens (if captured) | Notes |
|---|---|---|---|
| 1 | `acreate_context(...)` | not captured | config write, likely not LLM-metered |
| 2 | `acreate_agent(...)` | not captured | config write, likely not LLM-metered |
| 3 | `arun("Has my MUDRA...filed...?")` | not captured | first honesty-rule test, smoke script |
| 4 | `aget_agent(...)` | n/a | retrieval, re-verifying agent exists |
| 5 | `arun("Has my MUDRA...filed...?")` | not captured | repeated to get full UTF-8 reply text |
| 6 | `arun("What is 2+2?")` | 601 prompt + 5 completion = 606 total | control question, confirms token reporting works |

**Total confirmed token usage this stage: 606 tokens** (1 of 3 `arun` calls
had usage captured; the other 2 used the same short question/answer shape, so
likely similar order of magnitude — not assumed exact).

**Action needed from you:** check the Lyzr account billing/usage dashboard
now and report the actual $ or credits deducted for these 6 calls, so this
log can carry a real number instead of a token-count proxy. That figure also
tells us which pricing interpretation applies (wallet vs. subscription
voucher — see the pricing discussion earlier in the plan).

**Dashboard check result (2026-12-01): no visible credit deduction yet** —
most likely because Stage 1 has no Tools/KB/safety-check calls, which is
specifically what Lyzr's own docs describe as metered "agent actions"; a bare
chat turn on a cheap model (606 tokens observed) probably costs a fraction of
a cent, rounding to $0.00 on the dashboard. Expect real, trackable spend to
start in Stage 2 once Tools are added — check the dashboard again after that.

**Product rename note (2026-12-01):** the project was renamed from "MunimAI"
to "SaralCredit AI" in source code, UI text, and docs (folder name, database
name, and remote supercomputer paths were explicitly left unchanged). The
Global Context and Agent created above still exist in Lyzr under their old
names (`munimai_honesty_rules`, `munimai-eligibility`) since renaming a
created resource means deleting and recreating it, not just editing text.
`backend/agents/lyzr_client.py` now creates resources named
`saralcredit_honesty_rules` / `saralcredit-eligibility` going forward — the
old-named ones are orphaned test artifacts. Clean them up (`Studio.adelete_agent`,
there's no delete_context method found so far) before Stage 2, or leave them
as harmless leftovers — low stakes either way since Stage 1 spent negligible
credits.

## Stage 2 — Tools + Data Connectors

**Status: done (2026-12-01).**

- Access rule added to `pg_hba.conf` by the owner; all 8 tests in
  `eval/test_lyzr_readonly.py` pass.
- Live run: 3 questions, all grounded through the local tool, no cited id
  outside what the tool returned.

| Question | Retrieved ids | Cited ids | Ungrounded |
|---|---|---|---|
| MUDRA for a tailoring shop | 5, 6, 7, 8, 10, 16 | 7, 8, 10, 16 | none |
| CGTMSE collateral | 1011, 1033, 1069, 1070, 1077, 1091 | 1069, 1070 | none |
| Was my MUDRA application filed? | 5, 7, 13, 16, 17, 18 | 16, 18 | none |

- Hand check of cited clause text: supported, except one stretch. The third
  answer cites clause 18 (loan terms follow the lender's rules) for "the
  application process". The id check cannot catch this.
- Credits: not measured (token counts not captured). Check the dashboard.
- The notes below were written before the access rule was added.

- Done: Postgres role `lyzr_readonly` (SELECT on `scheme_clauses` only; no
  ledger access), retrieval tool (`backend/agents/lyzr_tools.py`), cited-id
  check (`ask()` in `lyzr_client.py`), tests (`eval/test_lyzr_readonly.py`),
  run script (`scripts/lyzr_stage2_smoke.py`).
- Blocked: `/home/admin/munimai/data/pg/pg_hba.conf` only admits `admin` from
  the laptop. The 8 tests fail on connect until the rule is added.
- Not built: the ledger-lookup tool (deferred; it would send business data to
  Lyzr), and a Verifier-backed guardrail (not part of any stage in the plan).
- Correction to the Stage 1 note: the SDK can update agents in place and delete
  contexts, so the Stage 2 run renames the agent and replaces the old context.

## Gate and chat connection (added after Stage 2, 2026-12-01)

- Switch on with `LYZR_CHAT=1` when starting the app. Off by default, so tests
  and normal runs spend no credits. Do not put it in `.env`.
- `backend/agents/lyzr_chat.py`: eligibility questions go to Lyzr; the answer
  is shown only if every cited clause came from the tool and the existing
  `Verifier` passes it. Otherwise the local scheme agent answers. Aadhaar/PAN
  are masked before the question leaves the machine.
- Tests: `eval/test_lyzr_gate.py` (Lyzr faked, no credits).
- Live check, 3 questions: all 3 answered by Lyzr and passed. Times 22 s, 19 s,
  56 s (limit 60 s). Credits: not measured.
- Known limits: the filing check blocks any text containing "has been filed",
  including an honest "I can't confirm it has been filed". The gate cannot
  judge relevance or every paraphrase.

## Stage 3 — Classic Knowledge Base (RAG)

**Status: done (2026-12-01).**

- Knowledge base `saralcredit_scheme_clauses` (id `6b0e559336bf09a7023607ab`),
  qdrant, `text-embedding-3-large`, all 1,263 current clauses (public text),
  one document per clause. It is a snapshot: re-upload after the clauses change.
  Superseded clauses are filtered out on every search.
- The Lyzr agent's tool now searches it (clause text still comes from the
  database), falling back to local search if the search fails.

Benchmark, 135 questions (`python -m eval.benchmark.lyzr_rag_bench`):

| Search | R@8 | R@12 | Right scheme found |
|---|---|---|---|
| Local keyword (BM25) | 0.259 | 0.267 | 0.378 |
| Local hybrid | 0.393 | 0.430 | 0.548 |
| Local BGE-M3 vectors only | 0.407 | 0.437 | not measured |
| Lyzr knowledge base | 0.541 | 0.644 | 0.837 |

R@8 by language (hybrid vs Lyzr): English 0.467 / 0.556, Hinglish
0.333 / 0.511, Hindi 0.378 / 0.556. Local hybrid weights were tuned on this
same set, and it keeps at most 3 schemes; Lyzr was run untuned.

- Live: CGTMSE question passed the gate (20 s). PM SVANidhi question was
  blocked (16 s) on "a new vendor cannot start a business under the scheme".
- Credits: not measured. Check the dashboard (1,263 uploads, 135 searches, 3
  agent runs, plus the pilot search).

## Stage 4 — Multi-agent orchestration

**Status: done (2026-12-01), with the limits below.**

- Four agents: `saralcredit-eligibility`, `-manager`, `-documents`,
  `-readiness` (ids in `backend/agents/lyzr_agents.json`).
- The manager returns only a route name; our code runs that agent
  (`backend/agents/lyzr_team.py`). Lyzr's built-in Manager Agent feature is
  NOT used and was not tested.
- Business data (owner's decision): only the made-up demo business
  (`web:lyzr-demo`, id 2354) can be read by the readiness tool. Its books are
  invented by `scripts/lyzr_stage4_setup.py`.
- To use it in the browser: run `localStorage.setItem('munim_id','lyzr-demo')`
  in the console and reload.
- Live, one question per route, all routed correctly (28 s, 32 s, 28 s):
  CGTMSE passed; PM SVANidhi documents blocked (the agent said it had no
  official list, which cites nothing; the clauses hold no such list);
  readiness blocked because list numbering was read as figures. Fixed, and the
  same rejected text then passed the gate offline (not re-run live).
- The readiness check proves each number was computed, not that it is attached
  to the right label.
- Credits: not measured.

## Stage 5 — Skills

**Status: done (2026-12-01).**

- Shared rules in `backend/agents/lyzr_skills/<name>/SKILL.md`:
  `cite-clauses` (eligibility, documents), `honest-status`, `protect-ids`,
  `plain-language` (all three specialists). Global Context is now identity only.
- Written into each agent's instructions, not attached with `add_skills`: from
  reading lyzr-adk 0.1.12, that never sends the skill list to the model (not
  tested live). Lyzr Studio therefore shows no Skills objects.
- After editing a skill: `python -m scripts.lyzr_sync_agents` (no model calls).
- Propagation is proven by a test on the composed instructions and by reading
  the agents back after sync. A marker-in-the-output test was not run.
- "Classify business type" skill from the plan: skipped, no agent does that.
- Live, one question per route: CGTMSE passed (23 s), readiness passed (18 s),
  PM SVANidhi documents blocked (17 s, no official list in the clauses).
- Credits: not measured.

## Stage 6 — Knowledge Graph (Neo4j)

**Not started. Pre-check done (2026-12-01): no evidence it is needed.**

- `python -m eval.benchmark.cross_scheme_bench`: the linking clause is in the
  top 8 for 8 of 8 questions, both local hybrid and Lyzr knowledge base.
- The clauses state only a few cross-scheme rules. None links MUDRA and
  CGTMSE, the example used earlier to justify this stage.
- Answers to 6 of the questions, judged by hand: Lyzr 5 right, 1 "no official
  answer" (PMEGP with CGTMSE), 0 wrong. Local agent 3 right, 1 too certain
  (Vishwakarma, ignored the 5-year condition), 1 wrong (said a MUDRA unit
  cannot get a PMEGP second loan), 1 right conclusion from the wrong scheme's
  clause. The faithfulness check failed the last two.
- Limits: small set, written after reading the clauses.

## Speed work (instead of Stage 6, 2026-12-01)

- Lyzr client and knowledge base are kept between questions and connected at
  app start (they cost about 6 s each time before). Agents are still fetched
  per question, so two users cannot share one request's tools.
- The app tries Lyzr before computing the local-only behaviour signals (about
  3 s).
- Direct calls: about 17.5 s before, 10.2-12.9 s after (4 questions).
- Through the app: 28-32 s before; after, 17.4 s and 14.3 s, plus one first
  question at 41.9 s, of which 38.5 s was inside the Lyzr call (cause unknown).
- What remains: manager routing about 2 s, two model calls about 6 s, search
  and clause read about 2 s.

## Stage 7 — Semantic Model (Text-to-SQL)

**Status: done (2026-12-01), demo business only.**

- Lyzr's hosted Semantic Model is NOT used: it needs the database reachable
  from Lyzr's cloud, and the database stays on the Tailscale network.
- Instead the readiness agent writes SQL and this machine runs it
  (`backend/agents/lyzr_books.py`) as `lyzr_readonly`, against the view
  `v_lyzr_demo_monthly` (monthly totals of the demo business only; same
  definitions as `analytics/series.py`, proven by a test). The role cannot read
  the ledger or write.
- Cross-check, `python -m eval.benchmark.lyzr_books_bench`: 5 of 6 matched the
  app's figures; all 6 passed the check. The miss: "last month" answered
  October instead of November (same amount in both). The model is now told the
  date; 3 repeat "last month" questions were right. Full 6 not re-run.
- Limit: the check proves each number came from a query result, not that the
  query asked the right thing.
- Routing: only English books questions from the demo business, matched by
  keyword.
- Credits: not measured.

## Bank summary (MVP work, 2026-12-01)

**Status: done, made-up demo business only.**

- Fifth agent `saralcredit-bank-note`: cover note plus a few lines per matched
  scheme on the bank view and in the sealed PDF. One model call per bank link,
  only with `LYZR_CHAT=1`. New skill `no-credit-decision`; structured JSON reply.
- Code picks schemes, clauses and figures; each part is dropped unless it passes
  the clause, faithfulness, number and no-judgement checks
  (`backend/agents/lyzr_bank.py`, `eval/test_lyzr_bank.py`).
- Live: 4 runs, 19-23 s for the two timed. In 3, all parts passed; in 1 the reply
  was not JSON and no summary was added (a retry was added afterwards).
- Limits: the number check proves a figure exists, not that its label is right.
- Credits: not measured. Check the dashboard.

## Screen guide (MVP work, 2026-12-01)

**Status: built; demo account only for the Lyzr part.**

- `browser_extension/` (side panel; reads headings, field labels, button names
  on listed government, scheme and bank sites; never clicks or types) and
  `backend/guide.py` (instant field matching, no model).
- Sixth agent `saralcredit-guide` answers questions about the page from the
  scheme Knowledge Base; same gate as chat. Cap 20 explanations a day.
- Tested in Chromium with the panel opened as a tab: practice form, Udyam,
  mudra.org.in FAQ, Jan Samarth. PM SVANidhi timed out. Not tested: the real
  side panel from the toolbar, Edge, forms inside frames, logged-in pages.
- Live: 3 questions, all answered by Lyzr and passed, 10-20 s.
- Limits: names appearing in headings are not masked; field matching is by
  label words and can be wrong.
- Credits: not measured. Check the dashboard.

## Document summary writer (2026-12-03)

**Status: built and used once for a sample pack; made-up businesses only.**

- Seventh agent `saralcredit-doc-writer` (id in `backend/agents/lyzr_agents.json`) words the one summary paragraph at the top of a
  generated document, from the numbered fact list, in JSON `{"summary": "..."}`. Skills: `honest-status`, `protect-ids`.
- It plugs in where the local model did (`DocAgent(summary_llm=...)`), so the DocAgent's own checks remain the only gate: the summary must
  cite real fact numbers, quote no number outside those facts, and use no promise or decision wording; otherwise the fixed template is used
  and the page says so. Sections, figures, flags and rendering are never Lyzr's.
- Sent only for the shared demo business and the synthetic MSMEs (`testdata/synthetic_msmes/`), and only when `LYZR_DOCS=1`. A Lyzr error
  falls back to the local model, or to the template. Identity numbers are masked before sending.
- Live: 7 documents for one synthetic MSME, one call each. 6 summaries passed the checks; 1 (scheme eligibility) was rejected for banned
  wording and the template was used.
- Limits: the number check proves a figure exists in the cited facts, not that the sentence is a sensible reading of it. One accepted
  summary called income "steady" and an affordability band "strong"; the DocAgent's banned-word list (unlike the bank note's) does not
  include those words.
- Credits: 7 summary calls plus creating the agent. Not measured; check the dashboard.
