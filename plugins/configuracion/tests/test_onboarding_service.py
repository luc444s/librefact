from __future__ import annotations

import base64
import threading
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from plugins.configuracion.backend import onboarding_runner
from plugins.configuracion.backend.certificate_client import (
    CertificateAdapterRejected,
    CertificateAdapterUnavailable,
)
from plugins.configuracion.backend.certificate_models import ConfigSunatCertificate
from plugins.configuracion.backend.onboarding_models import ConfigFiscalOnboarding
from plugins.configuracion.backend.onboarding_router import (
    onboarding_router,
    post_billing_onboarding,
)
from plugins.configuracion.backend.onboarding_schemas import (
    OnboardingRead,
    OnboardingStartRequest,
)
from plugins.configuracion.backend.onboarding_services import (
    OnboardingError,
    get_onboarding,
    start_onboarding,
    start_onboarding_async,
)
from plugins.configuracion.backend.onboarding_runner import (
    OnboardingRunnerError,
    OnboardingRunnerTimeout,
)
from plugins.configuracion.backend.certificate_services import CertificateConflict


def _metadata(ruc: str) -> dict:
    return {
        "ruc": ruc,
        "subject": "CN=LIBREFACT ONBOARDING TEST",
        "issuer": "CN=LIBREFACT ONBOARDING TEST",
        "serial": "01",
        "not_before": "2026-01-01T00:00:00+00:00",
        "not_after": "2027-01-01T00:00:00+00:00",
        "fingerprint_sha256": "f" * 64,
        "filename": "certificado.p12",
        "sol_user": "BOT12345",
        "uploaded_at": "2026-01-01T00:00:00+00:00",
    }


