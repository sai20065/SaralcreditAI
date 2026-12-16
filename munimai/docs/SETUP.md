# Setup

How to get SaralcreditAI running, written from what the repository shows. A step that the repo does not show is marked "unverified" and left for you to confirm. Nothing here contains a secret value; environment variables are named only.

All paths assume the project lives at `D:\param shavak\project KS` and the application folder is `D:\param shavak\project KS\munimai` (called `munimai/` below). Keep everything on the D drive: the app, any virtual environments, model files and temporary files.

## What runs where

| Component | Where | Started by | Needed for |
|---|---|---|---|
| Gateway (FastAPI, port 8088) and the browser app | This machine | `start.ps1` or `uvicorn` | Everything |
| PostgreSQL with pgvector | Reachable from this machine | Not shown in the repo (unverified) | Everything except pure unit tests |
| Whisper speech service (port 8094) | This machine, separate venv | `start.ps1` or by hand | English voice input. Optional: English falls back to Bhashini. |
| Boss, worker and math model servers, embedding service, OCR | Lab box, reached over Tailscale | Systemd user units (`selfloop/install_services.sh`) | Model answers, bill reading, dense retrieval |
| Bhashini keys | Remote API | n/a | Hindi and Kannada voice and translation |
| Lyzr account and key | Remote API | n/a | Only the opt-in Lyzr track |
| Chrome extension | This machine | Loaded by hand | The screen guide |

The lab box is not reproducible from this repo alone. Its service units are described in `selfloop/install_services.sh`; the model files, the vLLM command and the `ocr_worker.py` script it calls are not in the repo (unverified).

## 1. Python environment

Requirements file: `D:\param shavak\project KS\requirements.txt`. It sits one level above `munimai/`, not inside it. It lists `requests`, `python-dotenv`, `psycopg[binary]`, `pytest`, `reportlab`, `fastapi`, `uvicorn[standard]`, `imageio-ffmpeg`, `segno`, `pymupdf` and `ddgs`.

The backend also imports packages the file does not list:

| Package | Imported by | Note |
|---|---|---|
| `numpy` | `backend/agents/behaviour.py`, `consensus.py`, `math_agent.py` | Required. |
| `lyzr` (Lyzr SDK) | `backend/agents/lyzr_client.py`, `lyzr_kb.py`, `lyzr_skills/__init__.py` | Imported by modules the tests load; install even if you leave Lyzr off. |
| `python-multipart` | FastAPI form and file routes in `backend/gateway.py` | FastAPI needs it for `UploadFile` and `Form`. It was importable on the development machine; whether a clean install pulls it in is unverified. |

`reportlab` is listed but no reviewed backend module imports it (PDF output uses PyMuPDF). Leave it, or remove it after you confirm nothing else needs it.

Suggested setup on D:

```powershell
cd "D:\param shavak\project KS"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt numpy lyzr python-multipart
```

The repo documents Python 3.11 or newer (parent `README.md`). The development shell reports 3.14.4. Which versions work on a clean machine is unverified. On the development machine, pytest loaded packages from a user-site directory on C:, so the existing install is not on D:; the venv above avoids that.

Temporary files: the gateway uses the OS temp folder for uploads in flight (`tempfile` in `backend/gateway.py`). Set `TEMP` and `TMP` to a folder on D: before starting it if you want those off C:. The Whisper service already does this for itself.

## 2. Environment variables

`backend/config.py` loads `D:\param shavak\project KS\.env` (the folder above `munimai/`, computed in `ROOT`). Copy `.env.example` to `.env` and fill in values. Never commit `.env`.

`.env.example` currently lists only `BHASHINI_API_KEY` and `BHASHINI_USER_ID`. The code reads `BHASHINI_UDYAT_KEY` and `BHASHINI_INFERENCE_KEY` (`backend/bhashini_client.py`), so the example file is out of date. The names below come from the code.

### Required to start the gateway

`backend/gateway.py` builds its settings at import time, so the process fails to start without these.

