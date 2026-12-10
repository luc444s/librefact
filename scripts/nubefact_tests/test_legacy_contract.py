from plugins.nubefact_compat.backend.services.contract import normalize


def test_replay_corpus_has_no_shape_errors():
    payload = {
        "operacion": "generar_comprobante", "tipo_de_comprobante": 2,
        "serie": "-", "numero": "1", "fecha_de_emision": "09/12/2026",
        "cliente_tipo_de_documento": "", "cliente_numero_de_documento": "00000000",
        "cliente_denominacion": "PUBLICO", "items": [None, {"descripcion": "X", "cantidad": "1,00", "total": "1,18"}],
    }
    result = normalize(payload, profile="legacy_permissive")
    assert result["serie"] == "-"
    assert result["fecha_de_emision"] == "09-12-2026"
