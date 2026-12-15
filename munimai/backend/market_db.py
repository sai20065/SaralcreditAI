"""PostgreSQL version of backend.market_ledger: same function names and return shapes.

The gateway picks this module when the market_* tables exist, and falls back to the JSON file otherwise.
"""

from __future__ import annotations

import uuid
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from typing import Callable, Optional

from psycopg.types.json import Jsonb

from .market_ledger import DPDP_RIGHTS, GRIEVANCE_OFFICER, dpdp_notice  # noqa: F401  (re-exported for the gateway)

_connect: Optional[Callable[[], AbstractContextManager]] = None


def configure(connect: Callable[[], AbstractContextManager]) -> None:
    """``connect`` returns a context manager yielding a connection that commits on clean exit (POOL.connection)."""
    global _connect
    _connect = connect


def available() -> bool:
    try:
        with _connect() as c:
            return c.execute("SELECT to_regclass('market_unlocks') IS NOT NULL").fetchone()[0]
    except Exception:
        return False


def _iso(ts) -> Optional[str]:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(ts, datetime) else ts


def _log(c, kind: str, file_id=None, bank_id=None, **detail) -> dict:
    ev_id = "ev-" + uuid.uuid4().hex[:10]
    at = c.execute("INSERT INTO market_events (id, kind, file_id, bank_id, detail) VALUES (%s,%s,%s,%s,%s) RETURNING at",
                   (ev_id, kind, file_id, bank_id, Jsonb(detail))).fetchone()[0]
    ev = {"id": ev_id, "at": _iso(at), "kind": kind, **detail}
    if file_id is not None:
        ev["file_id"] = file_id
    if bank_id is not None:
        ev["bank_id"] = bank_id
    return ev


def _revoked(c, file_id: str) -> bool:
    return c.execute("SELECT 1 FROM market_revoked WHERE file_id=%s", (file_id,)).fetchone() is not None


def is_revoked(file_id: str) -> bool:
    with _connect() as c:
        return _revoked(c, file_id)


def revoke(file_id: str, by: str = "owner") -> dict:
    with _connect() as c:
        c.execute("INSERT INTO market_revoked (file_id, by_who) VALUES (%s,%s) ON CONFLICT DO NOTHING", (file_id, by))
        _log(c, "consent_revoked", file_id=file_id, by=by)
    return {"file_id": file_id, "revoked": True}


def reinstate(file_id: str) -> dict:
    with _connect() as c:
        c.execute("DELETE FROM market_revoked WHERE file_id=%s", (file_id,))
        _log(c, "consent_reinstated", file_id=file_id)
    return {"file_id": file_id, "revoked": False}


def is_unlocked(bank_id: str, file_id: str) -> bool:
    with _connect() as c:
        return not _revoked(c, file_id) and c.execute(
            "SELECT 1 FROM market_unlocks WHERE bank_id=%s AND file_id=%s", (bank_id, file_id)).fetchone() is not None


def _grant(row) -> dict:
    return {"id": row[0], "bank_id": row[1], "file_id": row[2], "fee": row[3], "purpose": row[4], "at": _iso(row[5])}


_COLS = "id, bank_id, file_id, fee, purpose, at"


def record_unlock(bank_id: str, file_id: str, fee: int, purpose: str = "credit underwriting") -> dict:
    with _connect() as c:
        if _revoked(c, file_id):
            _log(c, "unlock_refused_revoked", file_id=file_id, bank_id=bank_id)
            return {"ok": False, "reason": "The owner has withdrawn consent for this file."}
        row = c.execute(f"INSERT INTO market_unlocks (id, bank_id, file_id, fee, purpose) VALUES (%s,%s,%s,%s,%s)"
                        f" ON CONFLICT (bank_id, file_id) DO NOTHING RETURNING {_COLS}",
                        ("ul-" + uuid.uuid4().hex[:10], bank_id, file_id, fee, purpose)).fetchone()
        if row is None:
            old = c.execute(f"SELECT {_COLS} FROM market_unlocks WHERE bank_id=%s AND file_id=%s", (bank_id, file_id)).fetchone()
            return {"ok": True, "grant": _grant(old), "already": True}
        _log(c, "unlock", file_id=file_id, bank_id=bank_id, fee=fee, purpose=purpose)
        return {"ok": True, "grant": _grant(row), "already": False}


