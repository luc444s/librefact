import httpx
import pytest

from plugins.ventas.facturacion.backend.services import adapter_client


def _response(status_code):
    request = httpx.Request("POST", "http://adapter/documents/emit")
    return httpx.Response(status_code, request=request, json={"status": "error"})


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.ConnectError("refused"), adapter_client.PreTransportEmissionError),
        (_response(404), adapter_client.PreTransportEmissionError),
        (httpx.ReadTimeout("read timed out"), adapter_client.AmbiguousEmissionError),
        (httpx.WriteTimeout("write timed out"), adapter_client.AmbiguousEmissionError),
        (_response(429), adapter_client.AmbiguousEmissionError),
        (_response(500), adapter_client.AmbiguousEmissionError),
        (ValueError("invalid response"), adapter_client.AmbiguousEmissionError),
    ],
)
def test_emit_classifies_failure_without_cli_fallback(monkeypatch, failure, expected):
    def fail_post(*_args, **_kwargs):
        if isinstance(failure, httpx.Response):
            failure.raise_for_status()
        raise failure

    import subprocess

    monkeypatch.setattr(adapter_client.httpx, "post", fail_post)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("emission CLI fallback must not run"),
    )

    with pytest.raises(expected):
        adapter_client.emit_document({"document": {"type": "factura"}})


def test_non_emitting_operations_do_not_use_local_cli_fallback(monkeypatch):
    import subprocess

    def fail_post(*_args, **_kwargs):
        raise httpx.ConnectError("connection refused")

    def forbid_subprocess(*_args, **_kwargs):
        pytest.fail("local PHP CLI fallback must not run")

    monkeypatch.setattr(adapter_client.httpx, "post", fail_post)
    monkeypatch.setattr(subprocess, "run", forbid_subprocess)

    for call in (
        lambda: adapter_client.sign_document({"document": {"type": "factura"}}),
        lambda: adapter_client.consult_status({"document": {"type": "factura"}}),
    ):
        with pytest.raises(adapter_client.AdapterUnavailableError) as exc_info:
            call()
        assert adapter_client.ADAPTER_URL in str(exc_info.value)
        assert "connection refused" in str(exc_info.value)


def test_non_emitting_operation_surfaces_adapter_validation_errors(monkeypatch):
    request = httpx.Request("POST", "http://adapter/documents/sign")
    response = httpx.Response(
        400,
        request=request,
        json={
            "success": False,
            "status": "invalid_request",
            "errors": [
                {"field": "totals.total", "message": "totals.total must be greater than 0"}
            ],
        },
    )

    def fail_post(*_args, **_kwargs):
        response.raise_for_status()

    monkeypatch.setattr(adapter_client.httpx, "post", fail_post)
    with pytest.raises(adapter_client.AdapterUnavailableError) as exc_info:
        adapter_client.sign_document({"document": {"type": "invoice"}})
    assert "totals.total: totals.total must be greater than 0" in str(exc_info.value)
