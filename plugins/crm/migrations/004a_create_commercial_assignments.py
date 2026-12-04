from __future__ import annotations

from typing import Any

from plugins.crm.backend.models import CrmCustomerCommercialAssignment

revision = "0004a"


def _create_table(table: Any, bind) -> None:
    table.create(bind=bind, checkfirst=True)


def upgrade(db) -> None:
    bind = db.connection()
    _create_table(CrmCustomerCommercialAssignment.__table__, bind)


def downgrade(db) -> None:
    bind = db.connection()
    CrmCustomerCommercialAssignment.__table__.drop(bind=bind, checkfirst=True)
