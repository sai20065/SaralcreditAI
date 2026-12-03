---
name: dpr
title: Detailed project report
description: A draft DPR for a loan or scheme: project cost, means of finance, repayment and projections from your own books, with every unknown left blank and listed.
audience: bank
delegate: dpr
sections:
formats: pdf
context: language, scheme, activity, project_cost_rupees, own_contribution_rupees, loan_amount_rupees, employees, tenure_months, interest_rate_pct, product_or_service, growth_pct
triggers: dpr, detailed project report, project report, डीपीआर, परियोजना रिपोर्ट, ಡಿಪಿಆರ್, ಯೋಜನಾ ವರದಿ
---
This kind is built by the existing DPR agent (backend/agents/dpr.py), which writes its own PDF. The owner states the activity, cost and rate; nothing is guessed. It never claims a subsidy or an approval. It is still saved as a draft for the owner's review and logged.
