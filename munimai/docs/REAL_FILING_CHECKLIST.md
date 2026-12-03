# Before any real filing is switched on

SaralcreditAI does not file anything today. `SandboxFiler` (`backend/filing/sandbox.py`) accepts an approved payload and returns a receipt that is always labelled SIMULATED; `GspFiler` is a disabled stub. This page lists what must exist before the stub is enabled. It is a checklist for the people who would take that step, not a statement that any item is done.

Items marked "confirm" come from our understanding of how GST filing and financial-data access work and have not been verified with a regulator, a GST Suvidha Provider (GSP) or a CA.

## Authority and consent

- [ ] The taxpayer's written authorisation for SaralcreditAI (or the operator) to prepare and submit on their behalf. Held outside the chat, retrievable per business.
- [ ] The owner supplies the portal's one-time code (OTP or EVC) or a digital signature for each filing. The system never stores a portal password or a code, and never asks for them in chat (`backend/agents/lyzr_skills/never-operate/SKILL.md`).
- [ ] A named, qualified person (the owner or their CA) approves each return. Items reserved to a CA, such as signing an audit or tax-audit report or certifying figures, stay with the CA; the assistant prepares drafts and findings only.

## Access route

- [ ] A licensed GSP, or another route the GST system permits, with a signed agreement. Confirm the current onboarding requirements and costs with the provider.
- [ ] If the assistant ever receives bank data through the Account Aggregator system, confirm with a partner bank or a mentor whether the receiving entity must be regulated by a financial regulator. Our understanding is that it must, so the route would be through a partner institution, not our own registration (confirm).
- [ ] If a lender engages us, confirm whether the RBI digital-lending directions on lending service providers apply to us (confirm).

## Technical gates that already exist and must stay

- [ ] The filing gate is enforced in the database: a filing attempt cannot exist without an approval whose snapshot hash matches the payload (`backend/schema_ext.py`, `eval/test_filing_gate.py`). Do not weaken it to ship an adapter.
- [ ] Approved snapshots are immutable (database trigger). Changing a ledger row after approval invalidates the approval.
- [ ] The kill switch (`autonomy_state`) is checked before every autonomous step.
- [ ] The Verifier rule "never claim something was filed without a receipt" (`backend/agents/verifier.py`) is changed only to accept a real receipt from the new adapter, never to relax the claim check.
- [ ] `GspFiler` stays behind a feature flag that is off by default, and every receipt it returns is stored with `simulated = false` only after a real response.

## Data protection

- [ ] Real customer data is handled under access control, encryption, retention limits and audit logging. During development use synthetic or properly authorised, anonymised data only.
- [ ] Only the made-up demo business's data may be sent to hosted model services today (`backend/agents/lyzr_team.py: is_demo`). Extending that to real businesses needs a separate decision, consent text and review.

## Legal and presentation

- [ ] No claim that a document is bank-verified, government-verified or legally admissible as evidence. Electronic records may need a formal certificate to be admitted (confirm with counsel).
- [ ] Every screen and PDF that shows a draft keeps its "draft for your review" wording.
- [ ] A CA or lawyer reviews the above before the first real filing.
