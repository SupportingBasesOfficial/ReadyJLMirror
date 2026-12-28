-- Extend backup_job target_type CHECK to include 'filesystem'.
BEGIN;

ALTER TABLE g1.backup_job
    DROP CONSTRAINT IF EXISTS backup_target_type_check;

ALTER TABLE g1.backup_job
    ADD CONSTRAINT backup_target_type_check
        CHECK (target_type IN ('local', 's3', 'sftp', 'nfs', 'rsync', 'filesystem'));

COMMIT;
