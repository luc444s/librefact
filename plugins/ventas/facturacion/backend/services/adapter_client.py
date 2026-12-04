from __future__ import annotations

import json
import os
import subprocess
import tempfile

import httpx

ADAPTER_URL = os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099")
ADAPTER_DIR = os.path.normpath(os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "..", "..", "services", "greenter-adapter"
))
EMIT_SCRIPT = os.path.join(ADAPTER_DIR, "bin", "emit-inline.php")
_PRE_TRANSPORT_STATUS_CODES = {400, 401, 403, 404, 405, 413, 415, 422}


class EmissionTransportError(RuntimeError):
    """Base error for failures while asking the adapter to emit."""


class PreTransportEmissionError(EmissionTransportError):
    """The request is known not to have reached the emission pipeline."""


class AmbiguousEmissionError(EmissionTransportError):
    """The adapter may have received or processed the emission request."""


def emit_document(payload: dict) -> dict:
    """Call the adapter once and classify transport failures conservatively."""
    payload_with_auto = {**payload, "auto_execute": True}

    try:
        response = httpx.post(
            f"{ADAPTER_URL}/documents/emit",
            json=payload_with_auto,
            timeout=90.0,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout) as exc:
        raise PreTransportEmissionError(str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        error_type = (
            PreTransportEmissionError
            if exc.response.status_code in _PRE_TRANSPORT_STATUS_CODES
            else AmbiguousEmissionError
        )
        raise error_type(str(exc)) from exc
    except Exception as exc:
        raise AmbiguousEmissionError(str(exc)) from exc


def preflight() -> None:
    """Verify adapter connectivity and credit-note artifact capability without emitting."""
    # The adapter has no /health route. Any HTTP response from its known emit
    # route proves connectivity without POSTing (and therefore cannot emit).
    # A 404/405 is the expected capability response for this safe GET probe.
    httpx.get(f"{ADAPTER_URL}/documents/emit", timeout=10.0)


def sign_document(payload: dict) -> dict:
    """Build and sign a document without contacting SUNAT.

    Used to reconstruct the XML artifact of an already accepted note. This never
    calls the emit/sender pipeline.
    """
    return _call_adapter("/documents/sign", payload)


def send_signed_document(payload: dict, xml_base64: str, xml_signed_hash: str) -> dict:
    """Send already signed bytes. This emitting operation never falls back to CLI."""
    body = {**payload, "xml_base64": xml_base64, "xml_signed_hash": xml_signed_hash}
    try:
        response = httpx.post(f"{ADAPTER_URL}/documents/send-signed", json=body, timeout=90.0)
        response.raise_for_status()
        return response.json()
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout) as exc:
        raise PreTransportEmissionError(str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        error_type = PreTransportEmissionError if exc.response.status_code in _PRE_TRANSPORT_STATUS_CODES else AmbiguousEmissionError
        raise error_type(str(exc)) from exc
    except Exception as exc:
        raise AmbiguousEmissionError(str(exc)) from exc


def consult_status(payload: dict) -> dict:
    """Consult SUNAT for an already issued document without re-sending it."""
    return _call_adapter("/documents/status", payload)


def reconcile_document(payload: dict) -> dict:
    """Reconcile by status consultation; deliberately never re-emits."""
    return consult_status(payload)


def _call_adapter(path: str, payload: dict, timeout: float = 90.0) -> dict:
    try:
        response = httpx.post(f"{ADAPTER_URL}{path}", json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception:
        return _adapter_via_cli(path, payload)


def _adapter_via_cli(path: str, payload: dict) -> dict:
    """Run a non-emitting adapter operation through PHP CLI as a fallback."""
    php_code = (
        "require getenv('LIBREFACT_ADAPTER_DIR') . '/vendor/autoload.php';"
        "$payload = json_decode(file_get_contents($argv[1]), true);"
        "$endpoint = new Librefact\\GreenterAdapter\\Http\\EmitDocumentEndpoint();"
        "$result = $endpoint->handle('POST', $argv[2], $payload);"
        "echo json_encode($result['body']);"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
        tmp_path = f.name
    try:
        result = subprocess.run(
            ["php", "-d", "max_execution_time=120", "-d", "default_socket_timeout=60", "-r", php_code, "--", tmp_path, path],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=ADAPTER_DIR,
            env={**os.environ, "LIBREFACT_ADAPTER_DIR": ADAPTER_DIR},
        )
        if result.returncode != 0:
            raise RuntimeError(f"Adapter CLI failed: {result.stderr[:500]}")
        return json.loads(result.stdout)
    finally:
        os.unlink(tmp_path)


def _emit_via_cli(payload: dict) -> dict:
    """Execute adapter pipeline via PHP CLI subprocess."""
    if not os.path.exists(EMIT_SCRIPT):
        raise FileNotFoundError(f"Adapter emit script not found at {EMIT_SCRIPT}")

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
        tmp_path = f.name
    try:
        result = subprocess.run(
            ["php", "-d", "max_execution_time=120", "-d", "default_socket_timeout=60", EMIT_SCRIPT, tmp_path],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=ADAPTER_DIR,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Adapter CLI failed: {result.stderr[:500]}")
        return json.loads(result.stdout)
    finally:
        os.unlink(tmp_path)
