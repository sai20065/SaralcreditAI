"""
Persistence, audit and the learning signal for generated documents.

`generated_documents` holds every document the DocAgent made: its structured form (`ir`, so another format can
be rendered later without recomputing anything), the flags and metrics code produced, the rating the owner
gave. Status is "draft" until the owner marks it reviewed; `mark_reviewed` is the ONLY function that writes
"reviewed", and `save` cannot create a reviewed document. There is no automatic review.

`audit_log` appends one JSON line per generation to <ROOT>/logs/docgen_audit.jsonl. It records what happened
(ids, kind, format, hash of the rendered bytes, which context keys were given, flag codes, section statuses,
metrics, timings) and never the content: no document text, no business name, no figure values. Stored metrics,
flags, ratings and this log are the data a later scoring loop can learn from.
"""

from __future__ import annotations

import json
import re
import sys
import threading
from datetime import datetime, timezone
from typing import Any, Optional

import psycopg
from psycopg.types.json import Jsonb

from ..config import ROOT

AUDIT_PATH = ROOT / "logs" / "docgen_audit.jsonl"
_LOCK = threading.Lock()
_SAFE_STR = re.compile(r"^[A-Za-z0-9_.:\-]{1,40}$")
_COLUMNS = ("id, business_id, kind, fmt, context, ir, sha256, status, flags, metrics, model_used, duration_ms, "
            "rating, feedback, created_at, reviewed_at")


def ensure(conn: psycopg.Connection) -> None:
    """Idempotent DDL, same pattern as journey.ensure."""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS generated_documents (
               id          BIGSERIAL PRIMARY KEY,
               business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
               kind        TEXT        NOT NULL,
               fmt         TEXT        NOT NULL,
               context     JSONB       NOT NULL DEFAULT '{}'::jsonb,
               ir          JSONB,
               sha256      TEXT,
               status      TEXT        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed')),
               flags       JSONB       NOT NULL DEFAULT '[]'::jsonb,
               metrics     JSONB       NOT NULL DEFAULT '{}'::jsonb,
               model_used  TEXT,
               duration_ms INTEGER,
               rating      SMALLINT    CHECK (rating BETWEEN 1 AND 5),
               feedback    TEXT,
               created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
               reviewed_at TIMESTAMPTZ)""")
    conn.execute("CREATE INDEX IF NOT EXISTS generated_documents_business_idx "
                 "ON generated_documents (business_id, created_at DESC)")
    conn.commit()


def _row(r: tuple) -> dict:
    (id_, bid, kind, fmt, context, ir, sha, status, flags, metrics, model, ms, rating, feedback, created, reviewed) = r
    return {"id": id_, "business_id": bid, "kind": kind, "fmt": fmt, "context": context or {}, "ir": ir, "sha256": sha,
            "status": status, "flags": flags or [], "metrics": metrics or {}, "model_used": model, "duration_ms": ms,
            "rating": rating, "feedback": feedback, "created_at": created.isoformat() if created else None,
            "reviewed_at": reviewed.isoformat() if reviewed else None}


def save(conn: psycopg.Connection, business_id: int, kind: str, fmt: str, context: dict, ir: Optional[dict],
         sha256: str, flags: list[dict], metrics: dict, model_used: str, duration_ms: int) -> int:
    """Store one generated document as a DRAFT and return its id. `ir` is None for a document built by an
    existing PDF agent (dossier, application, dpr). There is no status argument on purpose."""
    row = conn.execute(
        """INSERT INTO generated_documents
               (business_id, kind, fmt, context, ir, sha256, flags, metrics, model_used, duration_ms)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (business_id, kind, fmt, Jsonb(context or {}), Jsonb(ir) if ir is not None else None, sha256,
         Jsonb(flags or []), Jsonb(metrics or {}), model_used, int(duration_ms))).fetchone()
    conn.commit()
    return int(row[0])


def get(conn: psycopg.Connection, business_id: int, doc_id: int) -> Optional[dict]:
    """One document, only if it belongs to this business. None otherwise (same answer for 'missing' and 'not yours')."""
    r = conn.execute(f"SELECT {_COLUMNS} FROM generated_documents WHERE id=%s AND business_id=%s",
                     (doc_id, business_id)).fetchone()
    return _row(r) if r else None


