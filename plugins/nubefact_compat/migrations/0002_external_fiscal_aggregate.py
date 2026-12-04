from sqlalchemy import text

revision = "0002"
down_revision = "0001"


def upgrade(db) -> None:
    bind = db.connection()
    columns = (
        ("transport_status", "VARCHAR(24) NOT NULL DEFAULT 'PREPARED'"),
        ("tax_status", "VARCHAR(32) NOT NULL DEFAULT 'PENDING'"),
        ("adapter_payload_json", "TEXT"), ("adapter_response_json", "TEXT"),
        ("xml_base64", "TEXT"), ("cdr_zip_base64", "TEXT"),
        ("cdr_code", "VARCHAR(16)"), ("cdr_description", "TEXT"),
    )
    for name, definition in columns:
        bind.execute(text(f"ALTER TABLE nubefact_requests ADD COLUMN IF NOT EXISTS {name} {definition}"))


def downgrade(db) -> None:
    bind = db.connection()
    for name in ("cdr_description", "cdr_code", "cdr_zip_base64", "xml_base64", "adapter_response_json", "adapter_payload_json", "tax_status", "transport_status"):
        bind.execute(text(f"ALTER TABLE nubefact_requests DROP COLUMN IF EXISTS {name}"))
