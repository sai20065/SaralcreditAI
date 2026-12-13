"""
Server-authoritative marketplace ledger — the source of truth the roundtable
asked for, replacing browser-only (localStorage) state.

Backs three roundtable concerns at once:

  * #7 (CTO/CRO) — **unlock is a server record, not a cosmetic browser flag.**
    A bank's unlock is recorded here with the fee and a timestamp; the drawer is
    granted only after the server records it, and the server can revoke it.

  * #9 (CCO) — **DPDP: consent, audit trail, grievance, erasure.** Every unlock,
    transfer and access is appended to an immutable-in-spirit audit log; a named
    grievance officer and a consent notice are exposed; an owner can revoke
    consent (erasure) which disables further unlocks.

  * #6 (CPO/COO) — **owner ↔ bank question thread.** Banks post questions against
    a file; the owner sees and answers them; both sides read the same thread. This
    closes the loop that previously dead-ended when an owner sealed and heard
    nothing back.

Persistence is a single JSON file under backend/data/, guarded by a process lock.
It is deliberately simple (demo-grade, synthetic data only) — not a production
datastore — but it is genuinely *server-side*, which is the honest step the
roundtable wanted. All records are demo/synthetic.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_DATA = Path(__file__).parent / "data"
_FILE = _DATA / "market_ledger.json"
_LOCK = threading.RLock()

# Synthetic, demo-only grievance officer (DPDP Act §13 requires a named contact).
# .example domain is reserved and non-routable — never a real inbox.
GRIEVANCE_OFFICER = {
    "name": "Grievance Officer",
    "org": "SaralcreditAI (demo)",
    "email": "grievance@saralcredit.example",
    "location": "Bengaluru, Karnataka",
    "responds_within": "30 days (DPDP Act, 2023)",
}

DPDP_RIGHTS = [
    "Access — see what data of yours a lender received and when.",
    "Correction — ask for a figure sourced wrongly to be fixed before you seal.",
    "Erasure / revoke consent — withdraw a listing so no further lender can unlock it.",
    "Grievance — raise a complaint with the officer above; escalate to the Data Protection Board if unresolved.",
]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _empty() -> dict:
    return {"unlocks": [], "events": [], "grievances": [], "threads": {}, "revoked": []}


def _load() -> dict:
    try:
        with _FILE.open(encoding="utf-8") as fh:
            data = json.load(fh)
        for k, v in _empty().items():
            data.setdefault(k, v)
        return data
    except Exception:
        return _empty()


def _save(data: dict) -> None:
    _DATA.mkdir(parents=True, exist_ok=True)
    tmp = _FILE.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    tmp.replace(_FILE)


def _log(data: dict, kind: str, **fields) -> dict:
    ev = {"id": "ev-" + uuid.uuid4().hex[:10], "at": _now(), "kind": kind}
    ev.update(fields)
    data["events"].append(ev)
    return ev


# ---- consent / revocation (DPDP) ------------------------------------------

def is_revoked(file_id: str) -> bool:
    with _LOCK:
        return any(r["file_id"] == file_id for r in _load()["revoked"])


def revoke(file_id: str, by: str = "owner") -> dict:
    """Owner withdraws consent for a listing — no lender can unlock it afterwards."""
    with _LOCK:
        data = _load()
        if not any(r["file_id"] == file_id for r in data["revoked"]):
            data["revoked"].append({"file_id": file_id, "by": by, "at": _now()})
        _log(data, "consent_revoked", file_id=file_id, by=by)
        _save(data)
        return {"file_id": file_id, "revoked": True}


def reinstate(file_id: str) -> dict:
    """Undo a revocation (demo convenience)."""
    with _LOCK:
        data = _load()
        data["revoked"] = [r for r in data["revoked"] if r["file_id"] != file_id]
        _log(data, "consent_reinstated", file_id=file_id)
        _save(data)
        return {"file_id": file_id, "revoked": False}


# ---- unlock ledger (server-authoritative paywall) -------------------------

def is_unlocked(bank_id: str, file_id: str) -> bool:
    with _LOCK:
        data = _load()
        if any(r["file_id"] == file_id for r in data["revoked"]):
            return False
        return any(u["bank_id"] == bank_id and u["file_id"] == file_id for u in data["unlocks"])


def record_unlock(bank_id: str, file_id: str, fee: int, purpose: str = "credit underwriting") -> dict:
    """Record a lender's unlock. Refused if the owner has revoked consent."""
    with _LOCK:
        data = _load()
        if any(r["file_id"] == file_id for r in data["revoked"]):
            _log(data, "unlock_refused_revoked", bank_id=bank_id, file_id=file_id)
            _save(data)
            return {"ok": False, "reason": "The owner has withdrawn consent for this file."}
        existing = next((u for u in data["unlocks"] if u["bank_id"] == bank_id and u["file_id"] == file_id), None)
        if existing:
            return {"ok": True, "grant": existing, "already": True}
        grant = {"id": "ul-" + uuid.uuid4().hex[:10], "bank_id": bank_id, "file_id": file_id,
                 "fee": fee, "purpose": purpose, "at": _now()}
        data["unlocks"].append(grant)
        _log(data, "unlock", bank_id=bank_id, file_id=file_id, fee=fee, purpose=purpose)
        _save(data)
        return {"ok": True, "grant": grant, "already": False}


