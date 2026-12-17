-- F3-10: Portal invite & session — acesso externo do cliente final
--
-- Fluxo:
--   1. Admin cria portal_invite → recebe link com token bruto
--   2. Cliente abre link → POST /api/v1/portal/redeem → recebe portal_session token
--   3. Cliente usa token como X-Portal-Token em chamadas ao /api/v1/portal/*

-- Convites gerados pelo admin do MSP/tenant
CREATE TABLE IF NOT EXISTS g1.portal_invite (
    invite_id       UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT        NOT NULL REFERENCES g1.tenants(tenant_id) ON DELETE CASCADE,
    created_by      TEXT        NOT NULL REFERENCES g1.principals(principal_id),
    email           TEXT        NOT NULL,
    token_digest    TEXT        NOT NULL UNIQUE,  -- sha256(raw_token)
    expires_at      TIMESTAMPTZ NOT NULL,
    redeemed_at     TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS portal_invite_tenant
    ON g1.portal_invite (tenant_id, created_at DESC);

CREATE INDEX IF NOT EXISTS portal_invite_digest
    ON g1.portal_invite (token_digest)
    WHERE redeemed_at IS NULL AND revoked_at IS NULL;

-- Sessões abertas após resgate do invite
CREATE TABLE IF NOT EXISTS g1.portal_session (
    session_id      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    invite_id       UUID        NOT NULL REFERENCES g1.portal_invite(invite_id) ON DELETE CASCADE,
    tenant_id       TEXT        NOT NULL,
    email           TEXT        NOT NULL,
    token_digest    TEXT        NOT NULL UNIQUE,  -- sha256(raw_session_token)
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at    TIMESTAMPTZ
);

-- Partial predicate removed: now() is STABLE, not IMMUTABLE — PostgreSQL
-- rejects it in index predicates. The token_digest column index suffices;
-- expiry filtering happens in the query WHERE clause.
CREATE INDEX IF NOT EXISTS portal_session_digest
    ON g1.portal_session (token_digest);

-- Worker BYPASSRLS tem acesso para criar sessões e validar tokens
GRANT SELECT, INSERT, UPDATE ON g1.portal_invite  TO jlmirror_worker;
GRANT SELECT, INSERT, UPDATE ON g1.portal_session TO jlmirror_worker;

-- App role tem acesso completo para a lógica do middleware e dos routers
GRANT SELECT, INSERT, UPDATE, DELETE ON g1.portal_invite  TO jlmirror_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON g1.portal_session TO jlmirror_app;
