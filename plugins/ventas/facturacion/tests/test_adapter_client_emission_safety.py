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

    monkeypatch.setattr(adapter_client.httpx, "post", fail_post)
    monkeypatch.setattr(
        adapter_client,
        "_emit_via_cli",
        lambda _payload: pytest.fail("emission CLI fallback must not run"),
    )

    with pytest.raises(expected):
        adapter_client.emit_document({"document": {"type": "factura"}})
