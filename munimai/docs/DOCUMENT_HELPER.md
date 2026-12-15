# Documents helper

A small local agent that knows which papers Indian banks ask a small business for, and asks the owner for them without wearing them out.

## Where the knowledge comes from
`backend/kb/loan_documents.json`, version `2026-12`. It was built from the published MSME checklists of Kotak Mahindra Bank, Indian Overseas Bank, IDBI Bank, HSBC India and Bank of Maharashtra, plus SBI's commercial-loan FAQ and the PM MUDRA scheme page. Every document lists which sources name it (`seen_in`), and the sources with their URLs are in the same file.

Banks differ and change their lists, so the helper always tells the owner to confirm the exact list with their bank. About 16 papers are askable; the rest (board resolution, property papers, CMA data, audited statements for larger loans) are marked "the bank will guide you" and are never asked.

To refresh: re-read the bank pages, edit the JSON, bump `version`, run `python -m pytest eval/test_doc_checklist.py`. The tests check every paper has sources and English, Hindi and Kannada text.

## What it does
1. Works out which papers apply: business type, loan size (small loans skip tax papers), term loan or working capital, GST registered.
2. Marks a paper **on file** by itself when it is already uploaded (recognised by `backend/intake`) or on the profile. It never asks for what it can see.
3. Asks **one** plain question at a time, most important first. After the basics it asks once how the business is registered (alone, partnership or company), because that changes the list.
4. Treats "I do not have it" as a complete answer: a short how-to-get-it tip, never asked again, and the roadmap stops listing it as a to-do.
5. "Yes, I have it" opens an upload step with **Take a photo** (the same scanner as the chat camera button), **Choose from gallery or files**, and **Not now**. The file goes through the normal upload path (`/sim/image`), is recognised by `backend/intake`, and the paper then shows as on file.

## Where it appears
- **My file**: a "Documents your bank may ask for" card.
- **Chat** (owners who are logged in): a button on the start screen, and asking "which documents do I need?" (English, Hindi or Kannada) answers with the personal list and the same question, instead of a generic reply. Guests get the normal chat answer.

Both use one component, `sim_ui_v2/docshelper.js`.

## Not wearing the owner out
All in `backend/agents/doc_checklist.py`, all tested:

| Rule | Value |
|---|---|
| Questions per day | 3 |
| Two skips ("do not have" or "later") in a row | stops for the day |
| After 3 "do not have" answers | only the five most important papers are asked |
| "Later" | asked once more after 3 days, never a third time |
| "Stop asking for a week" | silent for 7 days |

It uses no language model and sends nothing off the server.

## API
- `GET /owner/documents?lang=en|hi|kn` returns the list with each paper's state, the single next question if there is one, and why it is quiet if not.
- `POST /owner/documents/answer` with `{doc_id, action, lang}`; `action` is `have`, `not_have`, `later`, or `stop` (with `doc_id` `__pause__`), or a business-type choice with `doc_id` `__entity__`.

Storage: `owner_doc_answers`, `owner_doc_pause` (migration `005_doc_checklist.sql`).

## Known limits
- Hindi and Kannada wording was written for this project and has not had a native-speaker review.
- A paper marked "have" without an upload stays a gentle to-do in the roadmap; it is the owner's word, not a verified document.
- Checklists are indicative. The agent is not a substitute for the bank's own list.
