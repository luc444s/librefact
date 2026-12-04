from plugins.ventas.facturacion.backend.credit_notes.service import _canonical
def test_payload_hash_input_is_canonical():
    assert _canonical({"b": 2, "a": 1}) == _canonical({"a": 1, "b": 2})