def _cert_row(tenant_id: str, ruc: str) -> ConfigSunatCertificate:
    return ConfigSunatCertificate(
        id=f"cert-{tenant_id}",
        tenant_id=tenant_id,
        ruc=ruc,
        subject="CN=OLD",
        issuer="CN=OLD",
        serial="01",
        not_before=datetime(2026, 1, 1, tzinfo=UTC),
        not_after=datetime(2027, 1, 1, tzinfo=UTC),
        fingerprint_sha256="e" * 64,
        filename="old.p12",
        sol_user="OLDUSER1",
        previous_ruc=None,
        uploaded_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _onboarding_row(
    tenant_id: str,
    *,
    status: str = "RUNNING",
    started_at: datetime | None = None,
    secondary_user: str | None = None,
) -> ConfigFiscalOnboarding:
    return ConfigFiscalOnboarding(
        id=f"onb-{tenant_id}",
        tenant_id=tenant_id,
        ruc="20123456789",
        sol_user="PRIMARY1",
        secondary_user=secondary_user,
        status=status,
        last_error_code=None,
        last_error_message=None,
        started_at=started_at or datetime.now(UTC),
        completed_at=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


class FakeSession:
    def __init__(
        self,
        onboarding_rows: list[ConfigFiscalOnboarding] | None = None,
        cert_rows: list[ConfigSunatCertificate] | None = None,
    ) -> None:
        self.onboarding_rows = list(onboarding_rows or [])
        self.cert_rows = list(cert_rows or [])
        self.commits = 0
        self.flushes = 0
        self.rollbacks = 0
        self.locks: list[str] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        if "pg_advisory_xact_lock" in sql:
            self.locks.append((params or {}).get("key"))
        return SimpleNamespace()

    def scalar(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        criteria = {}
        for criterion in getattr(statement, "_where_criteria", ()):
            left = getattr(criterion, "left", None)
            right = getattr(criterion, "right", None)
            if hasattr(left, "key") and hasattr(right, "value"):
                criteria[left.key] = right.value
        rows = (
            self.onboarding_rows
            if entity is ConfigFiscalOnboarding
            else self.cert_rows
        )
        for row in rows:
            if all(getattr(row, key) == value for key, value in criteria.items()):
                return row
        return None

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = f"generated-{len(self.onboarding_rows) + len(self.cert_rows)}"
        if isinstance(row, ConfigFiscalOnboarding):
            self.onboarding_rows.append(row)
        elif isinstance(row, ConfigSunatCertificate):
            self.cert_rows.append(row)

    def flush(self):
        self.flushes += 1

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def refresh(self, _row):
        return None

    def delete(self, row):
        if row in self.onboarding_rows:
            self.onboarding_rows.remove(row)
        if row in self.cert_rows:
            self.cert_rows.remove(row)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is not None:
            self.rollback()
        return False


class FakeClient:
    def __init__(self, *, error: Exception | None = None, events: list | None = None) -> None:
        self.error = error
        self.events = events if events is not None else []
        self.imports: list[dict] = []
        self.deletes: list[str] = []

    def import_certificate(self, **kwargs):
        self.events.append(("import", kwargs["ruc"]))
        if self.error is not None:
            raise self.error
        self.imports.append(kwargs)
        return _metadata(kwargs["ruc"])

    def delete_certificate(self, ruc: str):
        self.events.append(("delete", ruc))
        self.deletes.append(ruc)


def _success_result(ruc: str = "20123456789", password: str = "BotSecret9") -> dict:
    return {
        "status": "completed",
        "ruc": ruc,
        "secondary_user": "BOT12345",
        "p12_base64": base64.b64encode(b"p12-bytes").decode("ascii"),
        "p12_password": password,
        "filename": "certificado.p12",
    }


class RunnerRecorder:
    def __init__(
        self,
        *,
        result: dict | None = None,
        error: Exception | None = None,
        session: FakeSession | None = None,
    ) -> None:
        self.result = result if result is not None else _success_result()
        self.error = error
        self.session = session
        self.calls: list[dict] = []

    def __call__(self, payload, *, timeout_seconds=None, secrets=()):
        self.calls.append(
            {
                "payload": payload,
                "timeout_seconds": timeout_seconds,
                "secrets": list(secrets),
                "commits": self.session.commits if self.session else None,
                "row_status": (
                    self.session.onboarding_rows[0].status
                    if self.session and self.session.onboarding_rows
                    else None
                ),
            }
        )
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture(autouse=True)
def _secondary_env(monkeypatch):
    for name in (
        "LIBREFACT_ONBOARDING_SECONDARY_TIPO_DOC",
        "LIBREFACT_ONBOARDING_SECONDARY_DNI",
        "LIBREFACT_ONBOARDING_SECONDARY_NOMBRES",
        "LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS",
        "LIBREFACT_ONBOARDING_SECONDARY_EMAIL",
        "LIBREFACT_ONBOARDING_SECONDARY_USER",
        "LIBREFACT_ONBOARDING_SECONDARY_PASS",
        "LIBREFACT_ONBOARDING_TIMEOUT_SECONDS",
        "LIBREFACT_ONBOARDING_STALE_GRACE_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_DNI", "12345678")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_USER", "BOT12345")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_PASS", "BotSecret9")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_TIMEOUT_SECONDS", "30")


def test_start_onboarding_async_returns_running_and_finishes_in_background() -> None:
    db = FakeSession()
    started = threading.Event()
    release = threading.Event()

    class BlockingRunner:
        def __call__(self, payload, *, timeout_seconds=None, secrets=()):
            started.set()
            assert release.wait(timeout=5)
            return _success_result()

    status = start_onboarding_async(
        db,
        tenant_id="tenant-a",
        authenticated_email="owner@example.com",
        ruc="20123456789",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
        session_factory=lambda: db,
        runner=BlockingRunner(),
        client=FakeClient(),
    )

    assert status.status == "RUNNING"
    assert status.required is True
    assert status.certificate_configured is False
    assert started.wait(timeout=2)
    release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not db.cert_rows:
        time.sleep(0.01)

    assert db.cert_rows[0].ruc == "20123456789"
    assert db.onboarding_rows[0].status == "COMPLETED"
    assert db.onboarding_rows[0].secondary_user == "BOT12345"


def test_get_status_required_without_certificate_and_false_with_certificate() -> None:
    db = FakeSession()
    status = get_onboarding(db, tenant_id="tenant-a")
    assert isinstance(status, OnboardingRead)
    assert status.required is True
    assert status.status == "PENDING"
    assert status.certificate_configured is False
    assert status.secondary_user_configured is False

    db_with_cert = FakeSession(cert_rows=[_cert_row("tenant-a", "20123456789")])
    status = get_onboarding(db_with_cert, tenant_id="tenant-a")
    assert status.required is False
    assert status.certificate_configured is True
    assert status.status == "COMPLETED"


def test_start_onboarding_success_runs_isolated_runner_and_imports_p12() -> None:
    db = FakeSession()
    runner = RunnerRecorder(session=db)
    client = FakeClient()

    result = start_onboarding(
        db,
        tenant_id="tenant-a",
        authenticated_email="owner@example.com",
        ruc="20123456789",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
        runner=runner,
        client=client,
    )

    assert result.required is False
    assert result.status == "COMPLETED"
    assert result.certificate_configured is True
    assert result.secondary_user_configured is True
    assert result.secondary_user == "BOT12345"
    assert result.completed_at is not None
    assert len(runner.calls) == 1
    call = runner.calls[0]
    assert call["commits"] >= 1
    assert call["row_status"] == "RUNNING"
    assert call["payload"]["ruc"] == "20123456789"
    assert call["payload"]["sol_password"] == "PrimarySecret123"
    assert call["payload"]["secondary"] == {
        "tipo_doc": "1",
        "num_doc": "12345678",
        "nombres": "",
        "apellidos": "",
        "email": "owner@example.com",
        "usuario": "BOT12345",
        "clave": "BotSecret9",
    }
    assert len(client.imports) == 1
    imported = client.imports[0]
    assert imported["p12_base64"] == base64.b64encode(b"p12-bytes").decode("ascii")
    assert imported["password"] == "BotSecret9"
    assert imported["ruc"] == "20123456789"
    assert imported["sol_user"] == "BOT12345"
    assert imported["sol_password"] == "BotSecret9"
    assert len(db.cert_rows) == 1
    assert db.cert_rows[0].tenant_id == "tenant-a"
    assert db.cert_rows[0].ruc == "20123456789"
    assert len(db.onboarding_rows) == 1
    row = db.onboarding_rows[0]
    assert row.status == "COMPLETED"
    assert row.secondary_user == "BOT12345"
    dumped = str(result.model_dump())
    assert "PrimarySecret123" not in dumped
    assert "BotSecret9" not in dumped


def test_second_post_with_certificate_is_idempotent_without_runner() -> None:
    db = FakeSession(cert_rows=[_cert_row("tenant-a", "20123456789")])
    runner = RunnerRecorder()
    client = FakeClient()

    result = start_onboarding(
        db,
        tenant_id="tenant-a",
        authenticated_email="owner@example.com",
        ruc="20999999999",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
        runner=runner,
        client=client,
    )

    assert result.required is False
    assert runner.calls == []
    assert client.imports == []
    assert db.commits == 0


def test_second_post_while_running_returns_409_without_runner() -> None:
    db = FakeSession(onboarding_rows=[_onboarding_row("tenant-a", status="RUNNING")])
    runner = RunnerRecorder()

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-a",
            authenticated_email="owner@example.com",
            ruc="20123456789",
            sol_user="PRIMARY1",
            sol_password="PrimarySecret123",
            runner=runner,
            client=FakeClient(),
        )

    assert error.value.code == "ONBOARDING_IN_PROGRESS"
    assert error.value.status_code == 409
    assert runner.calls == []


def test_stale_running_row_is_replaced_and_retried() -> None:
    stale_started = datetime.now(UTC) - timedelta(hours=2)
    db = FakeSession(
        onboarding_rows=[
            _onboarding_row("tenant-a", status="RUNNING", started_at=stale_started)
        ]
    )
    runner = RunnerRecorder(session=db)
    client = FakeClient()

    result = start_onboarding(
        db,
        tenant_id="tenant-a",
        authenticated_email="owner@example.com",
        ruc="20123456789",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
        runner=runner,
        client=client,
    )

    assert result.status == "COMPLETED"
    assert len(runner.calls) == 1
    assert len(db.onboarding_rows) == 1
    assert db.onboarding_rows[0].status == "COMPLETED"


def test_ruc_owned_by_another_tenant_fails_409_without_new_certificate() -> None:
    owner = _cert_row("tenant-a", "20123456789")
    db = FakeSession(cert_rows=[owner])
    runner = RunnerRecorder()
    client = FakeClient()

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-b",
            authenticated_email="owner-b@example.com",
            ruc="20123456789",
            sol_user="PRIMARY2",
            sol_password="PrimarySecret123",
            runner=runner,
            client=client,
        )

    assert error.value.code == "RUC_ALREADY_OWNED"
    assert error.value.status_code == 409
    assert len(client.imports) == 0
    assert runner.calls == []
    assert db.cert_rows == [owner]
    assert len(db.onboarding_rows) == 1
    assert db.onboarding_rows[0].status == "FAILED"
    assert db.onboarding_rows[0].last_error_code == "RUC_ALREADY_OWNED"


