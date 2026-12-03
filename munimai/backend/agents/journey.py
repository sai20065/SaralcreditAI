"""
The Journey agent: turns a goal ("get my business ready for a bank loan") into a visible, persistent plan and
keeps it up to date by itself.

It never asks a model anything. Each step is a deterministic check over data the other agents already
produce (profile, documents, ledger, auditor findings, scheme fit, consent), so the plan shows exactly what is
done, what only the owner can do next, and what is waiting. State lives in Postgres (goals, goal_steps), so a
restart resumes where it was, and every re-evaluation is idempotent. The kill switch (gate.autonomy_enabled)
freezes it. It can read and plan; it cannot approve, file or submit anything.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Callable, Optional

import psycopg

from ..filing import gate
from .auditor import Auditor, audit_rows
from .dossier import _REQUIRED
from .fit import FIELDS, FitAgent
from .readiness import CONSENT_PURPOSE

KIND = "loan_readiness"
MIN_ENTRIES, MIN_MONTHS = 10, 3
_PROFILE_MUST = ("activity", "loan_amount")


def ensure(conn: psycopg.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS goals (
               id BIGSERIAL PRIMARY KEY,
               business_id BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
               kind TEXT NOT NULL,
               state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active','completed','blocked')),
               created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
               UNIQUE (business_id, kind))""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS goal_steps (
               goal_id BIGINT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
               seq INTEGER NOT NULL, key TEXT NOT NULL, title TEXT NOT NULL, agent TEXT NOT NULL,
               status TEXT NOT NULL CHECK (status IN ('done','needs_you','pending')),
               detail TEXT NOT NULL DEFAULT '', action TEXT,
               updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
               PRIMARY KEY (goal_id, seq))""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS application_progress (
               business_id BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
               stage TEXT NOT NULL CHECK (stage IN ('submitted','acknowledged','queried','sanctioned','disbursed')),
               reported_on DATE NOT NULL, note TEXT NOT NULL DEFAULT '',
               created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
               PRIMARY KEY (business_id, stage))""")


Result = tuple[str, str, Optional[str]]          # (status, detail, action)

# ---- after you apply -------------------------------------------------------------------------------------------
# The system cannot see a bank's systems, so every one of these is something the OWNER tells us. Nothing here is
# inferred, and no waiting time is promised: the knowledge base holds no official decision deadline, so none is quoted.
POST_STAGES: list[tuple[str, str]] = [
    ("submitted", "Application submitted"),
    ("acknowledged", "Bank or portal acknowledged it"),
    ("queried", "Bank asked for more documents (only if it happens)"),
    ("sanctioned", "Bank sanctioned the loan"),
    ("disbursed", "Money received"),
]
_OPTIONAL = {"queried"}
_STAGE_KEYS = [k for k, _ in POST_STAGES]
_LABEL = dict(POST_STAGES)
_CITE_ID = "PMEGP:revised_scheme_guide.revised_scheme_guidelines_of_prime_m.33"        # Application ID + acknowledgment
_CITE_COMPLAINT = "PMEGP:termsandconditions.8_grievance_redressal.7"                    # complaints via the online portal


def _reported(conn, bid) -> dict[str, dict]:
    ensure(conn)
    return {r[0]: {"on": r[1], "note": r[2]} for r in conn.execute(
        "SELECT stage, reported_on, note FROM application_progress WHERE business_id=%s", (bid,)).fetchall()}


def report(conn: psycopg.Connection, bid: int, stage: str, on=None, note: str = "") -> dict:
    """The owner says a stage happened on a date. Rejects unknown stages, future dates, skipped steps and dates out of order."""
    if stage not in _LABEL:
        raise ValueError("I do not know that step.")
    if on in (None, ""):
        on = date.today()
    elif isinstance(on, str):
        try:
            on = date.fromisoformat(on)
        except ValueError:
            raise ValueError("Please give the date as year-month-day, for example 2026-12-05.")
    if on > date.today():
        raise ValueError("That date is in the future. Please give the day it actually happened.")
    have = _reported(conn, bid)
    at = _STAGE_KEYS.index(stage)
    for k in _STAGE_KEYS[:at]:
        if k not in _OPTIONAL and k not in have:
            raise ValueError(f"Please tell me first: {_LABEL[k].lower()}.")
        if k in have and have[k]["on"] > on:
            raise ValueError(f"That is earlier than '{_LABEL[k].lower()}' ({have[k]['on'].isoformat()}). Please check the dates.")
    for k in _STAGE_KEYS[at + 1:]:
        if k in have and have[k]["on"] < on:
            raise ValueError(f"That is later than '{_LABEL[k].lower()}' ({have[k]['on'].isoformat()}). Please check the dates.")
    conn.execute(
        """INSERT INTO application_progress (business_id, stage, reported_on, note) VALUES (%s,%s,%s,%s)
           ON CONFLICT (business_id, stage) DO UPDATE SET reported_on=EXCLUDED.reported_on, note=EXCLUDED.note""",
        (bid, stage, on, (note or "")[:300]))
    conn.commit()
    return {"ok": True, "stage": stage, "reported_on": on.isoformat()}


