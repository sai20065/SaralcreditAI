"""
The WhatsApp gateway.

Receives a webhook, figures out what kind of message it is, routes it to the
right agent, and replies. This is the live-path entry point described in the
pitch: owner on WhatsApp -> router -> agents -> verifier -> reply.

Message type -> path:
    text  -> Scheme agent (treated as an eligibility/loan question)
    image -> Ledger agent (a bill photo -> a ledger entry)
    audio -> Bhashini ASR -> text -> same path as text

Every webhook event is deduplicated on wa_message_id (Meta retries delivery;
the messages table's UNIQUE constraint makes a retry a no-op, not a double
reply) and is fully traced.

Run:  uvicorn backend.gateway:app --host 0.0.0.0 --port 8088
Needs a public HTTPS URL in front of it (Cloudflare Tunnel / ngrok) for Meta's
webhook to reach it.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

import anyio
from datetime import date
from pathlib import Path
from typing import Optional

import psycopg
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, StreamingResponse

from .agents.ledger import LedgerAgent
from .agents.scheme import SchemeAgent
from .agents.verifier import Verifier
from .agents import council as _council
from .agents import graphs as _graphs
from .agents import bank_market as _bank_market
from .agents import assurance as _assurance
from .agents import attestation as _attestation
from . import market_ledger as _ledger
from .agents import portfolio as _portfolio
from .agents import bank_assistant as _bank_assistant
from . import bank_view as _bank_view
from . import docstore
from . import guide as _guide
from . import own_answers as _own
from . import embed_client as _embed_client
from . import export as _export
from .agents import general as _general
from .agents import journey as _journey
from .agents import memory as _memory
from .agents.application import BANKS, SCHEMES, AppRequest, ApplicationAgent
from .agents.dossier import _KIND_LABEL, DossierAgent
from .agents import receivables as _recv
from .agents import compliance_check as _cc
from .agents.dpr import DprAgent, DprRequest
from .agents.doc_agent import DocAgent as _DocAgent, GeneratedDoc as _GeneratedDoc
from .docgen.plan import Clarify as _Clarify
from .docgen import store as _docgen_store
from .agents import fit as _fit
from .agents import readiness as _ready
from .agents.credit import CreditAgent
from .agents import credit as _credit
from . import proof as _proof
from . import schema_ext
from .agents import coordinator as _coord
from . import stt as _stt
from .agents.math_agent import MathAgent as _MathAgent
from .agents.auditor import Auditor as _Auditor
from .autonomy import scheduler as _scheduler
from .connectors import base as _cbase, csvimport as _csvimport, tally as _tally
from .filing import gate as _gate
from .router import CANNED, classify
from .bhashini_client import BhashiniClient, BhashiniConfigError
from .config import DBSettings, LLMSettings, WhatsAppSettings
from .llm import LLM
from .ocr import RemoteEasyOCR
from .seeds import send_seed
from . import public_guard as _public_guard
from . import market_db as _market_db
from . import owner_notes as _notes
from . import routes_account as _accounts_api
from . import loanfile as _loanfile
from . import sample_files as _sample_files
from .intake import bills as _bills
from . import trace as _trace_sink
from .trace import Trace
from .voice import detect_language, iter_clips, localize_reply, speak_clips, to_english
from .whatsapp import InboundMessage, WhatsAppClient

app = FastAPI(title="SaralcreditAI WhatsApp Gateway")

_db = DBSettings.from_env()
_wa_settings = WhatsAppSettings.from_env()
_wa = WhatsAppClient(_wa_settings)
_llm = LLM()                                     # boss — Qwen/GPU, reasoning + citations
_math_llm = LLM(LLMSettings.from_env_math())       # second Gemma (3n E4B), system RAM only, proposes formulas
_ledger_llm = LLM(LLMSettings.from_env_worker())  # worker — Gemma/CPU, bill extraction only
_ocr = RemoteEasyOCR()
try:
    _bhashini: Optional[BhashiniClient] = BhashiniClient()
except BhashiniConfigError:
    _bhashini = None  # voice messages degrade to "please type instead"


def _to_wav(audio: bytes) -> bytes:
    """Bhashini ASR accepts WAV only; browsers record WebM/Opus and WhatsApp
    sends OGG/Opus. Re-encode anything else to 16 kHz mono WAV."""
    if audio[:4] == b"RIFF":
        return audio
    import subprocess

    import imageio_ffmpeg

    proc = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", "pipe:0",
         "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1"],
        input=audio, capture_output=True, timeout=60)
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError("could not decode audio: " + proc.stderr.decode(errors="replace")[:200])
    return proc.stdout


from psycopg_pool import ConnectionPool


# Per-connection safety guards so one slow or stuck request can never wedge the whole server: a leaked or
# forgotten transaction auto-releases, and no statement waits forever on a row or table lock. Given at
# connect time, so they cost no extra round trips to the database.
_GUARDS = "-c idle_in_transaction_session_timeout=15000 -c lock_timeout=8000 -c statement_timeout=60000"


# One bounded, shared connection pool for the whole process. max_size stays well
# under Postgres max_connections (100) even with several uvicorn workers, so the
# app can never exhaust the database. A request waits briefly for a free
# connection and then fails cleanly instead of hanging forever.
_POOL_MAX = int(os.environ.get("DB_POOL_MAX", "12"))
POOL = ConnectionPool(
    conninfo=_db.conninfo,
    kwargs={"options": _GUARDS},
    min_size=int(os.environ.get("DB_POOL_MIN", "3")),   # warm connections: opening one takes half a second from here
    max_size=_POOL_MAX,
    timeout=float(os.environ.get("DB_POOL_WAIT_S", "20")),
    max_lifetime=float(os.environ.get("DB_POOL_LIFETIME_S", "900")),
    max_idle=float(os.environ.get("DB_POOL_IDLE_S", "300")),
    name="munimai",
    open=False,
)
POOL.open(wait=True, timeout=20)
_trace_sink.write_in_background(POOL)

_market_db.configure(POOL.connection)
if _market_db.available():  # the JSON file stays as the fallback until backend.migrate has run
    _ledger = _market_db


def _get_conn() -> psycopg.Connection:
    """Check a connection out of the shared pool. Callers must release it with
    ``_put(conn)`` in a finally, which returns the connection to the pool instead
    of closing the real socket."""
    return POOL.getconn()


def _put(conn: psycopg.Connection) -> None:
    """Return a pooled connection. The pool resets it (rolling back any open
    transaction) so a forgotten commit/rollback can never leak a lock."""
    try:
        POOL.putconn(conn)
    except Exception:
        closer = getattr(conn, "close", None)
        if closer is not None:
            try:
                closer()
            except Exception:
                pass


def _direct_conn() -> psycopg.Connection:
    """A standalone connection for long-lived background work (scheduler), so it
    never holds a slot in the request pool."""
    return psycopg.connect(_db.conninfo)


try:
    # Short-lived, guarded startup DDL. With lock_timeout set it fails fast and
    # loud if something holds a lock, instead of hanging the boot silently.
    with POOL.connection() as _c:
        docstore.ensure_table(_c)
        schema_ext.ensure(_c)
except Exception:  # the app still starts; document features report the error when used
    pass


@app.on_event("shutdown")
def _close_pool() -> None:
    try:
        POOL.close()
    except Exception:
        pass


if os.environ.get("AUTONOMY_TICK_S"):
    _scheduler.start_background(_direct_conn, int(os.environ["AUTONOMY_TICK_S"]))

if os.environ.get("LYZR_CHAT") == "1":
    from .agents import lyzr_chat as _lyzr_chat
    _lyzr_chat.warm_up()

_FILES: dict[str, tuple[bytes, str, str]] = {}   # token -> (bytes, filename, mime)
_LAST: dict[str, dict] = {}                      # browser id -> last turn, for "save this as a PDF"


def _stash(data: bytes, name: str, mime: str) -> str:
    import uuid as _uuid

    tok = _uuid.uuid4().hex
    _FILES[tok] = (data, name, mime)
    while len(_FILES) > 40:
        _FILES.pop(next(iter(_FILES)))
    return tok


# Upload guard: no request may make the server hold an unbounded file in memory.
UPLOAD_MAX_BYTES = int(float(os.environ.get("UPLOAD_MAX_MB", "20")) * 1024 * 1024)


async def _read_capped(file, limit: Optional[int] = None) -> bytes:
    """Read an UploadFile in chunks and stop with a clear 413 the moment it passes the limit."""
    limit = limit or (min(UPLOAD_MAX_BYTES, _public_guard.MAX_BODY_BYTES) if _public_guard.enabled() else UPLOAD_MAX_BYTES)
    buf = bytearray()
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            return bytes(buf)
        buf.extend(chunk)
        if len(buf) > limit:
            raise HTTPException(
                status_code=413,
                detail=f"That file is too large. The limit is {limit // (1024 * 1024)} MB. "
                       "Please send a smaller photo or a shorter recording.")


def _issue(conn: psycopg.Connection, bid: int, data: bytes, fmt: str, kind: str, title: str, extra_text: str = "") -> tuple[bytes, dict]:
    """The security check and the QR for a document that is not built by the DocAgent (bank file, application, project report, answer
    export, reports). Returns the stamped file and its passport. A failed check raises HTTP 422 and nothing is delivered."""
    from .docgen import passport as _passport
    try:
        pp = _passport.issue(conn, bid, data, fmt, kind, title=title, applicable=False, extra_text=extra_text)
    except _passport.SecurityError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return pp.data, pp.info()


def _get_or_create_business(conn: psycopg.Connection, wa_number: str) -> int:
    row = conn.execute(
        "SELECT id FROM businesses WHERE whatsapp_phone=%s", (f"+{wa_number}",)
    ).fetchone()
    if row:
        return row[0]
    bid = conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, is_synthetic)"
        " VALUES (%s,%s,FALSE) RETURNING id",
        (f"+{wa_number}", f"WhatsApp user {wa_number[-4:]}"),
    ).fetchone()[0]
    conn.commit()
    return bid


@app.get("/webhook")
def verify_webhook(request: Request) -> Response:
    """Meta's one-time webhook verification handshake."""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge", "")
    if mode == "subscribe" and token == _wa_settings.verify_token:
        return PlainTextResponse(challenge)
    return Response(status_code=403)