| Name | Used for | Default |
|---|---|---|
| `PGHOST`, `PGUSER`, `PGPASSWORD` | Postgres login (`DBSettings`) | none, required |
| `PGPORT` | Postgres port | `5433` in the app. Tests read `os.environ["PGPORT"]` directly, so set it explicitly. |
| `PGDATABASE` | Database name | `munimai` |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp client (`WhatsAppSettings`) | none, required even though the WhatsApp channel is paused. Any placeholder satisfies the check; `/health` will report WhatsApp as unreachable. |

### Optional

| Name | Used for | Default or effect |
|---|---|---|
| `BHASHINI_UDYAT_KEY`, `BHASHINI_INFERENCE_KEY` | Hindi and Kannada ASR, TTS, translation | Unset: voice and translation degrade (`_bhashini` is `None`). |
| `WHATSAPP_VERIFY_TOKEN` | Webhook verification | `munimai-verify` |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_MODEL_PATH`, `LLM_TIMEOUT_S` | Boss model | Defaults point at the lab box. |
| `WORKER_LLM_BASE_URL`, `WORKER_LLM_MODEL`, `WORKER_LLM_MODEL_PATH`, `WORKER_LLM_TIMEOUT_S` | Worker model | Same. |
| `MATH_LLM_BASE_URL`, `MATH_LLM_MODEL`, `MATH_LLM_MODEL_PATH`, `MATH_LLM_TIMEOUT_S` | Math second-opinion model | Same. |
| `OLMOE_LLM_BASE_URL`, `OLMOE_LLM_MODEL`, `OLMOE_LLM_MODEL_PATH`, `OLMOE_LLM_TIMEOUT_S` | OLMoE candidate | Same; no agent uses it. |
| `EMBED_URL` | Embedding service | Lab box. If unreachable, retrieval uses BM25. |
| `SEED_URL`, `SEED_TOKEN` | Forward real inputs to the improvement loop | Lab box; failures are kept in `seeds_pending.jsonl`. |
| `STT_URL` | Whisper service address | `http://127.0.0.1:8094` |
| `STT_ROOT`, `STT_MODEL`, `STT_PORT`, `STT_THREADS` | Whisper service | Root `D:\param shavak\project KS`, model `small.en`, port `8094`, 6 threads. |
| `PUBLIC_BASE_URL` | Base for share and verify links in PDFs and bank links | `http://127.0.0.1:8088`. Set it to your public HTTPS address before sharing a link with anyone outside this machine. The QR code on every generated document (`/verify/d/...`) uses it too: on the default, a scanned code only opens on this machine. |
| `LYZR_CHAT` | `1` turns on the Lyzr track; every Lyzr answer spends credits | Off. `start.ps1 -Lyzr` sets it to `1`. |
| `LYZR_DOCS` | `1` lets the Lyzr doc-writer word document summaries for made-up businesses (one call per document) | Off. |
| `LYZR_CHARTS` | `1` lets the Lyzr chart-picker choose charts for an enhanced document, for made-up businesses only (one call per document; it sees only the shape of the data) | Off. The local model, then fixed rules, choose. |
| `LYZR_REVIEW` | `1` lets the Lyzr document reviewer add warning notes to a document for a made-up business (one call per document; it can only add warnings) | Off. |
| `LYZR_API_KEY`, `LYZR_MODEL`, `LYZR_AGENT_ID` | Lyzr SDK, model, agent | Only read when Lyzr is on or a Lyzr script runs. |
| `LYZR_DB_PASSWORD` | Password of the read-only Postgres login for Lyzr tools | Needed by `lyzr_tools.py` and `scripts/create_lyzr_readonly_role.py`. |
| `LEDGER_CONSENSUS_N` | Reads per bill; above 1 turns on cross-checking | `1` |
| `MATH_SECOND_OPINION` | `1` asks the math model for a second opinion | Off |
| `AUTONOMY_TICK_S` | Seconds between background month-close runs | Unset: no background thread |
| `LIBRARY_ALLOW_NC` | `0` hides non-commercial reading-library books | `1` |
| `REAL_FILING_ENABLED` | Read by the stub real-filing adapter, which still raises "not built" | Off |
| `MUNIMAI_REPLAY` | Parsed into `REPLAY_MODE` in `backend/config.py`; no other code reads it | No effect found |

