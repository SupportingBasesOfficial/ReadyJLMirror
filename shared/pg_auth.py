"""Production authority adapters backed by PostgreSQL.

Implements the authority ports from jlmirror_authority using g1 schema
tables. Use in production deployments; DevSessionStore/DevFenceStore
remain for development only.

PgFenceStore uses psycopg sync because FenceAuthorityPort is a sync
protocol and fence operations are rare (tenant bootstrap, epoch transitions).
Blocking the event loop briefly for fence CAS is acceptable; if this ever
shows in profiles, convert to run_in_executor or refactor to async protocol.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

_DSN_KEYS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")


def _build_dsn() -> str:
    return (
        f"host={os.environ.get('DB_HOST', 'localhost')} "
        f"port={os.environ.get('DB_PORT', '5432')} "
        f"dbname={os.environ.get('DB_NAME', 'jlmirror')} "
        f"user={os.environ.get('DB_USER', 'jlmirror_app')} "
        f"password={os.environ.get('DB_PASSWORD', '')}"
    )


class PgFenceStore:
    """PostgreSQL-backed fence authority for production.

    Thread-safe: each operation opens a short-lived sync connection.
    FenceAuthorityPort protocol is synchronous; psycopg sync is used
    to match without blocking a shared connection.
    """

    def __init__(self, dsn: Optional[str] = None) -> None:
        self._dsn = dsn or _build_dsn()

    def _connect(self):  # returns psycopg.Connection
        import psycopg  # noqa: PLC0415
        return psycopg.connect(self._dsn, autocommit=False)

    def current(self, fence_scope_id: str):
        from jlmirror_authority.fencing import FenceRecord  # noqa: PLC0415
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT fence_scope_id, current_fence_epoch, "
                    "       current_generation_id, authority_state "
                    "  FROM g1.fence_records WHERE fence_scope_id = %s",
                    (fence_scope_id,),
                )
                row = cur.fetchone()
            if row is None:
                return None
            return FenceRecord(
                fence_scope_id=row[0],
                current_fence_epoch=row[1],
                current_generation_id=row[2],
                authority_state=row[3],
            )
        except Exception as exc:
            logger.error("fence: current() DB error for %s: %s", fence_scope_id, exc)
            return None

    def acquire_successor(
        self,
        *,
        fence_scope_id: str,
        expected_predecessor_epoch: int,
        expected_predecessor_generation_id: str,
        successor_generation_id: str,
        successor_state: str,
    ):
        from jlmirror_authority.fencing import FenceRecord  # noqa: PLC0415
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    UPDATE g1.fence_records
                       SET current_fence_epoch   = current_fence_epoch + 1,
                           current_generation_id = %s,
                           authority_state       = %s,
                           updated_at            = now()
                     WHERE fence_scope_id          = %s
                       AND current_fence_epoch     = %s
                       AND current_generation_id   = %s
                     RETURNING fence_scope_id, current_fence_epoch,
                               current_generation_id, authority_state
                    """,
                    (
                        successor_generation_id,
                        successor_state,
                        fence_scope_id,
                        expected_predecessor_epoch,
                        expected_predecessor_generation_id,
                    ),
                )
                row = cur.fetchone()
                conn.commit()
            if row is None:
                return None
            return FenceRecord(
                fence_scope_id=row[0],
                current_fence_epoch=row[1],
                current_generation_id=row[2],
                authority_state=row[3],
            )
        except Exception as exc:
            logger.error("fence: acquire_successor() DB error for %s: %s", fence_scope_id, exc)
            return None

    def bootstrap(self, fence_scope_id: str, generation_id: str):
        from jlmirror_authority.fencing import (  # noqa: PLC0415
            EFFECT_ELIGIBLE_FENCE_AUTHORITY_STATE,
            FenceRecord,
        )
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO g1.fence_records
                           (fence_scope_id, current_fence_epoch,
                            current_generation_id, authority_state)
                    VALUES (%s, 1, %s, %s)
                    ON CONFLICT (fence_scope_id) DO NOTHING
                    """,
                    (fence_scope_id, generation_id,
                     EFFECT_ELIGIBLE_FENCE_AUTHORITY_STATE),
                )
                conn.commit()
            return self.current(fence_scope_id) or FenceRecord(
                fence_scope_id=fence_scope_id,
                current_fence_epoch=1,
                current_generation_id=generation_id,
                authority_state=EFFECT_ELIGIBLE_FENCE_AUTHORITY_STATE,
            )
        except Exception as exc:
            logger.error("fence: bootstrap() DB error for %s: %s", fence_scope_id, exc)
            from jlmirror_authority.fencing import (  # noqa: PLC0415
                EFFECT_ELIGIBLE_FENCE_AUTHORITY_STATE,
                FenceRecord,
            )
            return FenceRecord(
                fence_scope_id=fence_scope_id,
                current_fence_epoch=1,
                current_generation_id=generation_id,
                authority_state=EFFECT_ELIGIBLE_FENCE_AUTHORITY_STATE,
            )
