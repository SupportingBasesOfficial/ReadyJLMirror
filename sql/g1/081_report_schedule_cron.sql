-- F3-07: Suporte a cron expression em report schedules
-- interval_secs vira nullable; cron_expression + timezone adicionados.
-- Constraint garante que pelo menos um dos dois modos está configurado.

BEGIN;

ALTER TABLE g1.report_schedule
    ALTER COLUMN interval_secs DROP NOT NULL;

ALTER TABLE g1.report_schedule
    ADD COLUMN IF NOT EXISTS cron_expression TEXT,
    ADD COLUMN IF NOT EXISTS timezone        TEXT NOT NULL DEFAULT 'UTC';

ALTER TABLE g1.report_schedule
    ADD CONSTRAINT report_schedule_mode_check
    CHECK (interval_secs IS NOT NULL OR cron_expression IS NOT NULL);

COMMIT;