@app.post("/webhook")
async def receive_webhook(request: Request) -> dict:
    body = await request.json()

    # Debug trail: dump every raw webhook (messages AND status callbacks —
    # sent/delivered/read/failed) so delivery problems are diagnosable instead
    # of guessed at. Remove or gate behind an env flag once past the demo.
    try:
        import json as _json
        with open(Path(__file__).parent.parent / "webhook_raw.jsonl", "a", encoding="utf-8") as _f:
            _f.write(_json.dumps(body, ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"[gateway] raw log failed: {exc}")

    messages = WhatsAppClient.parse_webhook(body)

    def _process() -> None:
        for msg in messages:
            try:
                _handle_message(msg)
            except Exception as exc:  # a bad message must never take down the gateway
                print(f"[gateway] error handling {msg.wa_message_id}: {exc}")

    # Blocking DB + model work is run off the event loop so a slow reply can't
    # freeze other webhooks or UI requests.
    await anyio.to_thread.run_sync(_process)
    return {"status": "ok"}


def _handle_message(msg: InboundMessage) -> None:
    conn = _get_conn()
    try:
        business_id = _get_or_create_business(conn, msg.from_number)

        # dedupe at the DB level: a Meta retry hits the UNIQUE constraint and
        # this insert becomes a no-op via ON CONFLICT, so we return early.
        row = conn.execute(
            "INSERT INTO messages (business_id, direction, msg_type, body, wa_message_id)"
            " VALUES (%s,'in',%s,%s,%s) ON CONFLICT (wa_message_id) DO NOTHING RETURNING id",
            (business_id, msg.msg_type, msg.text, msg.wa_message_id),
        ).fetchone()
        conn.commit()
        if row is None:
            return  # already processed this wamid

        trace = Trace(business_id=business_id)
        trace.attach_db(conn)
        trace.emit("router", "message_in",
                   {"type": msg.msg_type, "from": msg.from_number})

        question: Optional[str] = None
        reply: str

        if msg.msg_type == "text":
            question = msg.text

        elif msg.msg_type == "audio":
            question = _transcribe_voice(msg, conn, trace)
            if question is None:
                reply = ("Voice messages need the Bhashini service, which isn't "
                         "configured right now. Please type your question instead.")
                _reply(msg.from_number, reply, business_id, conn, trace)
                return

        elif msg.msg_type == "image":
            reply = _handle_bill_photo(msg, business_id, conn, trace)
            _reply(msg.from_number, reply, business_id, conn, trace)
            return

        else:
            reply = "I can read text, voice notes, and bill photos. Please send one of those."
            _reply(msg.from_number, reply, business_id, conn, trace)
            return

        # text (typed or transcribed) -> scheme eligibility path
        reply = _handle_question(question or "", business_id, conn, trace)
        _reply(msg.from_number, reply, business_id, conn, trace)
    finally:
        _put(conn)


def _transcribe_voice(msg: InboundMessage, conn: psycopg.Connection,
                      trace: Trace) -> Optional[str]:
    if _bhashini is None:
        return None
    trace.emit("router", "tool_call", {"media_id": msg.media_id}, tool_name="wa.download")
    with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
        tmp_path = f.name
    try:
        _wa.download_media(msg.media_id, tmp_path)
        audio_bytes = Path(tmp_path).read_bytes()
        # Bhashini ASR expects WAV; WhatsApp sends OGG/Opus. For the demo we
        # try Hindi first — a real build would detect language or ask once.
        text = _bhashini.speech_to_text(_to_wav(audio_bytes), language="hi")
        trace.emit("router", "tool_result", {"transcript": text[:200]},
                  tool_name="bhashini.asr")
        return text
    except Exception as exc:
        trace.emit("router", "error", {"stage": "asr", "error": str(exc)})
        return None
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def _handle_bill_photo(msg: InboundMessage, business_id: int,
                       conn: psycopg.Connection, trace: Trace) -> str:
    trace.emit("router", "route", {"to": "ledger"})
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
        tmp_path = f.name
    try:
        _wa.download_media(msg.media_id, tmp_path)
        text = _ocr.read(tmp_path)
        if not text.strip():
            return ("I couldn't read any text from that photo. Could you "
                    "retake it with better light, closer and flat?")
        entry = LedgerAgent(conn, _ledger_llm).from_text(
            business_id, text, source="bill_photo",
            source_media_id=msg.media_id, trace=trace)
        conn.commit()
        if entry.needs_review:
            return (f"I've recorded a draft entry but need you to check it: "
                    f"{entry.review_reason}. Category: {entry.category}.")
        rupees = entry.amount_paise / 100
        return (f"Recorded: Rs {rupees:,.2f} ({entry.direction}, "
                f"{entry.category})" + (f", GST {entry.gst_rate_bp/100:.0f}%"
                if entry.gst_rate_bp else "") + ". Added to your books.")
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def _converse(text: str, lang: str, bid: int, conn: psycopg.Connection,
              trace: Trace, speak: bool) -> dict:
    """Any language in -> English reasoning -> same language out (+ speech)."""
    if lang == "auto":
        lang = detect_language(text)
    note = None
    try:
        text_en = to_english(_bhashini, text, lang)
    except Exception as exc:  # translation outage: degrade, don't fail the chat
        trace.emit("router", "error", {"stage": "translate_in", "error": str(exc)})
        text_en, lang, note = text, "en", "Translation is unavailable right now, so I'm answering in English."
    if lang != "en":
        trace.emit("router", "tool_result", {"language": lang, "understood": text_en[:200]},
                   tool_name="bhashini.translate")
    send_seed("question", text_en, lang)
    reply_en = _handle_question(text_en, bid, conn, trace)
    try:
        reply = localize_reply(_bhashini, reply_en, lang)
        clips = speak_clips(_bhashini, reply, lang) if speak else []
    except Exception as exc:
        trace.emit("router", "error", {"stage": "translate_out", "error": str(exc)})
        reply, clips, note = reply_en, [], "I couldn't translate the reply, so here it is in English."
    if note:
        reply = f"{note}\n\n{reply}"
    trace.emit("router", "message_out", {"reply": reply[:300], "language": lang})
    return {"reply": reply, "reply_en": reply_en, "language": lang,
            "understood": text_en, "audio": clips, "trace_id": str(trace.trace_id)}



def _latest_verify(conn: psycopg.Connection, bid: int) -> Optional[str]:
    r = conn.execute("SELECT token FROM seals WHERE business_id=%s ORDER BY id DESC LIMIT 1", (bid,)).fetchone()
    return f"/verify/{r[0]}" if r else None


def _fit_answer(conn: psycopg.Connection, bid: int) -> tuple[str, Optional[list], Optional[str]]:
    attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
    if not attrs:
        return ("I can check which schemes you meet and what would change a no. I need a few facts first: "
                "use the Scheme fit button and answer what you can.", None, "open_fit")
    fits = _fit.FitAgent(conn).evaluate(bid, attrs)
    return _fit.reply_text(fits), [_fit.to_dict(f) for f in fits], None


def _readiness_answer(conn: psycopg.Connection, bid: int, trace: Optional[Trace] = None, bus=None):
    view, claim = _ready.ReadinessAgent(conn).assess(bid, trace=trace)
    verdict = Verifier(conn).check(claim)
    if not verdict.passed:
        return ("To check how ready your books look, I need your OK to read them. Switch on 'Let SaralcreditAI read my "
                "books' in the side panel. You can switch it off any time.", None, "ask_consent")
    if bus:
        bus.publish("readiness", "assessment", {"band": view.band, "score": view.score, "status": "verified"})
    aff = None
    try:
        cv, _cclaim = CreditAgent(conn, bus=bus).assess(bid, trace=trace)
        if cv.band != "insufficient":
            aff = _credit.to_dict(cv)
            aff["emi"] = aff["suggested_emi_rupees"]   # keep the key the UI/reply_text already reads
            if bus:
                bus.publish("credit", "assessment", {"band": cv.band, "score": cv.score, "status": "verified"})
    except Exception:
        pass
    data = _ready.to_dict(view)
    data["affordability"] = aff
    return _ready.reply_text(view, aff), data, None


def _lyzr_readiness(intent: str, conn: psycopg.Connection, business_id: int) -> bool:
    """Only the made-up demo business's readiness may go to Lyzr."""
    if intent != "readiness" or os.environ.get("LYZR_CHAT") != "1":
        return False
    from .agents import lyzr_team
    return lyzr_team.is_demo(conn, business_id)


def _lyzr_books(intent: str, question: str, conn: psycopg.Connection, business_id: int) -> bool:
    """A question about amounts in the demo business's books."""
    from .agents import lyzr_team
    return (intent == "unknown" and bool(lyzr_team.BOOKS_QUESTION.search(question))
            and lyzr_team.is_demo(conn, business_id))


def _lyzr_reply(intent: str, question: str, business_id: int,
                conn: psycopg.Connection, trace: Trace) -> Optional[str]:
    """The Lyzr agents' checked answer, or None to let the local agents answer."""
    if os.environ.get("LYZR_CHAT") != "1":
        return None
    if intent == "eligibility":
        asked = _memory.augment_query(conn, business_id, question)
    elif _lyzr_readiness(intent, conn, business_id) or _lyzr_books(intent, question, conn, business_id):
        asked = question
    else:
        return None
    from .agents import lyzr_chat
    return lyzr_chat.gated_answer(conn, business_id, asked, trace)


_SCHEME_WORDS = (("pmegp", "PMEGP"), ("cgtmse", "CGTMSE"), ("stand-up", "STANDUP_INDIA"), ("standup", "STANDUP_INDIA"),
                 ("svanidhi", "PM_SVANIDHI"), ("vishwakarma", "PM_VISHWAKARMA"), ("udyam", "UDYAM"), ("treds", "TREDS"),
                 ("jan samarth", "JAN_SAMARTH"), ("nsic", "NSIC"), ("sidbi", "SIDBI"), ("mudra", "MUDRA_GENERAL"))


def _advisor_reply(intent: str, question: str, business_id: int, conn: psycopg.Connection, trace: Trace) -> Optional[str]:
    """Scheme matcher, document coach, bank-question reviewer and repayment planner. Each is checked or computed by code; the hosted Lyzr
    step only runs for a made-up business with LYZR_ADVISORS=1. None means: carry on with the normal answer."""
    from .agents import lyzr_advisors as _adv

    kind = _adv.which_advisor(question)
    if kind is None and (intent == "documents" or _adv.DOC_QUESTION.search(question)):
        low = question.lower()
        code = next((c for w, c in _SCHEME_WORDS if w in low), None)
        if code:
            kind = "doc_coach"
    if kind is None:
        return None
    try:
        if kind == "repay_plan":
            attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (business_id,)).fetchone()[0] or {}
            amount, rate, months, assumed = _adv.parse_loan_terms(question, attrs.get("loan_amount"))
            if not amount:
                return ("I can work out the monthly instalment in code. Tell me the loan amount, for example "
                        "'EMI for 5 lakh over 3 years at 11%'. If you do not know the rate I will use an example rate and say so.")
            out = _adv.plan_repayment(conn, business_id, trace, int(amount), rate, months, rate_assumed=assumed)
        elif kind == "scheme_match":
            out = _adv.match_schemes(conn, business_id, trace)
            if out is None:  # nothing to match on yet: ask for it rather than guess a scheme
                return _fit_answer(conn, business_id)[0]
        elif kind == "bank_questions":
            out = _adv.bank_questions(conn, business_id, trace)
        else:
            low = question.lower()
            code = next((c for w, c in _SCHEME_WORDS if w in low), None)
            out = _adv.coach_documents(conn, business_id, code, trace) if code else None
    except Exception as exc:  # an advisor must never break the chat: the normal answer takes over
        conn.rollback()
        trace.emit("router", "error", {"stage": f"advisor_{kind}", "error": repr(exc)[:200]})
        return None
    if not out:
        return None
    if out.get("citations"):
        trace.citations = _citations(conn, out["citations"])
        trace.verified = True
    return out["text"]


def _council_faith_ok(conn, text: str, clause_ids: list[int]) -> tuple[bool, list]:
    """Chain-of-Verification, done in code: does the answer stay within the clauses it cites?
    Fetches the cited clause texts and runs the faithfulness agent. No model call."""
    from .agents import faithfulness as _faith
    if not clause_ids:
        return False, ["no clause cited"]
    try:
        rows = conn.execute(
            "SELECT scheme_code, clause_text FROM scheme_clauses"
            " WHERE id = ANY(%s) AND superseded_at IS NULL", (list(clause_ids),)).fetchall()
    except Exception:
        return True, []                       # cannot check -> do not penalise the candidate
    clauses = [{"scheme_code": r[0], "text": r[1]} for r in rows if r and r[1]]
    if not clauses:
        return False, ["cited clauses not found"]
    res = _faith.check(text, clauses)
    return (res.score >= 0.7), list(res.reasons)


def _convene_council(conn, business_id, asked, answer, claim, scheme_agent, ctx, bus, trace):
    """COUNCIL=1, eligibility only: a Mixture-of-Agents cross-check. Proposer A is the boss
    (Qwen) answer; proposer B is the *worker* model (Gemma, on RAM, not the GPU boss)
    answering the same question from clauses -- a genuinely different model. Each answer is
    verified against its own cited clauses (Chain-of-Verification via the faithfulness agent),
    so `faith_ok` is real. The engine then picks the better-grounded, faithful answer and
    flags disagreement. The existing Verifier still gates; any failure keeps the first answer."""
    def _cand(agent, text, c):
        ids = list(getattr(c, "cited_clause_ids", []) or [])
        ok, issues = _council_faith_ok(conn, text, ids)
        return {"agent": agent, "text": text, "clause_ids": ids, "source": "clause",
                "faith_ok": ok, "faith_issues": issues, "_pair": (text, c)}

    cands = [_cand("scheme-boss", answer, claim)]
    try:
        worker_agent = SchemeAgent(conn, _ledger_llm, bus=bus)   # different model = diversity
        a2, c2 = worker_agent.answer(business_id, asked, trace=trace, memory=ctx)
        if (a2 or "").strip():
            cands.append(_cand("scheme-worker", a2, c2))
    except Exception as exc:
        trace.emit("council", "error", {"stage": "worker_proposer", "error": repr(exc)[:160]})

    # Optional third proposer: a Lyzr advisor, but only on a synthetic/demo business and only
    # when LYZR_ADVISORS=1. This one draws Lyzr credits, so it never runs on real owner data.
    try:
        from .agents import lyzr_advisors as _adv
        from .agents.verifier import Claim as _Claim
        if _adv.enabled() and _is_synthetic(conn, business_id):
            r = _adv.match_schemes(conn, business_id, trace)
            if r and (r.get("text") or "").strip():
                lc = _Claim(business_id=business_id, agent="scheme", text=r["text"],
                            cited_clause_ids=list(r.get("citations") or []),
                            needs_citation=True, check_faithfulness=True)
                cands.append(_cand("scheme-lyzr", r["text"], lc))
    except Exception as exc:
        trace.emit("council", "error", {"stage": "lyzr_proposer", "error": repr(exc)[:160]})

    if bus is not None:
        for c in cands:
            bus.publish("council", f"proposal.{c['agent']}",
                        {"status": "verified" if c["faith_ok"] else "indicative",
                         "clause_ids": c["clause_ids"], "source": "clause"})
    if len(cands) < 2:
        return answer, claim        # nothing to cross-check; keep the original
    d = _council.decide(cands)
    chosen = d.get("chosen") or cands[0]
    # Split (proposers cite different clauses): let the boss judge, limited to the answers given.
    if d["agreement"] == "split" and sum(1 for c in cands if c.get("faith_ok")) >= 2:
        try:
            idx = _council.judge(cands, lambda p: _llm.chat(
                [{"role": "user", "content": p}], agent="council", trace=trace, max_tokens=150).text)
            if idx is not None:
                chosen = cands[idx]
                trace.emit("council", "route", {"judge_picked": chosen.get("agent")})
        except Exception as exc:
            trace.emit("council", "error", {"stage": "judge", "error": repr(exc)[:160]})
    trace.emit("council", "agent_end",
               {"trust": d["trust"], "agreement": d["agreement"], "chosen": chosen.get("agent"),
                "dissent": len(d["dissent"]), "clause_ids": d["consensus_clause_ids"]})
    return chosen["_pair"]


def _documents_answer(conn: psycopg.Connection, bid: int) -> str:
    """What banks' published MSME checklists ask for, set against what this owner has already sent."""
    from .agents import doc_checklist as _checklist
    items = _checklist.overview(conn, bid)["items"]
    have = [i["label"] for i in items if i["state"] in ("on_file", "have")]
    need = [i["label"] for i in items if i["state"] in ("open", "later", "not_have")]
    lines = ["For a formal business loan, banks' published MSME checklists usually ask for these."]
    if have:
        lines.append("Already with you: " + "; ".join(have) + ".")
    if need:
        lines.append("Still to get: " + "; ".join(need) + ".")
    lines.append("Each bank sets its own list, so confirm with the branch.")
    return "\n\n".join(lines)


def _handle_question(question: str, business_id: int,
                     conn: psycopg.Connection, trace: Trace, intent: Optional[str] = None,
                     slots: Optional[dict] = None) -> str:
    from .agents.bus import AgentBus
    from .agents import behaviour as _beh
    intent = intent or classify(question)
    trace.emit("router", "route", {"intent": intent})
    if intent == "documents" and not any(word in question.lower() for word, _ in _SCHEME_WORDS):
        return _documents_answer(conn, business_id)
    if intent in CANNED:
        return CANNED[intent]
    if intent == "receivables":
        view = _recv.ReceivablesAgent(conn).assess(business_id)
        trace.emit("receivables", "tool_result", {"status": view.status}, tool_name="receivables.assess")
        return _recv.reply_text(view)
    if intent == "compliance_check":
        view = _cc.ComplianceCheckAgent(conn).assess(business_id)
        trace.emit("compliance_check", "tool_result", {"status": view.status, "applicable": view.applicable},
                   tool_name="compliance_check.assess")
        return _cc.reply_text(view)

    own = _own.detail(conn, business_id, question)
    if own:
        return own

    reply = _advisor_reply(intent, question, business_id, conn, trace)
    if reply:
        return reply

    # Tried first: the behaviour signals below take seconds and only the local agents read them.
    reply = _lyzr_reply(intent, question, business_id, conn, trace)
    if reply:
        return reply

    own = _own.books(conn, business_id, question)
    if own:
        trace.emit("books", "tool_result", {"answered_from": "ledger"}, tool_name="own_answers.books")
        return own

    bus = AgentBus(business_id=business_id, trace=trace)
    # pre-populate bus with behaviour signals (cheap, deterministic, no model call)
    try:
        beh_signals = _beh.all_signals(conn, business_id)
        for sig_name, sig_data in beh_signals.items():
            bus.publish("behaviour", sig_name, sig_data)
    except Exception:
        pass

    if intent == "fit":
        return _fit_answer(conn, business_id)[0]
    if intent == "readiness":
        return _readiness_answer(conn, business_id, trace, bus=bus)[0]
    if intent == "journey":
        plan = _journey.advance(conn, business_id)
        trace.emit("journey", "tool_result", {"done": plan["done"], "total": plan["total"],
                                              "next": (plan["next"] or {}).get("key")}, tool_name="journey.advance")
        return _journey.reply_text(plan)
    ctx = _memory.context(conn, business_id)
    try:
        with conn.transaction():
            ctx = (ctx + " " + _notes.recall(conn, business_id, question)).strip()
    except Exception as exc:  # recall is a convenience; the answer must not depend on it
        print(f"[notes] recall failed: {exc!r}", file=sys.stderr)
    if intent != "eligibility":
        trace.emit("router", "route", {"to": "general"})
        text, source = _general.answer(conn, business_id, question, _llm,
                                       has_docs=docstore.has_documents(conn, business_id), trace=trace, memory=ctx)
        trace.emit("router", "tool_result", {"answer_source": source}, tool_name="general")
        return text
    trace.emit("router", "route", {"to": "scheme"})
    asked = _memory.augment_query(conn, business_id, question)
    if asked != question:
        trace.emit("memory", "tool_result", {"follow_up_resolved_to": asked[-60:]}, tool_name="memory.augment_query")
    scheme_agent = SchemeAgent(conn, _llm, bus=bus)
    # the knowledge ladder: kb clause, answer cache, retrieval, then (sample businesses only, Reframer on) the web
    rung = scheme_agent.ladder(business_id, asked, intent, slots, trace=trace, memory=ctx, allow_web=_is_synthetic(conn, business_id))
    trace.emit("scheme", "tool_result", {"ladder": rung.tier, "tried": rung.tried}, tool_name="knowledge.ladder")
    if rung.tier in ("web", "suppressed"):
        return rung.text                          # reframed from an official page with every number intact, or the refusal
    answer, claim = rung.answer, rung.claim
    if _council.enabled() and intent == "eligibility":
        try:
            answer, claim = _convene_council(conn, business_id, asked, answer, claim,
                                             scheme_agent, ctx, bus, trace)
        except Exception as exc:
            trace.emit("council", "error", {"stage": "convene", "error": repr(exc)[:160]})
    trace.emit("verifier", "agent_start", {"claim_agent": "scheme"})
    verdict = Verifier(conn).check(claim)
    if not verdict.passed:                       # self-reflection: the checker's reasons go back once, never more
        trace.emit("scheme", "verifier", {"passed": False, "reasons": verdict.reasons, "action": "one revision"})
        answer, claim = scheme_agent.answer(business_id, asked, trace=trace, memory=ctx,
                                            revise="; ".join(verdict.reasons)[:500])
        trace.emit("verifier", "agent_start", {"claim_agent": "scheme", "after_revision": True})
        verdict = Verifier(conn).check(claim)
        trace.emit("scheme", "verifier", {"passed": verdict.passed, "after_revision": True, "reasons": verdict.reasons})
    trace.emit("verifier", "agent_end", {"passed": verdict.passed})
    trace.verified = bool(verdict.passed)
    if verdict.passed and rung.tier == "retrieval":
        scheme_agent.cache_put(business_id, intent, slots, asked, answer)
    trace.citations = _citations(conn, verdict.valid_clause_ids)
    if not verdict.passed and verdict.unfaithful and verdict.valid_clause_ids:
        # the citations are real but the summary still says more than they do: show the official words instead
        rows = conn.execute("SELECT clause_ref, clause_text FROM scheme_clauses WHERE id=ANY(%s) ORDER BY id LIMIT 2",
                            (verdict.valid_clause_ids,)).fetchall()
        quotes = "\n\n".join(f"“{' '.join(t.split())[:600]}” ({ref})" for ref, t in rows)
        trace.emit("scheme", "verifier", {"action": "verbatim_fallback", "clauses": [r[0] for r in rows]})
        return ("I could not check my own summary against the official text, so here is what the cited clause says, word for word:\n\n"
                + quotes + f"\n\n(Sources: {', '.join(r[0] for r in rows)})")
    if not verdict.passed:
        return ("I can't confirm that yet — " + "; ".join(verdict.reasons)
                + ". Let me find the right source before answering.")
    cited = conn.execute(
        "SELECT clause_ref FROM scheme_clauses WHERE id=ANY(%s)",
        (verdict.valid_clause_ids,),
    ).fetchall()
    refs = ", ".join(r[0] for r in cited)
    return f"{answer.text}\n\n(Sources: {refs})" if refs else answer.text


