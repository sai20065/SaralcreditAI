"""
Documents helper: knows what banks ask a small business for, and asks the owner for it without wearing them out.

The knowledge is `kb/loan_documents.json`, built from published bank MSME checklists (every item lists which). The helper:
  * works out which papers apply (business type, loan size, term loan or working capital, GST registered);
  * marks a paper "on file" by itself when it is already uploaded or on the profile, so it never asks for what it can see;
  * asks ONE plain question at a time, most important first;
  * treats "I do not have it" as a complete answer: it gives a short how-to-get-it tip, does not ask again, and does not
    count it against the owner anywhere.

Frustration guard (all in code, so it is testable): at most DAILY_LIMIT questions a day; two skips in a row and it stops for the
day; after three "do not have" answers it only asks the most important papers; "later" is asked once more after SNOOZE_DAYS;
"stop asking" silences it for PAUSE_DAYS. It never uses a language model and never sends anything outside the server.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional

import psycopg

from ..intake import analyze as _intake

KB_PATH = Path(__file__).resolve().parent.parent / "kb" / "loan_documents.json"
DAILY_LIMIT = 3
SNOOZE_DAYS = 3
PAUSE_DAYS = 7
EASE_OFF_AFTER = 2          # skips in a row (within a day) before it goes quiet for the day
STRICT_AFTER = 3            # "do not have" answers after which only tier 1 papers are asked
SMALL_LOAN = 2_00_000
LARGE_LOAN = 25_00_000
TERM_WORDS = re.compile(r"machine|equipment|die\b|dies\b|vehicle|tempo|oven|shop|renovat|expan|furnace|plant|construct|purchase of|buy", re.I)
ENTITY_KEY = "__entity__"
LANGS = ("en", "hi", "kn")

BASIS = "Based on published MSME checklists of several banks. Banks differ, so confirm the exact list with your bank."

# lines the owner reads; kept here so a translator can find them
SAY = {
    "have": {"en": "Good. Add a clear photo of it in Documents when you can; it makes your file stronger.",
             "hi": "अच्छा। जब समय मिले, इसकी साफ़ फ़ोटो Documents में जोड़ दें; इससे आपकी फ़ाइल मज़बूत होती है।",
             "kn": "ಒಳ್ಳೆಯದು. ಸಮಯ ಸಿಕ್ಕಾಗ ಇದರ ಸ್ಪಷ್ಟ ಫೋಟೋವನ್ನು Documents ನಲ್ಲಿ ಸೇರಿಸಿ; ನಿಮ್ಮ ಫೈಲ್ ಬಲವಾಗುತ್ತದೆ."},
    "not_have": {"en": "That is fine, we will carry on without it and I will not ask again.",
                 "hi": "कोई बात नहीं, हम इसके बिना आगे बढ़ेंगे और मैं दोबारा नहीं पूछूँगा।",
                 "kn": "ಪರವಾಗಿಲ್ಲ, ಇದಿಲ್ಲದೆ ಮುಂದುವರಿಯೋಣ; ಮತ್ತೆ ಕೇಳುವುದಿಲ್ಲ."},
    "later": {"en": "No problem, I will ask again in a few days.", "hi": "कोई बात नहीं, कुछ दिन बाद फिर पूछूँगा।", "kn": "ಪರವಾಗಿಲ್ಲ, ಕೆಲವು ದಿನಗಳ ನಂತರ ಮತ್ತೆ ಕೇಳುತ್ತೇನೆ."},
    "stop": {"en": "Understood. I will stay quiet for a week. Your list is always here if you want it.",
             "hi": "ठीक है, एक हफ़्ते तक चुप रहूँगा। आपकी सूची यहाँ हमेशा रहेगी।",
             "kn": "ಸರಿ, ಒಂದು ವಾರ ಸುಮ್ಮನಿರುತ್ತೇನೆ. ನಿಮ್ಮ ಪಟ್ಟಿ ಯಾವಾಗಲೂ ಇಲ್ಲಿರುತ್ತದೆ."},
    "entity": {"en": "Thanks, that helps me list the right papers.", "hi": "धन्यवाद, इससे मैं सही काग़ज़ बता पाऊँगा।", "kn": "ಧನ್ಯವಾದ, ಸರಿಯಾದ ದಾಖಲೆ ಪಟ್ಟಿ ಮಾಡಲು ಇದು ಸಹಾಯ ಮಾಡುತ್ತದೆ."},
    "enough_today": {"en": "That is enough questions for today. Your list is below, and we can carry on another day.",
                     "hi": "आज के लिए इतने सवाल काफ़ी हैं। आपकी सूची नीचे है, बाकी किसी और दिन।",
                     "kn": "ಇಂದಿಗೆ ಇಷ್ಟು ಪ್ರಶ್ನೆ ಸಾಕು. ನಿಮ್ಮ ಪಟ್ಟಿ ಕೆಳಗಿದೆ; ಉಳಿದದ್ದು ಇನ್ನೊಂದು ದಿನ."},
    "easing_off": {"en": "No worries, I will stop asking for today. Many businesses do not have all of these.",
                   "hi": "कोई बात नहीं, आज और नहीं पूछूँगा। कई व्यवसायों के पास ये सब नहीं होते।",
                   "kn": "ಚಿಂತೆ ಬೇಡ, ಇಂದು ಇನ್ನು ಕೇಳುವುದಿಲ್ಲ. ಅನೇಕ ವ್ಯಾಪಾರಗಳಲ್ಲಿ ಇವೆಲ್ಲ ಇರುವುದಿಲ್ಲ."},
    "paused": {"en": "I am staying quiet as you asked. Your list is below.", "hi": "आपके कहने पर चुप हूँ। आपकी सूची नीचे है।", "kn": "ನೀವು ಹೇಳಿದಂತೆ ಸುಮ್ಮನಿದ್ದೇನೆ. ನಿಮ್ಮ ಪಟ್ಟಿ ಕೆಳಗಿದೆ."},
    "all_done": {"en": "Nothing more to ask right now. Banks may ask for more at the application, and they will tell you.",
                 "hi": "अभी और कुछ पूछने को नहीं है। आवेदन के समय बैंक और माँग सकता है, वह बता देगा।",
                 "kn": "ಈಗ ಕೇಳಲು ಇನ್ನೇನೂ ಇಲ್ಲ. ಅರ್ಜಿ ಸಮಯದಲ್ಲಿ ಬ್ಯಾಂಕ್ ಇನ್ನಷ್ಟು ಕೇಳಬಹುದು; ಅವರು ತಿಳಿಸುತ್ತಾರೆ."},
}


@lru_cache(maxsize=1)
def kb() -> dict:
    return json.loads(KB_PATH.read_text(encoding="utf-8"))


def _t(field: dict, lang: str) -> str:
    return (field or {}).get(lang) or (field or {}).get("en") or ""


def _say(key: str, lang: str) -> str:
    return _t(SAY[key], lang)


def _now(now: Optional[datetime]) -> datetime:
    return now or datetime.now(timezone.utc)


def _amount(raw) -> Optional[float]:
    digits = re.sub(r"[^\d.]", "", str(raw or ""))
    try:
        return float(digits) if digits else None
    except ValueError:
        return None


class Context:
    """Everything about the business the helper needs, read once."""

    def __init__(self, conn: psycopg.Connection, bid: int, now: datetime):
        self.now = now
        name, udyam, gstin, attrs = conn.execute("SELECT display_name, udyam_number, gstin, attrs FROM businesses WHERE id=%s", (bid,)).fetchone()
        attrs = attrs or {}
        self.profile = {"udyam": bool(udyam), "gstin": bool(gstin), "pan": bool(attrs.get("pan"))}
        self.amount = _amount(attrs.get("loan_amount"))
        self.purpose = str(attrs.get("loan_purpose") or "")
        self.types = set(_intake.analyse(conn, bid)["by_type"])
        self.answers = {r[0]: {"status": r[1], "choice": r[2], "times": r[3], "snooze": r[4], "at": r[5]} for r in conn.execute(
            "SELECT doc_id, status, choice, times_asked, snooze_until, answered_at FROM owner_doc_answers WHERE business_id=%s", (bid,)).fetchall()}
        row = conn.execute("SELECT paused_until FROM owner_doc_pause WHERE business_id=%s", (bid,)).fetchone()
        self.paused_until = row[0] if row else None
        ent = self.answers.get(ENTITY_KEY, {}).get("choice")
        self.entity_asked = ent in ("proprietorship", "partnership", "company", "skip")
        if ent in ("partnership", "company"):
            self.entity = ent
        elif "incorporation" in self.types:
            self.entity = "company"
        elif "partnership_deed" in self.types:
            self.entity = "partnership"
        else:
            self.entity = "proprietorship"

    @property
    def gst_registered(self) -> bool:
        return self.profile["gstin"] or "gst_certificate" in self.types or self.answers.get("gst_certificate", {}).get("status") == "have"


def _applies(doc: dict, ctx: Context) -> bool:
    ent = doc.get("entity", "all")
    if ent != "all" and ctx.entity not in ent:
        return False
    when = doc.get("when", "always")
    if when == "always":
        return True
    if when == "gst_registered":
        return ctx.gst_registered
    if when == "over_2lakh":
        return ctx.amount is None or ctx.amount > SMALL_LOAN
    if when == "term_loan":
        return bool(TERM_WORDS.search(ctx.purpose))
    if when == "large":
        return bool(ctx.amount and ctx.amount > LARGE_LOAN)
    if when == "collateral":
        return bool(ctx.amount and ctx.amount > 10_00_000)
    return True


def _state(doc: dict, ctx: Context) -> str:
    """on_file | have | not_have | later | open | guided (the bank will guide, never asked)."""
    if not doc.get("ask"):
        return "guided"
    if set(doc.get("covers_types", [])) & ctx.types or (doc.get("profile_has") and ctx.profile.get(doc["profile_has"])):
        return "on_file"
    a = ctx.answers.get(doc["id"])
    if not a:
        return "open"
    if a["status"] == "later":
        return "later"
    return a["status"]


def _sources(doc: dict) -> list[dict]:
    src = kb()["sources"]
    return [{"name": src[k]["name"], "url": src[k]["url"]} for k in doc.get("seen_in", []) if k in src]


def declined(conn: psycopg.Connection, bid: int) -> set[str]:
    """Papers the owner said they do not have. Other parts of the app stop nagging about these."""
    return {r[0] for r in conn.execute("SELECT doc_id FROM owner_doc_answers WHERE business_id=%s AND status='not_have'", (bid,)).fetchall()}


def _recent(conn: psycopg.Connection, bid: int, now: datetime) -> list[tuple[str, datetime]]:
    return [(r[0], r[1]) for r in conn.execute(
        "SELECT status, answered_at FROM owner_doc_answers WHERE business_id=%s AND answered_at > %s ORDER BY answered_at DESC",
        (bid, now - timedelta(days=1))).fetchall()]


def _quiet_reason(ctx: Context, recent: list[tuple[str, datetime]]) -> Optional[str]:
    if ctx.paused_until and ctx.paused_until > ctx.now:
        return "paused"
    if len(recent) >= DAILY_LIMIT:
        return "enough_today"
    last = [s for s, _ in recent[:EASE_OFF_AFTER]]
    if len(last) == EASE_OFF_AFTER and all(s in ("not_have", "later") for s in last):
        return "easing_off"
    return None


def _question(doc: Optional[dict], ctx: Context, lang: str, kind: str = "doc") -> Optional[dict]:
    if kind == "entity":
        q = kb()["entity_question"]
        return {"kind": "entity", "id": ENTITY_KEY, "text": _t(q["ask"], lang), "options": [{"id": o["id"], "label": _t(o, lang)} for o in q["options"]]}
    return {"kind": "doc", "id": doc["id"], "text": _t(doc["q"], lang), "label": _t(doc["label"], lang), "tier": doc["tier"],
            "banks_listing": len(doc.get("seen_in", [])), "actions": ["have", "not_have", "later"]}


def _next(ctx: Context, recent: list[tuple[str, datetime]], lang: str) -> tuple[Optional[dict], Optional[str]]:
    why = _quiet_reason(ctx, recent)
    if why:
        return None, why
    skips = sum(1 for k, a in ctx.answers.items() if a["status"] == "not_have" and k != ENTITY_KEY)
    docs = [d for d in kb()["documents"] if d.get("ask") and _applies(d, ctx)]
    cands = []
    for d in docs:
        st = _state(d, ctx)
        if st == "open":
            cands.append(d)
        elif st == "later":
            a = ctx.answers[d["id"]]
            if a["snooze"] and a["snooze"] <= ctx.now and a["times"] < 2:
                cands.append(d)
    if skips >= STRICT_AFTER:
        cands = [d for d in cands if d["tier"] == 1]
    cands.sort(key=lambda d: (d["tier"], -len(d.get("seen_in", []))))
    if cands:
        first = cands[0]
        if first["tier"] >= 2 and not ctx.entity_asked and ctx.entity == "proprietorship" and skips < STRICT_AFTER:
            return _question(None, ctx, lang, "entity"), None   # one tap that makes the rest of the list right
        return _question(first, ctx, lang), None
    return None, "all_done"


def overview(conn: psycopg.Connection, bid: int, lang: str = "en", now: Optional[datetime] = None) -> dict:
    lang = lang if lang in LANGS else "en"
    now = _now(now)
    ctx = Context(conn, bid, now)
    recent = _recent(conn, bid, now)
    q, why = _next(ctx, recent, lang)
    items = []
    for d in kb()["documents"]:
        if not _applies(d, ctx):
            continue
        item = {"id": d["id"], "label": _t(d["label"], lang), "state": _state(d, ctx), "tier": d["tier"], "banks_listing": len(d.get("seen_in", [])),
                "sources": _sources(d)}
        if d.get("we_can_make"):
            item["we_can_make"] = d["we_can_make"]
        if item["state"] == "not_have" and d.get("tip"):
            item["tip"] = _t(d["tip"], lang)
        if d.get("note"):
            item["note"] = d["note"]
        items.append(item)
    counts = {k: sum(1 for i in items if i["state"] == k) for k in ("on_file", "have", "not_have", "later", "open", "guided")}
    return {"entity": ctx.entity, "items": items, "counts": counts, "question": q,
            "quiet": ({"reason": why, "text": _say(why, lang)} if why else None),
            "basis": BASIS, "kb_version": kb()["version"]}


def answer(conn: psycopg.Connection, bid: int, doc_id: str, action: str, lang: str = "en", now: Optional[datetime] = None) -> dict:
    """action: have | not_have | later | stop | one of the entity choices. Returns what to say and what (if anything) to ask next."""
    lang = lang if lang in LANGS else "en"
    now = _now(now)
    docs = {d["id"]: d for d in kb()["documents"] if d.get("ask")}
    reply = ""
    if doc_id == "__pause__" or action == "stop":
        conn.execute("INSERT INTO owner_doc_pause (business_id, paused_until) VALUES (%s,%s) ON CONFLICT (business_id) DO UPDATE SET paused_until=EXCLUDED.paused_until",
                     (bid, now + timedelta(days=PAUSE_DAYS)))
        reply = _say("stop", lang)
    elif doc_id == ENTITY_KEY:
        valid = {o["id"] for o in kb()["entity_question"]["options"]}
        if action not in valid:
            raise ValueError("unknown choice")
        conn.execute("""INSERT INTO owner_doc_answers (business_id, doc_id, status, choice, answered_at) VALUES (%s,%s,'have',%s,%s)
                        ON CONFLICT (business_id, doc_id) DO UPDATE SET choice=EXCLUDED.choice, answered_at=EXCLUDED.answered_at""", (bid, ENTITY_KEY, action, now))
        reply = _say("entity", lang)
    else:
        if doc_id not in docs:
            raise ValueError("unknown document")
        if action not in ("have", "not_have", "later"):
            raise ValueError("unknown answer")
        snooze = now + timedelta(days=SNOOZE_DAYS) if action == "later" else None
        conn.execute("""INSERT INTO owner_doc_answers (business_id, doc_id, status, snooze_until, answered_at) VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (business_id, doc_id) DO UPDATE SET status=EXCLUDED.status, snooze_until=EXCLUDED.snooze_until,
                            answered_at=EXCLUDED.answered_at, times_asked=owner_doc_answers.times_asked + 1""", (bid, doc_id, action, snooze, now))
        reply = _say(action, lang)
        if action == "not_have" and docs[doc_id].get("tip"):
            reply = _t(docs[doc_id]["tip"], lang) + " " + reply
    ctx = Context(conn, bid, now)
    q, why = _next(ctx, _recent(conn, bid, now), lang)
    return {"reply": reply, "question": q, "quiet": ({"reason": why, "text": _say(why, lang)} if why else None)}