def list_unlocks(bank_id: str) -> list:
    with _LOCK:
        return [u for u in _load()["unlocks"] if u["bank_id"] == bank_id]


def access_log(file_id: str) -> list:
    """Who accessed a file, newest first — the owner's transparency view (DPDP access right)."""
    with _LOCK:
        evs = [e for e in _load()["events"]
               if e.get("file_id") == file_id and e["kind"] in ("unlock", "transfer", "question", "answer")]
        return list(reversed(evs))


def log_transfer(bank_id: str, file_id: str, items: int) -> dict:
    with _LOCK:
        data = _load()
        ev = _log(data, "transfer", bank_id=bank_id, file_id=file_id, items=items)
        _save(data)
        return ev


# ---- owner <-> bank question thread (#6) ----------------------------------

def ask(file_id: str, bank_id: str, question: str) -> dict:
    with _LOCK:
        data = _load()
        th = data["threads"].setdefault(file_id, [])
        msg = {"id": "q-" + uuid.uuid4().hex[:8], "file_id": file_id, "from": "bank",
               "bank_id": bank_id, "question": (question or "").strip()[:800],
               "answer": None, "asked_at": _now(), "answered_at": None}
        th.append(msg)
        _log(data, "question", file_id=file_id, bank_id=bank_id, q_id=msg["id"])
        _save(data)
        return msg


def answer(file_id: str, q_id: str, text: str) -> dict:
    with _LOCK:
        data = _load()
        for m in data["threads"].get(file_id, []):
            if m["id"] == q_id:
                m["answer"] = (text or "").strip()[:800]
                m["answered_at"] = _now()
                _log(data, "answer", file_id=file_id, q_id=q_id)
                _save(data)
                return m
        return {"error": "question not found"}


def thread(file_id: str) -> list:
    with _LOCK:
        return list(_load()["threads"].get(file_id, []))


def pending_for_owner(file_id: str) -> int:
    with _LOCK:
        return sum(1 for m in _load()["threads"].get(file_id, []) if not m["answer"])


# ---- grievances (DPDP) ----------------------------------------------------

def add_grievance(file_id: Optional[str], bank_id: Optional[str], text: str, contact: str = "") -> dict:
    with _LOCK:
        data = _load()
        g = {"id": "gr-" + uuid.uuid4().hex[:8], "file_id": file_id, "bank_id": bank_id,
             "text": (text or "").strip()[:1200], "contact": (contact or "").strip()[:160],
             "at": _now(), "status": "received", "officer": GRIEVANCE_OFFICER["name"]}
        data["grievances"].append(g)
        _log(data, "grievance", file_id=file_id, gr_id=g["id"])
        _save(data)
        return g


def dpdp_notice() -> dict:
    """The consent / privacy notice shown to owners and lenders."""
    return {
        "controller": "SaralcreditAI (demo)",
        "purpose": "To let a consenting MSME owner share a sealed, verified credit file with lenders of their choice.",
        "lawful_basis": "Consent of the data principal (the business owner).",
        "data_shared": "Only the fields in the sealed file the owner chose to list; no data is sold.",
        "retention": "Until the consent expiry shown on the file, or until the owner revokes — whichever is first.",
        "grievance_officer": GRIEVANCE_OFFICER,
        "rights": DPDP_RIGHTS,
        "note": "Synthetic demo. Not a live DPDP registration; illustrates the consent architecture only.",
    }
