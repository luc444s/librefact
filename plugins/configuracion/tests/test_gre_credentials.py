from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from plugins.configuracion.backend.gre_credential_router import (
    gre_credential_router,
    put_gre_credentials,
    verify_gre_credentials,
)
from plugins.configuracion.backend.gre_credential_schemas import GreCredentialMetadata, GreCredentialVerification, GrePreflight
from plugins.configuracion.backend.gre_credential_services import (
    GreCredentialConfigurationError,
    delete_credentials,
    get_metadata,
    preflight,
    put_credentials,
    verify_credentials,
)


class Session:
    def __init__(self, rows):
        self.rows = rows

    def scalar(self, statement):
        tenant = next(iter(statement._where_criteria)).right.value
        return next((row for row in self.rows if row.tenant_id == tenant), None)


class Client:
    def __init__(self):
        self.calls = []
        self.tenants = []

    def put_credentials(self, *args, **kwargs):
        self.calls.append(("put", *args))
        self.tenants.append(kwargs.get("tenant_id"))
        return {"environment": args[1], "ruc": args[0], "configured": True, "updated_at": "2026-01-01T00:00:00Z"}

    def get_credentials(self, *args, **kwargs):
        self.calls.append(("get", *args))
        self.tenants.append(kwargs.get("tenant_id"))
        return {"environment": args[1], "ruc": args[0], "configured": True, "updated_at": None}

    def preflight(self, *args, **kwargs):
        self.calls.append(("preflight", *args))
        self.tenants.append(kwargs.get("tenant_id"))
        return {"status": "READY", "code": "READY"}

    def verify_credentials(self, *args, **kwargs):
        self.calls.append(("verify", *args))
        self.tenants.append(kwargs.get("tenant_id"))
        return {"status": "READY", "code": "READY", "environment": args[1], "ruc": args[0], "expires_at": None}

    def delete_credentials(self, *args, **kwargs):
        self.calls.append(("delete", *args))
        self.tenants.append(kwargs.get("tenant_id"))


def row(tenant, ruc="20123456789", *, expired=False, sol_user="test-sol-user"):
    return SimpleNamespace(
        tenant_id=tenant,
        ruc=ruc,
        sol_user=sol_user,
        not_after=datetime.now(UTC) + (timedelta(days=-1) if expired else timedelta(days=1)),
    )


def test_ruc_is_always_resolved_from_tenant_certificate():
    client = Client()
    db = Session([row("tenant-a"), row("tenant-b", "20987654321")])
    result = put_credentials(db, tenant_id="tenant-b", environment="beta", client_id="test-client-id-alpha", client_secret="test-client-secret-alpha", client=client)
    assert result["ruc"] == "20987654321"
    assert client.calls[0][1] == "20987654321"
    assert set(result) == {"environment", "ruc", "configured", "updated_at"}
    assert "client_id" not in result
    assert "client_secret" not in result


def test_public_schemas_have_no_credential_return_fields():
    for schema in (GreCredentialMetadata, GrePreflight, GreCredentialVerification):
        assert "client_id" not in schema.model_fields
        assert "client_id_hint" not in schema.model_fields
        assert "client_secret" not in schema.model_fields
    assert set(GreCredentialMetadata.model_fields) == {
        "environment",
        "ruc",
        "configured",
        "updated_at",
    }
    assert set(GreCredentialVerification.model_fields) == {
        "status",
        "code",
        "environment",
        "ruc",
        "expires_at",
    }


def test_verify_uses_tenant_resolved_ruc_and_forwards_tenant_header():
    client = Client()
    db = Session([row("tenant-b", "20987654321")])

    result = verify_credentials(
        db, tenant_id="tenant-b", environment="beta", client=client
    )

    assert result["status"] == "READY"
    assert client.calls == [("verify", "20987654321", "BETA")]
    assert client.tenants == ["tenant-b"]


def test_verify_without_certificate_never_calls_adapter():
    client = Client()
    with pytest.raises(GreCredentialConfigurationError):
        verify_credentials(
            Session([]), tenant_id="tenant-a", environment="BETA", client=client
        )
    assert client.calls == []
    assert client.tenants == []


def test_every_service_call_forwards_tenant_header():
    client = Client()
    db = Session([row("tenant-a")])
    get_metadata(db, tenant_id="tenant-a", environment="BETA", client=client)
    put_credentials(
        db,
        tenant_id="tenant-a",
        environment="BETA",
        client_id="test-client-id-alpha",
        client_secret="test-client-secret-alpha",
        client=client,
    )
    verify_credentials(db, tenant_id="tenant-a", environment="BETA", client=client)
    preflight(db, tenant_id="tenant-a", environment="BETA", client=client)
    delete_credentials(db, tenant_id="tenant-a", environment="BETA", client=client)

    assert client.tenants == ["tenant-a"] * 5



def test_get_and_preflight_are_side_effect_free():
    client = Client()
    db = Session([row("tenant-a")])
    metadata = get_metadata(db, tenant_id="tenant-a", environment="beta", client=client)
    result = preflight(db, tenant_id="tenant-a", environment="beta", client=client)

    assert set(metadata) == {"environment", "ruc", "configured", "updated_at"}
    assert result == {"status": "READY", "code": "READY"}
    assert client.calls == [
        ("get", "20123456789", "BETA"),
        ("preflight", "20123456789", "BETA"),
    ]


