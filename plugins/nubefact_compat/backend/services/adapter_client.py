from __future__ import annotations

import os

import httpx

ADAPTER_URL = os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099")
_PRE_TRANSPORT = {400, 401, 403, 404, 405, 413, 415, 422}


class PreTransportError(RuntimeError):
    pass


class AmbiguousTransportError(RuntimeError):
    pass


def _post(path: str, payload: dict, timeout: float) -> dict:
    try:
        response = httpx.post(f"{ADAPTER_URL}{path}", json=payload, timeout=timeout)
        response.raise_for_status()
        value = response.json()
        if not isinstance(value, dict):
            raise ValueError("Respuesta no JSON del adaptador fiscal")
        return value
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise PreTransportError(str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        error = PreTransportError if exc.response.status_code in _PRE_TRANSPORT else AmbiguousTransportError
        raise error(str(exc)) from exc
    except PreTransportError:
        raise
    except Exception as exc:
        raise AmbiguousTransportError(str(exc)) from exc


def emit(payload: dict) -> dict:
    return _post("/documents/emit", {**payload, "auto_execute": True}, 120)


def status(payload: dict) -> dict:
    return _post("/documents/status", payload, 60)
