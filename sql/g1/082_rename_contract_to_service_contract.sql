-- F3-08: Renomear g1.contract → g1.service_contract
-- Tabelas filhas (contract_hour_entry, contract_closure) mantêm seus nomes;
-- FKs em PostgreSQL são por OID, não por nome — continuam válidas sem re-grant.

BEGIN;

ALTER TABLE g1.contract RENAME TO service_contract;

-- Renomear índices para consistência
ALTER INDEX IF EXISTS contract_tenant RENAME TO service_contract_tenant;
ALTER INDEX IF EXISTS contract_status RENAME TO service_contract_status;

COMMIT;
