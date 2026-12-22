from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "onboarding-deploy-check.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("onboarding_deploy_check", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def mod():
    return _load_module()


def _valid_config_env(monkeypatch):
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_TIPO_DOC", "1")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_DNI", "12345678")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_USER", "soluser1")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_PASS", "Clave12345")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_NOMBRES", "")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS", "")
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_EMAIL", "")


def test_check_config_valid(mod, monkeypatch):
    _valid_config_env(monkeypatch)
    result = mod.check_config()
    assert result["name"] == "config"
    assert result["ok"] is True
    assert "Clave12345" not in result["detail"]
    assert "12345678" not in result["detail"]


def test_check_config_invalid_does_not_leak_secret(mod, monkeypatch):
    _valid_config_env(monkeypatch)
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_PASS", "short")
    result = mod.check_config()
    assert result["name"] == "config"
    assert result["ok"] is False
    assert "short" not in result["detail"]

    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_PASS", "Clave12345")
    monkeypatch.delenv("LIBREFACT_ONBOARDING_SECONDARY_USER")
    result = mod.check_config()
    assert result["ok"] is False
    assert "LIBREFACT_ONBOARDING_SECONDARY_USER" in result["detail"]


def test_check_config_sanitizes_exception_message(mod, monkeypatch):
    _valid_config_env(monkeypatch)
    secret = "Clave12345"

    def boom(_email):
        raise RuntimeError(f"fallo con {secret} y DNI 12345678")

    monkeypatch.setattr(mod.onboarding_services, "load_secondary_identity", boom)
    result = mod.check_config()
    assert result["ok"] is False
    assert secret not in result["detail"]
    assert "12345678" not in result["detail"]


def test_check_automation_runtime_ok(mod, monkeypatch):
    monkeypatch.setattr(mod.onboarding_runner, "resolve_automation_python", lambda: "/fake/python")
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout="ok\n", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    result = mod.check_automation_runtime(timeout=5)
    assert result["name"] == "automation-runtime"
    assert result["ok"] is True
    assert calls and calls[0][0][0] == "/fake/python"
    assert calls[0][1]["timeout"] == 5


def test_check_automation_runtime_missing(mod, monkeypatch):
    monkeypatch.setattr(mod.onboarding_runner, "resolve_automation_python", lambda: "/missing/python")

    def fake_run(command, **kwargs):
        raise FileNotFoundError("no such file")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    result = mod.check_automation_runtime()
    assert result["ok"] is False
    assert "No se pudo ejecutar" in result["detail"]


def test_check_automation_runtime_probe_failure(mod, monkeypatch):
    monkeypatch.setattr(mod.onboarding_runner, "resolve_automation_python", lambda: "/fake/python")
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 2, stdout="", stderr="playwright import failed: ModuleNotFoundError"
        ),
    )
    result = mod.check_automation_runtime()
    assert result["ok"] is False
    assert "Firefox" in result["detail"]


def test_check_adapter_ok(mod, monkeypatch):
    seen = []
    monkeypatch.setattr(
        mod.certificate_client,
        "get_certificate",
        lambda ruc: seen.append(ruc) or None,
    )
    result = mod.check_adapter()
    assert result["name"] == "adapter"
    assert result["ok"] is True
    assert seen == ["00000000000"]


def test_check_adapter_down(mod, monkeypatch):
    def unavailable(ruc):
        raise mod.certificate_client.CertificateAdapterUnavailable("sin conexión")

    monkeypatch.setattr(mod.certificate_client, "get_certificate", unavailable)
    result = mod.check_adapter()
    assert result["ok"] is False
    assert "no disponible" in result["detail"].lower()


