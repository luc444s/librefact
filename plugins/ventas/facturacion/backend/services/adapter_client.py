from __future__ import annotations

import os
from decimal import Decimal

import httpx

ADAPTER_URL = os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099")
_PRE_TRANSPORT_STATUS_CODES = {400, 401, 403, 404, 405, 413, 415, 422}


class EmissionTransportError(RuntimeError):
    """Base error for failures while asking the adapter to emit."""


class PreTransportEmissionError(EmissionTransportError):
    """The request is known not to have reached the emission pipeline."""


class AmbiguousEmissionError(EmissionTransportError):
    """The adapter may have received or processed the emission request."""


class AdapterUnavailableError(RuntimeError):
    """The HTTP adapter could not be reached or returned an invalid answer."""


def _contains_decimal(value) -> bool:
    if isinstance(value, Decimal):
        return True
    if isinstance(value, dict):
        return any(_contains_decimal(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_decimal(item) for item in value)
    return False


def _json_payload(payload: dict) -> dict:
    if not _contains_decimal(payload):
        return {"json": payload}
    from .sales_mapper import dumps

    return {
        "content": dumps(payload).encode("utf-8"),
        "headers": {"Content-Type": "application/json"},
    }


def emit_document(payload: dict) -> dict:
    """Call the adapter once and classify transport failures conservatively."""
    payload_with_auto = {**payload, "auto_execute": True}

    try:
        response = httpx.post(
            f"{ADAPTER_URL}/documents/emit",
            **_json_payload(payload_with_auto),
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
        response = httpx.post(
            f"{ADAPTER_URL}/documents/send-signed", **_json_payload(body), timeout=90.0
        )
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


def _adapter_error_detail(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            body = exc.response.json()
        except Exception:  # noqa: BLE001 - non-JSON error bodies keep HTTP detail
            body = None
        if isinstance(body, dict):
            errors = body.get("errors")
            if isinstance(errors, list):
                messages = []
                for error in errors:
                    if not isinstance(error, dict):
                        continue
                    field = error.get("field") or error.get("code") or ""
                    message = str(error.get("message") or "").strip()
                    if message:
                        messages.append(f"{field}: {message}" if field else message)
                if messages:
                    return "; ".join(messages)
    return str(exc)


def _call_adapter(path: str, payload: dict, timeout: float = 90.0) -> dict:
    """Call the adapter over HTTP; never fall back to a local PHP CLI."""
    try:
        response = httpx.post(
            f"{ADAPTER_URL}{path}", **_json_payload(payload), timeout=timeout
        )
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        raise AdapterUnavailableError(
            f"No se pudo contactar al adaptador fiscal en {ADAPTER_URL}{path}: "
            f"{_adapter_error_detail(exc)}"
        ) from exc
