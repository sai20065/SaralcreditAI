<div align="center">

<img src="docs/img/banner.svg" alt="SaralcreditAI: you speak, agents prepare, you decide, the bank lends" width="100%">

<br>

![Tech4Bharat 2026](https://img.shields.io/badge/Tech4Bharat-2026-9B7BFF?style=for-the-badge)
![Problem](https://img.shields.io/badge/Problem-3.2%20Credit%20%26%20Schemes-4DB8FF?style=for-the-badge)
![Also](https://img.shields.io/badge/Also-Loan%20ready%20documents-3FE0A8?style=for-the-badge&labelColor=14143A)
![Languages](https://img.shields.io/badge/Speaks-English%20%C2%B7%20%E0%A4%B9%E0%A4%BF%E0%A4%A8%E0%A5%8D%E0%A4%A6%E0%A5%80%20%C2%B7%20%E0%A2%95%E0%B2%A8%E0%B3%8D%E0%B2%A8%E0%B2%A1-FF5E8A?style=for-the-badge)
![Tests](https://img.shields.io/badge/tests-1300%2B%20passing-2EA44F?style=for-the-badge)

**Speak in your language. A team of small AI agents reads your bills, checks the government's rules, and prepares the file a bank needs. You stay in control, and the bank lends to you directly.**

[Live demo](https://saralcreditai.civicsortlabs.site) · [How it works](#-how-it-works-in-one-minute) · [For owners](#-what-an-owner-gets) · [For banks](#-what-a-bank-gets) · [Agentic AI](#-the-heart-of-it-agentic-ai) · [Run it](#-run-it-yourself) · [What is next](#-what-comes-next)

</div>

---

## 💡 The problem in one paragraph

Millions of small business owners in India (tailors, kirana shops, street vendors) qualify for government loans and schemes, and **never apply**. The forms are in English, the rules are scattered across many websites, and nobody tells them what a bank actually wants. Banks, meanwhile, struggle to find small borrowers whose paperwork is ready to review. A normal chatbot cannot fix this: getting a loan is a *job with many steps*, not a single question.

## ✨ Our idea

> **We don't lend. We build the bridge.**
> A team of small AI agents helps the owner build a complete, honest loan file. A strict auditor checks the work. The owner makes every decision, and a bank can look at the file only when the owner agrees.

<img src="docs/img/bridge.svg" alt="Small businesses send bills and papers to SaralcreditAI. Banks unlock the sealed file and lend directly." width="100%">

---

## 🎬 Watch it

| 🎥 Demo | 🔐 Trust demo | 🧑‍🏫 Technical explainer |
|---|---|---|
| The whole product, Kannada voice and English | Sealed files, scheme fit and readiness in English, Hindi and Kannada | The agents, RAG and models inside, in 3 minutes |
| [**Watch on Drive**](https://drive.google.com/file/d/1V9TAmQRKxwu_3EQzT1bpwPWRZcsEfmC3/view?usp=sharing) | [**Watch on Drive**](https://drive.google.com/file/d/1u7RdKy2xO-AGNXNwJ_Az3tqlhTSrF3W-/view?usp=sharing) | [**Watch on YouTube**](https://youtu.be/vZZKdmH-4bI) |

### 🏛️ What two bank branches told us

We showed the prototype to the State Bank of India and Union Bank of India branches in Sahkarnagar, Bengaluru, and they wrote their feedback on our note.

📄 [**Bank visit documents**](https://drive.google.com/file/d/18k9jS1TXj6ufoLjqQnFJBRaXtFrDCkFg/view?usp=sharing)

*The feedback is on a prototype shown with made-up data. It is not an approval or endorsement by either bank.*

---

## 🧭 How it works in one minute

<img src="docs/img/how-it-works.svg" alt="Four steps: the owner speaks, agents prepare, the file is sealed, the bank unlocks it." width="100%">

Under the hood, most steps are **plain code**. The AI model is used **only where language is needed**.

```mermaid
flowchart LR
    A["🗣️ Owner asks<br/>by voice or text"]:::blue --> B["🔤 Speech<br/>to text"]:::violet
    B --> C["🧭 Router<br/>picks the agent"]:::violet
    C --> D["🏛️ Agents<br/>books, schemes, documents"]:::green
    D --> E["🧠 Model<br/>writes the words"]:::amber
    E --> F["🛡️ Verifier<br/>blocks uncited claims"]:::rose
    F --> G["📁 Answer, loan pack,<br/>sealed PDF"]:::blue
    classDef blue fill:#BFE3FF,stroke:#1368B8,color:#14143A
    classDef violet fill:#E3D9FF,stroke:#5B38D0,color:#14143A
    classDef green fill:#C9F5E3,stroke:#0B7F58,color:#14143A
    classDef amber fill:#FFE3B0,stroke:#A65F00,color:#14143A
    classDef rose fill:#FFD6E0,stroke:#C8244E,color:#14143A
```

---

## 🧑‍💼 What an owner gets

| | What the owner gets |
|---|---|
| 🚀 | **Starts in seconds.** Only a company name and a GST number. No sign-in, no password. English by default; Hindi and Kannada are one tap away. |
| 🗣️ | **Talks in their own language.** Voice or text. Answers come back in the same language. |
| 📒 | **Bills become books.** Send a photo or PDF and it lands in the ledger. Anything unclear is flagged for the owner to confirm. |
| 🏛️ | **Scheme answers with proof.** It names the scheme and the exact official rule it used, and shows every eligibility condition as met, not met or unknown. |
| 📄 | **A documents helper.** It knows which papers banks ask for and asks one question at a time. "I don't have it" is always a fine answer. [Details](munimai/docs/DOCUMENT_HELPER.md) |
| 🎯 | **A plain "what to do next" list.** Ranked steps toward a loan-ready file, each with its reason. It is not a hidden score. [Details](munimai/docs/INTELLIGENCE.md) |
| 📁 | **A loan pack.** A bank-style PDF built only from the owner's own records, in 16 document types. [Details](munimai/docs/LOAN_PACK.md) |
| 🧮 | **What-if loan sizing.** Try another amount or period and see what the cash flow can carry. |

### 📄 The documents helper

<img src="docs/img/documents-helper.svg" alt="The documents helper asks one question at a time. Have it: add by camera or gallery. Do not have it: a short tip and never asked again." width="100%">

It is built from the published MSME checklists of five Indian banks, with the sources listed in [`munimai/backend/kb/loan_documents.json`](munimai/backend/kb/loan_documents.json). The same helper works in the **My file** page and in **chat**.

---

## 🏦 What a bank gets

| | What the bank gets |
|---|---|
| 🛒 | **A marketplace of consented files.** Browse by trade, district and ticket size. Names and figures stay hidden until the bank unlocks a file. |
| 🔐 | **A sealed, verifiable pack.** Every figure shows where it came from, and a QR code opens a page that re-checks the file. |
| 📜 | **A certificate of assurance.** A short summary of what was checked: identity numbers, document cross-checks and repayment capacity. |
| 💬 | **Questions to the owner.** Ask for more through the platform. The owner answers; nothing goes around them. |

---

## 🤖 The heart of it: agentic AI

A **chatbot** takes a question and writes an answer.
An **agent** takes a goal and works through it in steps.

<img src="docs/img/agent-loop.svg" alt="The agent loop: hear, decide, act, check, remember" width="100%">

### Meet the team

| Agent | Think of it as | What it does |
|---|---|---|
| 🧭 **Router** | The receptionist | Reads each message and sends it to the right agent, using fixed rules |
| 📒 **Ledger** | The bookkeeper | Reads bills and adds them to the books. The arithmetic is done in code |
| 🏛️ **Scheme** | The scheme officer | Looks up official clauses across government schemes and cites the ones it used |
| 🎯 **Fit** | The eligibility advisor | Shows each condition as met, not met or unknown, with the clause behind it |
| 🔎 **Intake** | The document reader | Recognises what an uploaded paper is, checks ID numbers and flags papers that disagree |
| 📄 **Documents helper** | The polite checklist | Knows what banks ask for and asks the owner one question at a time |
| 🧠 **Intelligence** | The coach | Builds the ranked "what to do next" list and the what-if loan sizing |
| 📁 **Dossier and loan pack** | The file preparer | Builds the bank file and loan pack as a sealed PDF |
| 🛡️ **Verifier** | The auditor | Blocks any claim with no official clause, no consent or a stale rule |

### Agents that stay in their lane

> 🟢 **Agents prepare. The owner decides.** No agent can file a return or submit a loan.

- **Each agent has its own short list of tools.** It cannot use anyone else's.
- **The router is rule-based on purpose.** Letting the model pick freely was less reliable in our tests.
- **Money and rules are code, not guesses.** The AI never calculates a number.
- **Every step is saved.** A replayable trace shows who did what, and which model was used.

More: [agent governance](munimai/docs/agent_governance.md) · [agent inventory](munimai/docs/AGENTS.md) · [architecture](munimai/docs/ARCHITECTURE.md)

---

## 🧠 Two models, one supercomputer

<img src="docs/img/architecture.svg" alt="System map: owner, speech, router, agents, auditor and two models" width="100%">

| | 🧠 Qwen · the boss | 🛠️ Gemma · the worker |
|---|---|---|
| Size | 7 billion parameters | 4 billion parameters |
| Runs on | Graphics card (GPU) | Ordinary computer memory (CPU) |
| Does | Writes answers, explains rules | Reads bills, does routine jobs |
| Model | Qwen2.5-7B-Instruct (4-bit) on vLLM | Gemma 3 4B (4-bit) on llama.cpp |

Both are **free, open models**. They live on **Param Shavak**, a shared college supercomputer, because a laptop is too small. Optional Lyzr-hosted agents sit behind the same local checks and only ever see made-up businesses.

---

## 📚 Honest answers: the open-book exam

AI models can make things up. So before answering, the system **looks up the official rules**, like an open-book exam. This idea is called *retrieval-augmented generation*.

1. 📚 **Look up** the best clauses from **1,283 official clauses** across **21 scheme and state-policy files**, copied word for word with their source link and date.
2. 📖 **Show only those** clauses to the model.
3. ✍️ **Answer and cite.** The model names the clause numbers it used.
4. 🛡️ **Audit.** The verifier drops any citation the model was never shown.

```text
Q  Am I eligible for PMEGP?
(Sources: faq.eligibility_conditions_of_beneficiar.2)
```

**Covered:** MUDRA · PMEGP · CGTMSE · PM SVANidhi · Stand-Up India · PM Vishwakarma · NSIC · SIDBI · Startup India · SISFS · TReDS and several state policies.
If a rule changes, we re-fetch the page. No retraining is needed.

---

## 🔐 A bank file that proves itself

```mermaid
flowchart LR
    R1["Row 1"]:::b --> R2["Row 2"]:::b --> R3["Row 3"]:::b --> R4["Row 4"]:::b --> S["🔒 Seal + QR<br/>on page 1"]:::g
    S --> OK["✅ Untouched<br/>bank scans and it matches"]:::g
    S --> BAD["⚠️ Edited<br/>one change breaks the chain"]:::r
    classDef b fill:#BFE3FF,stroke:#1368B8,color:#14143A
    classDef g fill:#C9F5E3,stroke:#0B7F58,color:#14143A
    classDef r fill:#FFD6E0,stroke:#C8244E,color:#14143A
```

- Every ledger row and every proof document goes into a **SHA-256 hash chain**.
- A **QR code** on page 1 opens a public verify page that recomputes the chain, shows the totals, flags later changes to the live books, and checks an uploaded PDF byte for byte.
- *Honest limit:* our server is the only notary. A real deployment would add an outside timestamp authority.

---

## 🧑‍🏫 One AI teaching another

The idea we like most: **the system practises on homework made by another AI, and refuses to change unless it gets better.**

```mermaid
flowchart LR
    A["🛠️ Gemma invents<br/>practice bills"]:::g --> B["🐍 Python writes<br/>the correct answers"]:::b
    B --> C["🧠 Qwen studies them<br/>(QLoRA)"]:::v
    C --> D["📝 Exam on bills<br/>it has never seen"]:::a
    D --> E{"Strictly<br/>better?"}:::r
    E -- yes --> F["✅ Promote"]:::g
    E -- no --> G["❌ Keep the old model"]:::r
    classDef g fill:#C9F5E3,stroke:#0B7F58,color:#14143A
    classDef b fill:#BFE3FF,stroke:#1368B8,color:#14143A
    classDef v fill:#E3D9FF,stroke:#5B38D0,color:#14143A
    classDef a fill:#FFE3B0,stroke:#A65F00,color:#14143A
    classDef r fill:#FFD6E0,stroke:#C8244E,color:#14143A
```

<img src="docs/img/exam-scores.svg" alt="Exam scores: original 0.976, new tries 0.943 and 0.679, both rejected" width="720">

The safety check worked: both new versions scored lower than the original, so we kept it.

---

## ✅ What is real and what is simulated

| Status | What |
|---|---|
| ✅ **Working** | Voice and text assistant · bill reading · scheme answers with citations · document recognition · documents helper · "what to do next" list · loan pack · sealed bank file · bank marketplace |
| 🧪 **Simulated, labelled** | GST filing and loan submission. Nothing is ever really filed |
| ⏸️ **Paused** | WhatsApp, because Meta locked the test account. The same pipeline runs in the browser |
| 🗂️ **Synthetic data** | All demo businesses are made up. Please do not enter real personal or financial details |

**Our promises:** financial data is used only with consent, every eligibility claim cites an official source, and filing stays with the owner.

---

## 🚀 Try it

**Live demo:** [saralcreditai.civicsortlabs.site](https://saralcreditai.civicsortlabs.site)

1. Open the link and choose **I'm a business owner**.
2. Enter a company name and a GST number (any well-formed one, for example `29ABCDE1234F1Z5`), or choose *Look around with sample data*.
3. Chat, upload a bill, open **My file**, and answer the documents helper.
4. Go back and choose **I'm a bank** to see the marketplace side.

## 🛠️ Run it yourself

Needs Python 3.11+, a PostgreSQL 16 database with the `vector` extension, and a reachable model endpoint (see `.env.example`).

```bash
git clone https://github.com/sai20065/SaralcreditAI
cd SaralcreditAI
pip install -r requirements.txt
cp .env.example .env            # add your own database and model details
psql "$PG_CONNINFO" -f munimai/schema.sql
cd munimai
python -m backend.migrate       # apply the numbered migrations
python -m backend.kb.loader     # load the official-clause library
uvicorn backend.gateway:app --port 8088
```

Open **http://127.0.0.1:8088/start/**. Run the tests with `python -m pytest eval -q` from `munimai/`. Full steps: [SETUP.md](munimai/docs/SETUP.md).

> 🔑 `.env` holds live keys and is gitignored. Never commit it.

## 🎤 Voice, free and local

English speech and dictation use **Whisper** through [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT licence, no key, no cloud) running on your own computer. Hindi and Kannada use Bhashini.

```bash
python -m venv .venv-stt
.venv-stt\Scripts\python.exe -m pip install --no-cache-dir -r munimai/stt/requirements-stt.txt
.venv-stt\Scripts\python.exe munimai/stt/stt_service.py     # first run downloads a 0.5 GB model
```

Models and temporary files stay inside the project folder. See `NOTICE.md` for licences.

---

## ⚠️ Honest limits

- **It is not a bank, an accountant or a lawyer.** It prepares drafts and files for review.
- **Nothing is filed.** The only filing path is a sandbox whose receipts say SIMULATED.
- **The demo start is not verified.** There is no OTP, so anyone who knows a GST number can open that demo account. A real launch needs verified sign-in.
- **The credit scorecard is uncalibrated.** It is transparent and avoids sensitive attributes, but it has not been checked against real repayment outcomes.
- **A sealed file proves it matches the books at sealing time, not that the books are true.**
- **Bank checklists change.** The documents helper is built from several banks' published lists; always confirm with the bank.
- **Hindi and Kannada wording** on the newer screens was written by the builders and needs a native-speaker review.
- **Tax is out of scope.** The product focuses on documentation for formal loans.
- **It depends on a lab machine** for the models, which this repository does not provision.

---

## 🔭 What comes next

| | Plan | Why |
|---|---|---|
| 🔐 | **Verified sign-in** | Replace the demo start with OTP, so an account is really the owner's |
| ⏱️ | **Outside time stamp** | Make the sealed bank file independently verifiable |
| 🏦 | **Bank login** | Give each lender its own account and audit trail |
| 💬 | **WhatsApp live** | So owners need no new app |
| 🏛️ | **More schemes and states** | Keep widening the official-clause library |
| ⚖️ | **Fairness audit** | Check that results do not favour some groups of owners over others |
| 🎤 | **Field interviews** | Talk to owners, accountants and bank branches to fix what is confusing |
| 🏪 | **Pilot** | A first group of real businesses, then more states |

---

## 🗺️ Where things live

| Folder | What is inside |
|---|---|
| `munimai/backend/agents/` | The agents: ledger, scheme, fit, documents helper, dossier, verifier and more |
| `munimai/backend/intake/` | Document recognition and cross-checks |
| `munimai/backend/intelligence/` | The "what to do next" list, what-if sizing, nudges |
| `munimai/backend/docgen/` | The document system and the loan pack |
| `munimai/backend/kb/` | The official-clause library and the bank document checklist |
| `munimai/backend/proof.py` | Sealing and verifying bank files |
| `munimai/sim_ui_v2/` | The owner app |
| `munimai/sim_ui_bank/` | The bank marketplace |
| `munimai/sim_ui_entry/` | The role chooser |
| `munimai/selfloop/` | The "one model teaches another" training loop |
| `munimai/eval/` | The automated tests |
| `munimai/docs/` | Technical documentation |

---

<div align="center">

**Built for Tech4Bharat 2026 · Agents prepare, owners decide.**

Licence: [MIT](LICENSE). The open models we use (Qwen, Gemma) keep their own licences. See [NOTICE.md](NOTICE.md).

</div>
