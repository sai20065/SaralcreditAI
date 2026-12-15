"""Point the tests at a separate database when PGDATABASE_TEST is set (see migrations/manual_app_role.sql)."""

import os

if os.environ.get("PGDATABASE_TEST"):
    os.environ["PGDATABASE"] = os.environ["PGDATABASE_TEST"]