def list_unlocks(bank_id: str) -> list:
    with _connect() as c:
        return [_grant(r) for r in c.execute(f"SELECT {_COLS} FROM market_unlocks WHERE bank_id=%s ORDER BY at", (bank_id,))]


def access_log(file_id: str) -> list:
    with _connect() as c:
        rows = c.execute("SELECT id, at, kind, bank_id, detail FROM market_events WHERE file_id=%s"
                         " AND kind IN ('unlock','transfer','question','answer') ORDER BY seq DESC LIMIT 200", (file_id,)).fetchall()
    return [{"id": r[0], "at": _iso(r[1]), "kind": r[2], "file_id": file_id, "bank_id": r[3], **(r[4] or {})} for r in rows]


def log_transfer(bank_id: str, file_id: str, items: int) -> dict:
    with _connect() as c:
        return _log(c, "transfer", file_id=file_id, bank_id=bank_id, items=items)


_MSG = "id, file_id, bank_id, question, answer, asked_at, answered_at"


def _msg(r) -> dict:
    return {"id": r[0], "file_id": r[1], "from": "bank", "bank_id": r[2], "question": r[3], "answer": r[4],
            "asked_at": _iso(r[5]), "answered_at": _iso(r[6])}


def ask(file_id: str, bank_id: str, question: str) -> dict:
    with _connect() as c:
        row = c.execute(f"INSERT INTO market_threads (id, file_id, bank_id, question) VALUES (%s,%s,%s,%s) RETURNING {_MSG}",
                        ("q-" + uuid.uuid4().hex[:8], file_id, bank_id, (question or "").strip()[:800])).fetchone()
        _log(c, "question", file_id=file_id, bank_id=bank_id, q_id=row[0])
    return _msg(row)


def answer(file_id: str, q_id: str, text: str) -> dict:
    with _connect() as c:
        row = c.execute(f"UPDATE market_threads SET answer=%s, answered_at=now() WHERE file_id=%s AND id=%s RETURNING {_MSG}",
                        ((text or "").strip()[:800], file_id, q_id)).fetchone()
        if row is None:
            return {"error": "question not found"}
        _log(c, "answer", file_id=file_id, q_id=q_id)
    return _msg(row)


def thread(file_id: str) -> list:
    with _connect() as c:
        return [_msg(r) for r in c.execute(f"SELECT {_MSG} FROM market_threads WHERE file_id=%s ORDER BY asked_at", (file_id,))]


def pending_for_owner(file_id: str) -> int:
    with _connect() as c:
        return c.execute("SELECT count(*) FROM market_threads WHERE file_id=%s AND coalesce(answer,'')=''", (file_id,)).fetchone()[0]


def add_grievance(file_id: Optional[str], bank_id: Optional[str], text: str, contact: str = "") -> dict:
    g = {"id": "gr-" + uuid.uuid4().hex[:8], "file_id": file_id, "bank_id": bank_id, "text": (text or "").strip()[:1200],
         "contact": (contact or "").strip()[:160], "status": "received", "officer": GRIEVANCE_OFFICER["name"]}
    with _connect() as c:
        at = c.execute("INSERT INTO market_grievances (id, file_id, bank_id, body, contact, officer) VALUES (%s,%s,%s,%s,%s,%s) RETURNING at",
                       (g["id"], file_id, bank_id, g["text"], g["contact"], g["officer"])).fetchone()[0]
        _log(c, "grievance", file_id=file_id, gr_id=g["id"])
    g["at"] = _iso(at)
    return g
