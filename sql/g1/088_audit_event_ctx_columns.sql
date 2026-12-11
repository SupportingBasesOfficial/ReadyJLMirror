-- Adiciona colunas de contexto faltantes em audit.audit_event
-- ip_address, user_agent e session_ref são usadas pelo shared/audit.py
-- mas nunca foram adicionadas ao schema SQL original.
-- Sem essas colunas o INSERT falha silenciosamente, abortando a transação
-- e revertendo o browser_sessions INSERT (bug crítico de autenticação).

ALTER TABLE audit.audit_event
    ADD COLUMN IF NOT EXISTS ip_address INET NULL,
    ADD COLUMN IF NOT EXISTS user_agent TEXT NULL,
    ADD COLUMN IF NOT EXISTS session_ref TEXT NULL;

CREATE INDEX IF NOT EXISTS audit_event_session_ref_idx
    ON audit.audit_event (tenant_id, session_ref)
    WHERE session_ref IS NOT NULL;
