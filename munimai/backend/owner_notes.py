"""Per-owner recall by meaning, using the BGE-M3 embedding service. Account owners only; silent if it is down."""

from __future__ import annotations

import psycopg

from . import embed_client

KEEP = 200
MIN_SIMILARITY = 0.6


def _vector(text: str):
    got = embed_client.embed([text], timeout=6.0)
    return embed_client.to_pg(got[0]) if got else None


def add(conn: psycopg.Connection, bid: int, text: str) -> None:
    text = " ".join((text or "").split())[:300]
    if len(text) < 12 or not conn.execute("SELECT 1 FROM businesses WHERE id=%s AND owner_id IS NOT NULL", (bid,)).fetchone():
        return
    conn.execute("INSERT INTO owner_notes (business_id, body, embedding) VALUES (%s,%s,%s::vector)", (bid, text, _vector(text)))
    conn.execute("DELETE FROM owner_notes WHERE business_id=%s AND id NOT IN"
                 " (SELECT id FROM owner_notes WHERE business_id=%s ORDER BY id DESC LIMIT %s)", (bid, bid, KEEP))


def recall(conn: psycopg.Connection, bid: int, question: str, limit: int = 3) -> str:
    """A context line with this owner's earlier questions closest to the new one, or ''."""
    if not conn.execute("SELECT 1 FROM owner_notes WHERE business_id=%s LIMIT 1", (bid,)).fetchone():
        return ""
    vec = _vector(question)
    if not vec:
        return ""
    rows = conn.execute(
        "SELECT body FROM owner_notes WHERE business_id=%s AND embedding IS NOT NULL AND 1 - (embedding <=> %s::vector) >= %s"
        " ORDER BY embedding <=> %s::vector LIMIT %s", (bid, vec, MIN_SIMILARITY, vec, limit)).fetchall()
    return ("Earlier related questions from this owner: " + " | ".join(r[0] for r in rows))[:600] if rows else ""


def forget(conn: psycopg.Connection, bid: int) -> None:
    conn.execute("DELETE FROM owner_notes WHERE business_id=%s", (bid,))
