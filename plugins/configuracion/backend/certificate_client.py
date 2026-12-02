from __future__ import annotations

import os

import httpx


class CertificateAdapterError(Exception):
    code = "ADAPTER_ERROR"


class CertificateAdapterUnavailable(CertificateAdapterError):
    code = "ADAPTER_UNAVAILABLE"


class CertificateAdapterRejected(CertificateAdapterError):
    code = "ADAPTER_REJECTED"

    def __init__(self, message: str, *, error_code: str = "ADAPTER_REJECTED") -> None:
        super().__init__(message)
        self.error_code = error_code


def _adapter_url() -> str:
    return os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099").rstrip("/")


def _rejected_detail(response: httpx.Response) -> tuple[str, str]:
    try:
        body = response.json()
    except ValueError:
        return "ADAPTER_REJECTED", response.text or "El adaptador rechazó el certificado."

    errors = body.get("errors") if isinstance(body, dict) else None
    if isinstance(errors, list) and errors:
        first = errors[0]
        if isinstance(first, dict):
            return (
                str(first.get("code") or "ADAPTER_REJECTED"),
                str(first.get("message") or "El adaptador rechazó el certificado."),
            )

    return "ADAPTER_REJECTED", "El adaptador rechazó el certificado."


def import_certificate(
    *,
    p12_base64: str,
    password: str,
    ruc: str,
    sol_user: str,
    sol_password: str,
) -> dict:
    try:
        response = httpx.post(
            f"{_adapter_url()}/certificates/import",
            json={
                "p12_base64": p12_base64,
                "password": password,
                "ruc": ruc,
                "sol_user": sol_user,
                "sol_password": sol_password,
            },
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise CertificateAdapterUnavailable("No se pudo contactar al adaptador.") from exc

    if response.status_code == 200:
        payload = response.json()
        if not isinstance(payload, dict):
            raise CertificateAdapterUnavailable("El adaptador devolvió una respuesta inválida.")
        return payload

    if response.status_code == 400:
        code, message = _rejected_detail(response)
        raise CertificateAdapterRejected(message, error_code=code)

    raise CertificateAdapterUnavailable("No se pudo contactar al adaptador.")


def get_certificate(ruc: str) -> dict | None:
    try:
        response = httpx.get(f"{_adapter_url()}/certificates/{ruc}", timeout=10.0)
    except httpx.HTTPError as exc:
        raise CertificateAdapterUnavailable("No se pudo contactar al adaptador.") from exc

    if response.status_code == 404:
        return None
    if response.status_code == 200:
        payload = response.json()
        return payload if isinstance(payload, dict) else None

    raise CertificateAdapterUnavailable("No se pudo contactar al adaptador.")


def delete_certificate(ruc: str) -> None:
    try:
        response = httpx.delete(f"{_adapter_url()}/certificates/{ruc}", timeout=10.0)
    except httpx.HTTPError as exc:
        raise CertificateAdapterUnavailable("No se pudo contactar al adaptador.") from exc

    if response.status_code in (204, 404):
        return

    raise CertificateAdapterUnavailable("No se pudo contactar al adaptador.")