def undo(conn: psycopg.Connection, bid: int, stage: str) -> dict:
    """Take back a mistaken report. A step cannot be removed while a later one still stands on it."""
    if stage not in _LABEL:
        raise ValueError("I do not know that step.")
    have = _reported(conn, bid)
    later = [k for k in _STAGE_KEYS[_STAGE_KEYS.index(stage) + 1:] if k in have]
    if later:
        raise ValueError(f"Please remove '{_LABEL[later[0]].lower()}' first.")
    conn.execute("DELETE FROM application_progress WHERE business_id=%s AND stage=%s", (bid, stage))
    conn.commit()
    return {"ok": True, "stage": stage}


def tracker(conn: psycopg.Connection, bid: int, ready: bool, today: Optional[date] = None) -> list[dict]:
    """What happens after the bank file is built, from what the owner has told us. Same step shape as the plan."""
    today = today or date.today()
    have = _reported(conn, bid)
    d = lambda k: have[k]["on"].strftime("%d %b %Y").lstrip("0")
    out: list[dict] = []

    def add(key, status, detail, action=None):
        out.append({"key": key, "title": _LABEL[key], "status": status, "detail": detail, "action": action,
                    "reported_on": have[key]["on"].isoformat() if key in have else None})

    # submitted
    if "submitted" in have:
        add("submitted", "done", f"You told me you submitted it on {d('submitted')}.")
    elif ready:
        add("submitted", "needs_you", "Once you have submitted the application, at the bank or on a scheme portal, tell me the date so I can keep "
            "track. I cannot see the bank's systems, so I only know what you tell me.", "report_submitted")
    else:
        add("submitted", "pending", "Comes after the bank file is ready.")
    # acknowledged
    if "acknowledged" in have:
        add("acknowledged", "done", f"Acknowledged on {d('acknowledged')}.")
    elif "submitted" in have:
        add("acknowledged", "needs_you", "Ask the bank or portal for an acknowledgment or application ID and keep it safe. For PMEGP the unique "
            f"Application ID is how you track the status, and you can print the acknowledgment as proof ({_CITE_ID}).", "report_acknowledged")
    else:
        add("acknowledged", "pending", "Comes after you submit.")
    # queried (optional)
    sanctioned = "sanctioned" in have
    if "queried" in have and sanctioned:
        add("queried", "done", f"The bank asked for more on {d('queried')}; the loan was sanctioned afterwards.")
    elif "queried" in have:
        add("queried", "needs_you", f"The bank asked for more on {d('queried')}. Send what it asks for promptly, keep a copy, and upload any new "
            "document under Files.", "upload_docs")
    else:
        add("queried", "pending", "Only if it happens: if the bank asks for more documents, tell me.")
    # sanctioned
    if sanctioned:
        add("sanctioned", "done", f"Sanctioned on {d('sanctioned')}. Read the sanction letter for the amount, interest rate and conditions before you accept.")
    elif "acknowledged" in have:
        waited = (today - have["submitted"]["on"]).days
        add("sanctioned", "needs_you", f"Waiting for the bank's decision ({waited} day(s) since you submitted). Only the bank can decide and I cannot "
            "predict it. If you have heard nothing for a while, visit the branch with your acknowledgment and ask for the status. For PMEGP, "
            f"complaints can be filed on the online grievance portal ({_CITE_COMPLAINT}). If the bank declines, ask it for the reason; I can help you "
            "work on those points.", "report_sanctioned")
    else:
        add("sanctioned", "pending", "Comes after the bank acknowledges your application.")
    # disbursed
    if "disbursed" in have:
        add("disbursed", "done", f"Money received on {d('disbursed')}. Record it in your books so your records stay complete.")
    elif sanctioned:
        add("disbursed", "needs_you", "When the money reaches your account, tell me the date and add it to your books.", "report_disbursed")
    else:
        add("disbursed", "pending", "Comes after the sanction.")
    return out


