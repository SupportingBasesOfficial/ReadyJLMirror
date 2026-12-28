"""Application configuration loaded from environment variables.

All values have safe development defaults so the application can start
without a populated .env file. Production deployments must override
the secrets and connection strings explicitly.

Secrets (db_password, bff_internal_secret, keycloak_client_secret)
resolve through `_secret`: mounted file > env var > dev default.
`SECRETS_DIR` (default /run/secrets) follows the docker-secrets
pattern — injectable by Vault/OpenBao agents without code changes.
The dev default is development-only: outside `APP_ENVIRONMENT=
development` an unresolved secret fails settings construction.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def _secret(*file_names: str, env_name: str, default: str) -> str:
    """Resolve a secret: mounted file > env var > dev default.

    Multiple file names are tried in order (e.g. a per-role
    `db_password_jlmirror_app` before a generic `db_password`).

    Fail closed: outside development a missing secret raises at
    settings construction — a known dev default must never be
    silently usable where it authenticates a trust boundary.
    """
    secrets_dir = os.environ.get("SECRETS_DIR", "/run/secrets")
    for file_name in file_names:
        try:
            value = (Path(secrets_dir) / file_name).read_text(
                encoding="utf-8").strip()
            if value:
                return value
        except (OSError, ValueError):
            pass
    value = os.environ.get(env_name, "")
    if _env("APP_ENVIRONMENT", "development") != "development":
        if not value:
            raise RuntimeError(
                f"{env_name} is required outside development "
                f"(no mounted file or env var resolved)")
        if value == default:
            raise RuntimeError(
                f"{env_name} still holds the development default — "
                f"refusing to start outside development")
    return value or default


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the ReadyJLMirror application."""

    environment: str = field(default_factory=lambda: _env("APP_ENVIRONMENT", "development"))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))
    log_format: str = field(default_factory=lambda: _env("LOG_FORMAT", "json"))

    # Database
    db_host: str = field(default_factory=lambda: _env("DB_HOST", "localhost"))
    db_port: int = field(default_factory=lambda: int(_env("DB_PORT", "5432")))
    db_name: str = field(default_factory=lambda: _env("DB_NAME", "jlmirror"))
    db_user: str = field(default_factory=lambda: _env("DB_USER", "jlmirror_app"))
    db_password: str = field(
        default_factory=lambda: _secret(
            f"db_password_{_env('DB_USER', 'jlmirror_app')}", "db_password",
            env_name="DB_PASSWORD", default="jlmirror_dev")
    )
    db_schema: str = field(default_factory=lambda: _env("DB_SCHEMA", "public"))
    db_pool_min: int = field(default_factory=lambda: int(_env("DB_POOL_MIN", "5")))
    db_pool_max: int = field(default_factory=lambda: int(_env("DB_POOL_MAX", "50")))

    # API
    api_host: str = field(default_factory=lambda: _env("API_HOST", "0.0.0.0"))
    api_port: int = field(default_factory=lambda: int(_env("API_PORT", "8000")))
    api_version: str = field(default_factory=lambda: _env("API_VERSION", "v1"))

    # BFF (G1 identity + tenant + protected shell)
    bff_host: str = field(default_factory=lambda: _env("BFF_HOST", "0.0.0.0"))
    bff_port: int = field(default_factory=lambda: int(_env("BFF_PORT", "8080")))
    bff_public_url: str = field(default_factory=lambda: _env("BFF_PUBLIC_URL", "http://localhost:8080"))
    api_internal_url: str = field(default_factory=lambda: _env("API_INTERNAL_URL", "http://localhost:8000"))

    # Internal trust: BFF -> API signed context (dev HMAC; production = SPIRE/mTLS)
    bff_internal_secret: str = field(
        default_factory=lambda: _secret(
            "bff_internal_secret",
            env_name="BFF_INTERNAL_SECRET",
            default="dev-internal-secret-change-me")
    )

    # Keycloak / OIDC (IR-D-001 candidate: Keycloak 26.7.x)
    keycloak_internal_url: str = field(
        default_factory=lambda: _env("KEYCLOAK_INTERNAL_URL", "http://localhost:8180")
    )
    keycloak_public_url: str = field(
        default_factory=lambda: _env("KEYCLOAK_PUBLIC_URL", "http://localhost:8180")
    )
    keycloak_realm: str = field(default_factory=lambda: _env("KEYCLOAK_REALM", "jlmirror"))
    keycloak_client_id: str = field(default_factory=lambda: _env("KEYCLOAK_CLIENT_ID", "jlmirror-bff"))
    keycloak_client_secret: str = field(
        default_factory=lambda: _secret(
            "keycloak_client_secret",
            env_name="KEYCLOAK_CLIENT_SECRET",
            default="dev-bff-secret-change-me")
    )
    keycloak_admin_user: str = field(
        default_factory=lambda: _env("KEYCLOAK_ADMIN", "admin")
    )
    keycloak_admin_password: str = field(
        default_factory=lambda: _secret(
            "keycloak_admin_password",
            env_name="KEYCLOAK_ADMIN_PASSWORD",
            default="")
    )

    # Session policy
    session_lifetime_hours: int = field(
        default_factory=lambda: int(_env("SESSION_LIFETIME_HOURS", "8"))
    )
    cookie_secure: bool = field(
        default_factory=lambda: _env("COOKIE_SECURE", "true").lower() == "true"
    )

    # Web Push (VAPID — RFC 8292)
    vapid_private_key: str = field(
        default_factory=lambda: _env("VAPID_PRIVATE_KEY", "")
    )
    vapid_public_key: str = field(
        default_factory=lambda: _env("VAPID_PUBLIC_KEY", "")
    )
    vapid_claims_email: str = field(
        default_factory=lambda: _env("VAPID_CLAIMS_EMAIL", "push@jlinformatica.com.br")
    )

    # Dev-only auth bypass: simulates the OIDC callback without Keycloak.
    # MUST be false in production. Only honored when environment=development.
    dev_auth_bypass: bool = field(
        default_factory=lambda: _env("DEV_AUTH_BYPASS", "false").lower() == "true"
    )

    # Authority (development adapter)
    dev_principal_id: str = field(default_factory=lambda: _env("DEV_PRINCIPAL_ID", "dev-local-user"))
    dev_tenant_id: str = field(default_factory=lambda: _env("DEV_TENANT_ID", "tenant:dev"))
    dev_credential_generation: str = field(
        default_factory=lambda: _env("DEV_CREDENTIAL_GENERATION", "credential-gen-dev-1")
    )
    # Role granted to JIT-provisioned principals in development (never used in production).
    dev_jit_role: str = field(default_factory=lambda: _env("DEV_JIT_ROLE", "admin"))

    # SSH credential at-rest encryption (Fernet key, URL-safe base64, 32 bytes).
    # Empty in dev = plaintext storage. Required in production for new credentials.
    automation_cred_enc_key: str = field(
        default_factory=lambda: _env("AUTOMATION_CRED_ENC_KEY", "")
    )

    # SMTP password at-rest encryption (Fernet key, URL-safe base64, 32 bytes).
    # Empty in dev = plaintext storage. Required in production for new settings.
    smtp_password_enc_key: str = field(
        default_factory=lambda: _env("SMTP_PASSWORD_ENC_KEY", "")
    )

    # Worker
    worker_poll_interval_seconds: int = field(
        default_factory=lambda: int(_env("WORKER_POLL_INTERVAL_SECONDS", "5"))
    )
    worker_outbox_batch_size: int = field(
        default_factory=lambda: int(_env("WORKER_OUTBOX_BATCH_SIZE", "10"))
    )

    @property
    def db_dsn(self) -> str:
        return (
            f"postgresql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
            f"?connect_timeout=5"
        )

    @property
    def db_dsn_safe(self) -> str:
        """DSN with password masked — safe to log or include in error messages."""
        return (
            f"postgresql://{self.db_user}:***"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


settings = Settings()


def get_settings() -> Settings:
    """Return the current settings instance (for FastAPI dependency injection)."""
    return settings


EnvironmentClass = Literal["development", "staging", "production"]