def test_runner_failure_marks_failed_sanitized_and_allows_retry() -> None:
    db = FakeSession()
    failing = RunnerRecorder(
        error=OnboardingRunnerError(
            "falló con PrimarySecret123 y BotSecret9", code="SECONDARY_USER_FAILED"
        ),
        session=db,
    )

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-a",
            authenticated_email="owner@example.com",
            ruc="20123456789",
            sol_user="PRIMARY1",
            sol_password="PrimarySecret123",
            runner=failing,
            client=FakeClient(),
        )

    assert error.value.status_code == 502
    assert "PrimarySecret123" not in error.value.message
    assert "BotSecret9" not in error.value.message
    assert db.cert_rows == []
    row = db.onboarding_rows[0]
    assert row.status == "FAILED"
    assert row.last_error_code == "SECONDARY_USER_FAILED"
    assert "PrimarySecret123" not in (row.last_error_message or "")
    assert "BotSecret9" not in (row.last_error_message or "")

    retry_runner = RunnerRecorder(session=db)
    client = FakeClient()
    result = start_onboarding(
        db,
        tenant_id="tenant-a",
        authenticated_email="owner@example.com",
        ruc="20123456789",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
        runner=retry_runner,
        client=client,
    )
    assert result.status == "COMPLETED"
    assert len(db.onboarding_rows) == 1
    assert len(db.cert_rows) == 1


