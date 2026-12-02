from __future__ import annotations

import base64
import io
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import UploadFile

from plugins.configuracion.backend import certificate_client
from plugins.configuracion.backend.certificate_client import (
    CertificateAdapterRejected,
    CertificateAdapterUnavailable,
)
from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.certificate_services import (
    CertificateCompensationFailed,
    CertificateConflict,
    CertificateMetadataWriteFailed,
    delete_certificate,
    get_certificate,
    import_certificate,
)
from plugins.configuracion.backend.certificate_router import (
    certificate_router,
    put_billing_certificate,
)


def _metadata(ruc: str, *, fingerprint: str = "a" * 64) -> dict:
    return {
        "ruc": ruc,
        "subject": "CN=LIBREFACT TEST",
        "issuer": "CN=LIBREFACT TEST",
        "serial": "01",
        "not_before": "2026-01-01T00:00:00+00:00",
        "not_after": "2027-01-01T00:00:00+00:00",
        "fingerprint_sha256": fingerprint,
        "filename": "certificado.p12",
        "sol_user": "MODDATOS",
        "uploaded_at": "2026-01-01T00:00:00+00:00",
    }


def _row(*, tenant_id: str, ruc: str, previous_ruc: str | None = None) -> ConfigSunatCertificate:
    return ConfigSunatCertificate(
        id=f"row-{tenant_id}-{ruc}",
        tenant_id=tenant_id,
        ruc=ruc,
        subject="CN=OLD",
        issuer="CN=OLD",
        serial="01",
        not_before=datetime(2025, 1, 1, tzinfo=UTC),
        not_after=datetime(2027, 1, 1, tzinfo=UTC),
        fingerprint_sha256="b" * 64,
        filename="old.p12",
        sol_user="OLDUSER",
        previous_ruc=previous_ruc,
        uploaded_at=datetime(2025, 1, 1, tzinfo=UTC),
    )


class FakeSession:
    def __init__(self, rows=None, *, events=None) -> None:
        self.rows = list(rows or [])
        self._initial_rows = list(self.rows)
        self.events = events if events is not None else []
        self.fail_on_flush = 0
        self.flushed = 0
        self.commits = 0

    def execute(self, statement, params=None):
        sql = str(statement)
        if "pg_advisory_xact_lock" in sql:
            self.events.append(("lock", (params or {}).get("key")))
        return SimpleNamespace()

    def scalar(self, statement):
        criteria = {}
        for criterion in getattr(statement, "_where_criteria", ()):
            left = getattr(criterion, "left", None)
            right = getattr(criterion, "right", None)
            if hasattr(left, "key") and hasattr(right, "value"):
                criteria[left.key] = right.value
        for row in self.rows:
            if all(getattr(row, key) == value for key, value in criteria.items()):
                return row
        return None

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = f"generated-{len(self.rows)}"
        self.rows.append(row)

    def delete(self, row):
        if row in self.rows:
            self.rows.remove(row)

    def flush(self):
        self.flushed += 1
        if self.fail_on_flush > 0:
            self.fail_on_flush -= 1
            raise RuntimeError("database is down")

    def rollback(self):
        self.rows = list(self._initial_rows)

    def commit(self):
        self.commits += 1

    def refresh(self, _row):
        return None


class FakeClient:
    def __init__(self, *, events=None) -> None:
        self.events = events if events is not None else []
        self.imports: list[dict] = []
        self.deletes: list[str] = []
        self.import_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.metadata = _metadata("20123456789")

    def import_certificate(self, **kwargs):
        self.events.append(("adapter_import", kwargs["ruc"]))
        if self.import_error is not None:
            raise self.import_error
        self.imports.append(kwargs)
        return {**self.metadata, "ruc": kwargs["ruc"]}

    def delete_certificate(self, ruc: str):
        self.events.append(("adapter_delete", ruc))
        if self.delete_error is not None:
            raise self.delete_error
        self.deletes.append(ruc)


def _import(db, client, *, tenant_id="tenant-a", ruc="20123456789", filename="certificado.p12"):
    return import_certificate(
        db,
        tenant_id=tenant_id,
        filename=filename,
        p12_base64=base64.b64encode(b"p12").decode("ascii"),
        password="clave",
        ruc=ruc,
        sol_user="MODDATOS",
        sol_password="moddatos",
        client=client,
    )


