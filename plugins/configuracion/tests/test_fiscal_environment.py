from unittest.mock import Mock

import pytest

from plugins.configuracion.backend.fiscal_environment import (
    BETA_CONSULT_ENDPOINT,
    BETA_ENDPOINT,
    PRODUCTION_CONSULT_ENDPOINT,
    PRODUCTION_ENDPOINT,
    consult_endpoint_for,
    endpoint_for,
    endpoints_by_environment,
    set_fiscal_environment,
)


def test_endpoint_is_determined_by_canonical_value():
    assert endpoint_for("BETA") == BETA_ENDPOINT
    assert endpoint_for("PRODUCTION") == PRODUCTION_ENDPOINT


def test_consult_endpoint_is_determined_by_canonical_value():
    assert consult_endpoint_for("BETA") == BETA_CONSULT_ENDPOINT
    assert consult_endpoint_for("PRODUCTION") == PRODUCTION_CONSULT_ENDPOINT


def test_endpoints_by_environment_exposes_both():
    pairs = endpoints_by_environment()
    assert pairs["BETA"] == {"emission": BETA_ENDPOINT, "consult": BETA_CONSULT_ENDPOINT}
    assert pairs["PRODUCTION"] == {
        "emission": PRODUCTION_ENDPOINT,
        "consult": PRODUCTION_CONSULT_ENDPOINT,
    }


def test_production_requires_human_confirmation(monkeypatch):
    monkeypatch.setenv("LIBREFACT_ALLOW_PRODUCTION", "1")
    with pytest.raises(ValueError, match="confirmación explícita"):
        set_fiscal_environment(Mock(), tenant_id="tenant", user_id="user", environment="PRODUCTION", confirm_production=False)


def test_production_requires_deployment_guard(monkeypatch):
    monkeypatch.delenv("LIBREFACT_ALLOW_PRODUCTION", raising=False)
    with pytest.raises(PermissionError, match="no está habilitada"):
        set_fiscal_environment(Mock(), tenant_id="tenant", user_id="user", environment="PRODUCTION", confirm_production=True)
