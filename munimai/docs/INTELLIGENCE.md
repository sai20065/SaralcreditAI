# Document recognition and personal intelligence

All of this is deterministic code reading the owner's own records. No model writes a number, and no score is hidden.

## Document recognition (`backend/intake/`)
- `ids.py`: PAN, GSTIN, Udyam, IFSC, PIN and Aadhaar formats with real checksums (Verhoeff for Aadhaar, base-36 check digit for GSTIN, PAN holder letter). PAN and Aadhaar are shown masked (last four only).
- `classify.py`: reads a file's text and name against weighted evidence for 16 document types. If the evidence is thin or two types are close it says "unknown" rather than guessing.
- `crosscheck.py`: finds disagreements between papers and the profile (different PANs, GSTIN whose PAN differs, Udyam or GSTIN not matching the certificate, names, PIN codes, stale proofs).
- `analyze.py`: runs the three over a business's uploaded documents. The loan pack's document section uses it, so a badly named file still counts.
- Limits: a well-formed number is not proof it is genuine, and a failed check is more likely a misread than a forgery.

## Personal intelligence (`backend/intelligence/`)
- `facts.py` + table `owner_facts`: every observation with its source (stated, document, computed). When sources disagree it asks the owner which is right and never picks. Figures within 10% are treated as the same. The owner can ask to forget any fact; it stays forgotten until a different value appears (`owner_fact_blocks`).
- `roadmap.py`: ranked steps for loan readiness, each with points and a plain reason. "done / total" is shown, not a single score, and the note says points are not a credit score.
- `whatif.py`: monthly payment, coverage and the largest comfortable loan for 24 to 60 months, using the lender's usual minimum from `backend/standards/rules.json`.
- `nudges.py`: quiet books, gaps in months, entries waiting for review.
- Routes (login needed): `GET /owner/intelligence`, `POST /owner/whatif`, `DELETE /owner/fact/{id}`. UI: "What to do next" card on the owner's loan file page.
- Document kind `readiness_roadmap` (take-home plan for the owner).

## Privacy
Real owners' records stay on the local server. Nothing here sends owner data to an outside model.
