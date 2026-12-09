-- Migration 004: Add FORCE ROW LEVEL SECURITY to alerting.alert_snooze.
--
-- Migration 003_g21_alert_snooze.sql applied ENABLE RLS and a tenant policy
-- but omitted FORCE RLS, leaving the table owner able to bypass isolation.
--
-- This patch closes the gap without changing the existing policy.

BEGIN;

ALTER TABLE alerting.alert_snooze FORCE ROW LEVEL SECURITY;

COMMIT;