def test_runner_timeout_returns_504_and_failed_without_certificate() -> None:
    db = FakeSession()
    runner = RunnerRecorder(
        error=OnboardingRunnerTimeout("timeout con PrimarySecret123"), session=db
    )

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-a",
            authenticated_email="owner@example.com",
            ruc="20123456789",
            sol_user="PRIMARY1",
            sol_password="PrimarySecret123",
            runner=runner,
            client=FakeClient(),
        )

    assert error.value.status_code == 504
    assert error.value.code == "ONBOARDING_TIMEOUT"
    assert db.cert_rows == []
    assert db.onboarding_rows[0].status == "FAILED"
    assert db.onboarding_rows[0].last_error_code == "ONBOARDING_TIMEOUT"


def test_invalid_config_fails_closed_without_invoking_runner(monkeypatch) -> None:
    monkeypatch.delenv("LIBREFACT_ONBOARDING_SECONDARY_DNI", raising=False)
    db = FakeSession()
    runner = RunnerRecorder()

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-a",
            authenticated_email="owner@example.com",
            ruc="20123456789",
            sol_user="PRIMARY1",
            sol_password="PrimarySecret123",
            runner=runner,
            client=FakeClient(),
        )

    assert error.value.status_code == 400
    assert error.value.code == "INVALID_ONBOARDING_CONFIG"
    assert "PrimarySecret123" not in error.value.message
    assert runner.calls == []
    assert db.cert_rows == []
    assert db.onboarding_rows[0].status == "FAILED"
    assert db.onboarding_rows[0].last_error_code == "INVALID_ONBOARDING_CONFIG"


def test_adapter_failure_marks_failed_without_certificate_and_no_secret() -> None:
    db = FakeSession()
    client = FakeClient(error=CertificateAdapterUnavailable("adaptador caído"))
    runner = RunnerRecorder(session=db)

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-a",
            authenticated_email="owner@example.com",
            ruc="20123456789",
            sol_user="PRIMARY1",
            sol_password="PrimarySecret123",
            runner=runner,
            client=client,
        )

    assert error.value.status_code == 502
    assert error.value.code == "ADAPTER_UNAVAILABLE"
    assert db.cert_rows == []
    assert db.onboarding_rows[0].status == "FAILED"
    assert "PrimarySecret123" not in (db.onboarding_rows[0].last_error_message or "")
    assert "BotSecret9" not in (db.onboarding_rows[0].last_error_message or "")


def test_adapter_rejection_returns_400_with_adapter_code() -> None:
    db = FakeSession()
    client = FakeClient(
        error=CertificateAdapterRejected(
            "Certificado rechazado", error_code="INVALID_P12"
        )
    )
    runner = RunnerRecorder(session=db)

    with pytest.raises(OnboardingError) as error:
        start_onboarding(
            db,
            tenant_id="tenant-a",
            authenticated_email="owner@example.com",
            ruc="20123456789",
            sol_user="PRIMARY1",
            sol_password="PrimarySecret123",
            runner=runner,
            client=client,
        )

    assert error.value.status_code == 400
    assert error.value.code == "INVALID_P12"
    assert db.cert_rows == []
    assert db.onboarding_rows[0].status == "FAILED"