def _reply(to: str, text: str, business_id: int, conn: psycopg.Connection,
          trace: Trace) -> None:
    wamid = _wa.send_text(to, text)
    conn.execute(
        "INSERT INTO messages (business_id, direction, msg_type, body, wa_message_id)"
        " VALUES (%s,'out','text',%s,%s) ON CONFLICT (wa_message_id) DO NOTHING",
        (business_id, text, wamid),
    )
    conn.commit()
    trace.emit("router", "message_out", {"reply": text[:300]})


# =========================================================================
#  Simulator mode: a web page talks to these endpoints and gets the SAME
#  agent pipeline that WhatsApp would, but with no Meta send. The reply is
#  returned synchronously so a browser can show it right away.
# =========================================================================

from fastapi import UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse

_SIM_PHONE = "+919900000001"      # shared made-up demo business


def _seed_sample(conn: psycopg.Connection, bid: int) -> None:
    """Give a new sample business the made-up demo ledger and reading consent, so every screen has something to show. Never raises."""
    try:
        with conn.transaction():
            src = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", ("web:lyzr-demo",)).fetchone()
            if not src or conn.execute("SELECT 1 FROM ledger_entries WHERE business_id=%s LIMIT 1", (bid,)).fetchone():
                return
            conn.execute(
                "INSERT INTO ledger_entries (business_id, entry_date, direction, amount_paise, category, counterparty, gst_rate_bp,"
                " source, needs_review, invoice_no, counterparty_gstin, payment_status, due_date, settled_on)"
                " SELECT %s, entry_date, direction, amount_paise, category, counterparty, gst_rate_bp, source, needs_review,"
                " invoice_no, counterparty_gstin, payment_status, due_date, settled_on FROM ledger_entries WHERE business_id=%s",
                (bid, src[0]))
            conn.execute(
                "INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via)"
                " SELECT %s, purpose, scope, now() + interval '30 days', 'simulated' FROM consents"
                " WHERE business_id=%s AND revoked_at IS NULL", (bid, src[0]))
    except Exception as exc:  # the sample is a convenience; an empty one still works
        print(f"[sample] could not seed sample business {bid}: {exc!r}", file=sys.stderr)


def _sim_business(conn: psycopg.Connection, munim_id: Optional[str] = None) -> int:
    """The business for this browser. Each browser gets its own real profile,
    keyed by an id it generates once; without an id we fall back to the shared
    synthetic demo business (used only by tests and old clients)."""
    import re as _re

    if munim_id and munim_id.startswith(_accounts_api.ACCOUNT_PREFIX):  # set by SessionMiddleware for a logged-in owner
        return int(munim_id[len(_accounts_api.ACCOUNT_PREFIX):])
    clean = _re.sub(r"[^A-Za-z0-9-]", "", munim_id or "")[:64]
    if not clean:
        row = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (_SIM_PHONE,)).fetchone()
        if row:
            return row[0]
        return conn.execute(
            "INSERT INTO businesses (whatsapp_phone, display_name, language, is_synthetic)"
            " VALUES (%s,%s,'kn',TRUE) ON CONFLICT (whatsapp_phone) DO UPDATE"
            " SET whatsapp_phone=EXCLUDED.whatsapp_phone RETURNING id", (_SIM_PHONE, "Demo Tailoring Unit (made-up data)"),
        ).fetchone()[0]
    key = f"web:{clean}"
    row = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (key,)).fetchone()
    if row:
        return row[0]
    if clean.startswith(_public_guard.SAMPLE_PREFIX):  # public demo: a private, made-up business per visitor
        bid = conn.execute(
            "INSERT INTO businesses (whatsapp_phone, display_name, language, is_synthetic, attrs)"
            " VALUES (%s,%s,'kn',TRUE, COALESCE((SELECT attrs FROM businesses WHERE whatsapp_phone=%s), '{}'::jsonb))"
            " ON CONFLICT (whatsapp_phone) DO UPDATE SET whatsapp_phone=EXCLUDED.whatsapp_phone RETURNING id",
            (key, "Sample Tailoring Unit (made-up data)", "web:lyzr-demo")).fetchone()[0]
        _seed_sample(conn, bid)
        return bid
    return conn.execute(
        "INSERT INTO businesses (whatsapp_phone, display_name, language, is_synthetic)"
        " VALUES (%s,%s,'kn',FALSE) ON CONFLICT (whatsapp_phone) DO UPDATE"
        " SET whatsapp_phone=EXCLUDED.whatsapp_phone RETURNING id", (key, "My business"),
    ).fetchone()[0]


