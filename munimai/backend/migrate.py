"""Apply backend/migrations/*.sql once each, then import the old JSON market ledger.

Run from munimai/:  python -m backend.migrate
"""

from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from .config import DBSettings

_DIR = Path(__file__).parent / "migrations"


def _statements(sql: str) -> list[str]:
    """Split on ';'. The migration files hold no functions or semicolons inside strings."""
    body = "\n".join(ln for ln in sql.splitlines() if not ln.strip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]


def apply(conn: psycopg.Connection) -> list[str]:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
    done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    applied = []
    for path in sorted(_DIR.glob("[0-9]*.sql")):
        if path.name in done:
            continue
        # autocommit: CREATE INDEX CONCURRENTLY cannot run inside a transaction
        for stmt in _statements(path.read_text(encoding="utf-8")):
            conn.execute(stmt)
        conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
        applied.append(path.name)
    return applied


def import_ledger_json(conn: psycopg.Connection) -> dict:
    """Copy market_ledger.json into the tables. Safe to run again; the JSON file is left in place."""
    from . import market_ledger

    data = market_ledger._load()
    with conn.transaction():
        for u in data["unlocks"]:
            conn.execute("INSERT INTO market_unlocks (id, bank_id, file_id, fee, purpose, at) VALUES (%s,%s,%s,%s,%s,%s)"
                         " ON CONFLICT DO NOTHING",
                         (u["id"], u["bank_id"], u["file_id"], u.get("fee", 0), u.get("purpose", "credit underwriting"), u["at"]))
        for e in data["events"]:
            detail = {k: v for k, v in e.items() if k not in ("id", "at", "kind", "file_id", "bank_id")}
            conn.execute("INSERT INTO market_events (id, at, kind, file_id, bank_id, detail) VALUES (%s,%s,%s,%s,%s,%s)"
                         " ON CONFLICT DO NOTHING",
                         (e["id"], e["at"], e["kind"], e.get("file_id"), e.get("bank_id"), Jsonb(detail)))
        for file_id, msgs in data["threads"].items():
            for m in msgs:
                conn.execute("INSERT INTO market_threads (id, file_id, bank_id, question, answer, asked_at, answered_at)"
                             " VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                             (m["id"], file_id, m.get("bank_id") or "", m["question"], m.get("answer"), m["asked_at"], m.get("answered_at")))
        for r in data["revoked"]:
            conn.execute("INSERT INTO market_revoked (file_id, by_who, at) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                         (r["file_id"], r.get("by", "owner"), r["at"]))
        for g in data["grievances"]:
            conn.execute("INSERT INTO market_grievances (id, file_id, bank_id, body, contact, at, status, officer)"
                         " VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                         (g["id"], g.get("file_id"), g.get("bank_id"), g["text"], g.get("contact", ""), g["at"],
                          g.get("status", "received"), g.get("officer", market_ledger.GRIEVANCE_OFFICER["name"])))
    return {"unlocks": len(data["unlocks"]), "events": len(data["events"]),
            "messages": sum(len(v) for v in data["threads"].values())}


def main() -> None:
    with psycopg.connect(DBSettings.from_env().conninfo, autocommit=True) as conn:
        conn.execute("SET lock_timeout = '15s'")
        print("applied:", apply(conn) or "nothing new")
        print("ledger rows seen in JSON:", import_ledger_json(conn))


if __name__ == "__main__":
    main()
