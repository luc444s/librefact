from __future__ import annotations

import os
import threading
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from plugins.ventas.facturacion.backend.credit_notes import service
from plugins.ventas.facturacion.tests.credit_note_helpers import accepted_result


def test_unknown_reserves_adjustment_during_reconciliation():
    assert "UNKNOWN" in service.RESERVED_TAX_STATUSES


pytestmark = pytest.mark.skipif(
    os.environ.get("SYSTUTOR_DATABASE_URL") is None,
    reason="SYSTUTOR_DATABASE_URL is required for real Postgres concurrency proof",
)


def test_concurrent_partial_notes_cannot_over_adjust_the_same_invoice(tmp_path, monkeypatch):
    from sqlalchemy import text

    import plugins.crm.backend.models  # noqa: F401  (resolve SalesOrder FK metadata)
    import plugins.configuracion.backend.models  # noqa: F401
    from plugins.ventas.backend.models import SalesOrder
    from plugins.ventas.facturacion.backend.models import FiscalEmission, FiscalEmissionItem
    from systutor.core.config import get_settings
    from systutor.core.database import build_session_factory
    from systutor.kernel.auth.models import User
    from systutor.kernel.tenants.models import Tenant

    session_factory = build_session_factory(get_settings())
    suffix = uuid.uuid4().hex[:10]
    tenant_id = user_id = order_id = emission_id = item_id = None
    monkeypatch.setattr(service, "ROOT", tmp_path)
    monkeypatch.setattr(service.adapter_client, "emit_document", lambda payload: accepted_result())
    monkeypatch.setattr(
        service,
        "preflight",
        lambda db, *, tenant_id, emission, request: (
            {"document": {"currency": "PEN", "serie": "F001", "number": 1, "type": "invoice"},
             "issuer": {"ruc": "20123456789"},
             "totals": {"taxable": 84.75, "igv": 15.25, "total": 100.00},
             "items": [{"description": "Linea", "quantity": 1, "unit_value": 84.75,
                        "subtotal": 84.75, "igv": 15.25, "total": 100.00,
                        "tax_rate": 18, "tax_affectation_code": "10"}]},
            "20123456789",
            "BETA",
        ),
    )

    try:
        with session_factory() as session:
            tenant = Tenant(name="credit-note-concurrency", slug=f"credit-note-{suffix}")
            session.add(tenant)
            session.flush()
            tenant_id = tenant.id
            user = User(
                tenant_id=tenant.id,
                email=f"credit-note-{suffix}@example.com",
                full_name="Concurrency Test",
                password_hash="x",
            )
            session.add(user)
            session.flush()
            user_id = user.id
            order = SalesOrder(
                tenant_id=tenant.id,
                document_type="FACTURA",
                customer_name="Cliente",
                customer_document_type="6",
                customer_document_number="10180103126",
                status="CONFIRMED",
                order_date=date.today(),
                document_series="F001",
                document_number=1,
                created_by=user.id,
            )
            session.add(order)
            session.flush()
            order_id = order.id
            payload = {
                "tax_authority": {"country": "PE", "code": "SUNAT", "provider": "greenter"},
                "document": {"type": "invoice", "serie": "F001", "number": 1, "currency": "PEN", "issue_date": "2026-12-02"},
                "issuer": {"ruc": "20123456789", "legal_name": "Emisor", "address": ""},
                "customer": {"document_type": "6", "document_number": "10180103126", "legal_name": "Cliente"},
                "items": [{"description": "Linea", "quantity": 1, "unit_value": 84.75,
                           "subtotal": 84.75, "igv": 15.25, "total": 100.00,
                           "tax_rate": 18.0, "tax_affectation_code": "10"}],
                "totals": {"taxable": 84.75, "igv": 15.25, "total": 100.00},
            }
            emission = FiscalEmission(
                tenant_id=tenant.id,
                order_id=order.id,
                document_type="FACTURA",
                document_series="F001",
                document_number=1,
                status="ACCEPTED",
                environment="BETA",
                request_payload=__import__("json").dumps(payload),
            )
            session.add(emission)
            session.flush()
            emission_id = emission.id
            item = FiscalEmissionItem(
                tenant_id=tenant.id,
                emission_id=emission.id,
                line_number=1,
                description="Linea",
                quantity=Decimal("1"),
                unit_value=Decimal("84.75"),
                discount=Decimal("0"),
                subtotal=Decimal("84.75"),
                igv=Decimal("15.25"),
                tax_rate=Decimal("18"),
                total=Decimal("100.00"),
                tax_affectation_code="10",
                snapshot_json="{}",
            )
            session.add(item)
            session.flush()
            item_id = item.id
            session.commit()

        barrier = threading.Barrier(2)
        results: list[str] = []

        def worker(key: str) -> None:
            with session_factory() as session:
                try:
                    barrier.wait(timeout=10)
                    service.create(
                        session,
                        tenant_id=tenant_id,
                        idempotency_key=key,
                        request={
                            "affected_document_id": emission_id,
                            "series": "F001",
                            "reason_code": "09",
                            "reason": "DISMINUCION",
                            "amount": "70.00",
                        },
                    )
                    session.commit()
                    results.append("ok")
                except service.ConflictError:
                    session.rollback()
                    results.append("conflict")
                except BaseException as exc:  # pragma: no cover - reported below
                    session.rollback()
                    results.append(f"error:{exc}")

        threads = [
            threading.Thread(target=worker, args=(f"concurrency-a-{suffix}",)),
            threading.Thread(target=worker, args=(f"concurrency-b-{suffix}",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        assert sorted(results) == ["conflict", "ok"], results
        with session_factory() as session:
            reserved = session.execute(
                text("SELECT coalesce(sum(monetary_effect), 0) FROM fiscal_credit_notes WHERE affected_emission_id = :id"),
                {"id": emission_id},
            ).scalar()
            note_count = session.execute(
                text("SELECT count(*) FROM fiscal_credit_notes WHERE affected_emission_id = :id"),
                {"id": emission_id},
            ).scalar()
        assert Decimal(str(reserved)) == Decimal("70.00")
        assert note_count == 1
    finally:
        with session_factory() as session:
            if emission_id:
                session.execute(text("DELETE FROM fiscal_credit_note_items WHERE credit_note_id IN (SELECT id FROM fiscal_credit_notes WHERE affected_emission_id = :id)"), {"id": emission_id})
                session.execute(text("DELETE FROM fiscal_credit_notes WHERE affected_emission_id = :id"), {"id": emission_id})
                session.execute(text("DELETE FROM fiscal_sequences WHERE tenant_id = :id"), {"id": tenant_id})
                session.execute(text("DELETE FROM fiscal_emission_items WHERE emission_id = :id"), {"id": emission_id})
                session.execute(text("DELETE FROM fiscal_emissions WHERE id = :id"), {"id": emission_id})
            if order_id:
                session.execute(text("DELETE FROM ventas_orders WHERE id = :id"), {"id": order_id})
            if user_id:
                session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
            if tenant_id:
                session.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tenant_id})
            session.commit()
