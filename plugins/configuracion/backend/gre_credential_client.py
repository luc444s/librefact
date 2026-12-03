from __future__ import annotations

import os

import httpx

TENANT_HEADER = "X-Librefact-Tenant"


class GreCredentialAdapterError(Exception):
    def __init__(self, message: str, *, code: str = "ADAPTER_ERROR") -> None:
        super().__init__(message)
        self.code = code


def _url() -> str:
    return os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099").rstrip("/")


def _headers(tenant_id: str | None) -> dict[str, str]:
    return {TENANT_HEADER: (tenant_id or "-").strip() or "-"}


def _request(
    method: str,
    path: str,
    *,
    payload: dict | None = None,
    tenant_id: str | None = None,
) -> dict | None:
    url = f"{_url()}{path}"
    headers = _headers(tenant_id)
    try:
        if method == "PUT":
            response = httpx.put(url, json=payload, headers=headers, timeout=10.0)
        elif method == "POST":
            response = httpx.post(url, json=payload, headers=headers, timeout=10.0)
        elif method == "DELETE":
            response = httpx.delete(url, headers=headers, timeout=10.0)
        else:
            response = httpx.get(url, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        raise GreCredentialAdapterError("No se pudo contactar al adaptador.", code="ADAPTER_UNAVAILABLE") from exc
    if response.status_code == 204:
        return None
    if response.status_code == 200:
        body = response.json()
        if isinstance(body, dict):
            return body
    code = "ADAPTER_REJECTED"
    try:
        errors = response.json().get("errors", [])
        if errors and isinstance(errors[0], dict):
            code = str(errors[0].get("code") or code)
    except (ValueError, AttributeError):
        pass
    raise GreCredentialAdapterError("El adaptador rechazó la operación GRE.", code=code)


def _requires_body(result: dict | None) -> dict:
    if result is None:
        raise GreCredentialAdapterError("El adaptador devolvió una respuesta inválida.", code="ADAPTER_UNAVAILABLE")
    return result


def put_credentials(
    ruc: str,
    environment: str,
    client_id: str,
    client_secret: str,
    *,
    tenant_id: str | None = None,
) -> dict:
    return _requires_body(
        _request(
            "PUT",
            f"/gre-credentials/{ruc}/{environment}",
            payload={"client_id": client_id, "client_secret": client_secret},
            tenant_id=tenant_id,
        )
    )


def get_credentials(ruc: str, environment: str, *, tenant_id: str | None = None) -> dict:
    return _requires_body(
        _request("GET", f"/gre-credentials/{ruc}/{environment}", tenant_id=tenant_id)
    )


def delete_credentials(ruc: str, environment: str, *, tenant_id: str | None = None) -> None:
    _request("DELETE", f"/gre-credentials/{ruc}/{environment}", tenant_id=tenant_id)


def preflight(ruc: str, environment: str, *, tenant_id: str | None = None) -> dict:
    return _requires_body(
        _request("GET", f"/gre-credentials/{ruc}/{environment}/preflight", tenant_id=tenant_id)
    )


def verify_credentials(ruc: str, environment: str, *, tenant_id: str | None = None) -> dict:
    return _requires_body(
        _request("POST", f"/gre-credentials/{ruc}/{environment}/verify", tenant_id=tenant_id)
    )