def test_two_tenants_keep_isolated_onboarding_rows_and_payloads() -> None:
    db = FakeSession()
    client_a = FakeClient()
    client_b = FakeClient()

    runner_a = RunnerRecorder(result=_success_result("20111111111"), session=db)
    runner_b = RunnerRecorder(result=_success_result("20222222222"), session=db)

    result_a = start_onboarding(
        db,
        tenant_id="tenant-a",
        authenticated_email="a@example.com",
        ruc="20111111111",
        sol_user="PRIMARYA",
        sol_password="SecretA123",
        runner=runner_a,
        client=client_a,
    )
    result_b = start_onboarding(
        db,
        tenant_id="tenant-b",
        authenticated_email="b@example.com",
        ruc="20222222222",
        sol_user="PRIMARYB",
        sol_password="SecretB123",
        runner=runner_b,
        client=client_b,
    )

    assert result_a.ruc == "20111111111"
    assert result_b.ruc == "20222222222"
    assert runner_a.calls[0]["payload"]["secondary"]["email"] == "a@example.com"
    assert runner_b.calls[0]["payload"]["secondary"]["email"] == "b@example.com"
    assert "SecretA123" not in str(runner_b.calls)
    assert {row.tenant_id for row in db.onboarding_rows} == {"tenant-a", "tenant-b"}
    assert {row.tenant_id for row in db.cert_rows} == {"tenant-a", "tenant-b"}


def test_schema_validates_ruc_and_non_empty_fields() -> None:
    payload = OnboardingStartRequest(
        ruc="20123456789",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
    )
    assert payload.ruc == "20123456789"
    assert payload.sol_password.get_secret_value() == "PrimarySecret123"
    assert "PrimarySecret123" not in repr(payload)
    assert "PrimarySecret123" not in str(payload.model_dump())

    for bad in (
        {"ruc": "123", "sol_user": "PRIMARY1", "sol_password": "x"},
        {"ruc": "2012345678A", "sol_user": "PRIMARY1", "sol_password": "x"},
        {"ruc": "20123456789", "sol_user": "   ", "sol_password": "x"},
        {"ruc": "20123456789", "sol_user": "PRIMARY1", "sol_password": "   "},
    ):
        with pytest.raises(ValueError):
            OnboardingStartRequest(**bad)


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
            if isinstance(value, str) and value.startswith("configuracion."):
                permissions.add(value)
    return permissions


def test_onboarding_routes_permissions() -> None:
    by_path = {
        (route.path, tuple(sorted(route.methods))): _route_permissions(route)
        for route in onboarding_router.routes
    }
    assert ("/billing/onboarding", ("GET",)) in by_path
    assert ("/billing/onboarding", ("POST",)) in by_path
    assert "configuracion.certificate.manage" in by_path[
        ("/billing/onboarding", ("POST",))
    ]
    assert "configuracion.certificate.manage" not in by_path[
        ("/billing/onboarding", ("GET",))
    ]


def test_router_maps_onboarding_error_without_echoing_secret(monkeypatch) -> None:
    def fake_start(*args, **kwargs):
        raise OnboardingError(
            "fallo saneado", code="ONBOARDING_TIMEOUT", status_code=504
        )

    monkeypatch.setattr(
        "plugins.configuracion.backend.onboarding_router.start_onboarding", fake_start
    )
    payload = OnboardingStartRequest(
        ruc="20123456789",
        sol_user="PRIMARY1",
        sol_password="PrimarySecret123",
    )
    with pytest.raises(HTTPException) as error:
        post_billing_onboarding(
            payload,
            tenant_context=SimpleNamespace(current_tenant_id="tenant-a"),
            current_user=SimpleNamespace(email="owner@example.com"),
            db=FakeSession(),
        )
    assert error.value.status_code == 504
    assert error.value.detail["code"] == "ONBOARDING_TIMEOUT"
    assert "PrimarySecret123" not in repr(error.value.detail)
    assert "PrimarySecret123" not in str(payload.model_dump())


