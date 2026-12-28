-- Add severity and title columns that the client portal reads but
-- were missing from the initial alerting.alert DDL.
-- These are populated by the alerting worker; existing rows are NULL.
ALTER TABLE alerting.alert
    ADD COLUMN IF NOT EXISTS severity TEXT NULL
        CHECK (severity IS NULL OR severity IN ('critical', 'warning', 'info', 'unknown')),
    ADD COLUMN IF NOT EXISTS title    TEXT NULL;