def test_import_takes_tenant_and_ruc_locks_before_adapter() -> None:
    events: list = []
    db = FakeSession(events=events)
    client = FakeClient(events=events)

    row = _import(db, client)

    lock_events = [event for event in events if event[0] == "lock"]
    adapter_events = [event for event in events if event[0] == "adapter_import"]
    assert len(lock_events) >= 2
    assert adapter_events
    assert events.index(adapter_events[0]) > events.index(lock_events[0])
    assert "configuracion:certificate:tenant:tenant-a" in [event[1] for event in lock_events]
    assert "configuracion:certificate:ruc:20123456789" in [event[1] for event in lock_events]
    assert row.ruc == "20123456789"
    assert row.fingerprint_sha256 == "a" * 64


def test_multipart_fields_map_to_adapter_import() -> None:
    db = FakeSession()
    observed = {}

    def fake_import(**kwargs):
        observed.update(kwargs)
        return _metadata(kwargs["ruc"])

    with patch.object(certificate_client, "import_certificate", side_effect=fake_import):
        response = put_billing_certificate(
            file=UploadFile(filename="certificado.p12", file=io.BytesIO(b"binary-p12")),
            password="clave-certificado",
            ruc="20123456789",
            sol_user="MODDATOS",
            sol_password="clave-sol",
            tenant_context=SimpleNamespace(current_tenant_id="tenant-a"),
            db=db,
        )

    assert observed["p12_base64"] == base64.b64encode(b"binary-p12").decode("ascii")
    assert observed["password"] == "clave-certificado"
    assert observed["ruc"] == "20123456789"
    assert observed["sol_user"] == "MODDATOS"
    assert observed["sol_password"] == "clave-sol"
    assert response.ruc == "20123456789"
    assert "sol_password" not in response.model_dump()
    assert "password" not in response.model_dump()


def test_second_tenant_cannot_claim_or_delete_ruc() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20123456789")
    db = FakeSession([owner])
    client = FakeClient()

    try:
        _import(db, client, tenant_id="tenant-b")
        raise AssertionError("Tenant B must not claim tenant A's RUC")
    except CertificateConflict:
        pass

    assert client.imports == []
    assert owner.ruc == "20123456789"

    deleted = delete_certificate(db, tenant_id="tenant-b", client=client)
    assert deleted is False
    assert client.deletes == []
    assert owner in db.rows


def test_concurrent_second_tenant_gets_409_without_adapter_write() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20123456789")
    db = FakeSession([owner])
    client = FakeClient()

    try:
        _import(db, client, tenant_id="tenant-b")
        raise AssertionError("Second tenant must receive a conflict")
    except CertificateConflict:
        pass

    assert client.imports == []
    assert client.deletes == []


def test_adapter_failure_leaves_previous_row_untouched() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20111111111")
    db = FakeSession([owner])
    client = FakeClient()
    client.import_error = CertificateAdapterUnavailable("adapter down")

    try:
        _import(db, client, ruc="20222222222")
        raise AssertionError("Adapter failure must propagate")
    except CertificateAdapterUnavailable:
        pass

    assert owner.ruc == "20111111111"
    assert owner.fingerprint_sha256 == "b" * 64
    assert db.flushed == 0


def test_adapter_validation_error_does_not_modify_rows() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20111111111")
    db = FakeSession([owner])
    client = FakeClient()
    client.import_error = CertificateAdapterRejected("Certificado vencido", error_code="CERTIFICATE_EXPIRED")

    try:
        _import(db, client, ruc="20222222222")
        raise AssertionError("Rejected import must propagate")
    except Exception as exc:
        assert "vencido" in str(exc)

    assert owner.ruc == "20111111111"
    assert db.flushed == 0


def test_delete_failure_keeps_row() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20123456789")
    db = FakeSession([owner])
    client = FakeClient()
    client.delete_error = CertificateAdapterUnavailable("adapter down")

    try:
        delete_certificate(db, tenant_id="tenant-a", client=client)
        raise AssertionError("Delete failure must propagate")
    except CertificateAdapterUnavailable:
        pass

    assert owner in db.rows


