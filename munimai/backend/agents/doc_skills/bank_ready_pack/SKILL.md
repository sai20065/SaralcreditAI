---
name: bank_ready_pack
title: Bank-ready file
description: The full evidence pack for a lender: profile, books by month, GST draft, scheme fit, affordability (if you consented), proof checklist and your original documents if you ticked them.
audience: bank
delegate: dossier
sections:
formats: pdf
needs_consent: loan_eligibility_assessment
context: language, bank
triggers: bank ready pack, bank-ready pack, bank ready file, bank file, bank pack, bank dossier, loan file, dossier, file for the bank, बैंक फाइल, बैंक फ़ाइल, ಬ್ಯಾಂಕ್ ಫೈಲ್
---
This kind is built by the existing dossier agent (backend/agents/dossier.py), which writes its own PDF; the document model and the executive-summary call are not used. It is still saved as a draft for the owner's review and logged.