def test_runner_resolves_interpreter_and_timeout(monkeypatch) -> None:
    monkeypatch.delenv("LIBREFACT_AUTOMATION_PYTHON", raising=False)
    monkeypatch.setenv("LIBREFACT_ONBOARDING_TIMEOUT_SECONDS", "12.5")
    resolved = onboarding_runner.resolve_automation_python()
    assert resolved == str(onboarding_runner.sys.executable) or resolved.endswith(
        "automation/.venv/bin/python"
    )
    assert onboarding_runner.resolve_timeout_seconds() == 12.5
    assert onboarding_runner.resolve_timeout_seconds(3) == 3

    monkeypatch.setenv("LIBREFACT_AUTOMATION_PYTHON", "/tmp/custom-python")
    assert onboarding_runner.resolve_automation_python() == "/tmp/custom-python"


def test_runner_uses_stdin_result_file_and_cleans_workdir(tmp_path) -> None:
    script = tmp_path / "fake-python.py"
    capture = tmp_path / "capture.json"
    script.write_text(
        """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
capture = Path(__file__).with_name("capture.json")
args = sys.argv[1:]
result_path = Path(args[args.index("--result") + 1])
workdir = Path(args[args.index("--workdir") + 1])
payload = json.loads(sys.stdin.read())
capture.write_text(json.dumps({
    "args": args,
    "payload": payload,
    "workdir_mode": oct(workdir.stat().st_mode & 0o777),
}), encoding="utf-8")
result_path.write_text(json.dumps({
    "status": "completed",
    "ruc": payload["ruc"],
    "secondary_user": payload["secondary"]["usuario"],
    "p12_base64": "cDEy",
    "p12_password": payload["secondary"]["clave"],
}), encoding="utf-8")
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    payload = {
        "ruc": "20123456789",
        "sol_user": "PRIMARY1",
        "sol_password": "PrimarySecret123",
        "secondary": {
            "tipo_doc": "1",
            "num_doc": "12345678",
            "nombres": "",
            "apellidos": "",
            "email": "bot@example.com",
            "usuario": "BOT12345",
            "clave": "BotSecret9",
        },
    }

    import os

    old = os.environ.get("LIBREFACT_AUTOMATION_PYTHON")
    os.environ["LIBREFACT_AUTOMATION_PYTHON"] = str(script)
    try:
        result = onboarding_runner.run_onboarding(
            payload, timeout_seconds=5, secrets=["PrimarySecret123", "BotSecret9"]
        )
    finally:
        if old is None:
            os.environ.pop("LIBREFACT_AUTOMATION_PYTHON", None)
        else:
            os.environ["LIBREFACT_AUTOMATION_PYTHON"] = old

    assert result["ruc"] == "20123456789"
    captured = __import__("json").loads(capture.read_text(encoding="utf-8"))
    assert captured["payload"] == payload
    assert "PrimarySecret123" not in " ".join(captured["args"])
    assert "BotSecret9" not in " ".join(captured["args"])
    assert captured["workdir_mode"] == "0o700"
    workdir = captured["args"][captured["args"].index("--workdir") + 1]
    assert not __import__("pathlib").Path(workdir).exists()


def test_runner_timeout_and_error_redaction(tmp_path) -> None:
    script = tmp_path / "slow-python.py"
    script.write_text(
        """#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
args = sys.argv[1:]
result_path = Path(args[args.index("--result") + 1])
payload = json.loads(sys.stdin.read())
time.sleep(2)
result_path.write_text(json.dumps({
    "status": "failed",
    "error_code": "AUTOMATION_FAILED",
    "error_message": "fallo " + payload["sol_password"],
}), encoding="utf-8")
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    payload = {
        "ruc": "20123456789",
        "sol_user": "PRIMARY1",
        "sol_password": "PrimarySecret123",
        "secondary": {"clave": "BotSecret9"},
    }
    import os

    old = os.environ.get("LIBREFACT_AUTOMATION_PYTHON")
    os.environ["LIBREFACT_AUTOMATION_PYTHON"] = str(script)
    try:
        with pytest.raises(OnboardingRunnerTimeout):
            onboarding_runner.run_onboarding(payload, timeout_seconds=0.2)
        with pytest.raises(OnboardingRunnerError) as error:
            onboarding_runner.run_onboarding(payload, timeout_seconds=5)
        assert "PrimarySecret123" not in str(error.value)
        assert "BotSecret9" not in str(error.value)
    finally:
        if old is None:
            os.environ.pop("LIBREFACT_AUTOMATION_PYTHON", None)
        else:
            os.environ["LIBREFACT_AUTOMATION_PYTHON"] = old