## 3. PostgreSQL

Needed: a Postgres server with the `vector` extension available. The parent `README.md` names PostgreSQL 16; other versions are unverified. The app's default port is 5433.

1. Create an empty database (name from `PGDATABASE`, default `munimai`). Command not in the repo; unverified.
2. Apply the base schema once. No Python file in the repo does this; the parent `README.md` gives the command:

   ```powershell
   psql "<your connection string>" -f munimai\schema.sql
   ```

   `schema.sql` begins with `CREATE EXTENSION IF NOT EXISTS vector`, which normally needs a privileged role (unverified for your server).
3. Start the gateway. At import it creates the rest idempotently: `docstore.ensure_table` then `schema_ext.ensure`, which also creates the memory, journey and bank-link tables. Errors here are swallowed (`except Exception: pass`), so a wrong password shows up later as failures on the first request, not at start. To apply the extensions without starting the app, `tools_tmp/apply_schema.py` calls `schema_ext.ensure` and prints which tables it sees.
4. Load the scheme library (verbatim official clauses, 20 JSON files in `backend/kb/`):

   ```powershell
   cd "D:\param shavak\project KS\munimai"
   python -m backend.kb.loader
   python -m backend.kb.embed     # optional; needs the embedding service
   ```

   Re-running the loader is idempotent. To re-fetch the sources, `python -m backend.kb.fetch` (polite, robots-respecting; see its docstring for `--inspect` and `--only`).
5. Optional: reading library for the Insights tab, `python scripts/ingest_library.py`. It reads local clones of the OpenStax repositories from `D:\param shavak\project KS\library_src` (path set in the script). The script also reads `PGPORT` directly, so set it.

Table detail: [SCHEMA.md](SCHEMA.md).

## 4. Whisper speech service (separate venv)

`stt/stt_service.py` runs in its own environment so nothing is added to the main Python. From `stt/requirements-stt.txt`:

```powershell
cd "D:\param shavak\project KS"
python -m venv .venv-stt
.\.venv-stt\Scripts\python.exe -m pip install --no-cache-dir -r munimai\stt\requirements-stt.txt
.\.venv-stt\Scripts\python.exe munimai\stt\stt_service.py
```

The only requirement is `faster-whisper`. The first run downloads the `small.en` model (the parent README says about 0.5 GB) into `D:\param shavak\project KS\models\whisper`; Hugging Face cache and temp files also go under `D:\param shavak\project KS` unless `STT_ROOT` is set. The service listens on `127.0.0.1:8094` only. Endpoints: `GET /health`, `POST /transcribe?lang=en` with WAV or other audio bytes. English only unless you set `STT_MODEL=small` or another multilingual model.

## 5. Starting the gateway

The gateway docstring (`backend/gateway.py`) gives the command, run from `munimai/`:

```powershell
cd "D:\param shavak\project KS\munimai"
python -m uvicorn backend.gateway:app --host 0.0.0.0 --port 8088
```

Meta's webhook would need a public HTTPS address in front of it (Cloudflare Tunnel or ngrok, per the same docstring). For local use `start.ps1` is simpler:

```powershell
.\start.ps1            # Lyzr off, spends no credits
.\start.ps1 -Lyzr      # Lyzr on, every Lyzr answer spends credits
.\start.ps1 -Port 8090
```

`start.ps1` sets `PYTHONUTF8=1` and `LYZR_CHAT`, refuses to start if the port is already in use, launches the Whisper service from `D:\param shavak\project KS\.venv-stt` if that venv exists and port 8094 is free, then runs uvicorn on the default host (127.0.0.1). The parent folder also has `start_munimai.ps1`, which starts the gateway and Whisper and reports which ports are listening; it does not start the lab box.