def test_db_upsert_failure_compensates_adapter_store() -> None:
    db = FakeSession()
    db.fail_on_flush = 1
    client = FakeClient()

    try:
        _import(db, client)
        raise AssertionError("Metadata failure must propagate")
    except CertificateMetadataWriteFailed:
        pass

    assert client.imports
    assert client.deletes == ["20123456789"]
    assert db.rows == []


def test_compensation_failure_returns_500() -> None:
    db = FakeSession()
    db.fail_on_flush = 1
    client = FakeClient()
    client.delete_error = CertificateAdapterUnavailable("adapter down")

    try:
        _import(db, client)
        raise AssertionError("Compensation failure must propagate")
    except CertificateCompensationFailed:
        pass


def test_rotation_removes_old_ruc_store() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20111111111")
    db = FakeSession([owner])
    client = FakeClient()

    row = _import(db, client, ruc="20222222222")

    assert row.ruc == "20222222222"
    assert row.previous_ruc is None
    assert client.deletes == ["20111111111"]


def test_rotation_cleanup_failure_is_retried() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20111111111")
    db = FakeSession([owner])
    client = FakeClient()
    client.delete_error = CertificateAdapterUnavailable("adapter down")

    row = _import(db, client, ruc="20222222222")
    assert row.ruc == "20222222222"
    assert row.previous_ruc == "20111111111"

    client.delete_error = None
    assert delete_certificate(db, tenant_id="tenant-a", client=client) is True
    assert client.deletes == ["20111111111", "20222222222"]
    assert db.rows == []


def test_rotation_cleanup_does_not_delete_new_owner_store() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20222222222", previous_ruc="20111111111")
    new_owner = _row(tenant_id="tenant-b", ruc="20111111111")
    db = FakeSession([owner, new_owner])
    client = FakeClient()

    assert delete_certificate(db, tenant_id="tenant-a", client=client) is True

    assert "20111111111" not in client.deletes
    assert new_owner in db.rows
    assert owner not in db.rows


def test_get_certificate_is_side_effect_free() -> None:
    owner = _row(tenant_id="tenant-a", ruc="20123456789")
    db = FakeSession([owner])
    client = FakeClient()

    assert get_certificate(db, tenant_id="tenant-a") is owner
    assert client.imports == []
    assert client.deletes == []
    assert db.events == []


def _route_permissions(route) -> set[str]:
    permissions: set[str] = set()
    dependencies = list(getattr(route, "dependencies", ()))
    dependant = getattr(route, "dependant", None)
    if dependant is not None:
        dependencies.extend(dependant.dependencies)

    for dependency in dependencies:
        call = getattr(dependency, "dependency", None) or getattr(dependency, "call", None)
        closure = getattr(call, "__closure__", None) or ()
        for cell in closure:
            try:
                value = cell.cell_contents
            except ValueError:
                continue
            if isinstance(value, str) and value.startswith("configuracion.certificate."):
                permissions.add(value)
    return permissions


def test_certificate_routes_require_permissions() -> None:
    by_path = {
        (route.path, tuple(sorted(route.methods))): _route_permissions(route)
        for route in certificate_router.routes
    }

    assert "configuracion.certificate.read" in by_path[("/billing/certificate", ("GET",))]
    assert "configuracion.certificate.manage" in by_path[("/billing/certificate", ("PUT",))]
    assert "configuracion.certificate.manage" in by_path[("/billing/certificate", ("DELETE",))]


def test_error_path_does_not_log_secrets() -> None:
    db = FakeSession()
    client = FakeClient()
    client.import_error = CertificateAdapterRejected(
        "No se pudo abrir el PKCS#12. Verifica el archivo y la contraseña.",
        error_code="INVALID_P12",
    )

    with patch("builtins.print") as print_mock:
        try:
            _import(db, client)
            raise AssertionError("Import must fail")
        except Exception as exc:
            message = str(exc)
        assert print_mock.call_count == 0

    assert "clave" not in message


if __name__ == "__main__":
    unittest.main()
