from __future__ import annotations

import io
import json
import os
import stat
import threading
import time
from contextlib import redirect_stderr
from pathlib import Path

import pytest

from automation import onboarding

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = {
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


def _payload(**overrides):
    data = json.loads(json.dumps(PAYLOAD))
    data.update(overrides)
    return data


def test_parse_payload_accepts_complete_contract() -> None:
    parsed = onboarding.parse_payload(_payload())
    assert parsed.ruc == "20123456789"
    assert parsed.sol_user == "PRIMARY1"
    assert parsed.secondary.usuario == "BOT12345"
    assert parsed.secondary.clave == "BotSecret9"
    assert "PrimarySecret123" not in repr(parsed)
    assert "BotSecret9" not in repr(parsed)
    assert "BotSecret9" not in repr(parsed.secondary)


def test_parse_payload_rejects_invalid_ruc_and_secrets_are_not_echoed() -> None:
    invalid = _payload(ruc="123")
    invalid["sol_password"] = "PrimarySecret123"
    with pytest.raises(onboarding.OnboardingPayloadError) as error:
        onboarding.parse_payload(invalid)
    assert "PrimarySecret123" not in str(error.value)
    assert "11 dígitos" in str(error.value)

    invalid_secondary = _payload()
    invalid_secondary["secondary"]["usuario"] = "SHORT"
    with pytest.raises(onboarding.OnboardingPayloadError):
        onboarding.parse_payload(invalid_secondary)


def test_protocol_writes_result_0600_and_uses_private_workdir(tmp_path: Path) -> None:
    result_path = tmp_path / "result.json"

    def fake_flow(payload, *, workdir: Path, timeout_ms: int):
        assert payload.ruc == "20123456789"
        assert stat.S_IMODE(workdir.stat().st_mode) == 0o700
        assert workdir.name.startswith("librefact-onboarding-")
        assert not (workdir / ".env").exists()
        assert not (workdir / "sunat.json").exists()
        return {
            "ruc": payload.ruc,
            "secondary_user": payload.secondary.usuario,
            "p12_base64": "cDEy",
            "p12_password": payload.secondary.clave,
            "filename": "certificado.p12",
        }

    code = onboarding.run_protocol(
        result_path=result_path,
        stdin=io.StringIO(json.dumps(_payload())),
        flow=fake_flow,
    )
    assert code == 0
    assert stat.S_IMODE(result_path.stat().st_mode) == 0o600
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert result["status"] == "completed"
    assert result["ruc"] == "20123456789"
    assert result["secondary_user"] == "BOT12345"
    assert result["p12_base64"] == "cDEy"


def test_protocol_sanitizes_failure_and_never_writes_secret(tmp_path: Path) -> None:
    result_path = tmp_path / "result.json"
    stderr = io.StringIO()

    def failing_flow(payload, *, workdir: Path, timeout_ms: int):
        raise RuntimeError(
            "fallo sol_password=PrimarySecret123 clave=BotSecret9 para BOT12345"
        )

    with redirect_stderr(stderr):
        code = onboarding.run_protocol(
            result_path=result_path,
            stdin=io.StringIO(json.dumps(_payload())),
            flow=failing_flow,
        )
    assert code == 1
    raw = result_path.read_text(encoding="utf-8")
    result = json.loads(raw)
    assert result["status"] == "failed"
    assert result["error_code"] == "ONBOARDING_FAILED"
    assert "PrimarySecret123" not in raw
    assert "BotSecret9" not in raw
    assert "PrimarySecret123" not in stderr.getvalue()
    assert "BotSecret9" not in stderr.getvalue()
    assert stat.S_IMODE(result_path.stat().st_mode) == 0o600


def test_protocol_invalid_json_does_not_launch_flow(tmp_path: Path) -> None:
    called = False

    def flow(payload, *, workdir: Path, timeout_ms: int):
        nonlocal called
        called = True
        return {}

    result_path = tmp_path / "result.json"
    code = onboarding.run_protocol(
        result_path=result_path,
        stdin=io.StringIO("not-json"),
        flow=flow,
    )
    assert code == 1
    assert called is False
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert result["status"] == "failed"
    assert result["error_code"] == "INVALID_PAYLOAD"


def test_protocol_does_not_read_or_write_global_automation_files(tmp_path: Path) -> None:
    env_file = ROOT / "automation" / ".env"
    state_file = ROOT / "automation" / "state" / "sunat.json"
    before = {
        "env": (env_file.stat().st_mtime_ns, env_file.stat().st_size),
        "state": (state_file.stat().st_mtime_ns, state_file.stat().st_size),
    }
    env_snapshot = dict(os.environ)

    def flow(payload, *, workdir: Path, timeout_ms: int):
        (workdir / "isolated.txt").write_text("ok", encoding="utf-8")
        return {"ruc": payload.ruc, "secondary_user": "BOT12345", "p12_base64": "cDEy"}

    for index in range(2):
        result_path = tmp_path / f"result-{index}.json"
        assert (
            onboarding.run_protocol(
                result_path=result_path,
                stdin=io.StringIO(json.dumps(_payload())),
                flow=flow,
            )
            == 0
        )
    after = {
        "env": (env_file.stat().st_mtime_ns, env_file.stat().st_size),
        "state": (state_file.stat().st_mtime_ns, state_file.stat().st_size),
    }
    assert after == before
    assert dict(os.environ) == env_snapshot


def test_concurrent_simulated_runs_are_isolated_by_workdir_and_result(
    tmp_path: Path,
) -> None:
    barrier = threading.Barrier(2)
    seen: dict[str, Path] = {}
    lock = threading.Lock()
    errors: list[BaseException] = []

    def flow(payload, *, workdir: Path, timeout_ms: int):
        barrier.wait(timeout=5)
        marker = workdir / f"tenant-{payload.ruc}.txt"
        marker.write_text(payload.secondary.usuario, encoding="utf-8")
        time.sleep(0.05)
        assert marker.read_text(encoding="utf-8") == payload.secondary.usuario
        with lock:
            seen[payload.ruc] = workdir
        return {
            "ruc": payload.ruc,
            "secondary_user": payload.secondary.usuario,
            "p12_base64": "cDEy",
            "p12_password": payload.secondary.clave,
        }

    def worker(ruc: str, usuario: str, index: int) -> None:
        try:
            data = _payload(ruc=ruc)
            data["secondary"]["usuario"] = usuario
            result_path = tmp_path / f"result-{index}.json"
            assert (
                onboarding.run_protocol(
                    result_path=result_path,
                    stdin=io.StringIO(json.dumps(data)),
                    flow=flow,
                )
                == 0
            )
        except BaseException as exc:  # pragma: no cover - se reporta abajo
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=("20111111111", "USER0001", 1)),
        threading.Thread(target=worker, args=("20222222222", "USER0002", 2)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert errors == []
    assert seen["20111111111"] != seen["20222222222"]
    assert "20111111111" in json.loads(
        (tmp_path / "result-1.json").read_text(encoding="utf-8")
    )["ruc"]
    assert "20222222222" in json.loads(
        (tmp_path / "result-2.json").read_text(encoding="utf-8")
    )["ruc"]


def test_extraer_enlace_conserva_el_token_completo_con_guiones() -> None:
    from automation.enlaces import extraer_enlace

    texto = (
        "El enlace de descarga es: "
        "https://cdt.reniec.gob.pe/DHZ-jzYOrTdFyd7cekJWEenvSpc "
        "y estará disponible hasta el 23/01/2027."
    )
    assert (
        extraer_enlace(texto)
        == "https://cdt.reniec.gob.pe/DHZ-jzYOrTdFyd7cekJWEenvSpc"
    )


def test_sanitize_text_masks_known_and_assigned_secrets() -> None:
    message = onboarding.sanitize_text(
        "error sol_password=Abc12345 password: 'OtraClave'",
        ["OtraClave"],
    )
    assert "Abc12345" not in message
    assert "OtraClave" not in message
    assert "***" in message
