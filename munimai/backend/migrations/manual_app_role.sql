-- Run by hand on the database server as the superuser. backend.migrate skips this file.
-- Purpose: the app stops connecting as a superuser. NOT yet tried against this server.
--
--   psql -d munimai -v pw="'choose-a-long-password'" -f manual_app_role.sql
--
-- Then set PGUSER=munimai_app and PGPASSWORD=... in .env and restart. To go back, restore the two .env lines.

CREATE ROLE munimai_app LOGIN PASSWORD :pw NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT CONNECT ON DATABASE munimai TO munimai_app;
GRANT USAGE, CREATE ON SCHEMA public TO munimai_app;

-- the app alters its own tables at startup, so it has to own them
SELECT format('ALTER TABLE public.%I OWNER TO munimai_app', tablename) FROM pg_tables WHERE schemaname = 'public' \gexec
SELECT format('ALTER FUNCTION %s OWNER TO munimai_app', p.oid::regprocedure)
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'public' AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e') \gexec

-- A separate database for tests (then set PGDATABASE_TEST=munimai_test before running pytest):
--   CREATE DATABASE munimai_test TEMPLATE munimai;   -- with the app stopped
-- and add to pg_hba.conf, replacing the address with your PC's Tailscale address, then reload:
--   host  munimai_test  admin  100.x.y.z/32  scram-sha-256
