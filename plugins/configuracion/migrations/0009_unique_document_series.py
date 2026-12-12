"""Enforce one canonical document series per tenant/type/series identity.

Auto-created series are inserted under an advisory lock, and this unique index
is the final arbiter under concurrency.  ``COALESCE(branch_id, '')`` makes the
tenant-wide series (``branch_id IS NULL``) comparable with branch-scoped ones.
"""

from sqlalchemy import text

revision = "0009"

INDEX_NAME = "uq_cfg_document_series_canonical"


def upgrade(db) -> None:
    db.connection().execute(
        text(
            f"""
            CREATE UNIQUE INDEX IF NOT EXISTS {INDEX_NAME}
            ON cfg_document_series (tenant_id, COALESCE(branch_id, ''), document_type, series)
            """
        )
    )


def downgrade(db) -> None:
    # Reversible: only the index is removed; no rows or series are touched.
    db.connection().execute(text(f"DROP INDEX IF EXISTS {INDEX_NAME}"))
