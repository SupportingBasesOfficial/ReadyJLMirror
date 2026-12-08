-- Corrige gap de segurança: alert_snooze tinha ENABLE RLS mas não FORCE RLS.
-- Sem FORCE, o owner da tabela (jlmirror_app) bypassa o isolamento de tenant.

ALTER TABLE alerting.alert_snooze FORCE ROW LEVEL SECURITY;
