---
name: loan_application
title: Loan application pack
description: A covering letter, application details, repayment illustration, document checklist and declaration page, with every missing fact left as a visible blank.
audience: bank
delegate: application
sections:
formats: pdf
needs_consent: loan_eligibility_assessment
context: language, bank, scheme, amount_rupees, purpose, tenure_months, phone, address
requires: bank, amount_rupees, purpose
triggers: loan application, application for a loan, apply for a loan, apply for loan, loan form, application letter, covering letter, loan request letter, लोन आवेदन, ऋण आवेदन, लोन का आवेदन, ಸಾಲದ ಅರ್ಜಿ, ಸಾಲ ಅರ್ಜಿ
---
This kind is built by the existing application agent (backend/agents/application.py), which writes its own PDF. It needs the bank, the amount and the purpose; the owner supplies them. It never submits anything. It is still saved as a draft for the owner's review and logged.
