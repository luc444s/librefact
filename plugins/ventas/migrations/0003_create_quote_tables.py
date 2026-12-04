from __future__ import annotations

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    Time,
    UniqueConstraint,
)

revision = "0003"

metadata = MetaData()

# Local stubs so the migration's foreign keys resolve without importing the
# whole kernel metadata (which would make repeated plugin loads collide).
Table("tenants", metadata, Column("id", String(36), primary_key=True))
Table("users", metadata, Column("id", String(36), primary_key=True))
quote_drafts = Table(
    "ventas_quote_drafts",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("tenant_id", String(36), ForeignKey("tenants.id"), nullable=False, index=True),
    Column("customer_id", String(36), nullable=False, index=True),
    Column("customer_name", String(255)),
    Column("status", String(50), nullable=False, index=True),
    Column("delivery_date", Date, index=True),
    Column("delivery_time", Time),
    Column("vehicle_id", String(36), index=True),
    Column("vehicle_plate", String(20)),
    Column("conditions", Text),
    Column("notes", Text),
    Column("quote_number", Integer),
    Column("issue_date", Date),
    Column("valid_until", Date),
    Column("currency", String(3), nullable=False, server_default="PEN"),
    Column("customer_contact", String(255)),
    Column("customer_document", String(50)),
    Column("customer_address", String(255)),
    Column("warehouse_name", String(255)),
    Column("seller_name", String(255)),
    Column("created_by", String(36), ForeignKey("users.id"), nullable=False, index=True),
    Column("updated_by", String(36), ForeignKey("users.id"), index=True),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
    UniqueConstraint("tenant_id", "quote_number", name="uq_quote_draft_tenant_quote_number"),
)
quote_items = Table(
    "ventas_quote_items",
    metadata,
    Column("id", String(36), primary_key=True),
    Column(
        "quote_draft_id",
        String(36),
        ForeignKey("ventas_quote_drafts.id"),
        nullable=False,
        index=True,
    ),
    Column("product_id", String(36), nullable=False, index=True),
    Column("product_name", String(255)),
    Column("quantity", Integer, nullable=False),
    Column("unit_price", Numeric(10, 2)),
    Column("line_total", Numeric(10, 2)),
    Column("unit_weight_kg", Numeric(10, 3)),
    Column("created_at", DateTime(timezone=True)),
    UniqueConstraint("quote_draft_id", "product_id", name="uq_quote_item_draft_product"),
)


def upgrade(db) -> None:
    bind = db.connection()
    quote_drafts.create(bind=bind, checkfirst=True)
    quote_items.create(bind=bind, checkfirst=True)


def downgrade(db) -> None:
    bind = db.connection()
    quote_items.drop(bind=bind, checkfirst=True)
    quote_drafts.drop(bind=bind, checkfirst=True)
