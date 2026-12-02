from __future__ import annotations

import importlib.util
import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.certificate_services import (
    CertificateConflict,
    delete_certificate,
    import_certificate,
)
from systutor.core.config import get_settings
from systutor.core.database import build_session_factory
from systutor.kernel.tenants.models import Tenant

pytestmark = pytest.mark.skipif(
    os.environ.get("SYSTUTOR_DATABASE_URL") is None,
    reason="SYSTUTOR_DATABASE_URL is required for real Postgres concurrency proof",
)

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "migrations" / "0004_create_sunat_certificate.py"
)


def _ensure_schema(session_factory) -> None:
    with session_factory() as session:
        exists = session.execute(text("SELECT to_regclass('cfg_sunat_certificate')")).scalar()
        if exists is not None:
            return
        spec = importlib.util.spec_from_file_location("cert_test_migration_0004", MIGRATION_PATH)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.upgrade(session)
        session.commit()


def _create_tenant(session_factory, prefix: str) -> str:
    with session_factory() as session:
        tenant = Tenant(name=prefix, slug=f"{prefix}-{uuid.uuid4().hex[:10]}")
        session.add(tenant)
        session.commit()
        return tenant.id


def _cleanup(session_factory, tenant_ids: list[str], rucs: list[str]) -> None:
    with session_factory() as session:
        if rucs:
            session.execute(
                text("DELETE FROM cfg_sunat_certificate WHERE ruc = ANY(:rucs)"),
                {"rucs": rucs},
            )
        if tenant_ids:
            session.execute(
                text("DELETE FROM cfg_sunat_certificate WHERE tenant_id = ANY(:ids)"),
                {"ids": tenant_ids},
            )
            session.execute(
                text("DELETE FROM tenants WHERE id = ANY(:ids)"),
                {"ids": tenant_ids},
            )
        session.commit()


def _ruc(prefix: str = "9") -> str:
    return prefix + "".join(str(uuid.uuid4().int)[:10])


def _metadata(ruc: str) -> dict:
    return {
        "ruc": ruc,
        "subject": "CN=CONCURRENCY TEST",
        "issuer": "CN=CONCURRENCY TEST",
        "serial": "01",
        "not_before": "2026-01-01T00:00:00+00:00",
        "not_after": "2027-01-01T00:00:00+00:00",
        "fingerprint_sha256": "c" * 64,
        "filename": "certificado.p12",
        "sol_user": "MODDATOS",
        "uploaded_at": "2026-01-01T00:00:00+00:00",
    }


class RecordingClient:
    def __init__(self, *, delay: float = 0.2) -> None:
        self.delay = delay
        self.events: list[tuple[float, str, str]] = []
        self._lock = threading.Lock()

    def import_certificate(self, **kwargs):
        with self._lock:
            self.events.append((time.monotonic(), "import", kwargs["ruc"]))
        time.sleep(self.delay)
        return {**_metadata(kwargs["ruc"]), "ruc": kwargs["ruc"]}

    def delete_certificate(self, ruc: str):
        with self._lock:
            self.events.append((time.monotonic(), "delete", ruc))
        time.sleep(self.delay / 4)


def _import(session, client, tenant_id: str, ruc: str):
    return import_certificate(
        session,
        tenant_id=tenant_id,
        filename="certificado.p12",
        p12_base64="cDEy",
        password="clave",
        ruc=ruc,
        sol_user="MODDATOS",
        sol_password="moddatos",
        client=client,
    )


def test_concurrent_second_tenant_gets_409_without_adapter_write() -> None:
    settings = get_settings()
    session_factory = build_session_factory(settings)
    _ensure_schema(session_factory)
    tenant_a = _create_tenant(session_factory, "cert-a")
    tenant_b = _create_tenant(session_factory, "cert-b")
    ruc = _ruc()
    client = RecordingClient()
    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker(tenant_id: str) -> None:
        with session_factory() as session:
            try:
                barrier.wait(timeout=10)
                _import(session, client, tenant_id, ruc)
                session.commit()
                results.append("ok")
            except CertificateConflict:
                session.rollback()
                results.append("conflict")

    threads = [
        threading.Thread(target=worker, args=(tenant_a,)),
        threading.Thread(target=worker, args=(tenant_b,)),
    ]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        assert sorted(results) == ["conflict", "ok"]
        imports = [event for event in client.events if event[1] == "import"]
        assert len(imports) == 1

        with session_factory() as session:
            rows = session.execute(
                text("SELECT tenant_id FROM cfg_sunat_certificate WHERE ruc = :ruc"),
                {"ruc": ruc},
            ).all()
        assert len(rows) == 1
        assert rows[0].tenant_id in {tenant_a, tenant_b}
    finally:
        _cleanup(session_factory, [tenant_a, tenant_b], [ruc])


def test_delete_previous_ruc_race_never_deletes_new_owner_store() -> None:
    settings = get_settings()
    session_factory = build_session_factory(settings)
    _ensure_schema(session_factory)
    tenant_a = _create_tenant(session_factory, "rotate-a")
    tenant_b = _create_tenant(session_factory, "rotate-b")
    current_ruc = _ruc("8")
    previous_ruc = _ruc("7")

    with session_factory() as session:
        session.add(
            ConfigSunatCertificate(
                tenant_id=tenant_a,
                ruc=current_ruc,
                subject="CN=ROTATION",
                issuer="CN=ROTATION",
                serial="01",
                not_before=datetime.fromisoformat(_metadata(current_ruc)["not_before"]),
                not_after=datetime.fromisoformat(_metadata(current_ruc)["not_after"]),
                fingerprint_sha256="d" * 64,
                filename="old.p12",
                sol_user="MODDATOS",
                previous_ruc=previous_ruc,
                uploaded_at=datetime.fromisoformat(_metadata(current_ruc)["uploaded_at"]),
            )
        )
        session.commit()

    client = RecordingClient()
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def delete_worker() -> None:
        with session_factory() as session:
            try:
                barrier.wait(timeout=10)
                delete_certificate(session, tenant_id=tenant_a, client=client)
                session.commit()
            except BaseException as exc:  # pragma: no cover - reported below
                session.rollback()
                errors.append(exc)

    def import_worker() -> None:
        with session_factory() as session:
            try:
                barrier.wait(timeout=10)
                _import(session, client, tenant_b, previous_ruc)
                session.commit()
            except BaseException as exc:  # pragma: no cover - reported below
                session.rollback()
                errors.append(exc)

    threads = [threading.Thread(target=delete_worker), threading.Thread(target=import_worker)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        assert errors == []
        with session_factory() as session:
            owners = session.execute(
                text("SELECT tenant_id FROM cfg_sunat_certificate WHERE ruc = :ruc"),
                {"ruc": previous_ruc},
            ).all()
        assert [row.tenant_id for row in owners] == [tenant_b]

        import_events = [event for event in client.events if event[1] == "import"]
        assert len(import_events) == 1
        import_time = import_events[0][0]
        late_deletes = [
            event
            for event in client.events
            if event[1] == "delete" and event[2] == previous_ruc and event[0] > import_time
        ]
        assert late_deletes == []
    finally:
        _cleanup(session_factory, [tenant_a, tenant_b], [current_ruc, previous_ruc])