def _profile(conn, bid) -> Result:
    attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
    labels = {k: lbl for k, lbl, _, _ in FIELDS}
    missing = [labels[k] for k in _PROFILE_MUST if attrs.get(k) in (None, "")]
    if missing:
        return "needs_you", "Still needed: " + "; ".join(missing), "open_profile"
    return "done", f"{len([v for v in attrs.values() if v not in (None, '')])} profile answers on file.", None


def _identity(conn, bid) -> Result:
    g, u = conn.execute("SELECT gstin, udyam_number FROM businesses WHERE id=%s", (bid,)).fetchone()
    missing = [n for n, v in (("GSTIN", g), ("Udyam number", u)) if not v]
    if missing:
        return "needs_you", "Missing: " + " and ".join(missing) + ". Uploading the certificate fills it in.", "upload_docs"
    return "done", "GSTIN and Udyam number are on file.", None


def _documents(conn, bid) -> Result:
    have = {r[0] for r in conn.execute("SELECT DISTINCT kind FROM documents WHERE business_id=%s", (bid,)).fetchall()}
    missing = [label for kind, label in _REQUIRED if kind not in have]
    if missing:
        return "needs_you", f"{len(_REQUIRED) - len(missing)} of {len(_REQUIRED)} proofs on file. Missing: " + "; ".join(missing), "upload_docs"
    return "done", "All the usual proofs are on file.", None


def _books(conn, bid) -> Result:
    n, months = conn.execute(
        "SELECT count(*), count(DISTINCT date_trunc('month', entry_date)) FROM ledger_entries "
        "WHERE business_id=%s AND needs_review=FALSE", (bid,)).fetchone()
    if n < MIN_ENTRIES or months < MIN_MONTHS:
        return ("needs_you", f"{n} entries across {months} month(s) so far. Banks look for at least {MIN_ENTRIES} entries "
                f"over {MIN_MONTHS} months; add bills or import your books.", "import_books")
    return "done", f"{n} entries across {months} months.", None


def _audit(conn, bid) -> Result:
    today = date.today()
    rows, b2 = Auditor(conn).load(bid, today - timedelta(days=365), today)
    if not rows:
        return "pending", "Nothing to check until your books have entries.", None
    found = audit_rows(rows, b2, today)
    crit = sum(f.severity == "critical" for f in found)
    warn = sum(f.severity == "warn" for f in found)
    if crit:
        return "needs_you", f"{crit} critical problem(s) in the books must be fixed first ({warn} smaller warning(s)).", "review_findings"
    return "done", f"No critical problems ({warn} warning(s) to look at).", None


def _schemes(conn, bid) -> Result:
    attrs = conn.execute("SELECT attrs FROM businesses WHERE id=%s", (bid,)).fetchone()[0] or {}
    if not attrs:
        return "pending", "Waiting for your profile answers.", None
    fits = FitAgent(conn).evaluate(bid, attrs)
    ok = [f.name for f in fits if f.status == "eligible"]
    almost = [f.name for f in fits if f.status == "almost"]
    if ok:
        return "done", "You meet the published conditions for: " + ", ".join(ok[:3]) + ".", None
    if almost:
        return "needs_you", "Close, but more facts are needed for: " + ", ".join(almost[:3]) + ".", "open_profile"
    return "done", "No scheme fully matched your answers yet; ask me what would make you eligible.", None


def _consent(conn, bid) -> Result:
    if conn.execute("SELECT has_active_consent(%s,%s)", (bid, CONSENT_PURPOSE)).fetchone()[0]:
        return "done", "You have allowed your books to be used for the bank file.", None
    return "needs_you", "I need your permission before using your books in a bank file. You can withdraw it any time.", "grant_consent"


STEPS: list[tuple[str, str, str, Callable[..., Result]]] = [
    ("profile", "Tell me about the business", "fit", _profile),
    ("identity", "GSTIN and Udyam number on file", "docstore", _identity),
    ("documents", "Proof documents uploaded", "docstore", _documents),
    ("books", "Books recorded", "ledger", _books),
    ("audit", "Books checked for errors", "auditor", _audit),
    ("schemes", "Best-fit schemes identified", "fit", _schemes),
    ("consent", "Your permission to use the books", "consent", _consent),
]
FINAL = ("bank_file", "Bank file ready to build", "dossier")


