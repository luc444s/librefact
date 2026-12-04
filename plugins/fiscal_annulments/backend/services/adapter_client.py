from __future__ import annotations
import os
import httpx

ADAPTER_URL = os.getenv("LIBREFACT_ADAPTER_URL", "http://localhost:8099")


class PreTransportError(RuntimeError): pass
class AmbiguousTransportError(RuntimeError): pass


def _post(path: str, body: dict, tenant_id: str, *, emitting: bool = False) -> dict:
    try:
        response = httpx.post(f"{ADAPTER_URL}{path}", json=body, headers={"X-LibreFact-Tenant": tenant_id}, timeout=90.0)
        response.raise_for_status(); value = response.json()
        if not value.get("success", False) and emitting and str(value.get("code") or "").isdigit():
            return value
        if not value.get("success", False):
            raise RuntimeError(str(value.get("errors") or value))
        return value
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout) as exc:
        raise (AmbiguousTransportError if emitting else PreTransportError)(str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        known = exc.response.status_code in {400, 401, 403, 404, 405, 413, 415, 422}
        raise (PreTransportError if known or not emitting else AmbiguousTransportError)(str(exc)) from exc
    except (PreTransportError, AmbiguousTransportError): raise
    except Exception as exc:
        raise (AmbiguousTransportError if emitting else PreTransportError)(str(exc)) from exc


def prepare(payload: dict, *, tenant_id: str) -> dict:
    return _post("/fiscal-annulments/prepare", payload, tenant_id)


def send(payload: dict, xml: str, digest: str, *, tenant_id: str) -> dict:
    return _post("/fiscal-annulments/send", {**payload, "signed_xml_base64": xml, "xml_sha256": digest}, tenant_id, emitting=True)


def status(payload: dict, ticket: str, *, tenant_id: str) -> dict:
    return _post("/fiscal-annulments/status", {**payload, "ticket": ticket}, tenant_id)
