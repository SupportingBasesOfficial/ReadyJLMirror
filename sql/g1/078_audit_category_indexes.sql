-- F2-04: audit_event enrichment — category GENERATED, ip/ua/session_ref, perf indexes.
-- category = split_part(action, '.', 1) — permite filtrar por domínio (auth, platform, etc.)
-- sem custo de coluna extra em writes (STORED GENERATED).

ALTER TABLE audit.audit_event
    ADD COLUMN IF NOT EXISTS category TEXT
        GENERATED ALWAYS AS (split_part(action, '.', 1)) STORED,
    ADD COLUMN IF NOT EXISTS ip_address INET,
    ADD COLUMN IF NOT EXISTS user_agent TEXT,
    ADD COLUMN IF NOT EXISTS session_ref TEXT;

-- Filtro por actor (quem fez) — queries de investigação por usuário
CREATE INDEX IF NOT EXISTS audit_event_actor_idx
    ON audit.audit_event (tenant_id, actor_id, occurred_at DESC);

-- Filtro por domínio (category) — relatórios por tipo de evento
CREATE INDEX IF NOT EXISTS audit_event_category_idx
    ON audit.audit_event (tenant_id, category, occurred_at DESC);
