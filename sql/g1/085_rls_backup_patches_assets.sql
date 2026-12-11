-- RLS para tabelas de backup, patches e assets sem isolamento de tenant.
-- Padrão idêntico ao 079_rls_batch.sql: política usa jlmirror.tenant_id GUC.

BEGIN;

-- Backup
ALTER TABLE g1.backup_job      ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.backup_job      FORCE  ROW LEVEL SECURITY;
ALTER TABLE g1.backup_snapshot ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.backup_snapshot FORCE  ROW LEVEL SECURITY;

DROP POLICY IF EXISTS backup_job_tenant      ON g1.backup_job;
DROP POLICY IF EXISTS backup_snapshot_tenant ON g1.backup_snapshot;
CREATE POLICY backup_job_tenant      ON g1.backup_job
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));
CREATE POLICY backup_snapshot_tenant ON g1.backup_snapshot
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

-- Patches
ALTER TABLE g1.patch_scan ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.patch_scan FORCE  ROW LEVEL SECURITY;
ALTER TABLE g1.patch      ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.patch      FORCE  ROW LEVEL SECURITY;
ALTER TABLE g1.patch_job  ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.patch_job  FORCE  ROW LEVEL SECURITY;

DROP POLICY IF EXISTS patch_scan_tenant ON g1.patch_scan;
DROP POLICY IF EXISTS patch_tenant      ON g1.patch;
DROP POLICY IF EXISTS patch_job_tenant  ON g1.patch_job;
CREATE POLICY patch_scan_tenant ON g1.patch_scan
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));
CREATE POLICY patch_tenant ON g1.patch
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));
CREATE POLICY patch_job_tenant ON g1.patch_job
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

-- Assets
ALTER TABLE g1.asset ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.asset FORCE  ROW LEVEL SECURITY;

DROP POLICY IF EXISTS asset_tenant ON g1.asset;
CREATE POLICY asset_tenant ON g1.asset
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

COMMIT;