def list_for(conn: psycopg.Connection, business_id: int, limit: int = 20) -> list[dict]:
    """Newest first, without the stored document body."""
    rows = conn.execute(f"SELECT {_COLUMNS} FROM generated_documents WHERE business_id=%s ORDER BY id DESC LIMIT %s",
                        (business_id, max(1, min(int(limit), 200)))).fetchall()
    out = []
    for r in rows:
        d = _row(r)
        d["has_ir"] = d.pop("ir") is not None
        out.append(d)
    return out


def mark_reviewed(conn: psycopg.Connection, business_id: int, doc_id: int) -> dict:
    """The only way a document becomes 'reviewed'. Raises ValueError if the document is not this business's."""
    conn.execute("UPDATE generated_documents SET status='reviewed', reviewed_at=COALESCE(reviewed_at, now()) "
                 "WHERE id=%s AND business_id=%s", (doc_id, business_id))
    conn.commit()
    d = get(conn, business_id, doc_id)
    if d is None:
        raise ValueError("no such document for this business")
    return d


def record_feedback(conn: psycopg.Connection, business_id: int, doc_id: int, rating: int, note: str = "") -> dict:
    """Owner rating 1 to 5 and an optional note. Raises ValueError for a bad rating or a document that is not theirs."""
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValueError("rating must be a whole number from 1 to 5")
    note = (note or "").strip()
    if len(note) > 1000:
        raise ValueError("feedback note is too long (1000 characters at most)")
    cur = conn.execute("UPDATE generated_documents SET rating=%s, feedback=%s WHERE id=%s AND business_id=%s",
                       (rating, note or None, doc_id, business_id))
    conn.commit()
    if cur.rowcount == 0:
        raise ValueError("no such document for this business")
    return get(conn, business_id, doc_id)  # type: ignore[return-value]


# ------------------------------------------------------------------------- audit log
def _safe_metrics(metrics: dict) -> dict:
    """Only numbers, booleans and short code-like strings survive; nested dicts are filtered the same way.
    Free text of any kind is dropped, so a metric can never carry document content."""
    out: dict[str, Any] = {}
    for k, v in (metrics or {}).items():
        key = str(k)
        if isinstance(v, bool) or isinstance(v, (int, float)):
            out[key] = v
        elif isinstance(v, str) and _SAFE_STR.match(v):
            out[key] = v
        elif isinstance(v, dict):
            sub = _safe_metrics(v)
            if sub:
                out[key] = sub
        elif isinstance(v, (list, tuple)) and all(isinstance(x, str) and _SAFE_STR.match(x) for x in v):
            out[key] = list(v)
    return out


def audit_log(entry: dict) -> None:
    """Append one JSON line. `entry` is reduced to an allow-list of fields, so a caller cannot leak content by
    accident. Never raises: an unwritable log must not break document generation."""
    line = {
        "ts": entry.get("ts") or datetime.now(timezone.utc).isoformat(),
        "event": str(entry.get("event", "generate")),
        "doc_id": entry.get("doc_id"),
        "business_id": entry.get("business_id"),
        "kind": entry.get("kind"),
        "fmt": entry.get("fmt"),
        "sha256": entry.get("sha256"),
        "context_keys": sorted(str(k) for k in (entry.get("context_keys") or [])),
        "flag_codes": sorted({str(c) for c in (entry.get("flag_codes") or [])}),
        "section_statuses": {str(k): str(v) for k, v in (entry.get("section_statuses") or {}).items()},
        "metrics": _safe_metrics(entry.get("metrics") or {}),
        "model_used": entry.get("model_used"),
        "duration_ms": entry.get("duration_ms"),
        "review_required": entry.get("review_required"),
    }
    try:
        with _LOCK:
            AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(AUDIT_PATH, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as exc:   # pragma: no cover - disk problems
        print(f"[docgen] could not write {AUDIT_PATH}: {exc}", file=sys.stderr)