Open `http://127.0.0.1:8088/sim/` (or `/`). The side panel's status strip comes from `GET /sim/status`; models that are down show as unavailable and the app degrades (BM25 instead of dense retrieval, Bhashini instead of Whisper, "type instead" for voice).

Nothing restarts these processes after a reboot or sleep. That is a documented gap (`start_munimai.ps1`).

## 6. Lab box services

Expected to be running before the gateway can answer model questions. Defaults come from `backend/config.py` and the environment variables above.

| Service | Default port | Notes |
|---|---|---|
| Boss (Qwen2.5-7B-Instruct AWQ, vLLM) | 8077 | GPU. |
| Worker (Gemma 3 4B-it, llama.cpp) | 8090 | CPU and RAM only. |
| Self-improvement inbox | 8091 | Receives seeds. |
| Math (Gemma 3n E4B, llama.cpp) | 8092 | CPU and RAM only; optional. |
| OLMoE candidate | 8093 | Not used by any agent. |
| Embeddings (BGE-M3) | 8095 | `scripts/embed_service.py`; CPU only. |
| OCR | 8096 | `scripts/ocr_service.py` on the box keeps EasyOCR loaded (bound to the Tailscale address). The gateway starts it over SSH if it is not running, and falls back to one script run per image. `OCR_URL` overrides the address. |

`selfloop/install_services.sh` installs the boss, worker, math, embedding and self-improvement units as systemd user units on the box. Run it there, not here. How the box itself was provisioned is unverified.

## 7. Chrome extension (screen guide)

`browser_extension/` is a Manifest V3 side-panel extension (minimum Chrome 116). It reads the labels on government, scheme and bank pages and calls `POST /sim/guide/read` and `/sim/guide/explain` on the gateway; it never clicks or types. Its server defaults to `http://127.0.0.1:8088` (`panel.js`), so start the gateway first.

Load it with the usual Chrome steps: open `chrome://extensions`, turn on Developer mode, choose Load unpacked, select `munimai\browser_extension`. The repo has no install document for it; these steps are standard Chrome behaviour, not verified on this machine.

## 8. Lyzr track (optional)

Off by default. To use it you need a Lyzr key and credits (the key goes in `.env` as `LYZR_API_KEY`). Setup scripts, run from `munimai/`:

| Script | Purpose |
|---|---|
| `python -m scripts.create_lyzr_readonly_role` | Create the read-only Postgres login used by Lyzr tools (needs `LYZR_DB_PASSWORD`). |
| `python -m scripts.lyzr_stage4_setup` | Create the manager and specialist agents and the made-up demo business. |
| `python -m scripts.lyzr_bank_setup` | Create the bank-note agent and give the demo business eligibility answers. |
| `python -m scripts.lyzr_guide_setup` | Create the guide agent. |
| `python -m scripts.lyzr_sync_agents` | Push shared skills and context to the agents. |

Agent IDs are stored in `backend/agents/lyzr_agents.json`. Check your Lyzr credit balance before enabling:

## 9. Check that it works

1. `GET http://127.0.0.1:8088/sim/status` shows `boss`, `worker`, `stt`, `math`, `embed` as true or false.
2. `GET http://127.0.0.1:8088/health` shows `model`, `whatsapp`, `bhashini`.
3. Run the offline tests first: `python -m pytest eval -q` from `munimai/` (see [TESTING.md](TESTING.md) for which tests need Postgres, the model or a running gateway).
4. Ask a scheme question in the browser app and open the Trace panel for the turn.

## Known setup gaps

- `requirements.txt` is missing `numpy`, `lyzr` and `python-multipart`; `.env.example` is missing most variable names.
- No script applies `schema.sql`.
- Lab box provisioning, vLLM launch command and `ocr_worker.py` are not in the repo.
- The WhatsApp variables are required to import the gateway even though the channel is paused.
- `sandbox.py` mentions `docs/REAL_FILING_CHECKLIST.md`, which is not on disk.