def test_check_database_missing_url(mod, monkeypatch):
    monkeypatch.delenv("SYSTUTOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("LIBREFACT_DATABASE_URL", raising=False)
    result = mod.check_database(probe=lambda url: True)
    assert result["name"] == "database"
    assert result["ok"] is False
    assert "configuración" in result["detail"]


def test_check_database_migration_present(mod, monkeypatch):
    url = "postgresql://user:SuperSecret99@db:5432/librefact"
    monkeypatch.setenv("SYSTUTOR_DATABASE_URL", url)
    monkeypatch.delenv("LIBREFACT_DATABASE_URL", raising=False)
    seen = []
    result = mod.check_database(probe=lambda value: seen.append(value) or True)
    assert result["ok"] is True
    assert seen == [url]
    assert "SuperSecret99" not in result["detail"]
    assert url not in result["detail"]


def test_check_database_migration_missing(mod, monkeypatch):
    url = "postgresql://user:SuperSecret99@db:5432/librefact"
    monkeypatch.setenv("SYSTUTOR_DATABASE_URL", url)
    result = mod.check_database(probe=lambda value: False)
    assert result["ok"] is False
    assert "0010" in result["detail"]
    assert "SuperSecret99" not in result["detail"]


def test_check_database_error_sanitizes_url(mod, monkeypatch):
    url = "postgresql://user:SuperSecret99@db:5432/librefact"
    monkeypatch.setenv("SYSTUTOR_DATABASE_URL", url)

    def boom(value):
        raise RuntimeError(f"no connect {value}")

    result = mod.check_database(probe=boom)
    assert result["ok"] is False
    assert "SuperSecret99" not in result["detail"]
    assert url not in result["detail"]


def test_check_network_ok(mod):
    seen = []
    result = mod.check_network(
        timeout=3,
        get_status=lambda url, timeout: seen.append((url, timeout)) or 404,
    )
    assert result["name"] == "network"
    assert result["ok"] is True
    assert [item[0] for item in seen] == list(mod.NETWORK_TARGETS)
    assert all(item[1] == 3 for item in seen)


def test_check_network_failure(mod):
    def fail_second(url, timeout):
        if "reniec" in url:
            raise OSError("TLS timeout")
        return 200

    result = mod.check_network(get_status=fail_second)
    assert result["ok"] is False
    assert "reniec" in result["detail"]


def test_run_checks_skip_network(mod, monkeypatch):
    monkeypatch.setattr(mod, "check_config", lambda: mod._check("config", True, "ok"))
    monkeypatch.setattr(
        mod, "check_automation_runtime", lambda timeout=10: mod._check("automation-runtime", True, "ok")
    )
    monkeypatch.setattr(mod, "check_adapter", lambda: mod._check("adapter", True, "ok"))
    monkeypatch.setattr(mod, "check_database", lambda: mod._check("database", True, "ok"))
    checks = mod.run_checks(skip_network=True)
    assert [item["name"] for item in checks] == [
        "config",
        "automation-runtime",
        "adapter",
        "database",
    ]


def test_main_json_and_exit_codes(mod, monkeypatch, capsys):
    monkeypatch.setattr(mod, "check_config", lambda: mod._check("config", True, "ok"))
    monkeypatch.setattr(
        mod, "check_automation_runtime", lambda timeout=10: mod._check("automation-runtime", True, "ok")
    )
    monkeypatch.setattr(mod, "check_adapter", lambda: mod._check("adapter", True, "ok"))
    monkeypatch.setattr(mod, "check_database", lambda: mod._check("database", True, "ok"))
    monkeypatch.setattr(
        mod, "check_network", lambda timeout=10: mod._check("network", True, "ok")
    )

    assert mod.main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert isinstance(payload, list)
    assert [item["name"] for item in payload] == [
        "config",
        "automation-runtime",
        "adapter",
        "database",
        "network",
    ]
    assert all(set(item) == {"name", "ok", "detail"} for item in payload)

    assert mod.main(["--json", "--skip-network"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 4

    monkeypatch.setattr(mod, "check_adapter", lambda: mod._check("adapter", False, "caído"))
    assert mod.main(["--skip-network", "--timeout", "2.5"]) == 1
    output = capsys.readouterr().out
    assert "FAIL adapter: caído" in output


def test_main_no_secret_in_text_or_json(mod, monkeypatch, capsys):
    password = "SuperSecret99"
    dni = "87654321"
    _valid_config_env(monkeypatch)
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_PASS", password)
    monkeypatch.setenv("LIBREFACT_ONBOARDING_SECONDARY_DNI", dni)

    def fake_load(_email):
        raise RuntimeError(f"valor inválido {password} {dni}")

    monkeypatch.setattr(mod.onboarding_services, "load_secondary_identity", fake_load)
    monkeypatch.setattr(
        mod, "check_automation_runtime", lambda timeout=10: mod._check("automation-runtime", True, "ok")
    )
    monkeypatch.setattr(mod, "check_adapter", lambda: mod._check("adapter", True, "ok"))
    monkeypatch.setattr(mod, "check_database", lambda: mod._check("database", True, "ok"))

    assert mod.main(["--json", "--skip-network"]) == 1
    out_json = capsys.readouterr().out
    assert password not in out_json
    assert dni not in out_json

    assert mod.main(["--skip-network"]) == 1
    out_text = capsys.readouterr().out
    assert password not in out_text
    assert dni not in out_text


def test_main_invalid_timeout(mod):
    with pytest.raises(SystemExit) as excinfo:
        mod.main(["--timeout", "0"])
    assert excinfo.value.code != 0

    with pytest.raises(SystemExit) as excinfo:
        mod.main(["--timeout", "abc"])
    assert excinfo.value.code != 0


def test_help(mod, capsys):
    with pytest.raises(SystemExit) as excinfo:
        mod.main(["--help"])
    assert excinfo.value.code == 0
    output = capsys.readouterr().out
    assert "--json" in output
    assert "--skip-network" in output
    assert "--timeout" in output
