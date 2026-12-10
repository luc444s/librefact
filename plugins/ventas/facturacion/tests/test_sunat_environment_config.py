from __future__ import annotations

import inspect

from plugins.ventas.facturacion.backend import config
from plugins.ventas.facturacion.backend.credit_notes import service as credit_notes
from plugins.ventas.facturacion.backend.debit_notes import service as debit_notes
from plugins.ventas.facturacion.backend.services import emissions


def test_legacy_env_does_not_select_destination(monkeypatch, tmp_path):
    monkeypatch.setenv("LIBREFACT_SUNAT_ENV", " production ")
    assert config.configured_environment() == "BETA"


def test_missing_legacy_environment_has_safe_setup_default(monkeypatch, tmp_path):
    monkeypatch.delenv("LIBREFACT_SUNAT_ENV", raising=False)
    assert config.configured_environment() == "BETA"


def test_invalid_legacy_environment_has_safe_setup_default(monkeypatch, tmp_path):
    monkeypatch.setenv("LIBREFACT_SUNAT_ENV", "SANDBOX")
    assert config.configured_environment() == "BETA"


def test_emission_environment_comes_from_tenant_config():
    source = inspect.getsource(emissions.emit_order)
    assert "configured_environment(db, tenant_id)" in source
    assert 'os.getenv("LIBREFACT_SUNAT_ENV"' not in source


def test_notes_do_not_hardcode_beta():
    debit_source = inspect.getsource(debit_notes.create)
    credit_preflight = inspect.getsource(credit_notes.preflight)
    assert '"BETA"' not in debit_source
    assert 'environment="BETA"' not in credit_preflight
    assert "configured_environment(db, tenant_id)" in debit_source
    assert "configured_environment(db, tenant_id)" in credit_preflight
