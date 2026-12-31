"""Opaque public identifiers for archived fiscal artifacts.

Public download links no longer expose the internal object key
(tenant/RUC/series/filename and its ``.xml`` extension).  Each archive row gets
a random 128-bit token and is served from ``d/{token}``.
"""

from sqlalchemy import text

revision = "0021"


def upgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            "ALTER TABLE fiscal_artifact_archives "
            "ADD COLUMN IF NOT EXISTS public_token VARCHAR(32)"
        )
    )
    bind.execute(
        text(
            """
            UPDATE fiscal_artifact_archives
            SET public_token = substr(
                md5(id || ':' || random()::text || ':' || clock_timestamp()::text),
                1,
                32
            )
            WHERE public_token IS NULL
            """
        )
    )
    bind.execute(
        text(
            "ALTER TABLE fiscal_artifact_archives "
            "ALTER COLUMN public_token SET NOT NULL"
        )
    )
    bind.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS "
            "uq_fiscal_artifact_archive_public_token "
            "ON fiscal_artifact_archives (public_token)"
        )
    )
    # Archived objects were uploaded under the legacy structured key. Requeue
    # them so the Rust worker publishes them under the opaque ``d/{token}`` key.
    bind.execute(
        text(
            """
            UPDATE fiscal_artifact_archives
            SET status = 'PENDING',
                attempt_count = 0,
                available_at = now(),
                locked_by = NULL,
                locked_until = NULL,
                bucket = NULL,
                object_key = NULL,
                etag = NULL,
                archived_size = NULL,
                archived_at = NULL,
                last_error_code = NULL,
                last_error_message = NULL,
                updated_at = now()
            WHERE status = 'ARCHIVED'
              AND (object_key IS NULL OR object_key NOT LIKE 'd/%')
            """
        )
    )


def downgrade(db) -> None:
    bind = db.connection()
    bind.execute(
        text(
            "DROP INDEX IF EXISTS uq_fiscal_artifact_archive_public_token"
        )
    )
    bind.execute(
        text(
            "ALTER TABLE fiscal_artifact_archives "
            "DROP COLUMN IF EXISTS public_token"
        )
    )
