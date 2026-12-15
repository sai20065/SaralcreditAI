# Loan pack and credit standards

The loan pack (`loan_pack` document kind) is the proposal a small business hands a lender. It is built from the owner's own
books and the terms the owner states, in the order a credit consultant would write it: the answer first, then the evidence.

## Sections (`backend/docgen/loanpack.py`)
| Section | What it answers |
|---|---|
| Executive summary | What is asked, whether the books can service it, what is still needed |
| The business | Who, where, registrations |
| Financial analysis | Twelve complete months of money in, out and surplus; seasonality |
| Project and funding | Uses and sources of funds, repayment plan by year |
| Repayment capacity | Coverage by year and a stress test at 10, 20 and 30 percent less cash, plus the weakest month |
| Is the amount reasonable? | Working-capital yardstick on projected sales |
| Risks and how they are covered | Short record, uneven sales, one large buyer, thin cover, low own contribution |
| Documents for the lender | What lenders usually ask for and what is on file |
| Method, standards and terms | The rules used, each with its source and status, and a glossary |

## Rules, not guesses
All arithmetic is in `backend/standards/ratios.py` and is checked against worked examples in `eval/test_credit_standards.py`.
Thresholds live in `backend/standards/rules.json`, each with a source and one of four statuses:

- `official`: a regulator or scheme text states it (RBI collateral-free limit, RBI turnover method, Mudra categories).
- `typical`: common across bank MSME policies but set by each lender (minimum coverage 1.25, current ratio, outside liabilities to net worth).
- `reported`: from secondary sources, to be confirmed on the primary text.
- `unverified`: not confirmed. It carries no number and is never shown to a lender as a norm (promoter contribution).

A lender can override any threshold with a profile (`ratios.judge(metric, value, profile)`). Rules were last checked on 2026-12-15
and must be re-checked before relying on them; the rulebook has a version for that.

## Honesty rules
- A model never produces a number. The cover summary is written by code from section headlines.
- Missing input is asked for (`needs_owner_input`) or marked as an assumption (`assumption_used`), never filled in silently.
- A document is reported "not seen", never "missing", because absence of a match is not proof it does not exist.
- Sections that read the books need the owner's consent, the same as the affordability view.
- Aadhaar and PAN numbers stay masked in the output.

## Sample
`python scripts/seed_sample_paper_plates.py` creates the made-up "Kavitha Paper Plates" with twelve months of books, used by the tests.