def advance(conn: psycopg.Connection, bid: int) -> dict:
    """Re-evaluate every step, save the result and return the plan. Safe to call at any time."""
    ensure(conn)
    goal_id, old_state = conn.execute(
        "INSERT INTO goals (business_id, kind) VALUES (%s,%s) ON CONFLICT (business_id, kind) DO UPDATE SET kind=EXCLUDED.kind "
        "RETURNING id, state", (bid, KIND)).fetchone()
    before = {r[0]: r[1] for r in conn.execute("SELECT key, status FROM goal_steps WHERE goal_id=%s", (goal_id,)).fetchall()}
    if not gate.autonomy_enabled(conn, bid):
        conn.execute("UPDATE goals SET state='blocked', updated_at=now() WHERE id=%s", (goal_id,))
        conn.commit()
        return _plan(conn, goal_id, [], note="Autonomy is switched off, so the plan is frozen.")

    results: list[tuple[str, str, str, Result]] = []
    for key, title, agent, check in STEPS:
        try:
            res = check(conn, bid)
        except Exception as exc:                       # one broken check must not hide the rest of the plan
            conn.rollback()
            res = ("pending", f"Could not check this step ({type(exc).__name__}).", None)
        results.append((key, title, agent, res))
    waiting = [r for r in results if r[3][0] != "done"]
    if waiting:
        final = ("pending", f"Waiting on {len(waiting)} earlier step(s).", None)
    else:
        final = ("done", "Everything needed is in place. You can build the bank file now.", "build_file")
    results.append((FINAL[0], FINAL[1], FINAL[2], final))

    for seq, (key, title, agent, (status, detail, action)) in enumerate(results, 1):
        conn.execute(
            """INSERT INTO goal_steps (goal_id, seq, key, title, agent, status, detail, action) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (goal_id, seq) DO UPDATE SET key=EXCLUDED.key, title=EXCLUDED.title, agent=EXCLUDED.agent,
                   status=EXCLUDED.status, detail=EXCLUDED.detail, action=EXCLUDED.action,
                   updated_at=CASE WHEN goal_steps.status<>EXCLUDED.status OR goal_steps.detail<>EXCLUDED.detail
                                   THEN now() ELSE goal_steps.updated_at END""",
            (goal_id, seq, key, title, agent, status, detail, action))
    state = "completed" if final[0] == "done" else "active"
    conn.execute("UPDATE goals SET state=%s, updated_at=now() WHERE id=%s", (state, goal_id))
    conn.commit()
    newly = [r[0] for r in results if r[3][0] == "done" and before.get(r[0]) not in (None, "done")]
    return _plan(conn, goal_id, newly)


def _plan(conn, goal_id: int, newly_done: list[str], note: str = "") -> dict:
    state = conn.execute("SELECT state FROM goals WHERE id=%s", (goal_id,)).fetchone()[0]
    steps = [dict(seq=r[0], key=r[1], title=r[2], agent=r[3], status=r[4], detail=r[5], action=r[6])
             for r in conn.execute("SELECT seq, key, title, agent, status, detail, action FROM goal_steps "
                                   "WHERE goal_id=%s ORDER BY seq", (goal_id,)).fetchall()]
    done = sum(s["status"] == "done" for s in steps)
    nxt = next((s for s in steps if s["status"] == "needs_you"), None)
    bid = conn.execute("SELECT business_id FROM goals WHERE id=%s", (goal_id,)).fetchone()[0]
    return {"kind": KIND, "title": "Get ready for a bank loan", "state": state, "done": done, "total": len(steps),
            "next": nxt, "steps": steps, "newly_done": newly_done, "note": note,
            "after": tracker(conn, bid, ready=(state == "completed"))}


_MARK = {"done": "[done]", "needs_you": "[you]", "pending": "[waiting]"}


def reply_text(plan: dict) -> str:
    """The chat answer, written in code from the saved plan."""
    lines = [f"Here is your plan to get ready for a bank loan: {plan['done']} of {plan['total']} steps done."]
    for s in plan["steps"]:
        lines.append(f"{s['seq']}. {_MARK[s['status']]} {s['title']}: {s['detail']}")
    if plan["note"]:
        lines.append(plan["note"])
    elif plan["next"]:
        lines.append(f"Your next step: {plan['next']['title']}. {plan['next']['detail']}")
    elif plan["state"] == "completed":
        lines.append("Everything is ready. Ask me for the bank file whenever you want it.")
    after = plan.get("after") or []
    if any(s["reported_on"] for s in after) or plan["state"] == "completed":
        lines.append("After you apply (only what you have told me):")
        for s in after:
            lines.append(f"- {_MARK[s['status']]} {s['title']}: {s['detail']}")
    lines.append("I check these steps myself each time you ask. I prepare, you decide; nothing is submitted for you.")
    return "\n".join(lines)
