from __future__ import annotations

import os
from typing import Any

import httpx

DEFAULT_CONTROL_URL = "http://r2-archiver:9118"
CONTROL_TIMEOUT_SECONDS = 10.0
ALLOWED_BACKFILL_STATES = {"IDLE", "RUNNING", "COMPLETED", "FAILED"}


class R2ArchiveControlError(Exception):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class R2ControlUnavailableError(R2ArchiveControlError):
    def __init__(self, message: str = "El servicio de archivo R2 no está disponible.") -> None:
        super().__init__(message, code="R2_CONTROL_UNAVAILABLE")


class R2ControlInvalidResponseError(R2ArchiveControlError):
    def __init__(self, message: str = "El servicio de archivo R2 respondió de forma inválida.") -> None:
        super().__init__(message, code="R2_CONTROL_INVALID_RESPONSE")


class R2BackfillInProgressError(R2ArchiveControlError):
    def __init__(self, message: str = "Ya hay un backfill en curso.") -> None:
        super().__init__(message, code="BACKFILL_IN_PROGRESS")


def control_url() -> str:
    raw = (os.getenv("LIBREFACT_R2_CONTROL_URL") or "").strip()
    return (raw or DEFAULT_CONTROL_URL).rstrip("/")


def _url(path: str) -> str:
    return f"{control_url()}{path}"


def _request(method: str, path: str, *, payload: dict | None = None) -> httpx.Response:
    url = _url(path)
    try:
        if method == "POST":
            return httpx.post(url, json=payload, timeout=CONTROL_TIMEOUT_SECONDS)
        return httpx.get(url, timeout=CONTROL_TIMEOUT_SECONDS)
    except (httpx.TimeoutException, httpx.HTTPError) as exc:
        raise R2ControlUnavailableError() from exc


def _json_dict(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError as exc:
        raise R2ControlInvalidResponseError() from exc
    if not isinstance(body, dict):
        raise R2ControlInvalidResponseError()
    return body


def check_connection() -> dict[str, Any]:
    response = _request("POST", "/admin/check-connection")
    if response.status_code != 200:
        raise R2ControlInvalidResponseError()
    body = _json_dict(response)
    if not isinstance(body.get("ok"), bool):
        raise R2ControlInvalidResponseError()
    latency = body.get("latency_ms")
    if latency is not None and not isinstance(latency, int):
        raise R2ControlInvalidResponseError()
    return {
        "ok": body["ok"],
        "checked_at": body.get("checked_at"),
        "latency_ms": latency,
        "error_code": body.get("error_code"),
        "message": body.get("message"),
    }


def start_backfill(tenant_id: str) -> dict[str, Any]:
    response = _request("POST", "/admin/backfill", payload={"tenant_id": tenant_id})
    if response.status_code == 409:
        raise R2BackfillInProgressError()
    if response.status_code != 202:
        raise R2ControlInvalidResponseError()
    body = _json_dict(response)
    if body.get("status") != "RUNNING":
        raise R2ControlInvalidResponseError()
    return {"status": "RUNNING"}


def get_backfill_status() -> dict[str, Any]:
    response = _request("GET", "/admin/backfill/status")
    if response.status_code != 200:
        raise R2ControlInvalidResponseError()
    body = _json_dict(response)
    status = body.get("status")
    if status not in ALLOWED_BACKFILL_STATES:
        raise R2ControlInvalidResponseError()
    summary = body.get("summary")
    if summary is not None and not isinstance(summary, dict):
        raise R2ControlInvalidResponseError()
    return {
        "status": status,
        "started_at": body.get("started_at"),
        "finished_at": body.get("finished_at"),
        "summary": summary,
        "error_code": body.get("error_code"),
        "message": body.get("message"),
    }
