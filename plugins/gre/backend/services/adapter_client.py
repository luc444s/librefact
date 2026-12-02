from __future__ import annotations

import os

import httpx

from plugins.gre.backend.errors import GreAdapterError, GreAdapterTimeout


def _url() -> str:
    return os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099").rstrip("/")


def _post(path: str, payload: dict, *, timeout: float = 90.0) -> dict:
    try:
        response = httpx.post(f"{_url()}{path}", json=payload, timeout=timeout)
    except httpx.TimeoutException as exc:
        raise GreAdapterTimeout(
            "El adaptador no respondió a tiempo; la guía queda en conciliación.",
            code="ADAPTER_TIMEOUT",
        ) from exc
    except httpx.HTTPError as exc:
        raise GreAdapterError(
            "No se pudo contactar al adaptador GRE.", code="ADAPTER_UNAVAILABLE"
        ) from exc

    try:
        body = response.json()
    except ValueError as exc:
        raise GreAdapterError(
            "El adaptador devolvió una respuesta inválida.", code="ADAPTER_INVALID_RESPONSE"
        ) from exc
    if not isinstance(body, dict):
        raise GreAdapterError(
            "El adaptador devolvió una respuesta inválida.", code="ADAPTER_INVALID_RESPONSE"
        )
    if response.status_code >= 400 and body.get("success") is not False:
        raise GreAdapterError("El adaptador rechazó la operación GRE.", code="ADAPTER_REJECTED")
    return body


def emit_despatch(payload: dict) -> dict:
    return _post("/gre/despatches/emit", payload)


def despatch_status(payload: dict) -> dict:
    return _post("/gre/despatches/status", payload)
