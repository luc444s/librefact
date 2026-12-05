from __future__ import annotations

import inspect

import pytest

from plugins.ventas.facturacion.backend import config
from plugins.ventas.facturacion.backend.credit_notes import service as credit_notes
from plugins.ventas.facturacion.backend.debit_notes import service as debit_notes
from plugins.ventas.facturacion.backend.services import emissions


def test_reads_configured_environment_and_normalizes(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "REPO_ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setenv("LIBREFACT_SUNAT_ENV", " production ")
    assert config.configured_environment() == "PRODUCTION"


def test_missing_environment_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "REPO_ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv("LIBREFACT_SUNAT_ENV", raising=False)
    with pytest.raises(config.SunatConfigurationError):
        config.configured_environment()


def test_invalid_environment_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "REPO_ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setenv("LIBREFACT_SUNAT_ENV", "SANDBOX")
    with pytest.raises(config.SunatConfigurationError):
        config.configured_environment()


def test_emission_environment_comes_from_deployment_config():
    source = inspect.getsource(emissions.emit_order)
    assert "configured_environment()" in source
    assert 'os.getenv("LIBREFACT_SUNAT_ENV"' not in source


def test_notes_do_not_hardcode_beta():
    debit_source = inspect.getsource(debit_notes.create)
    credit_preflight = inspect.getsource(credit_notes.preflight)
    assert '"BETA"' not in debit_source
    assert 'environment="BETA"' not in credit_preflight
    assert "configured_environment()" in debit_source
    assert "configured_environment()" in credit_preflight
