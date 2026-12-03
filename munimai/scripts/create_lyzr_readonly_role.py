"""
Create (or re-key) the read-only Postgres login used by the Lyzr tools.
SELECT on scheme_clauses only. Idempotent. Run from munimai/:

    python -m scripts.create_lyzr_readonly_role
"""

from __future__ import annotations

import os
import secrets

import psycopg
from psycopg import sql

from backend.config import ROOT, DBSettings

ROLE = "lyzr_readonly"


def main() -> None:
    db = DBSettings.from_env()
    password = os.environ.get("LYZR_DB_PASSWORD") or secrets.token_urlsafe(32)
    role = sql.Identifier(ROLE)
    with psycopg.connect(db.conninfo) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone()
        verb = sql.SQL("ALTER" if exists else "CREATE")
        conn.execute(sql.SQL(
            "{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 5 PASSWORD {}"
        ).format(verb, role, sql.Literal(password)))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(db.dbname), role))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        conn.execute(sql.SQL("GRANT SELECT ON scheme_clauses TO {}").format(role))
        conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
        conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '10s'").format(role))

    if not os.environ.get("LYZR_DB_PASSWORD"):
        with (ROOT / ".env").open("a", encoding="utf-8") as f:
            f.write(f"\n# Read-only login for the Lyzr tools (SELECT on scheme_clauses only)\n"
                    f"LYZR_DB_PASSWORD={password}\n")
    print(f"role {ROLE} {'updated' if exists else 'created'}")


if __name__ == "__main__":
    main()
