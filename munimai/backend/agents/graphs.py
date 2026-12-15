"""
Agent graphs for the two-sided marketplace.

Single source of truth for the pivot's restructure: which agents serve the
**owner** side (intake -> sealing) and which serve the **bank** side
(marketplace -> lender note), and which agents are **retired** from the live
activity path.

This is the "safe" restructure: every agent that is live today does real work
(we audited it), so **nothing live is removed** — the graphs organise the
existing agents into an owner side and a bank side, and ADD the new bank
`market` agent. The only genuinely removable thing is the experimental OLMoE
worker, which is a *model candidate*, never a live display agent, so it is noted
in MODEL_CANDIDATES rather than hidden here. Deleting agents outright is the
"aggressive" pass and is intentionally not done in safe mode.

The ids below are the *display ids* the gateway already emits as `agent` SSE
events (see gateway `_agent_event`). `LIVE_DISPLAY` replaces the old hand-kept
`_LIVE_AGENTS` set, so the activity dots now reflect exactly this restructure.
"""

from __future__ import annotations

# ---- OWNER side: build the books, match schemes, and seal a verified file ----
OWNER_DISPLAY: frozenset[str] = frozenset({
    "router",            # intent classifier (deterministic)
    "scheme",            # scheme eligibility, cited clauses
    "scheme_match",      # which schemes fit this owner
    "ledger",            # bill / book extraction
    "books",             # book questions
    "credit",            # affordability / credit view
    "readiness",         # loan-readiness score
    "journey",           # the owner's next-step plan
    "receivables",       # who owes the owner money
    "compliance_check",  # registrations / licences needed
    "math",              # deterministic maths (close-the-month, intelligence)
    "demand",            # market-demand trend (pattern recognition on sales + grounded sector demand);
                         # computed from the owner's books, shown on both the owner and bank windows
    "memory",            # what we remember about the owner
    "doc_agent",         # named document generation
    "dpr",               # detailed project report
    "doc_coach",         # document coaching
    "repay_plan",        # repayment planner
    "general",           # general fallback
    "web",               # web search when official pages miss
    "translation_check", # local translation checker
    "coordinator",       # multi-step orchestration
    "behaviour",         # analytics signals (concentration, structural breaks, Benford) consumed by credit + intelligence
})

# ---- BANK side: browse consented files, and reason about lendability ----
BANK_DISPLAY: frozenset[str] = frozenset({
    "market",            # NEW: rank/filter consented files + build the lender note
    "dossier",           # the sealed, hash-verified bank file
    "dossier_pro",       # the richer "pro" bank dossier PDF (reports/dossier_pro.py)
    "bank_questions",    # the questions a lender will ask, answered from the file
    "lyzr",              # cloud bank-note advisor (synthetic-only, gated)
})

# ---- SHARED: the trust layer serves both graphs ----
SHARED_DISPLAY: frozenset[str] = frozenset({
    "verifier",            # "no clause, no claim" — runs on both sides
    "faithfulness",        # answer says only what its cited clauses say
    "bill_inspector",      # per-invoice arithmetic, GSTIN, duplicates, reconciliation
    "financial_inspector", # recompute every financial claim from its source
    "identity_inspector",  # Udyam/PAN/GSTIN checksums, hash seal, consent
    "consistency",         # cross-source agreement (authoritative-source binding)
    "assurance",           # aggregates the inspectors + mints the Certificate of Assurance
})

# ---- RETIRED: nothing, in safe mode ----
# We audited every live display id and all do real work, so none is retired here.
# The aggressive pass (user-gated) is where deletion would happen.
RETIRED_DISPLAY: frozenset[str] = frozenset()

# Not live agents — model candidates only. OLMoE is benchmarked against the Gemma
# worker (config.from_env_olmoe); it is the realistic deletion target for the
# aggressive pass since it is wired to no agent's default.
MODEL_CANDIDATES: frozenset[str] = frozenset({"olmoe"})

# The live activity set the gateway shows. Union of the two graphs plus shared.
LIVE_DISPLAY: frozenset[str] = OWNER_DISPLAY | BANK_DISPLAY | SHARED_DISPLAY


def graph_of(display_id: str) -> str:
    """'owner', 'bank', 'shared', 'retired' or 'unknown' for a display id."""
    if display_id in OWNER_DISPLAY:
        return "owner"
    if display_id in BANK_DISPLAY:
        return "bank"
    if display_id in SHARED_DISPLAY:
        return "shared"
    if display_id in RETIRED_DISPLAY:
        return "retired"
    return "unknown"


def is_live(display_id: str) -> bool:
    return display_id in LIVE_DISPLAY
