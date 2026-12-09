-- Migration 033: Add FORCE ROW LEVEL SECURITY to monitoring.maintenance_window.
--
-- Migration 020_maintenance_window.sql applied ENABLE RLS and a tenant policy
-- but omitted FORCE RLS, leaving the table owner able to bypass isolation.

BEGIN;

ALTER TABLE monitoring.maintenance_window FORCE ROW LEVEL SECURITY;

COMMIT;
