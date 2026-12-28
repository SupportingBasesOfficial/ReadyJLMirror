-- Migration 104: Add ssh_key_ref column for OpenBao secret references (T1-1).
--
-- When ssh_key_ref IS NOT NULL the application stores the SSH private key in
-- OpenBao KV v2 and this column holds the KV path under jlmirror/ssh-credentials/.
-- The key_pem column is set to an empty string in that case.
--
-- When ssh_key_ref IS NULL the legacy key_pem + key_pem_encrypted path is
-- used (backward compatible with credentials created before this migration).
--
-- Resolution order at runtime:
--   1. ssh_key_ref IS NOT NULL -> OpenBao live read (no DB secret at rest)
--   2. ssh_key_ref IS NULL     -> Fernet-encrypted key_pem (existing path)
--
-- The g1 schema deliberately has no RLS; isolation is via tenant-scoped
-- connections (db_tenant_connection).  See CLAUDE.md for the rationale.

BEGIN;

ALTER TABLE g1.automation_credential
  ADD COLUMN IF NOT EXISTS ssh_key_ref TEXT;

COMMENT ON COLUMN g1.automation_credential.ssh_key_ref IS
  'OpenBao KV v2 path for the SSH private key '
  '(e.g. jlmirror/ssh-credentials/cred-<uuid>_key). '
  'NULL means key_pem holds the key (plaintext or Fernet-encrypted).';

COMMIT;