def test_tenant_without_certificate_cannot_infer_write_or_delete_ruc():
    client = Client()
    db = Session([row("tenant-a")])
    with pytest.raises(GreCredentialConfigurationError) as error:
        get_metadata(db, tenant_id="tenant-b", environment="BETA", client=client)
    assert error.value.code == "CERTIFICATE_NOT_CONFIGURED"
    with pytest.raises(GreCredentialConfigurationError) as delete_error:
        delete_credentials(db, tenant_id="tenant-b", environment="BETA", client=client)
    assert delete_error.value.code == "CERTIFICATE_NOT_CONFIGURED"
    assert client.calls == []


def test_delete_uses_tenant_resolved_ruc_and_normalized_environment():
    client = Client()
    delete_credentials(
        Session([row("tenant-b", "20987654321")]),
        tenant_id="tenant-b",
        environment="beta",
        client=client,
    )
    assert client.calls == [("delete", "20987654321", "BETA")]


def test_preflight_checks_certificate_before_adapter_and_is_side_effect_free():
    client = Client()
    assert preflight(Session([]), tenant_id="tenant-a", environment="BETA", client=client)["code"] == "CERTIFICATE_NOT_CONFIGURED"
    assert preflight(Session([row("tenant-a", expired=True)]), tenant_id="tenant-a", environment="BETA", client=client)["code"] == "CERTIFICATE_EXPIRED"
    unreadable = SimpleNamespace(tenant_id="tenant-a", ruc="20123456789", sol_user="test-sol-user", not_after=None)
    assert preflight(Session([unreadable]), tenant_id="tenant-a", environment="BETA", client=client)["code"] == "CERTIFICATE_UNREADABLE"
    missing_sol = row("tenant-a", sol_user="   ")
    assert preflight(Session([missing_sol]), tenant_id="tenant-a", environment="BETA", client=client)["code"] == "SOL_CREDENTIALS_MISSING"
    assert client.calls == []
    assert preflight(Session([row("tenant-a")]), tenant_id="tenant-a", environment="PRODUCTION", client=client)["status"] == "READY"


def test_rejected_payload_does_not_echo_secret():
    secret = "test-client-secret-" + "x" * 5000
    with pytest.raises(HTTPException) as error:
        put_gre_credentials(
            "BETA",
            {"client_id": "test-client-id-alpha", "client_secret": secret},
            tenant_context=SimpleNamespace(current_tenant_id="tenant-a"),
            db=Session([]),
        )
    assert error.value.status_code == 400
    assert "test-client-secret-" not in repr(error.value.detail)
    assert "x" * 100 not in repr(error.value.detail)


@pytest.mark.parametrize(
    "payload",
    [
        {"client_id": "", "client_secret": "test-client-secret-alpha"},
        {"client_id": "test-client-id-alpha", "client_secret": "   "},
    ],
)
def test_blank_credentials_are_rejected_without_echo(payload):
    with pytest.raises(HTTPException) as error:
        put_gre_credentials(
            "BETA",
            payload,
            tenant_context=SimpleNamespace(current_tenant_id="tenant-a"),
            db=Session([]),
        )
    assert error.value.status_code == 400
    assert "test-client-id-alpha" not in repr(error.value.detail)
    assert "test-client-secret-alpha" not in repr(error.value.detail)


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
            if isinstance(value, str) and value.startswith("configuracion.gre_credentials."):
                permissions.add(value)
    return permissions


def test_routes_have_read_and_manage_permissions_and_no_ruc_parameter():
    by_path = {
        (route.path, tuple(sorted(route.methods))): _route_permissions(route)
        for route in gre_credential_router.routes
    }
    assert all("ruc" not in route.path for route in gre_credential_router.routes)
    assert "configuracion.gre_credentials.read" in by_path[
        ("/billing/gre-credentials/{environment}", ("GET",))
    ]
    assert "configuracion.gre_credentials.manage" in by_path[
        ("/billing/gre-credentials/{environment}", ("PUT",))
    ]
    assert "configuracion.gre_credentials.manage" in by_path[
        ("/billing/gre-credentials/{environment}", ("DELETE",))
    ]
    assert "configuracion.gre_credentials.read" in by_path[
        ("/billing/gre-credentials/{environment}/preflight", ("GET",))
    ]
    assert "configuracion.gre_credentials.manage" in by_path[
        ("/billing/gre-credentials/{environment}/verify", ("POST",))
    ]


def test_verify_router_returns_safe_verification_schema(monkeypatch):
    monkeypatch.setattr(
        "plugins.configuracion.backend.gre_credential_router.verify_credentials",
        lambda *args, **kwargs: {
            "status": "READY",
            "code": "READY",
            "environment": "BETA",
            "ruc": "20123456789",
            "expires_at": None,
        },
    )

    result = verify_gre_credentials(
        "BETA",
        tenant_context=SimpleNamespace(current_tenant_id="tenant-a"),
        db=Session([row("tenant-a")]),
    )

    assert result.status == "READY"
    assert result.code == "READY"
    assert result.ruc == "20123456789"
    assert "client_secret" not in result.model_dump()
