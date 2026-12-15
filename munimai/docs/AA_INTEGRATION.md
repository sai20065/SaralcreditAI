# Account Aggregator integration

## Where we stand

| Piece | State |
|---|---|
| Consent flow for a logged-in owner (request, approve, reject, withdraw) | Built, sandbox |
| Fetch after approval | Built, **made-up** transactions, stored apart from the books |
| Connection to a real Account Aggregator | Not built. Needs a regulated partner |

## Who plays which role

- **Financial Information Provider (FIP):** the owner's bank. Holds the statement.
- **Account Aggregator (AA):** an RBI-licensed consent manager (for example Finvu, OneMoney, CAMSfinserv). Carries the consent and the encrypted data. It cannot read the data.
- **Financial Information User (FIU):** whoever receives the data. It must be regulated by RBI, SEBI, IRDAI or PFRDA.
- **Technology Service Provider (TSP):** software that runs the FIU's side on its behalf.

SaralcreditAI cannot be an FIU. It can be the TSP. Our paying customers are lenders, and a lender is already eligible to be an FIU, so the natural partner is the first pilot bank or NBFC itself.

## Flow

1. Owner taps "Connect bank statement" and picks the period.
2. We send a consent request to the AA on the FIU's behalf: purpose, data types (deposit account), date range, how long we may keep it.
3. Owner approves inside the AA's own screen, after its OTP. We never see bank credentials.
4. We are notified, and ask for the data with a fresh encryption key pair.
5. The FIP returns it through the AA, encrypted to that key. We decrypt it on our server.
6. Transactions enter the books through the existing idempotent import (`connectors/base.py`), keyed by transaction id, with source recorded as bank data.
7. The loan file can now cross-check books against bank data, which is what the trust layer requires before it will seal.

## Steps, in order

| # | Step | Depends on | Who |
|---|---|---|---|
| 1 | Sign a pilot lender who is (or will register as) an FIU | A conversation | You |
| 2 | FIU joins the AA ecosystem (Sahamati) and signs with one AA | Step 1 | Lender |
| 3 | Get the AA's sandbox keys and API document | Step 2 | Lender and us |
| 4 | Write `backend/rails/aa_<provider>.py`: consent request, consent status, data request, data fetch, decryption | Step 3 | Us |
| 5 | Signed callback endpoint for consent and data notifications | Step 4 | Us |
| 6 | Add a `bank` source to `ledger_entries`, then import and reconcile | Step 4 | Us |
| 7 | Delete data when consent expires or is withdrawn | Step 6 | Us |
| 8 | Security review, then production keys | Steps 4 to 7 | All |

Confirm field names, encryption and timelines against the current ReBIT specification and the chosen AA's documents before step 4. They are not reproduced here.

## Rules we keep

- Simulated data never reaches a real owner's books or loan file.
- Phone login must be OTP-verified before any real bank data is accepted.
- Only the fields needed for credit assessment are requested.
