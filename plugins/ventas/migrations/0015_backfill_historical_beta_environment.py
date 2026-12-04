from sqlalchemy import text

revision = "0015"


def upgrade(db):
    """Label emissions accepted by the former beta-only adapter.

    Before environment was persisted, the adapter had no production transport.
    Restricting this to successful emissions with a fiscal snapshot avoids
    making claims about drafts, failures, or incomplete historical records.
    """
    db.connection().execute(
        text(
            """
            UPDATE fiscal_emissions
               SET environment = 'BETA'
             WHERE (environment IS NULL OR BTRIM(environment) = '')
               AND status IN ('ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS')
               AND request_payload IS NOT NULL
               AND BTRIM(request_payload) <> ''
            """
        )
    )


def downgrade(db):
    # Historical provenance must not be erased once established.
    pass