@app.get("/sim/profile")
def sim_profile(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        r = conn.execute("SELECT display_name, gstin, udyam_number FROM businesses WHERE id=%s", (bid,)).fetchone()
        return {"name": r[0], "gstin": r[1], "udyam": r[2], "is_new": r[0] == "My business"}
    finally:
        _put(conn)


@app.post("/sim/profile")
def sim_profile_save(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    name = (body.get("name") or "").strip()[:80]
    if not name:
        return {"error": "Enter your business name."}
    gstin = (body.get("gstin") or "").strip().upper()[:15] or None
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        conn.execute("UPDATE businesses SET display_name=%s, gstin=%s WHERE id=%s", (name, gstin, bid))
        conn.commit()
        return {"name": name, "gstin": gstin}
    finally:
        _put(conn)


_STATUS_CACHE: dict = {"ts": 0.0, "val": None}
_STATUS_TTL = 30.0


@app.get("/sim/status")
def sim_status() -> dict:
    """Health of the two models, for the test console's status strip. Cached 30 s."""
    import time as _time
    now = _time.time()
    if _STATUS_CACHE["val"] is not None and (now - _STATUS_CACHE["ts"]) < _STATUS_TTL:
        return _STATUS_CACHE["val"]
    checks = {"boss": _llm.health, "worker": _ledger_llm.health, "stt": _stt.health, "math": _math_llm.health,
              "embed": _embed_client.available, "resources": _lab_resources}
    with ThreadPoolExecutor(len(checks)) as pool:  # side by side: the wait is the slowest check, not the sum
        running = {name: pool.submit(check) for name, check in checks.items()}
        val = {name: future.result() for name, future in running.items()}
    _STATUS_CACHE["ts"] = now
    _STATUS_CACHE["val"] = val
    return val


VRAM_CAP_MIB = 17 * 1024      # the self-imposed GPU budget; the GPU belongs to the Qwen boss
WORKER_RAM_CAP_MIB = 30 * 1024


def _lab_resources() -> dict:
    """Live GPU and RAM use on the lab box against the budgets we set, or {} if the box does not answer."""
    import requests as _rq
    try:
        s = _rq.get(f"{_embed_client.EMBED_URL}/stats", timeout=4).json()
    except Exception:
        return {}
    gpu0 = (s.get("gpus") or [{}])[0]
    units = s.get("units") or {}
    ram_models = sum((u.get("ram_mib") or 0) for k, u in units.items() if k != "qwen-boss")
    return {"vram_used_mib": gpu0.get("used_mib"), "vram_cap_mib": VRAM_CAP_MIB, "gpu_total_mib": gpu0.get("total_mib"),
            "ram_models_mib": ram_models, "ram_models_cap_mib": WORKER_RAM_CAP_MIB,
            "ram_box_available_mib": s.get("ram_available_mib"), "ram_box_total_mib": s.get("ram_total_mib"),
            "units": units}


_GOAL_CACHE: dict[int, tuple[float, dict]] = {}
_GOAL_TTL = 30.0


@app.get("/sim/goal")
def sim_goal(x_munim_id: Optional[str] = Header(None)) -> dict:
    """The owner's loan-readiness plan, re-checked now. Cached 30 s per business."""
    import time as _time
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        cached = _GOAL_CACHE.get(bid)
        if cached and (_time.time() - cached[0]) < _GOAL_TTL:
            return cached[1]
        val = _journey.advance(conn, bid)
        _GOAL_CACHE[bid] = (_time.time(), val)
        return val
    finally:
        _put(conn)


@app.post("/sim/goal/progress")
def sim_goal_progress(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    """The owner reports a step after applying (submitted, acknowledged, ...) or takes a report back (undo: true).
    Returns the refreshed plan so the screen can redraw in one round trip. Nothing here talks to a bank."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        stage = str(body.get("stage") or "")
        try:
            if body.get("undo"):
                res = _journey.undo(conn, bid, stage)
            else:
                res = _journey.report(conn, bid, stage, body.get("date") or None, str(body.get("note") or ""))
        except ValueError as exc:
            return {"error": str(exc)}
        return {**res, "plan": _journey.advance(conn, bid)}
    finally:
        _put(conn)


@app.get("/sim/memory")
def sim_memory(x_munim_id: Optional[str] = Header(None)) -> dict:
    """Exactly what the assistant remembers about this owner, so the owner can read it."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return _memory.view(conn, bid)
    finally:
        _put(conn)


@app.delete("/sim/memory")
def sim_forget(x_munim_id: Optional[str] = Header(None)) -> dict:
    """Erase everything remembered about this owner (the ledger and documents are not touched)."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        _memory.forget(conn, bid)
        _notes.forget(conn, bid)
        conn.commit()
        return {"ok": True}
    finally:
        _put(conn)


@app.get("/sim/books")
def sim_books(x_munim_id: Optional[str] = Header(None)) -> dict:
    """Latest ledger entries for the demo business, for the test console."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        rows = conn.execute(
            """SELECT entry_date, direction, amount_paise, category, counterparty,
                      gst_rate_bp, needs_review, id
               FROM ledger_entries WHERE business_id=%s ORDER BY entry_date DESC, id DESC LIMIT 60""",
            (bid,)).fetchall()
        return {"entries": [
            {"date": str(r[0]), "direction": r[1], "amount": int(r[2]) / 100,
             "category": r[3], "counterparty": r[4],
             "gst_pct": (r[5] / 100) if r[5] else None, "review": r[6], "id": r[7]}
            for r in rows]}
    finally:
        _put(conn)


@app.post("/sim/text")
def sim_text(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    """Text in any supported language; reply in the same language.

    Sync ``def`` on purpose: FastAPI runs it in the worker threadpool, so the
    blocking DB + model work never stalls the event loop for other users."""
    text = (body.get("text") or "").strip()
    if not text:
        return {"reply": "(empty message)"}
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        trace.emit("router", "message_in", {"type": "text", "from": "sim"})
        return _converse(text, body.get("language", "auto"), bid, conn, trace,
                         bool(body.get("speak")))
    finally:
        _put(conn)


def _summarize_doc(doc_id: int, text: str) -> None:
    """Background Gemma-worker job: a two-sentence summary of an upload."""
    try:
        r = _ledger_llm.chat([
            {"role": "system", "content": "Summarise this document in at most two short sentences. "
             "Say what kind of document it is and its key facts. Dates are written day/month/year. "
             "Do not invent anything."},
            {"role": "user", "content": text[:1500]}], max_tokens=90)
        with psycopg.connect(_db.conninfo) as c:
            docstore.set_summary(c, doc_id, r.text.strip())
    except Exception:
        pass


def _pdf_text(path: str, max_pages: int = 15) -> str:
    """Digital PDFs carry a text layer (exact, free). Scanned ones don't, so
    render each page to PNG and send it through the same OCR as a photo."""
    import pymupdf

    parts: list[str] = []
    with pymupdf.open(path) as doc:
        for page in list(doc)[:max_pages]:
            embedded = page.get_text().strip()
            if embedded:
                parts.append(embedded)
                continue
            png = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            png.close()
            try:
                page.get_pixmap(dpi=200).save(png.name)
                parts.append(_ocr.read(png.name))
            finally:
                Path(png.name).unlink(missing_ok=True)
    return "\n".join(parts)


@app.post("/sim/image")
async def sim_image(file: UploadFile = File(...), x_munim_id: Optional[str] = Header(None)) -> dict:
    """Simulated bill upload (photo, PNG/JPEG or PDF). Runs the real Ledger
    pipeline (OCR -> structure). Reads the upload on the loop, then runs the
    blocking OCR/DB/model pipeline in a worker thread."""
    image_bytes = await _read_capped(file)  # 413 here, before any work
    return await anyio.to_thread.run_sync(
        _sim_image_blocking, image_bytes, file.filename, x_munim_id)


def _sim_image_blocking(image_bytes: bytes, filename: Optional[str], x_munim_id: Optional[str]) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        trace.emit("router", "message_in", {"type": "image", "from": "sim"})
        with tempfile.NamedTemporaryFile(
            suffix=Path(filename or "bill.jpg").suffix or ".jpg",
            delete=False,
        ) as f:
            f.write(image_bytes); tmp = f.name
        try:
            trace.emit("router", "route", {"to": "ledger"})
            conn.commit()  # reading the file can outlast the 15 s idle-in-transaction limit, so hold no transaction across it
            text = _pdf_text(tmp) if tmp.lower().endswith(".pdf") else _ocr.read(tmp)
            doc = None
            if text.strip():
                doc = docstore.save_upload(conn, bid, filename or "upload", Path(tmp).read_bytes(), text)
                if not doc.get("duplicate"):
                    threading.Thread(target=_summarize_doc, args=(doc["id"], text), daemon=True).start()
                trace.emit("router", "tool_result", {"saved_as": doc["kind"], "facts": list(doc["facts"])},
                           tool_name="docstore")
                conn.commit()  # the bill reader below waits on the model
            money = bool(doc) and doc["kind"] in ("invoice", "payment_receipt")
            if doc and not money:
                label = _KIND_LABEL.get(doc["kind"], "document")
                found = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in doc["facts"].items())
                reply = ((f"I already have this one, saved as: {label}." if doc.get("duplicate") else f"Saved as: {label}.")
                         + (f" I found {found}." if found else "")
                         + (" I have not added its figures to your books: send the bills or payment screenshots for that."
                            if doc["kind"] == "account_book" else "")
                         + " You can now ask me questions about it, and tick it in the Documents list if "
                           "you want it in your bank file.")
            elif text.strip():
                send_seed("bill", text, "en")
            if not text.strip():
                reply = ("I couldn't read any text from that photo. "
                         "Could you retake it with better light, closer and flat?")
            elif money:
                entries = _bills.record(LedgerAgent(conn, _ledger_llm), bid, text, trace=trace)
                conn.commit()
                reply = _bills.reply_text(entries)
            trace.emit("router", "message_out", {"reply": reply[:300]})
            return {"reply": reply, "trace_id": str(trace.trace_id),
                    "ocr_text": text[:500]}
        finally:
            Path(tmp).unlink(missing_ok=True)
    finally:
        _put(conn)


@app.post("/sim/voice")
async def sim_voice(
    file: UploadFile = File(...), language: str = Form("hi"),
    x_munim_id: Optional[str] = Header(None),
) -> dict:
    """Voice note: Bhashini ASR -> English reasoning -> reply translated back
    and spoken in the same language. The upload is read on the loop; the blocking
    ASR/model pipeline runs in a worker thread."""
    if _bhashini is None:
        return {"reply": "Bhashini isn't configured; voice messages aren't available."}
    audio_bytes = await _read_capped(file)
    return await anyio.to_thread.run_sync(_sim_voice_blocking, audio_bytes, language, x_munim_id)


def _sim_voice_blocking(audio_bytes: bytes, language: str, x_munim_id: Optional[str]) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        trace.emit("router", "message_in", {"type": "audio", "from": "sim", "language": language})
        trace.emit("router", "tool_call", {"bytes": len(audio_bytes)}, tool_name="bhashini.asr")
        try:
            text = _bhashini.speech_to_text(_to_wav(audio_bytes), language=language)  # type: ignore[arg-type]
        except Exception as exc:
            trace.emit("router", "error", {"stage": "asr", "error": str(exc)})
            return {"reply": f"Could not transcribe: {exc}", "trace_id": str(trace.trace_id)}
        trace.emit("router", "tool_result", {"transcript": text[:200]}, tool_name="bhashini.asr")
        out = _converse(text, language, bid, conn, trace, speak=True)
        out["transcript"] = text
        return out
    finally:
        _put(conn)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# ---- live agent activity -------------------------------------------------------------------
# The glass-box trace already records every agent step. These helpers turn those records into
# `agent` stream events so the browser can show which agent is working right now instead of a
# spinner. Ids only: the browser owns the names and the translations.
# The live activity set is now derived from the two agent graphs
# (backend/agents/graphs.py), the single source of truth for the owner/bank
# restructure. In safe mode nothing live is removed (every agent shown does real
# work); the set gains the new bank "market" agent. Modules are untouched — this
# only governs which agent activity the browser renders.
_LIVE_AGENTS = _graphs.LIVE_DISPLAY


def _agent_event(agent: str, event_type: str, tool_name: Optional[str], payload: dict) -> Optional[str]:
    """One trace record -> one `agent` SSE event, or None when it is not worth showing."""
    if agent not in _LIVE_AGENTS:
        return None
    if event_type in ("agent_start", "tool_call", "llm_call"):
        state = "working"
    elif event_type in ("agent_end", "tool_result"):
        state = "done"
    elif event_type == "route":
        state = "done"
    else:
        return None
    detail = tool_name or ""
    if event_type == "llm_call":
        detail = "llm"
    elif event_type == "route":
        detail = str(payload.get("to") or payload.get("intent") or "")
    elif event_type == "agent_end" and agent in ("verifier", "translation_check"):
        detail = "passed" if payload.get("passed") else "blocked"
    return _sse("agent", {"id": agent, "state": state, "detail": detail})


def _translation_check(reply_en: str, reply_local: str, trace: Trace) -> Optional[dict]:
    """Local Translation Checker: numbers preserved and meaning close. Never edits the reply; any failure means no verdict."""
    from .agents import translation_check as _tc

    trace.emit("translation_check", "agent_start", {"language_pair": "en->local"})
    try:
        res = _tc.check(reply_en, reply_local)
    except Exception as exc:
        trace.emit("translation_check", "error", {"error": repr(exc)[:200]})
        return None
    trace.emit("translation_check", "agent_end", {"passed": res.ok})
    return {"ok": res.ok, "reasons": res.reasons, "similarity": None if res.similarity is None else round(res.similarity, 3),
            "meaning_checked": res.meaning_checked}


def _run_with_agent_events(fn, trace: Trace):
    """Run a blocking function on a worker thread and yield an `agent` event for every trace
    record it produces while it works. Returns the function's result; re-raises its exception."""
    import queue

    q: "queue.Queue[Optional[str]]" = queue.Queue()

    def _listen(agent, event_type, tool_name, payload):
        ev = _agent_event(agent, event_type, tool_name, payload)
        if ev:
            q.put(ev)

    box: dict = {}

    def _work():
        try:
            box["value"] = fn()
        except BaseException as exc:  # handed back to the caller's thread below
            box["error"] = exc
        finally:
            q.put(None)

    trace.listener = _listen
    t = threading.Thread(target=_work, name="agent-work", daemon=True)
    t.start()
    while True:
        ev = q.get()
        if ev is None:
            break
        yield ev
    t.join()
    trace.listener = None
    if "error" in box:
        raise box["error"]
    return box["value"]


_SCHEME_ACRONYMS = {"MUDRA", "PMEGP", "CGTMSE", "TREDS", "MSME", "SIDBI", "NSIC", "GST", "DPR", "UP", "TN",
                    "NIDHI", "PRAYAS", "SISFS", "PM", "UDYAM", "AP", "TL", "GJ", "SC", "ST"}


def _pretty_scheme(code: str) -> str:
    parts = [p for p in (code or "").replace("-", "_").split("_") if p]
    return " ".join(p if (p.upper() in _SCHEME_ACRONYMS or p.isdigit()) else p.capitalize() for p in parts)


def _citations(conn: psycopg.Connection, clause_ids) -> list[dict]:
    """Structured form of the (Sources: ...) tail: what the browser needs to draw source chips."""
    import re as _re_c

    ids = [int(i) for i in (clause_ids or [])][:6]
    if not ids:
        return []
    rows = conn.execute(
        "SELECT id, scheme_code, clause_ref, clause_text, source_url FROM scheme_clauses WHERE id=ANY(%s) ORDER BY id",
        (ids,)).fetchall()
    from .agents import clause_facts as _cf

    facts = _cf.facts_for(conn, [r[0] for r in rows])  # clean quotes picked out by the local Clause Fact Extractor
    out = []
    for cid, code, ref, text, url in rows:
        m = _re_c.search(r"page_(\d+)", ref or "")
        out.append({"id": cid, "scheme_code": code, "scheme": _pretty_scheme(code), "clause_ref": ref,
                    "page": int(m.group(1)) if m else None, "source_url": url,
                    "excerpt": " ".join((text or "").split())[:420], "facts": facts.get(cid, [])})
    return out


def _special(intent: str, text_en: str, bid: int, conn: psycopg.Connection, trace: Trace,
             lang: str, munim_id: Optional[str], note: str = ""):
    """Deliverables: the bank file, the application form prompt, answer export. `note` is one extra sentence (a default
    that was assumed) put in front of the bank-file reply."""
    file_ev, after = None, []
    if intent == "dossier":
        yield _sse("stage", {"id": "dossier", "label": "Preparing your bank file"})
        pdf = _proof.seal_pdf(conn, bid, DossierAgent(conn, _llm).build(bid, trace=trace), "bank_file")
        try:
            pdf, _pp = _issue(conn, bid, pdf, "pdf", "bank_file", "Bank file")
        except HTTPException as exc:
            return str(exc.detail)
        tok = _stash(pdf, "SaralcreditAI-bank-file.pdf", "application/pdf")
        msg = ("Your bank file is ready and its books are sealed: the bank can scan the QR code on page 1 to check that "
               "the file matches your books. It has your books, GST summary, the proofs on file and what is still "
               "missing. Please review it before you share it. Tick the documents you want attached in the Documents list.")
        if note:
            msg = note + "\n\n" + msg
        file_ev = {"url": f"/sim/file/{tok}", "name": "SaralcreditAI-bank-file.pdf", "verify": _latest_verify(conn, bid), "passport": _pp}
    elif intent in ("fit", "readiness"):
        yield _sse("stage", {"id": intent, "label": "Checking the scheme conditions" if intent == "fit" else "Reading your books"})
        msg, data, act = (_fit_answer(conn, bid) if intent == "fit" else _readiness_answer(conn, bid, trace))
        after = ([_sse("card", {"kind": intent, "data": data})] if data is not None else []) + \
                ([_sse("action", {"name": act})] if act else [])
    elif intent == "application":
        msg = ("I can draft the covering letter and loan application for your bank. Use the Loan application "
               "button to choose the bank, scheme, amount and purpose.")
        yield _sse("action", {"name": "open_application"})
    elif intent == "document":
        yield _sse("stage", {"id": "document", "label": "Preparing your document"})
        res = _doc_generate(conn, bid, {"text": text_en, "language": lang}, trace)
        if "url" in res:
            msg = res["echo"] + ". It is a draft."
            if res["flags"] or res["review_required"]:
                msg += " Please read the 'Needs your review' list at the end before you share it."
            file_ev = {"url": res["url"], "name": res["name"]}
            after = [_sse("card", {"kind": "document", "data": {k: res[k] for k in ("doc_id", "kind", "fmt", "status", "review_required", "flags")}})]
        elif "clarify" in res:
            msg = res["clarify"]["message"] + "\n" + "\n".join(f"- {o['title']}" for o in res["clarify"]["options"])
        else:
            msg = res["error"]
    elif intent == "dpr":
        msg = ("I can draft a Detailed Project Report for a scheme such as PMEGP from your books and the project "
               "details you give me. Use the Project report button to enter the cost, your own contribution and the "
               "activity. Anything you leave out stays a blank for you to fill in.")
        yield _sse("action", {"name": "open_dpr"})
    else:
        last = _LAST.get((munim_id or "")[:64])
        if not last:
            msg = "Ask me something first, then I can save the answer as a PDF or an image."
        else:
            png = any(w in text_en.lower() for w in ("image", "png", "picture", "jpeg"))
            fn = _export.reply_png if png else _export.reply_pdf
            data = fn(last["q"], last["reply"], last["reply_en"], last["lang"])
            name = "SaralcreditAI-answer." + ("png" if png else "pdf")
            try:
                data, _pp = _issue(conn, bid, data, "png" if png else "pdf", "answer", "Saved answer",
                                   "\n".join(str(last.get(k) or "") for k in ("q", "reply", "reply_en")))
                file_ev = {"url": f"/sim/file/{_stash(data, name, 'image/png' if png else 'application/pdf')}", "name": name, "passport": _pp}
            except HTTPException as exc:
                msg = str(exc.detail)
            msg = "Here is your answer " + ("as an image." if png else "as a PDF.")
    try:
        text = localize_reply(_bhashini, msg, lang)
    except Exception:
        text = msg
    trace.emit("router", "message_out", {"reply": text[:300], "language": lang})
    yield _sse("reply", {"text": text, "text_en": msg, "language": lang})
    if file_ev:
        yield _sse("file", file_ev)
    for ev in after:
        yield ev
    return text


# ---- clarifying questions and direct document delivery ---------------------------------------------------
# An owner who says "give me a DPR" is asked at most MAX_CLARIFIERS short multiple-choice questions (the SSE `ask` event,
# a tappable card in the browser); the chosen option comes back as the next ordinary chat turn. Whatever is still
# missing after that is filled from the skill's SLOTS.json defaults and written on page 1 of the document as assumed.
# The pending question is held in memory per browser id for a short while: it is a conversation detail, not a stored fact.
_PENDING: dict[str, dict] = {}
_PENDING_TTL_S = 900
_PENDING_MAX = 2000
_DOC_FLOW_INTENTS = {"dpr", "application", "dossier", "document", "receivables", "compliance_check"}


def _direct_docs_on() -> bool:
    return os.environ.get("DIRECT_DOCS", "1") != "0"


def _pending_get(sid: str) -> Optional[dict]:
    import time as _t
    st = _PENDING.get(sid)
    if st and _t.time() - st["ts"] > _PENDING_TTL_S:
        _PENDING.pop(sid, None)
        return None
    return st


def _pending_set(sid: str, st: dict) -> None:
    import time as _t
    if len(_PENDING) >= _PENDING_MAX:                    # public mode: a bounded table, oldest entries go first
        for k in sorted(_PENDING, key=lambda k: _PENDING[k]["ts"])[: _PENDING_MAX // 10]:
            _PENDING.pop(k, None)
    _PENDING[sid] = {**st, "ts": _t.time()}


def _ask_event(question_by_lang: dict, options: list, *, lang: str = "en", slot: str = "", kind: str = "",
               asked: int = 0) -> str:
    """The `ask` SSE event: one question and 2 to 4 tappable options, each in every language.
    options: [{"id": str, "label_by_lang": {"en": ..., "hi": ..., "kn": ...}}]. The browser shows the entry for `language`."""
    lang = lang if lang in ("en", "hi", "kn") else "en"
    from .agents import doc_slots as _ds
    opts = [{"id": str(o["id"]), "label": (o.get("label_by_lang") or {}).get(lang) or (o.get("label_by_lang") or {}).get("en") or str(o["id"]),
             "label_by_lang": o.get("label_by_lang") or {}} for o in (options or [])][:4]
    q = question_by_lang.get(lang) or question_by_lang.get("en") or ""
    return _sse("ask", {"question": q, "question_by_lang": question_by_lang, "options": opts, "language": lang,
                        "slot": slot, "kind": kind, "asked": asked, "max": _ds.MAX_CLARIFIERS, "hint": _ds.HINT[lang]})


def _is_synthetic(conn: psycopg.Connection, bid: int) -> bool:
    """Only a made-up business may be sent to the hosted Lyzr agents: what an owner types never leaves the machine."""
    try:
        row = conn.execute("SELECT is_synthetic FROM businesses WHERE id=%s", (bid,)).fetchone()
        return bool(row and row[0])
    except Exception:
        conn.rollback()
        return False


def _resolve_pending(sid: str, text: str, text_en: str) -> Optional[dict]:
    """If this turn answers the question that is waiting for an answer, the resumed request: {intent, slots, kind, text_en,
    asked, orch_target}. Otherwise None, and the waiting question is dropped (a new topic)."""
    from .agents import doc_slots as _ds
    from .agents import intent_slots as _is
    st = _pending_get(sid)
    if not st:
        return None
    if st.get("orch"):
        label = next((o["label"] for o in st["orch"]["options"] if _ds._norm(text) in (_ds._norm(o["label"]), _ds._norm(o["id"]))), None)
        if label is None:
            _PENDING.pop(sid, None)
            return None
        _PENDING.pop(sid, None)
        return {"intent": _orch_intent(st["orch"]["target"]), "slots": st.get("slots", {}), "kind": None,
                "text_en": f"{st['text_en']} ({label})", "asked": st.get("asked", 0), "orch": True}
    m = _ds.manifest(st["kind"])
    if m is None:
        _PENDING.pop(sid, None)
        return None
    chosen = _ds.match_option(m, st["slot"], text) or _ds.match_option(m, st["slot"], text_en)
    if chosen is None:  # typed an answer in their own words: read it the same way a first message is read
        guess = _ds.normalise(m, {k: v for k, v in _is.regex_slots(text_en or text, st["intent"]).items() if k == st["slot"]})
        chosen = guess.get(st["slot"])
    if chosen is None:
        _PENDING.pop(sid, None)
        return None
    return {"intent": st["intent"], "slots": {**st["slots"], st["slot"]: chosen}, "kind": st["kind"],
            "text_en": st["text_en"], "asked": st["asked"], "orch": False}


def _orch_intent(target: str) -> str:
    from .agents import lyzr_orchestrator as _lo
    return _lo.HANDLERS.get(target, "unknown")


def _classify_slots(text_en: str, text: str, lang: str) -> dict:
    """Intent and slots for this turn. The English text first (the live path translates before it gets here); if that tells
    nothing and the owner's own words differ, those are tried too."""
    from .agents import intent_slots as _is
    info = _is.classify_and_extract(text_en, lang)
    if info["intent"] == "unknown" and text and text != text_en:
        alt = _is.classify_and_extract(text, lang)
        if alt["intent"] != "unknown":
            return alt
    return info


def _orchestrate(conn: psycopg.Connection, bid: int, text_en: str, info: dict, open_questions: int) -> Optional[dict]:
    """The hosted Orchestrator's decision for a message nothing else could settle, or None: switched off, no agent yet,
    a real (non-sample) business, a service error, or an answer that failed the schema check."""
    from .agents import lyzr_orchestrator as _lo
    if not _lo.enabled() or not _is_synthetic(conn, bid):
        return None
    return _lo.decide(text_en, info["intent"], info["slots"], open_questions)


def _flow_kind(intent: str, text_en: str, conn: psycopg.Connection, bid: int):
    """(document kind, planned request or None) when this intent builds a document straight away, else (None, None)."""
    from .agents import doc_slots as _ds
    if intent in ("receivables", "compliance_check") and not _ds.FILE_WORDS.search(text_en or ""):
        return None, None     # "who owes me money" is a question with a typed answer, not a request for a file
    if intent == "document":
        plan = _doc_agent(conn, bid).plan(text_en[:600])
        if isinstance(plan, _Clarify):
            return None, None  # the existing "which document?" reply handles it
        return plan.kind, plan
    return _ds.INTENT_KIND.get(intent), None


def _doc_flow(intent: str, slots: dict, text_en: str, lang: str, conn: psycopg.Connection, bid: int, trace: Trace,
              munim_id: Optional[str], asked: int = 0):
    """Ask what is missing (at most twice), then build the document. Returns the text to speak, or None when this request is
    not a document-with-slots request (the caller then takes the older path). Yields SSE events."""
    from .agents import doc_slots as _ds
    from .agents import doc_skills as _sk
    sid = (munim_id or "")[:64]
    kind, plan = _flow_kind(intent, text_en, conn, bid)
    m = _ds.manifest(kind) if kind else None
    if m is None:
        return None
    ctx_extra = dict(plan.context) if plan is not None else {}
    alias = {"period": "month", "bank": "bank", "scheme": "scheme"}
    slots = _ds.normalise(m, slots)
    missing = [s for s in _ds.missing_required(m, slots) if alias.get(s) not in ctx_extra]
    trace.emit("router", "route", {"intent": intent, "doc_kind": kind, "slots": list(slots), "missing": missing, "asked": asked})
    if missing and asked < _ds.MAX_CLARIFIERS:
        pay = _ds.ask_payload(m, missing[0], lang)
        if len(pay["options"]) >= 2:
            _pending_set(sid, {"kind": kind, "intent": intent, "slots": slots, "slot": missing[0], "asked": asked + 1,
                               "text_en": text_en, "lang": lang})
            trace.emit("router", "message_out", {"ask": missing[0], "options": [o["id"] for o in pay["options"]], "language": lang})
            yield _ask_event(pay["question_by_lang"], pay["options"], lang=lang, slot=missing[0], kind=kind, asked=asked + 1)
            return pay["question_by_lang"].get(lang) or pay["question_by_lang"]["en"]
    _PENDING.pop(sid, None)
    assumed: list[str] = []
    if missing:
        slots, assumed = _ds.apply_defaults(m, slots)
    note_en = _ds.proceed_line(m, assumed, slots, "en") if assumed else ""
    if kind == "bank_ready_pack":      # the sealed bank file keeps its own builder; the assumption is stated in the reply
        return (yield from _special("dossier", text_en, bid, conn, trace, lang, munim_id, note=note_en))
    skill = _sk.load(kind)
    ctx = _ds.to_context(kind, m, slots, allowed=set(skill.context_keys) | {"language"})
    ctx = {**ctx_extra, **ctx} if plan is not None else ctx
    if assumed:
        ctx["assumed"] = {"lang": lang, "en": _ds.assumed_notes(m, assumed, slots, "en"), "local": _ds.assumed_notes(m, assumed, slots, lang)}
    yield _sse("stage", {"id": "document", "label": "Preparing your document"})
    body = {"kind": kind, "context": ctx, "language": lang}
    if plan is not None:
        body.update({"fmt": plan.fmt, "sections": plan.custom_sections})
    res = yield from _run_with_agent_events(lambda: _doc_generate(conn, bid, body, trace), trace)
    file_ev, after = None, []
    if "url" in res:
        msg = res["echo"] + ". It is a draft."
        if res["flags"] or res["review_required"]:
            msg += " Please read the 'Needs your review' list at the end before you share it."
        file_ev = {"url": res["url"], "name": res["name"]}
        after = [_sse("card", {"kind": "document", "data": {k: res[k] for k in ("doc_id", "kind", "fmt", "status", "review_required", "flags")}})]
    else:
        msg = res.get("error") or (res.get("clarify") or {}).get("message") or "I could not prepare that document."
    try:
        text = localize_reply(_bhashini, msg, lang)
    except Exception:
        text = msg
    if assumed and file_ev:
        text = f"{text}\n\n{_ds.proceed_line(m, assumed, slots, lang)}"
        msg = f"{msg}\n\n{note_en}"
    trace.emit("router", "message_out", {"reply": text[:300], "language": lang})
    yield _sse("reply", {"text": text, "text_en": msg, "language": lang})
    if file_ev:
        yield _sse("file", file_ev)
    for ev in after:
        yield ev
    return text


def _chat_stream(kind: str, payload, lang: str, speak: bool, munim_id: Optional[str]):
    """One live turn as a stream of events: each pipeline stage is announced the
    moment it starts, the reply arrives as soon as it is ready, and spoken audio
    follows clip by clip so playback begins before synthesis finishes."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        trace.emit("router", "message_in", {"type": kind, "from": "web", "language": lang})
        yield _sse("start", {"trace_id": str(trace.trace_id)})
        if kind == "audio":
            if _bhashini is None:
                yield _sse("fail", {"message": "Voice is not configured on the server."}); return
            yield _sse("stage", {"id": "hearing", "label": "Listening to your recording"})
            try:
                text = None
                if lang == "en":  # the local voice service handles English; Bhashini is the fallback
                    try:  # Whisper decodes the raw recording itself; skip the ffmpeg round trip
                        text = _stt.transcribe(payload, "en")
                    except Exception:
                        pass
                if not text:
                    text = _bhashini.speech_to_text(_to_wav(payload), language=lang)  # type: ignore[arg-type]
            except Exception as exc:
                trace.emit("router", "error", {"stage": "asr", "error": str(exc)})
                yield _sse("fail", {"message": "I couldn't make out that recording. Please try again, closer to the mic."}); return
            trace.emit("router", "tool_result", {"transcript": text[:200]}, tool_name="bhashini.asr")
            if not text.strip():
                yield _sse("fail", {"message": "I didn't catch anything. Please try again."}); return
            yield _sse("heard", {"text": text})
        else:
            text = payload
        if lang == "auto":
            lang = detect_language(text)
        text_en = text
        if lang != "en":
            yield _sse("stage", {"id": "understanding", "label": "Translating to English"})
            try:
                text_en = to_english(_bhashini, text, lang)
            except Exception as exc:
                trace.emit("router", "error", {"stage": "translate_in", "error": str(exc)})
                text_en, lang = text, "en"
            trace.emit("router", "tool_result", {"language": lang, "understood": text_en[:200]}, tool_name="bhashini.translate")
        yield _sse("understood", {"text": text_en, "language": lang})
        send_seed("question", text_en, lang)
        sid = (munim_id or "")[:64]
        slots: dict = {}
        asked = 0
        resumed = _resolve_pending(sid, text, text_en) if _direct_docs_on() else None
        if resumed:                       # this turn answers the question the owner was just asked
            intent, slots, asked, text_en = resumed["intent"], resumed["slots"], resumed["asked"], resumed["text_en"]
        else:
            _PENDING.pop(sid, None)
            info = _classify_slots(text_en, text, lang)
            intent, slots = info["intent"], info["slots"]
            # hard block: prompt-injection and SQL/code tokens never reach any agent, never cost a Lyzr call
            from .agents import scope_guard as _sg
            hard = _sg.hard_block(text or text_en, lang)
            if hard is None and text_en and text_en != text:
                hard = _sg.hard_block(text_en, lang)
            if hard is not None:
                trace.emit("router", "route", {"scope_guard": hard["kind"], "intent": intent})
                yield _sse("reply", {"text": hard["text"], "text_en": hard["text"], "language": lang})
                yield _sse("done", {}); return
            decision = _orchestrate(conn, bid, text_en, info, 0) if info["confidence"] < 0.6 else None
            if decision and decision["action"] == "ask":
                opts = [{"id": o["id"], "label_by_lang": {"en": o["label"], "hi": o["label"], "kn": o["label"]}} for o in decision["options"]]
                _pending_set(sid, {"orch": {"target": decision["target"], "options": decision["options"]}, "slots": slots,
                                   "asked": 1, "text_en": text_en, "lang": lang})
                yield _ask_event({"en": decision["text"], "hi": decision["text"], "kn": decision["text"]}, opts,
                                 lang=lang, slot="orchestrator", kind=decision["target"], asked=1)
                yield _sse("done", {}); return
            if decision and decision["action"] == "reply":
                yield _sse("reply", {"text": decision["text"], "text_en": decision["text"], "language": lang})
                yield _sse("done", {}); return
            if decision and decision["action"] == "delegate":
                intent = _orch_intent(decision["target"])
            # soft redirect: nothing matched, Orchestrator did not help either, and the message has no business word
            if intent in ("unknown", "", None) and not decision:
                from .agents import scope_guard as _sg
                soft = _sg.soft_block(text or text_en, lang)
                if soft is None and text_en and text_en != text:
                    soft = _sg.soft_block(text_en, lang)
                if soft is not None:
                    trace.emit("router", "route", {"scope_guard": soft["kind"], "intent": intent})
                    yield _sse("reply", {"text": soft["text"], "text_en": soft["text"], "language": lang})
                    yield _sse("done", {}); return
        trace.emit("router", "route", {"intent": intent, "slots": sorted(slots), "resumed": bool(resumed)})
        if _direct_docs_on() and intent in _DOC_FLOW_INTENTS:
            spoken = yield from _doc_flow(intent, slots, text_en, lang, conn, bid, trace, munim_id, asked)
            if spoken is not None:
                if speak and lang in ("hi", "kn") and spoken:
                    yield _sse("stage", {"id": "speaking", "label": "Preparing the voice"})
                    try:
                        for i, clip in enumerate(iter_clips(_bhashini, spoken, lang)):
                            yield _sse("clip", {"i": i, "b64": clip})
                    except Exception as exc:
                        trace.emit("router", "error", {"stage": "tts", "error": str(exc)})
                yield _sse("done", {}); return
        if intent in ("dossier", "application", "dpr", "document", "export", "fit", "readiness") \
                and not _lyzr_readiness(intent, conn, bid):
            spoken = yield from _special(intent, text_en, bid, conn, trace, lang, munim_id)
            if speak and lang in ("hi", "kn") and spoken:
                yield _sse("stage", {"id": "speaking", "label": "Preparing the voice"})
                try:
                    for i, clip in enumerate(iter_clips(_bhashini, spoken, lang)):
                        yield _sse("clip", {"i": i, "b64": clip})
                except Exception as exc:
                    trace.emit("router", "error", {"stage": "tts", "error": str(exc)})
            yield _sse("done", {}); return
        yield _sse("stage", {"id": "thinking", "label": "Checking the official rules"})
        reply_en = yield from _run_with_agent_events(lambda: _handle_question(text_en, bid, conn, trace, intent, slots), trace)
        _memory.record_turn(conn, bid, text_en, reply_en, intent, lang)
        try:
            _notes.add(conn, bid, text_en)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            print(f"[notes] not saved: {exc!r}", file=sys.stderr)
        reply = reply_en
        if lang != "en":
            yield _sse("stage", {"id": "translating", "label": "Writing the reply in your language"})
            try:
                reply = localize_reply(_bhashini, reply_en, lang)
            except Exception as exc:
                trace.emit("router", "error", {"stage": "translate_out", "error": str(exc)})
                reply, lang = reply_en, "en"
        tcheck = None
        if lang != "en":
            tcheck = yield from _run_with_agent_events(lambda: _translation_check(reply_en, reply, trace), trace)
        trace.emit("router", "message_out", {"reply": reply[:300], "language": lang})
        _LAST[(munim_id or "")[:64]] = {"q": text, "reply": reply, "reply_en": reply_en, "lang": lang}
        yield _sse("reply", {"text": reply, "text_en": reply_en, "language": lang,
                             "citations": getattr(trace, "citations", []),
                             "verified": getattr(trace, "verified", None),
                             "translation_check": tcheck})
        if speak and lang in ("hi", "kn"):
            yield _sse("stage", {"id": "speaking", "label": "Preparing the voice"})
            try:
                for i, clip in enumerate(iter_clips(_bhashini, reply, lang)):
                    yield _sse("clip", {"i": i, "b64": clip})
            except Exception as exc:
                trace.emit("router", "error", {"stage": "tts", "error": str(exc)})
        yield _sse("done", {})
    except Exception as exc:  # never leave the browser waiting on a dead stream
        yield _sse("fail", {"message": "Something went wrong on my side. Please try again.", "detail": str(exc)[:200]})
    finally:
        _put(conn)


@app.post("/sim/chat")
async def sim_chat(
    text: str = Form(""), language: str = Form("auto"), speak: str = Form("1"),
    file: Optional[UploadFile] = File(None), x_munim_id: Optional[str] = Header(None),
):
    audio = await _read_capped(file) if file is not None else None
    if audio:
        gen = _chat_stream("audio", audio, language, speak == "1", x_munim_id)
    else:
        if not text.strip():
            return {"error": "empty"}
        gen = _chat_stream("text", text.strip(), language, speak == "1", x_munim_id)
    return StreamingResponse(gen, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/sim/documents")
def sim_documents(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return {"documents": docstore.list_docs(conn, bid),
                "banks": BANKS, "schemes": SCHEMES}
    finally:
        _put(conn)


@app.post("/sim/documents/{doc_id}/include")
def sim_doc_include(doc_id: int, body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        docstore.set_include(conn, bid, doc_id, bool(body.get("include")))
        return {"ok": True}
    finally:
        _put(conn)


@app.post("/sim/dossier")
def sim_dossier(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        pdf = _proof.seal_pdf(conn, bid, DossierAgent(conn, _llm).build(bid, trace=trace), "bank_file")
        pdf, pp = _issue(conn, bid, pdf, "pdf", "bank_file", "Bank file")
        return {"url": f"/sim/file/{_stash(pdf, 'SaralcreditAI-bank-file.pdf', 'application/pdf')}",
                "name": "SaralcreditAI-bank-file.pdf", "verify": _latest_verify(conn, bid), "passport": pp}
    finally:
        _put(conn)


@app.post("/sim/application")
def sim_application(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    try:
        req = AppRequest(
            bank=str(body.get("bank") or "Other bank")[:80], scheme=str(body.get("scheme") or "Other")[:80],
            amount_rupees=max(1000, int(float(body.get("amount") or 0))), purpose=str(body.get("purpose") or "").strip()[:400],
            tenure_months=max(6, min(120, int(body.get("tenure") or 36))),
            phone=str(body.get("phone") or "")[:20], address=str(body.get("address") or "")[:200])
    except (TypeError, ValueError):
        return {"error": "Enter the amount as a number."}
    if not req.purpose:
        return {"error": "Say what the loan is for."}
    lang = body.get("language", "en")
    tr = (lambda x: _bhashini.translate(x, "en", lang)) if (_bhashini and lang in ("hi", "kn")) else None
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        pdf = _proof.seal_pdf(conn, bid, ApplicationAgent(conn, _llm, tr).build(bid, req, trace=trace), "application")
        name = "SaralcreditAI-loan-application.pdf"
        pdf, pp = _issue(conn, bid, pdf, "pdf", "loan_application", "Loan application")
        return {"url": f"/sim/file/{_stash(pdf, name, 'application/pdf')}", "name": name,
                "verify": _latest_verify(conn, bid), "passport": pp}
    finally:
        _put(conn)


def _opt_int(v, lo: int = 0, hi: int = 10**10) -> Optional[int]:
    if v in (None, ""):
        return None
    return max(lo, min(hi, int(float(v))))


def _opt_float(v, lo: float = 0.0, hi: float = 100.0) -> Optional[float]:
    if v in (None, ""):
        return None
    return max(lo, min(hi, float(v)))


@app.post("/sim/dpr")
def sim_dpr(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    try:
        req = DprRequest(
            scheme=str(body.get("scheme") or "PMEGP")[:80], activity=str(body.get("activity") or "").strip().lower()[:20],
            project_cost_rupees=_opt_int(body.get("project_cost")), own_contribution_rupees=_opt_int(body.get("own_contribution")),
            loan_amount_rupees=_opt_int(body.get("loan_amount")), employees=_opt_int(body.get("employees"), 0, 100000),
            tenure_months=_opt_int(body.get("tenure"), 6, 120) or 60, interest_rate_pct=_opt_float(body.get("interest_rate")),
            product_or_service=str(body.get("product") or "").strip()[:200], growth_pct=_opt_float(body.get("growth_pct"), -50.0, 100.0) or 0.0)
    except (TypeError, ValueError):
        return {"error": "Enter amounts, employees and rates as numbers."}
    lang = body.get("language", "en")
    tr = (lambda x: _bhashini.translate(x, "en", lang)) if (_bhashini and lang in ("hi", "kn")) else None
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        agent = DprAgent(conn, _llm, tr)
        pdf = agent.build(bid, req, trace=trace)
        name = "SaralcreditAI-project-report.pdf"
        pdf, pp = _issue(conn, bid, pdf, "pdf", "dpr", "Detailed project report")
        return {"url": f"/sim/file/{_stash(pdf, name, 'application/pdf')}", "name": name,
                "still_needed": agent.missing(bid, req), "draft": True, "passport": pp}
    finally:
        _put(conn)


def _doc_agent(conn: psycopg.Connection, bid: Optional[int] = None) -> _DocAgent:
    from .agents.lyzr_docwriter import writer_for
    tr = (lambda text, lang: _bhashini.translate(text, "en", lang)) if _bhashini else None
    return _DocAgent(conn, _llm, tr, summary_llm=writer_for(conn, bid, _llm))      # Lyzr words the summary only for made-up businesses, when LYZR_DOCS=1


def _doc_payload(g: _GeneratedDoc) -> dict:
    return {"url": f"/sim/file/{_stash(g.data, g.filename, g.mime)}", "name": g.filename, "doc_id": g.doc_id, "kind": g.kind,
            "fmt": g.fmt, "status": g.status, "review_required": g.review_required, "flags": g.flags,
            "metrics": g.metrics, "echo": g.echo, "passport": g.security}


def _doc_generate(conn: psycopg.Connection, bid: int, body: dict, trace: Trace) -> dict:
    """One request to the DocAgent: free text (planned in code) or an explicit kind. Never raises to the caller."""
    agent = _doc_agent(conn, bid)
    kind, context, fmt = body.get("kind"), dict(body.get("context") or {}), str(body.get("fmt") or "pdf")
    sections = list(body.get("sections") or [])
    if not kind:
        plan = agent.plan(str(body.get("text") or "")[:600])
        if isinstance(plan, _Clarify):
            return {"clarify": {"message": plan.message, "options": [{"kind": k, "title": t} for k, t in zip(plan.kinds, plan.options)]}}
        kind, fmt, sections = plan.kind, plan.fmt, plan.custom_sections
        context = {**plan.context, **context}
    if body.get("language") in ("en", "hi", "kn"):
        context.setdefault("language", body["language"])     # the chat language is a default; "in Hindi" in the request wins
    try:
        return _doc_payload(agent.generate(bid, kind, context, fmt, custom_sections=sections or None, trace=trace))
    except ValueError as exc:
        return {"error": str(exc)}


@app.get("/sim/docgen/kinds")
def sim_docgen_kinds(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        return {"kinds": _doc_agent(conn).kinds()}
    finally:
        _put(conn)


@app.post("/sim/docgen")
def sim_docgen(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        return _doc_generate(conn, bid, body, trace)
    finally:
        _put(conn)


@app.get("/sim/docgen/list")
def sim_docgen_list(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return {"documents": [{**{k: d[k] for k in ("id", "kind", "fmt", "status", "rating", "created_at")},
                               "flags_count": len(d["flags"])} for d in _docgen_store.list_for(conn, bid)]}
    finally:
        _put(conn)


@app.post("/sim/docgen/{doc_id}/render")
def sim_docgen_render(doc_id: int, body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        try:
            return _doc_payload(_doc_agent(conn).render_stored(bid, doc_id, str(body.get("fmt") or "pdf")))
        except ValueError as exc:
            return {"error": str(exc)}
    finally:
        _put(conn)


@app.post("/sim/docgen/{doc_id}/review")
def sim_docgen_review(doc_id: int, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        try:
            return {"ok": True, "status": _doc_agent(conn).review(bid, doc_id)["status"]}
        except ValueError as exc:
            return {"error": str(exc)}
    finally:
        _put(conn)


@app.post("/sim/docgen/{doc_id}/feedback")
def sim_docgen_feedback(doc_id: int, body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        try:
            _doc_agent(conn).feedback(bid, doc_id, body.get("rating"), str(body.get("note") or ""))
            return {"ok": True}
        except ValueError as exc:
            return {"error": str(exc)}
    finally:
        _put(conn)


@app.post("/sim/docgen/{doc_id}/revoke")
def sim_docgen_revoke(doc_id: int, x_munim_id: Optional[str] = Header(None)) -> dict:
    """The owner withdraws a document: every file issued for it now verifies as withdrawn."""
    from .docgen import passport as _passport
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        if _docgen_store.get(conn, bid, doc_id) is None:
            return {"error": "no such document for this business"}
        return {"ok": True, "withdrawn_files": _passport.revoke(conn, bid, doc_id)}
    finally:
        _put(conn)


@app.get("/sim/receivables")
def sim_receivables(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        agent = _recv.ReceivablesAgent(conn)
        view = agent.assess(bid)
        out = _recv.to_dict(view)
        out["reply"] = _recv.reply_text(view)
        rows = conn.execute(
            "SELECT id, entry_date, amount_paise, counterparty, payment_status, due_date, settled_on "
            "FROM ledger_entries WHERE business_id=%s AND direction='in' AND needs_review=FALSE "
            "ORDER BY entry_date DESC, id DESC LIMIT 40", (bid,)).fetchall()
        out["recent_sales"] = [{"id": r[0], "date": r[1].isoformat(), "paise": r[2], "customer": r[3] or "Unnamed customer",
                                "status": r[4], "due_date": r[5].isoformat() if r[5] else None,
                                "settled_on": r[6].isoformat() if r[6] else None} for r in rows]
        return out
    finally:
        _put(conn)


@app.post("/sim/receivables/{entry_id}/payment")
def sim_receivable_mark(entry_id: int, body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        try:
            res = _recv.mark_payment(conn, bid, entry_id, str(body.get("status") or ""),
                                     due_date=body.get("due_date") or None, settled_on=body.get("settled_on") or None)
        except ValueError as exc:
            return {"error": str(exc)}
        return {"ok": True, **res}
    finally:
        _put(conn)


@app.get("/sim/compliance-check")
def sim_compliance_check(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        view = _cc.ComplianceCheckAgent(conn).assess(bid)
        out = _cc.to_dict(view)
        out["reply"] = _cc.reply_text(view)
        return out
    finally:
        _put(conn)


@app.post("/sim/export")
def sim_export(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    fmt = "png" if body.get("fmt") == "png" else "pdf"
    fn = _export.reply_png if fmt == "png" else _export.reply_pdf
    q, r, ren = str(body.get("question", ""))[:600], str(body.get("reply", ""))[:6000], str(body.get("reply_en", ""))[:6000]
    data = fn(q, r, ren, str(body.get("language", "en")))
    name = f"SaralcreditAI-answer.{fmt}"
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        data, pp = _issue(conn, bid, data, fmt, "answer", "Saved answer", "\n".join((q, r, ren)))
    finally:
        _put(conn)
    return {"url": f"/sim/file/{_stash(data, name, 'image/png' if fmt == 'png' else 'application/pdf')}", "name": name, "passport": pp}


@app.get("/sim/fit")
def sim_fit_get(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
        fields = [{"key": k, "label": lbl, "type": t, "options": [{"value": v, "label": l} for v, l in opts]}
                  for k, lbl, t, opts in _fit.FIELDS]
        return {"attrs": attrs, "fields": fields,
                "results": [_fit.to_dict(f) for f in _fit.FitAgent(conn).evaluate(bid, attrs)] if attrs else []}
    finally:
        _put(conn)


@app.get("/sim/offer")
def sim_offer(x_munim_id: Optional[str] = Header(None)) -> dict:
    """The owner's outcome card: how much, which (collateral-free) scheme, the one
    blocker, and the next physical step. Composed in code from Fit + Credit + identity;
    consent-first, and it never promises a sanction."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        from .agents import offer as _offer
        return _offer.gather(conn, bid)
    finally:
        _put(conn)


@app.post("/sim/fit")
def sim_fit_save(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    allowed = {k: (t, {v for v, _ in opts}) for k, _, t, opts in _fit.FIELDS}
    attrs: dict = {}
    for k, v in (body.get("attrs") or {}).items():
        if k not in allowed or v in (None, ""):
            continue
        t, opts = allowed[k]
        if t == "number":
            try:
                attrs[k] = float(v)
            except (TypeError, ValueError):
                continue
        elif t == "bool":
            attrs[k] = v in (True, "true", "yes", 1)
        elif v in opts:
            attrs[k] = v
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        conn.execute("UPDATE businesses SET attrs=%s WHERE id=%s", (json.dumps(attrs), bid))
        conn.commit()
        fits = _fit.FitAgent(conn).evaluate(bid, attrs)
        return {"attrs": attrs, "results": [_fit.to_dict(f) for f in fits], "text": _fit.reply_text(fits)}
    finally:
        _put(conn)


@app.get("/sim/readiness")
def sim_readiness(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        text, data, act = _readiness_answer(conn, bid)
        return {"text": text, "data": data, "action": act}
    finally:
        _put(conn)



# ------------------------------------------------------------------ virtual CA
def _period(month: Optional[str]):
    from datetime import date as _d
    if month:
        y, m = (int(x) for x in month.split("-"))
        return _coord.month_bounds(y, m)
    return _coord.previous_month(_d.today())


@app.post("/sim/import")
def sim_import(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    """Bring books in. kind: tally (voucher XML) | csv (books) | gstr2b (supplier file). Read-only on the source."""
    kind, text = body.get("kind"), body.get("text", "")
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        if kind in ("tally", "csv"):
            try:
                entries, info = (_tally.parse_vouchers if kind == "tally" else _csvimport.parse_books)(text)
            except Exception:
                return {"error": "I could not read that file. Use a Tally voucher XML or the CSV template."}
            return {**info, **_cbase.save(conn, bid, entries)}
        if kind == "gstr2b":
            try:
                lines = _csvimport.parse_gstr2b(text)
            except (KeyError, ValueError) as exc:
                return {"error": f"I could not read that supplier file ({exc}). It needs the columns "
                                 "supplier_gstin, invoice_no, invoice_date, taxable, tax."}
            for g in lines:
                conn.execute(
                    "INSERT INTO gstr2b_lines (business_id, supplier_gstin, supplier_name, invoice_no, invoice_date, taxable_paise, tax_paise)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (business_id, supplier_gstin, invoice_no) DO NOTHING",
                    (bid, g["supplier_gstin"], g["supplier_name"], g["invoice_no"], g["invoice_date"], g["taxable_paise"], g["tax_paise"]))
            conn.commit()
            return {"gstr2b_lines": len(lines), "note": "synthetic supplier file; nothing was fetched from the GST portal"}
        return {"error": "kind must be tally, csv or gstr2b"}
    finally:
        _put(conn)


@app.post("/sim/close")
def sim_close(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    """Run the autonomous month-close: prepare, self-audit, verify, snapshot. Stops at ready_for_review."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        start, end = _period(body.get("month"))
        tid = _coord.ensure_task(conn, bid, start, end)
        _coord.reopen(conn, tid)
        analyse = body.get("analyse", True)
        status = _coord.run_task(conn, tid, Trace(business_id=bid), analyser=_analyser if analyse else None)
        if analyse and status["state"] in ("approved", "filed"):
            # a closed month is never reopened, but the owner may still ask for fresh insights
            _analyser(conn, bid, start, end, tid, Trace(business_id=bid))
        return _close_view(conn, bid, status, start, end)
    finally:
        _put(conn)



def _analyser(conn, bid, start, end, task_id, trace) -> None:
    """Math agent step for the month-close. Web benchmarks only when the owner has given a sector or activity."""
    attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
    sector = attrs.get("sector") or attrs.get("activity")
    second = _math_llm if os.environ.get("MATH_SECOND_OPINION") == "1" and _math_llm.health() else None
    _MathAgent(conn, _llm, _llm, second_llm=second).run(
        bid, (end.year, end.month), task_id=task_id, sector=sector, use_web=bool(sector), trace=trace)


@app.get("/sim/intelligence")
def sim_intelligence(x_munim_id: Optional[str] = Header(None)) -> dict:
    """Business Personal Intelligence: a unified profile + rule-derived recommendations.

    - `profile` is assembled from Credit, Readiness, memory, auditor findings, and new
      behavioural signals (customer concentration, repeat buyers, category mix, cadence,
      seasonality, structural breaks, Benford's Law). Nothing here calls an LLM.
    - `recommendations` are deterministic, each with a `reason`, `gain` (where applicable),
      and the `fires_on` signal that triggered it. Never makes a numerical claim beyond
      re-quoting a signal already in the profile.
    - Fairness: reads only ledger + agent output; the businesses table has no demographic
      column, so two businesses with identical ledgers get identical output regardless
      of name/language. See docs/agent_governance.md.
    """
    from .agents import profile as _profile, recommendations as _recs
    from .agents.bus import AgentBus
    from .agents import behaviour as _beh
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        bus = AgentBus(business_id=bid)
        try:
            for sig_name, sig_data in _beh.all_signals(conn, bid).items():
                bus.publish("behaviour", sig_name, sig_data)
        except Exception:
            pass
        prof = _profile.assemble(conn, bid, bus=bus)
        recs = _recs.suggest(conn, bid, prof)
        return {"profile": _profile.to_dict(prof), "recommendations": _recs.to_list(recs),
                "agent_signals": bus.all_signals()}
    finally:
        _put(conn)


@app.get("/sim/demand")
def sim_demand(x_munim_id: Optional[str] = Header(None)) -> dict:
    """Market-demand trend (pattern recognition): the owner's own product-demand pattern read from the
    ledger series, beside the sector's grounded market-demand facts. Read-only, no web fetch here, no
    LLM; the month-close Math agent refreshes the stored sector facts. Context only — never a loan figure."""
    from .analytics import demand as _dem
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
        sector = attrs.get("sector") or attrs.get("activity")
        internal = _dem.classify(*_dem.load(conn, bid, date.today()))
        growth = _dem.market_growth_facts(conn, sector)
        return _dem.reading(internal, growth)
    finally:
        _put(conn)


@app.get("/sim/report/intelligence")
def sim_report_intelligence(x_munim_id: Optional[str] = Header(None)):
    """Download the consulting-grade Intelligence Report as a PDF."""
    from .reports import intelligence as _intel_report
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        trace = Trace(business_id=bid); trace.attach_db(conn)
        pdf, pp = _issue(conn, bid, _intel_report.build(conn, bid, trace=trace), "pdf", "intelligence_report", "Business intelligence report")
        tok = _stash(pdf, "SaralcreditAI-Intelligence-Report.pdf", "application/pdf")
        return {"url": f"/sim/file/{tok}", "name": "SaralcreditAI-Intelligence-Report.pdf", "passport": pp}
    finally:
        _put(conn)


@app.get("/sim/report/dossier")
def sim_report_dossier(x_munim_id: Optional[str] = Header(None)):
    """Download the consulting-grade Bank Dossier as a PDF."""
    from .reports import dossier_pro as _dossier_report
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        pdf, pp = _issue(conn, bid, _dossier_report.build(conn, _llm, bid, trace=trace), "pdf", "bank_dossier_pro", "Bank dossier")
        tok = _stash(pdf, "SaralcreditAI-Bank-Dossier-Pro.pdf", "application/pdf")
        return {"url": f"/sim/file/{tok}", "name": "SaralcreditAI-Bank-Dossier-Pro.pdf", "passport": pp}
    finally:
        _put(conn)


@app.get("/sim/insights")
def sim_insights(x_munim_id: Optional[str] = Header(None)) -> dict:
    """Latest insights and the formulas behind them (validated, descriptive, indicative or rejected, with reasons)."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        ins = [dict(title=r[0], body=r[1], facts=r[2], at=str(r[3]), notes=r[4]) for r in conn.execute(
            "SELECT title, body, numbers, created_at, notes FROM insights WHERE business_id=%s ORDER BY id DESC LIMIT 3", (bid,)).fetchall()]
        fs = [dict(name=r[0], expression=r[1], kind=r[2], status=r[3], unit=r[4], evidence=r[5], source=r[6]) for r in conn.execute(
            "SELECT name, expression, kind, status, unit, evidence, source FROM formulas WHERE business_id=%s ORDER BY id DESC LIMIT 20",
            (bid,)).fetchall()]
        return {"insights": ins, "formulas": fs, "math_model_up": _math_llm.health()}
    finally:
        _put(conn)


def _close_view(conn, bid, status, start, end) -> dict:
    findings = [dict(id=r[0], rule=r[1], severity=r[2], message=r[3], entry_ids=r[4], rule_ref=r[5], status=r[6]) for r in conn.execute(
        "SELECT id, rule, severity, message, entry_ids, rule_ref, status FROM findings WHERE task_id=%s ORDER BY "
        "CASE severity WHEN 'critical' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, id", (status["id"],)).fetchall()]
    snap = None
    if status.get("snapshot_id"):
        row = conn.execute("SELECT payload, sha256 FROM snapshots WHERE id=%s", (status["snapshot_id"],)).fetchone()
        snap = {"id": status["snapshot_id"], "sha256": row[1], "return": row[0]["return"]}
    ids = sorted({i for f in findings for i in (f["entry_ids"] or [])})
    entries = {}
    if ids:
        for r in conn.execute("SELECT id, entry_date, direction, amount_paise, counterparty, invoice_no, needs_review, category "
                              "FROM ledger_entries WHERE business_id=%s AND id = ANY(%s)", (bid, ids)).fetchall():
            entries[r[0]] = {"id": r[0], "date": str(r[1]), "direction": r[2], "amount": int(r[3]) / 100, "party": r[4],
                             "invoice_no": r[5], "review": r[6], "category": r[7]}
    approval = receipt = None
    if snap:
        a = conn.execute("SELECT id FROM approvals WHERE snapshot_id=%s ORDER BY id DESC LIMIT 1", (snap["id"],)).fetchone()
        if a:
            approval = a[0]
            f = conn.execute("SELECT receipt FROM filing_attempts WHERE approval_id=%s AND status='filed'", (a[0],)).fetchone()
            receipt = f[0] if f else None
    return {"task": status, "findings": findings, "snapshot": snap, "entries": entries, "approval_id": approval, "receipt": receipt,
            "autonomy": _gate.autonomy_enabled(conn, bid),
            "brief": _coord.consultant_brief(conn, bid, start, end),
            "note": "Draft for your review. Nothing is filed until you approve with a code."}


@app.post("/sim/code")
def sim_code(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        _gate._snapshot(conn, int(body["snapshot_id"]), bid)
        return {"code": _gate.issue_code(conn, int(body["snapshot_id"])),
                "note": "Sandbox: the code is shown here. A real portal would send it to your phone."}
    except _gate.GateError as e:
        return {"error": str(e)}
    finally:
        _put(conn)


@app.post("/sim/approve")
def sim_approve(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        aid = _gate.approve(conn, bid, int(body["snapshot_id"]), body.get("approver") or "owner", str(body.get("code", "")))
        return {"approval_id": aid}
    except _gate.GateError as e:
        conn.rollback()
        return {"error": str(e)}
    finally:
        _put(conn)


@app.post("/sim/file")
def sim_file(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    """File an approved return through the SANDBOX adapter. The receipt is labelled SIMULATED."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        return {"receipt": _gate.file_return(conn, bid, int(body["approval_id"]))}
    except _gate.GateError as e:
        conn.rollback()
        return {"error": str(e), "stale": isinstance(e, _gate.StaleApproval)}
    finally:
        _put(conn)


@app.post("/sim/autonomy")
def sim_autonomy(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        if "enabled" in body:
            _gate.set_autonomy(conn, bid, bool(body["enabled"]))
        return {"enabled": _gate.autonomy_enabled(conn, bid)}
    finally:
        _put(conn)


_CONSENT = "loan_eligibility_assessment"


@app.get("/sim/consent")
def sim_consent_get(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return {"on": bool(conn.execute("SELECT has_active_consent(%s,%s)", (bid, _CONSENT)).fetchone()[0])}
    finally:
        _put(conn)


@app.post("/sim/consent")
def sim_consent_set(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        conn.execute("UPDATE consents SET revoked_at=now() WHERE business_id=%s AND purpose=%s AND revoked_at IS NULL",
                     (bid, _CONSENT))
        if body.get("on"):
            conn.execute(
                "INSERT INTO consents (business_id, purpose, scope, expires_at, granted_via)"
                " VALUES (%s,%s,%s, now() + interval '90 days', 'web_click')", (bid, _CONSENT, ["ledger"]))
        conn.commit()
        return {"on": bool(body.get("on"))}
    finally:
        _put(conn)


from fastapi.responses import HTMLResponse


@app.get("/verify/d/{token}")
def verify_document_page(token: str) -> HTMLResponse:
    """Where a document's QR code leads. Shows no document content; see backend/docgen/passport.py."""
    from .docgen import passport as _passport
    conn = _get_conn()
    try:
        return HTMLResponse(_passport.render_page(_passport.verify(conn, token), token), headers=_PRIVATE_PAGE)
    finally:
        _put(conn)


@app.post("/verify/d/{token}/check")
async def verify_document_check(token: str, file: UploadFile = File(...)) -> HTMLResponse:
    data = await file.read(25_000_000)
    return await anyio.to_thread.run_sync(_verify_document_check_blocking, token, data)


def _verify_document_check_blocking(token: str, data: bytes) -> HTMLResponse:
    from .docgen import passport as _passport
    conn = _get_conn()
    try:
        return HTMLResponse(_passport.render_page(_passport.verify(conn, token), token, _passport.file_matches(conn, token, data)), headers=_PRIVATE_PAGE)
    finally:
        _put(conn)


@app.get("/verify/{token}")
def verify_page(token: str) -> HTMLResponse:
    conn = _get_conn()
    try:
        return HTMLResponse(_proof.render(_proof.verify(conn, token), token))
    finally:
        _put(conn)


@app.post("/verify/{token}/check")
async def verify_check(token: str, file: UploadFile = File(...)) -> HTMLResponse:
    data = await _read_capped(file)
    return await anyio.to_thread.run_sync(_verify_check_blocking, token, data)


def _verify_check_blocking(token: str, data: bytes) -> HTMLResponse:
    conn = _get_conn()
    try:
        return HTMLResponse(_proof.render(_proof.verify(conn, token), token, _proof.pdf_matches(conn, token, data)))
    finally:
        _put(conn)


@app.get("/sim/bank-links")
def sim_bank_links(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return {"links": _bank_view.list_links(conn, bid)}
    finally:
        _put(conn)


@app.post("/sim/bank-link")
def sim_bank_link(x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        summarise = None
        if os.environ.get("LYZR_CHAT") == "1":  # spends credits; demo business only
            from .agents import lyzr_bank
            summarise = lambda report: lyzr_bank.summarise(conn, bid, report, trace)
        return _bank_view.create_link(conn, bid, lambda: DossierAgent(conn, _llm).build(bid, trace=trace),
                                      summarise)
    except ValueError as exc:
        return {"error": str(exc)}
    finally:
        _put(conn)


@app.post("/sim/bank-link/{link_id}/revoke")
def sim_bank_link_revoke(link_id: int, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return {"revoked": _bank_view.revoke(conn, bid, link_id)}
    finally:
        _put(conn)


_PRIVATE_PAGE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}


def _open_bank_link(conn: psycopg.Connection, token: str, what: str, request: Request) -> Optional[dict]:
    return _bank_view.open_link(conn, token, what, request.client.host if request.client else "",
                                request.headers.get("user-agent", ""))


@app.get("/bank/{token}")
def bank_page(token: str, request: Request) -> HTMLResponse:
    conn = _get_conn()
    try:
        link = _open_bank_link(conn, token, "page", request)
        if not link:
            return HTMLResponse(_bank_view.render_gone(), status_code=404, headers=_PRIVATE_PAGE)
        seal = _proof.verify(conn, link["seal_token"])
        return HTMLResponse(_bank_view.render(link, token, seal), headers=_PRIVATE_PAGE)
    finally:
        _put(conn)


@app.get("/bank/{token}/file")
def bank_pdf(token: str, request: Request):
    conn = _get_conn()
    try:
        link = _open_bank_link(conn, token, "pdf", request)
        if not link:
            return HTMLResponse(_bank_view.render_gone(), status_code=404, headers=_PRIVATE_PAGE)
        return Response(content=link["pdf"], media_type="application/pdf", headers={
            **_PRIVATE_PAGE, "Content-Disposition": 'attachment; filename="SaralcreditAI-bank-file.pdf"'})
    finally:
        _put(conn)


_EXPLAIN_LIMIT = 20  # per business per day; each one spends Lyzr credits
_explained: dict[tuple[int, str], int] = {}


@app.post("/sim/guide/read")
def sim_guide_read(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        return _guide.read_page(conn, bid, _guide.clean_outline(body))
    finally:
        _put(conn)


@app.post("/sim/guide/explain")
def sim_guide_explain(body: dict, x_munim_id: Optional[str] = Header(None)) -> dict:
    outline = _guide.clean_outline(body)
    question = str(body.get("question") or "").strip()[:300]
    if not question:
        return {"error": "Type your question."}
    if not _guide.allowed_site(outline["url"]):
        return {"error": "I only help on government, scheme and bank sites."}
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id); conn.commit()
        trace = Trace(business_id=bid); trace.attach_db(conn)
        answer, by = None, ""
        key = (bid, f"{date.today()}")
        if os.environ.get("LYZR_CHAT") == "1" and _explained.get(key, 0) < _EXPLAIN_LIMIT:
            from .agents import lyzr_guide
            _explained[key] = _explained.get(key, 0) + 1
            answer, by = lyzr_guide.explain(conn, bid, outline, question, trace), "Lyzr"
        if not answer:
            try:
                about = " ".join([outline["title"], *outline["headings"][:3]])
                reply, claim = SchemeAgent(conn, _llm).answer(bid, f"{question} (page: {about})"[:600], trace=trace)
                if Verifier(conn).check(claim).passed:
                    answer, by = reply.text, "local model"
            except Exception as exc:
                trace.emit("guide", "error", {"error": repr(exc)[:300]})
        if not answer:
            return {"answer": "I don't have an official answer for that yet.", "by": ""}
        return {"answer": answer, "by": by}
    finally:
        _put(conn)


@app.get("/sim/file/{token}")
def sim_file(token: str):
    item = _FILES.get(token)
    if not item:
        return JSONResponse({"error": "This file has expired. Create it again."}, status_code=404)
    data, name, mime = item
    return Response(content=data, media_type=mime,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/sim/trace/{trace_id}")
def sim_trace(trace_id: str) -> JSONResponse:
    """Return a trace as JSON so the UI can show the glass box."""
    from .trace import TRACE_DIR
    import json as _json
    path = TRACE_DIR / f"{trace_id}.jsonl"
    if not path.exists():
        return JSONResponse({"events": []})
    events = [_json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return JSONResponse({"events": events})

# ------------------------------------------------------------------ voice: free local Whisper
@app.post("/sim/stt")
async def sim_stt(file: UploadFile = File(...), language: str = Form("en")) -> dict:
    """Speech to text only (no answer). English uses local Whisper; Hindi and Kannada use Bhashini.
    Falls back to Bhashini if Whisper is down, so dictation keeps working. Blocking
    transcription runs in a worker thread so it never stalls the event loop."""
    audio = await _read_capped(file)
    return await anyio.to_thread.run_sync(_sim_stt_blocking, audio, language)


def _sim_stt_blocking(audio: bytes, language: str) -> dict:
    if not audio:
        return {"text": "", "engine": None, "error": "empty audio"}
    if language == "en":
        try:  # Whisper decodes the raw recording itself; skip the ffmpeg round trip
            text = _stt.transcribe(audio, "en")
        except Exception:
            text = None
        if text:
            return {"text": text, "engine": "whisper"}
    if _bhashini is None:
        return {"text": "", "engine": None, "error": "no speech engine available"}
    try:
        return {"text": _bhashini.speech_to_text(_to_wav(audio), language=language), "engine": "bhashini"}  # type: ignore[arg-type]
    except Exception as exc:
        return {"text": "", "engine": None, "error": str(exc)[:200]}


# ------------------------------------------------------------------ data for the new screens
@app.get("/sim/series")
def sim_series(months: int = 12, x_munim_id: Optional[str] = Header(None)) -> dict:
    """Monthly figures for sparklines. Rupees as plain numbers; margin as a percentage."""
    from datetime import date as _d
    from .analytics import series as _S
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        today = _d.today()
        ms, s = _S.load(conn, bid, (today.year, today.month), max(2, min(24, months)))
        sales, buys = s["sales"].tolist(), s["purchases"].tolist()
        margin = [None if sa <= 0 else round(100 * (sa - bu) / sa, 1) for sa, bu in zip(sales, buys)]
        return {"months": ["%d-%02d" % m for m in ms], "sales": sales, "purchases": buys, "gross_profit": s["gross_profit"].tolist(),
                "margin_pct": margin}
    finally:
        _put(conn)


@app.get("/sim/close/last")
def sim_close_last(x_munim_id: Optional[str] = Header(None)) -> dict:
    """The most recent month-close for this business, so the screen survives a reload."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        row = conn.execute("SELECT id, period_start, period_end FROM tasks WHERE business_id=%s AND kind='month_close' "
                           "ORDER BY id DESC LIMIT 1", (bid,)).fetchone()
        if not row:
            return {"task": None, "autonomy": _gate.autonomy_enabled(conn, bid)}
        status = _coord.task_status(conn, row[0])
        out = _close_view(conn, bid, status, row[1], row[2])
        out["autonomy"] = _gate.autonomy_enabled(conn, bid)
        return out
    finally:
        _put(conn)


@app.post("/sim/entries/{entry_id}/confirm")
def sim_entry_confirm(entry_id: int, x_munim_id: Optional[str] = Header(None)) -> dict:
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        n = conn.execute("UPDATE ledger_entries SET needs_review=FALSE WHERE id=%s AND business_id=%s", (entry_id, bid)).rowcount
        conn.commit()
        Trace(business_id=bid).emit("ui", "tool_call", {"entry": entry_id, "changed": n}, tool_name="entry.confirm")
        return {"ok": bool(n)}
    finally:
        _put(conn)


@app.delete("/sim/entries/{entry_id}")
def sim_entry_delete(entry_id: int, x_munim_id: Optional[str] = Header(None)) -> dict:
    """Remove one ledger entry (for example a duplicate invoice). Recorded in the trace."""
    conn = _get_conn()
    try:
        bid = _sim_business(conn, x_munim_id)
        row = conn.execute("SELECT entry_date, direction, amount_paise, category, counterparty, invoice_no FROM ledger_entries "
                           "WHERE id=%s AND business_id=%s", (entry_id, bid)).fetchone()
        if not row:
            return {"ok": False}
        conn.execute("DELETE FROM ledger_entries WHERE id=%s AND business_id=%s", (entry_id, bid))
        conn.commit()
        Trace(business_id=bid).emit("ui", "tool_call", {"entry": entry_id, "removed": [str(x) for x in row]}, tool_name="entry.delete")
        return {"ok": True}
    finally:
        _put(conn)


@app.get("/sim/template.csv")
def sim_template() -> PlainTextResponse:
    text = ("date,type,party,gstin,invoice_no,amount,gst_rate\n"
            "2026-10-03,sale,Anita Tailors,29AAAAA0000A1Z5,S1,11800,18\n"
            "2026-10-05,purchase,Mysore Silk,29CCCCC2222C1Z5,P1,5900,18\n")
    return PlainTextResponse(text, headers={"Content-Disposition": 'attachment; filename="books-template.csv"'})



@app.get("/sim/facts")
def sim_facts() -> dict:
    """Live proof numbers for the first screen. Read-only; nothing about any business."""
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT count(*), count(DISTINCT scheme_code) FROM scheme_clauses WHERE superseded_at IS NULL").fetchone()
        return {"clauses": int(row[0]), "schemes": int(row[1]), "languages": 3, "public": _public_guard.enabled()}
    finally:
        _put(conn)


from fastapi.staticfiles import StaticFiles
app.mount("/ui", StaticFiles(directory=str(Path(__file__).parent.parent / "sim_ui"), html=True), name="ui")
# The redesigned front end is served beside the current one. /ui stays the default until it is approved.
_UI2 = Path(__file__).parent.parent / "sim_ui_v2"
if _UI2.is_dir():
    app.mount("/ui2", StaticFiles(directory=str(_UI2), html=True), name="ui2")
# Role gate (owner vs bank) and the bank marketplace window. Both are new, additive
# static mounts; the marketplace lives at /market so it never collides with the
# existing /bank/{token} sealed-link route.
_ENTRY = Path(__file__).parent.parent / "sim_ui_entry"
if _ENTRY.is_dir():
    app.mount("/start", StaticFiles(directory=str(_ENTRY), html=True), name="entry")
_MARKET = Path(__file__).parent.parent / "sim_ui_bank"
if _MARKET.is_dir():
    app.mount("/market", StaticFiles(directory=str(_MARKET), html=True), name="market")
_accounts_api.install(app, POOL, lambda: _ledger, _read_capped)
app.add_middleware(_accounts_api.SessionMiddleware, pool=POOL)  # added before public_guard, so it runs inside it
if _public_guard.enabled():  # reachable from the internet: closed routes, per-visitor sample business, rate limits
    _public_guard.install(app)


@app.get("/sim/")
def sim_root() -> FileResponse:
    """The simulator UI itself."""
    ui = Path(__file__).parent.parent / "sim_ui" / "index.html"
    return FileResponse(ui)


@app.get("/")
def sim_redirect() -> FileResponse:
    """The front door: the role gate (business owner vs bank). Falls back to the
    owner simulator if the gate is not present."""
    entry = Path(__file__).parent.parent / "sim_ui_entry" / "index.html"
    if entry.is_file():
        return FileResponse(entry)
    return sim_root()


@app.post("/bankapi/note")
def bank_note(file: dict) -> dict:
    """Bank graph: turn one consented, sealed file into a lender's note.

    Deterministic and stateless — the `file` is the marketplace record posted by
    the bank window. No DB or model call, so it is safe on the public demo path
    (it lives outside /sim, so it needs no browser id)."""
    return _bank_market.lender_note(file or {})


@app.post("/bankapi/assurance")
def bank_assurance(file: dict) -> dict:
    """Trust layer: run the inspectors over a file and return the assurance result
    (per-claim proof table, grade, blockers/caveats, and the Certificate of
    Assurance when it is ready to seal). Deterministic and stateless; used by the
    owner window before sealing and by the bank window after unlocking.

    The certificate is Ed25519-signed by the issuer key so a bank can verify,
    offline, that SaralcreditAI minted it (see /certapi/verify).

    Figures posted by a browser cannot be trusted, so only the registered made-up
    sample files are signed. Anything else comes back as an unsigned preview."""
    file = file or {}
    sample = _sample_files.is_registered(file)
    result = _assurance.assure(file, signer=_attestation.default_signer() if sample else None)
    if result["certificate"]:
        result["certificate"]["sample" if sample else "preview"] = True
    return result


@app.get("/certapi/issuer")
def cert_issuer() -> dict:
    """Issuer public key + fingerprint, so a bank can pin SaralcreditAI's key and
    verify certificates offline without trusting this server at request time."""
    return _attestation.public_key()


@app.post("/certapi/verify")
def cert_verify(payload: dict) -> dict:
    """Verify a Certificate of Assurance's Ed25519 signature offline. Accepts either
    the bare certificate or an assurance result containing one. Recomputes the
    signed payload from the certificate's own deterministic fields — proving who
    issued it, not merely that the hash is intact."""
    payload = payload or {}
    cert = payload.get("certificate") or payload.get("cert") or payload
    return _attestation.verify_cert(cert, trusted_key_id=payload.get("key_id"))


@app.post("/bankapi/rank")
def bank_rank(payload: dict) -> dict:
    """Matchmaker (bank graph): rank consented files for a lender's criteria,
    strongest first, each annotated with its score and the transparent reasons.
    Deterministic. Payload: {files:[...], criteria:{district,trade,ticket}}."""
    payload = payload or {}
    return {"ranked": _bank_market.rank_with_reasons(payload.get("files") or [], payload.get("criteria") or {})}


@app.post("/bankapi/questions")
def bank_due_diligence(file: dict) -> dict:
    """Bank graph: the standard due-diligence questions a lender asks, each
    answered from the file's own consented data. Deterministic and stateless."""
    return _bank_market.bank_questions(file or {})


@app.post("/bankapi/pack")
def bank_pack(file: dict) -> dict:
    """Bank graph: the consolidated transfer package — business profile, bank
    dossier, DPR, loan application, books, GST, AA statement, bills and the
    certificate, all in one place so the file transfers cleanly. Deterministic."""
    return _bank_market.data_room(file or {})


# --- Server-authoritative marketplace: unlock ledger, owner<->bank thread,
# --- and DPDP consent / audit / grievance (roundtable concerns #6, #7, #9).
# Demo-grade, synthetic data; see backend/market_ledger.py.

@app.post("/bankapi/unlock")
def market_unlock(payload: dict) -> dict:
    """Record a lender's unlock on the server (not just in the browser). Returns a
    grant, or refuses if the owner has revoked consent for the file."""
    payload = payload or {}
    bank_id = str(payload.get("bank_id") or "").strip()
    file_id = str(payload.get("file_id") or "").strip()
    if not bank_id or not file_id:
        return {"ok": False, "reason": "bank_id and file_id are required"}
    try:
        fee = int(payload.get("fee") or 0)
    except (TypeError, ValueError):
        fee = 0
    if _loanfile.business_of(file_id) is not None:
        with POOL.connection() as conn:
            if not _accounts_api.is_listed(conn, file_id):
                return {"ok": False, "reason": "The owner has taken this file off the marketplace."}
    return _ledger.record_unlock(bank_id, file_id, fee)


@app.get("/bankapi/unlocks")
def market_unlocks(bank_id: str) -> dict:
    """The files this lender has unlocked (server truth), so a reopened browser or
    a second device shows the same grants."""
    return {"unlocks": _ledger.list_unlocks(bank_id)}


@app.post("/bankapi/ask")
def market_ask(payload: dict) -> dict:
    """A lender posts a question to the owner of a listed file (closes the loop)."""
    payload = payload or {}
    file_id = str(payload.get("file_id") or "").strip()
    bank_id = str(payload.get("bank_id") or "").strip()
    q = str(payload.get("question") or "").strip()
    if not file_id or not q:
        return {"ok": False, "reason": "file_id and question are required"}
    return {"ok": True, "message": _ledger.ask(file_id, bank_id, q)}


@app.get("/marketapi/thread/{file_id}")
def market_thread(file_id: str) -> dict:
    """The owner<->bank question thread for a file; polled by both windows."""
    return {"file_id": file_id, "messages": _ledger.thread(file_id),
            "pending_for_owner": _ledger.pending_for_owner(file_id)}


def _only_owner(request: Request, file_id: str) -> None:
    if not _accounts_api.may_manage(request, file_id):
        raise HTTPException(403, "Only the owner of this file can do that.")


@app.post("/ownerapi/answer")
def market_answer(payload: dict, request: Request) -> dict:
    """The owner answers a lender's question."""
    payload = payload or {}
    _only_owner(request, str(payload.get("file_id") or ""))
    return {"ok": True, "message": _ledger.answer(
        str(payload.get("file_id") or ""), str(payload.get("q_id") or ""),
        str(payload.get("text") or ""))}


@app.get("/ownerapi/access/{file_id}")
def market_access(file_id: str, request: Request) -> dict:
    """Who accessed this file and when — the owner's DPDP access/transparency view."""
    _only_owner(request, file_id)
    return {"file_id": file_id, "revoked": _ledger.is_revoked(file_id),
            "access_log": _ledger.access_log(file_id)}


@app.post("/ownerapi/revoke")
def market_revoke(payload: dict, request: Request) -> dict:
    """Owner withdraws consent for a listing (DPDP erasure/revoke)."""
    file_id = str((payload or {}).get("file_id") or "").strip()
    _only_owner(request, file_id)
    if not file_id:
        return {"ok": False, "reason": "file_id is required"}
    return {"ok": True, **_ledger.revoke(file_id)}


@app.post("/ownerapi/reinstate")
def market_reinstate(payload: dict, request: Request) -> dict:
    file_id = str((payload or {}).get("file_id") or "").strip()
    _only_owner(request, file_id)
    if not file_id:
        return {"ok": False, "reason": "file_id is required"}
    return {"ok": True, **_ledger.reinstate(file_id)}


@app.get("/dpdp/notice")
def dpdp_notice() -> dict:
    """The consent / privacy notice + named grievance officer (DPDP Act, 2023)."""
    return _ledger.dpdp_notice()


@app.post("/dpdp/grievance")
def dpdp_grievance(payload: dict) -> dict:
    """File a grievance with the (demo) grievance officer."""
    payload = payload or {}
    text = str(payload.get("text") or "").strip()
    if not text:
        return {"ok": False, "reason": "a description is required"}
    g = _ledger.add_grievance(
        payload.get("file_id"), payload.get("bank_id"), text, str(payload.get("contact") or ""))
    return {"ok": True, "ticket": g, "officer": _ledger.GRIEVANCE_OFFICER}


_BRIDGED_FILES = {"KA-BLR-0412"}  # marketplace files linked to the live owner demo business


def _owner_intel_for(file_id: str) -> Optional[dict]:
    """Pull the owner finance agent's output for a bridged file, for bank/owner
    agent coordination. Best-effort; returns None if unavailable."""
    if file_id not in _BRIDGED_FILES:
        return None
    try:
        from .agents import profile as _profile, recommendations as _recs
        from .agents import behaviour as _beh
        from .agents.bus import AgentBus
        conn = _get_conn()
        try:
            bid = _sim_business(conn, None)  # the shared demo (owner) business
            bus = AgentBus(business_id=bid)
            try:
                for n, d in _beh.all_signals(conn, bid).items():
                    bus.publish("behaviour", n, d)
            except Exception:
                pass
            prof = _profile.assemble(conn, bid, bus=bus)
            recs = _recs.suggest(conn, bid, prof)
            return {"profile": _profile.to_dict(prof), "recommendations": _recs.to_list(recs),
                    "signals": bus.all_signals()}
        finally:
            _put(conn)
    except Exception:
        return None


@app.post("/bankapi/portfolio")
def bank_portfolio(file: dict) -> dict:
    """Consulting-grade MSME portfolio for one consented file: executive summary,
    financial analysis, risk, peer benchmark, documents and the trust layer. When
    the file is linked to the owner's live business, the owner finance agent's
    analysis is folded in and reconciled on a shared AgentBus. Deterministic."""
    file = file or {}
    owner_intel = _owner_intel_for(str(file.get("id") or ""))
    return _portfolio.build(file, owner_intel=owner_intel)


@app.post("/bankapi/assistant")
def bank_assistant(payload: dict) -> dict:
    """Deterministic lending-analyst chat for the bank window. Answers from the file's
    sealed figures via the existing agents (no new model); stays scoped to lending and
    never makes the credit decision. When a file is open it is run through the shared
    AgentBus with the owner finance agent's signals, so the assistant's answers are
    reconciled with the owner's side. payload: {question, file?}."""
    payload = payload or {}
    question = str(payload.get("question") or "")
    file = payload.get("file") or None
    portfolio = bus = None
    if file:
        from .agents.bus import AgentBus
        fid = str(file.get("id") or "")
        owner_intel = _owner_intel_for(fid)
        bus = AgentBus(business_id=fid or "file")
        try:
            portfolio = _portfolio.build(file, owner_intel=owner_intel, bus=bus)
        except Exception:
            portfolio = None
    return _bank_assistant.answer(question, file, portfolio=portfolio, bus=bus)


_HEALTH_CACHE: dict = {"ts": 0.0, "val": None}
_HEALTH_TTL = float(os.environ.get("HEALTH_TTL_S", "15"))


@app.get("/health")
def health() -> dict:
    """Cached so a frequent monitor can't tie up a worker thread on the LLM /
    WhatsApp network probes once per poll."""
    import time as _time
    now = _time.time()
    if _HEALTH_CACHE["val"] is not None and (now - _HEALTH_CACHE["ts"]) < _HEALTH_TTL:
        return _HEALTH_CACHE["val"]
    try:
        model_ok = _llm.health()
    except Exception:
        model_ok = False
    try:
        _wa.verify_credentials()
        wa_ok = True
    except Exception:
        wa_ok = False
    val = {"model": model_ok, "whatsapp": wa_ok, "bhashini": _bhashini is not None}
    _HEALTH_CACHE["val"] = val; _HEALTH_CACHE["ts"] = now
    return val


@app.get("/healthz")
def healthz() -> dict:
    """Cheap liveness probe: confirms the process and DB pool respond, with no
    external network calls. Use this for uptime monitors / the watchdog."""
    try:
        with POOL.connection() as c:
            c.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    stats = POOL.get_stats()
    return {"ok": db_ok, "pool_size": stats.get("pool_size"),
            "pool_available": stats.get("pool_available"),
            "requests_waiting": stats.get("requests_waiting")}
