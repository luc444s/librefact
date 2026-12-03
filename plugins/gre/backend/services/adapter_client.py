from __future__ import annotations

import os

import httpx

from plugins.gre.backend.errors import GreAdapterError, GreAdapterTimeout

TENANT_HEADER = "X-Librefact-Tenant"


def _url() -> str:
    return os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099").rstrip("/")


def _headers(tenant_id: str | None) -> dict[str, str]:
    return {TENANT_HEADER: (tenant_id or "-").strip() or "-"}


def _post(path: str, payload: dict, *, timeout: float = 90.0, tenant_id: str | None = None) -> dict:
    try:
        response = httpx.post(
            f"{_url()}{path}", json=payload, headers=_headers(tenant_id), timeout=timeout
        )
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


def emit_despatch(payload: dict, *, tenant_id: str | None = None) -> dict:
    return _post("/gre/despatches/emit", payload, tenant_id=tenant_id)


def despatch_status(payload: dict, *, tenant_id: str | None = None) -> dict:
    return _post("/gre/despatches/status", payload, tenant_id=tenant_id)
