from __future__ import annotations

import pytest
from pydantic import ValidationError

from plugins.gre.backend.config import configured_environment
from plugins.gre.backend.router import router
from plugins.gre.backend.schemas import DespatchCreate, DespatchRead, SeriesRead
from plugins.gre.tests.helpers import despatch_request

GRE_PERMISSIONS = {
    "gre.series.read",
    "gre.series.manage",
    "gre.despatch.read",
    "gre.despatch.manage",
}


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
            if isinstance(value, str) and value in GRE_PERMISSIONS:
                permissions.add(value)
    return permissions


def test_routes_expose_the_documented_surface_with_permissions():
    by_path = {
        (route.path, tuple(sorted(route.methods))): _route_permissions(route)
        for route in router.routes
    }
    assert by_path[("/gre/series", ("POST",))] == {"gre.series.manage"}
    assert by_path[("/gre/series", ("GET",))] == {"gre.series.read"}
    assert by_path[("/gre/despatches", ("POST",))] == {"gre.despatch.manage"}
    assert by_path[("/gre/despatches", ("GET",))] == {"gre.despatch.read"}
    assert by_path[("/gre/despatches/{document_id}", ("GET",))] == {"gre.despatch.read"}
    assert by_path[("/gre/despatches/{document_id}/preview", ("GET",))] == {
        "gre.despatch.read"
    }
    assert by_path[("/gre/despatches/{document_id}/emit", ("POST",))] == {"gre.despatch.manage"}
    assert by_path[("/gre/despatches/{document_id}/resend", ("POST",))] == {
        "gre.despatch.manage"
    }
    assert by_path[("/gre/despatches/{document_id}/reconcile", ("POST",))] == {
        "gre.despatch.manage"
    }
    assert by_path[("/gre/despatches/{document_id}/artifacts/{kind}", ("GET",))] == {
        "gre.despatch.read"
    }
    assert by_path[("/gre/config", ("GET",))] == {"gre.series.read"}


def test_legacy_env_does_not_select_environment(monkeypatch):
    monkeypatch.setenv("LIBREFACT_GRE_ENVIRONMENT", "production")
    assert configured_environment() == "BETA"


def test_unknown_legacy_environment_is_ignored(monkeypatch):
    monkeypatch.setenv("LIBREFACT_GRE_ENVIRONMENT", "invented")
    assert configured_environment() == "BETA"


def test_config_environment_has_safe_setup_default(monkeypatch, tmp_path):
    monkeypatch.delenv("LIBREFACT_GRE_ENVIRONMENT", raising=False)
    assert configured_environment() == "BETA"


def test_request_never_accepts_an_arbitrary_issuer_ruc():
    payload = despatch_request()
    payload["issuer_ruc"] = "20999999999"
    with pytest.raises(ValidationError):
        DespatchCreate.model_validate(payload)


def test_public_read_models_do_not_expose_secrets():
    forbidden = {"client_id", "client_secret", "sol_password", "snapshot_json", "response_json"}
    assert forbidden.isdisjoint(DespatchRead.model_fields)
    assert forbidden.isdisjoint(SeriesRead.model_fields)
    assert "issuer_ruc" in DespatchRead.model_fields


def test_series_schema_rejects_type_series_mismatch_at_domain_level():
    from plugins.gre.backend.services.series import validate_series

    with pytest.raises(ValueError):
        validate_series("31", "T001")
    with pytest.raises(ValueError):
        validate_series("09", "V001")
    validate_series("09", "T001")
    validate_series("31", "V001")
