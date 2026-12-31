from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from plugins.configuracion.backend import r2_archive_services
from plugins.configuracion.backend.r2_archive_client import (
    R2BackfillInProgressError,
    R2ControlInvalidResponseError,
    R2ControlUnavailableError,
)
from plugins.configuracion.backend.r2_archive_router import (
    post_r2_archive_backfill,
    post_r2_archive_check,
    post_r2_archive_retry_failed,
    post_r2_archive_sync_pdfs,
    r2_archive_router,
    read_r2_archive_backfill_status,
    read_r2_archive_status,
)
from plugins.configuracion.backend.r2_archive_schemas import (
    R2ArchiveFailure,
    R2ArchiveStatus,
    R2BackfillStatus,
    R2ConnectionCheck,
)

TENANT_A = SimpleNamespace(current_tenant_id="tenant-a")
TENANT_B = SimpleNamespace(current_tenant_id="tenant-b")


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE fiscal_artifact_archives (
                    id VARCHAR(36) PRIMARY KEY,
                    tenant_id VARCHAR(36) NOT NULL,
                    entity_type VARCHAR(24) NOT NULL,
                    entity_id VARCHAR(36) NOT NULL,
                    document_type VARCHAR(2) NOT NULL,
                    series VARCHAR(4) NOT NULL,
                    number INTEGER NOT NULL,
                    artifact_kind VARCHAR(4) NOT NULL,
                    source_path TEXT NOT NULL,
                    status VARCHAR(16) NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    available_at TEXT,
                    locked_by VARCHAR(128),
                    locked_until TEXT,
                    last_error_code VARCHAR(64),
                    last_error_message TEXT,
                    updated_at TEXT
                )
                """
            )
        )
    with Session(engine) as session:
        yield session


def _insert(
    db: Session,
    *,
    row_id: str,
    tenant_id: str,
    status: str,
    error_code: str | None = None,
    updated_at: str = "2026-12-30T00:00:00+00:00",
    source_path: str = "storage/sunat/secret/a.xml",
) -> None:
    db.execute(
        text(
            """
            INSERT INTO fiscal_artifact_archives (
                id, tenant_id, entity_type, entity_id, document_type, series,
                number, artifact_kind, source_path, status, attempt_count,
                available_at, locked_by, locked_until, last_error_code,
                last_error_message, updated_at
            ) VALUES (
                :id, :tenant_id, 'FISCAL_EMISSION', 'entity-1', '01', 'F001',
                1, 'XML', :source_path, :status, 2,
                '2026-12-30T00:00:00+00:00', 'worker-1', '2026-12-30T00:00:00+00:00',
                :error_code, 'error detail', :updated_at
            )
            """
        ),
        {
            "id": row_id,
            "tenant_id": tenant_id,
            "status": status,
            "error_code": error_code,
            "updated_at": updated_at,
            "source_path": source_path,
        },
    )
    db.commit()


def test_status_counts_and_failures_are_tenant_isolated_and_sanitized(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    monkeypatch.setenv("LIBREFACT_R2_PUBLIC_BASE_URL", "https://files.example.com")
    for index, status in enumerate(
        ["PENDING", "RUNNING", "RETRY_WAIT", "ARCHIVED", "FAILED", "CANCELLED"]
    ):
        _insert(
            db,
            row_id=f"a-{index}",
            tenant_id="tenant-a",
            status=status,
            error_code="R2_UNAUTHORIZED" if status == "FAILED" else None,
        )
    _insert(
        db,
        row_id="b-failed",
        tenant_id="tenant-b",
        status="FAILED",
        error_code="OTHER_TENANT",
        updated_at="2026-12-31T00:00:00+00:00",
    )

    result = read_r2_archive_status(tenant_context=TENANT_A, db=db)

    assert result.enabled is True
    assert result.config_error is False
    assert result.public_base_url_configured is True
    assert result.counts.model_dump() == {
        "pending": 1,
        "running": 1,
        "retry_wait": 1,
        "archived": 1,
        "failed": 1,
        "cancelled": 1,
        "total": 6,
    }
    assert [failure.id for failure in result.failures] == ["a-4"]
    assert result.failures[0].error_code == "R2_UNAUTHORIZED"
    dumped = result.model_dump()
    assert "source_path" not in str(dumped)
    assert "https://files.example.com" not in str(dumped)
    assert "OTHER_TENANT" not in str(dumped)


def test_status_flag_semantics_and_invalid_value(monkeypatch):
    for value in ("1", "true", "YES", " On "):
        monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", value)
        assert r2_archive_services.archive_flag_state() == (True, False)
    for value in ("0", "false", "NO", " off "):
        monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", value)
        assert r2_archive_services.archive_flag_state() == (False, False)
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "maybe")
    assert r2_archive_services.archive_flag_state() == (False, True)
    monkeypatch.delenv("LIBREFACT_R2_ARCHIVE_ENABLED")
    assert r2_archive_services.archive_flag_state() == (False, False)


def test_status_works_with_flag_disabled_and_empty_table(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "invalid")
    monkeypatch.delenv("LIBREFACT_R2_PUBLIC_BASE_URL", raising=False)
    result = read_r2_archive_status(tenant_context=TENANT_A, db=db)
    assert result.enabled is False
    assert result.config_error is True
    assert result.public_base_url_configured is False
    assert result.counts.total == 0
    assert result.failures == []


def test_disabled_actions_return_409_without_network_or_writes(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "false")
    _insert(db, row_id="failed-a", tenant_id="tenant-a", status="FAILED")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("network must not be called when disabled")

    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.check_connection", fail_if_called
    )
    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.start_backfill", fail_if_called
    )

    with pytest.raises(HTTPException) as check_error:
        post_r2_archive_check()
    assert check_error.value.status_code == 409
    assert check_error.value.detail["code"] == "R2_ARCHIVING_DISABLED"

    with pytest.raises(HTTPException) as backfill_error:
        post_r2_archive_backfill(tenant_context=TENANT_A)
    assert backfill_error.value.status_code == 409
    assert backfill_error.value.detail["code"] == "R2_ARCHIVING_DISABLED"

    with pytest.raises(HTTPException) as retry_error:
        post_r2_archive_retry_failed(tenant_context=TENANT_A, db=db)
    assert retry_error.value.status_code == 409
    assert retry_error.value.detail["code"] == "R2_ARCHIVING_DISABLED"

    with pytest.raises(HTTPException) as sync_error:
        post_r2_archive_sync_pdfs(tenant_context=TENANT_A, db=db)
    assert sync_error.value.status_code == 409
    assert sync_error.value.detail["code"] == "R2_ARCHIVING_DISABLED"

    status = db.execute(
        text("SELECT status, attempt_count FROM fiscal_artifact_archives WHERE id = 'failed-a'")
    ).one()
    assert (status[0], status[1]) == ("FAILED", 2)


def test_check_returns_rust_result_and_maps_errors(monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    payload = {
        "ok": True,
        "checked_at": "2026-12-30T12:00:00+00:00",
        "latency_ms": 42,
        "error_code": None,
        "message": None,
    }
    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.check_connection",
        lambda: payload,
    )
    result = post_r2_archive_check()
    assert isinstance(result, R2ConnectionCheck)
    assert result.ok is True
    assert result.latency_ms == 42

    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.check_connection",
        lambda: (_ for _ in ()).throw(R2ControlUnavailableError()),
    )
    with pytest.raises(HTTPException) as unavailable:
        post_r2_archive_check()
    assert unavailable.value.status_code == 503
    assert unavailable.value.detail["code"] == "R2_CONTROL_UNAVAILABLE"

    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.check_connection",
        lambda: (_ for _ in ()).throw(R2ControlInvalidResponseError()),
    )
    with pytest.raises(HTTPException) as invalid:
        post_r2_archive_check()
    assert invalid.value.status_code == 502
    assert invalid.value.detail["code"] == "R2_CONTROL_INVALID_RESPONSE"


def test_backfill_uses_authenticated_tenant_and_maps_conflict(monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    calls: list[str] = []

    def fake_start(tenant_id: str):
        calls.append(tenant_id)
        return {"status": "RUNNING"}

    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.start_backfill", fake_start
    )
    result = post_r2_archive_backfill(tenant_context=TENANT_B)
    assert result.status == "RUNNING"
    assert calls == ["tenant-b"]

    def conflict(tenant_id: str):
        raise R2BackfillInProgressError()

    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.start_backfill", conflict
    )
    with pytest.raises(HTTPException) as error:
        post_r2_archive_backfill(tenant_context=TENANT_B)
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "BACKFILL_IN_PROGRESS"


def test_backfill_status_is_200_unavailable_when_rust_is_down(monkeypatch):
    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.get_backfill_status",
        lambda: (_ for _ in ()).throw(R2ControlUnavailableError()),
    )
    result = read_r2_archive_backfill_status()
    assert result.status == "UNAVAILABLE"

    monkeypatch.setattr(
        "plugins.configuracion.backend.r2_archive_client.get_backfill_status",
        lambda: {
            "status": "COMPLETED",
            "started_at": "2026-12-30T12:00:00+00:00",
            "finished_at": "2026-12-30T12:00:05+00:00",
            "summary": {"scanned": 10, "queued": 4, "skipped": 6},
            "error_code": None,
            "message": None,
        },
    )
    completed = read_r2_archive_backfill_status()
    assert isinstance(completed, R2BackfillStatus)
    assert completed.status == "COMPLETED"
    assert completed.summary is not None
    assert completed.summary.queued == 4


def test_retry_failed_only_resets_failed_rows_of_current_tenant(db, monkeypatch):
    monkeypatch.setenv("LIBREFACT_R2_ARCHIVE_ENABLED", "true")
    _insert(db, row_id="failed-a", tenant_id="tenant-a", status="FAILED", error_code="ERR")
    _insert(db, row_id="pending-a", tenant_id="tenant-a", status="PENDING")
    _insert(db, row_id="archived-a", tenant_id="tenant-a", status="ARCHIVED")
    _insert(db, row_id="failed-b", tenant_id="tenant-b", status="FAILED", error_code="ERR")

    result = post_r2_archive_retry_failed(tenant_context=TENANT_A, db=db)
    assert result.requeued == 1

    row = db.execute(
        text(
            "SELECT status, attempt_count, locked_by, locked_until, "
            "last_error_code, last_error_message FROM fiscal_artifact_archives "
            "WHERE id = 'failed-a'"
        )
    ).one()
    assert row[0] == "PENDING"
    assert row[1] == 0
    assert row[2] is None
    assert row[3] is None
    assert row[4] is None
    assert row[5] is None

    other = db.execute(
        text("SELECT status, attempt_count, last_error_code FROM fiscal_artifact_archives WHERE id = 'failed-b'")
    ).one()
    assert (other[0], other[1], other[2]) == ("FAILED", 2, "ERR")
    pending = db.execute(
        text("SELECT status FROM fiscal_artifact_archives WHERE id = 'pending-a'")
    ).scalar_one()
    assert pending == "PENDING"


def _route_permissions(route) -> set[str]:
    permissions: set[str] = set()
    dependencies = list(getattr(route, "dependencies", ()))
    dependant = getattr(route, "dependant", None)
    if dependant is not None:
        dependencies.extend(dependant.dependencies)
    for dependency in dependencies:
        call = getattr(dependency, "dependency", None) or getattr(dependency, "call", None)
        for cell in getattr(call, "__closure__", None) or ():
            try:
                value = cell.cell_contents
            except ValueError:
                continue
            if isinstance(value, str) and value.startswith("configuracion.r2_archive."):
                permissions.add(value)
    return permissions


def test_routes_have_read_and_manage_permissions():
    by_path = {
        (route.path, tuple(sorted(route.methods))): _route_permissions(route)
        for route in r2_archive_router.routes
    }
    assert "configuracion.r2_archive.read" in by_path[
        ("/billing/r2-archive/status", ("GET",))
    ]
    assert "configuracion.r2_archive.read" in by_path[
        ("/billing/r2-archive/backfill/status", ("GET",))
    ]
    for path in (
        "/billing/r2-archive/check",
        "/billing/r2-archive/backfill",
        "/billing/r2-archive/retry-failed",
        "/billing/r2-archive/sync-pdfs",
    ):
        assert "configuracion.r2_archive.manage" in by_path[(path, ("POST",))]


def test_public_schemas_never_expose_source_path_or_secrets():
    assert "source_path" not in R2ArchiveFailure.model_fields
    assert "source_path" not in R2ArchiveStatus.model_fields
    for schema in (R2ArchiveStatus, R2ArchiveFailure, R2ConnectionCheck):
        fields = set(schema.model_fields)
        assert not fields & {
            "access_key_id",
            "secret_access_key",
            "endpoint",
            "bucket",
            "source_path",
        }


def test_client_flag_defaults_and_public_base_url(monkeypatch):
    monkeypatch.delenv("LIBREFACT_R2_ARCHIVE_ENABLED", raising=False)
    monkeypatch.delenv("LIBREFACT_R2_PUBLIC_BASE_URL", raising=False)
    enabled, config_error = r2_archive_services.archive_flag_state()
    assert (enabled, config_error) == (False, False)
    assert r2_archive_services.public_base_url_configured() is False
    monkeypatch.setenv("LIBREFACT_R2_PUBLIC_BASE_URL", "http://insecure.example.com")
    assert r2_archive_services.public_base_url_configured() is False
    monkeypatch.setenv("LIBREFACT_R2_PUBLIC_BASE_URL", "https://files.example.com/")
    assert r2_archive_services.public_base_url_configured() is True
    assert datetime.now(UTC).tzinfo is not None
