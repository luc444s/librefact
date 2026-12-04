import pytest

from plugins.nubefact_compat.backend.services.contract import ContractError, normalize


def test_normalizes_documented_string_scalars():
    value = normalize({"operacion": "generar_guia", "tipo_de_comprobante": "7", "serie": "ttt1", "numero": "1", "fecha_de_emision": "04-12-2026", "peso_bruto_total": "1.25", "peso_bruto_unidad_de_medida": "KGM", "enviar_automaticamente_al_cliente": "false",
        "cliente_tipo_de_documento": 6, "cliente_numero_de_documento": "20600695771", "cliente_denominacion": "DESTINO",
        "motivo_de_traslado": "01", "numero_de_bultos": "1", "tipo_de_transporte": "01", "fecha_de_inicio_de_traslado": "04-12-2026", "fecha_de_entrega_al_transportista": "04-12-2026",
        "transportista_documento_tipo": 6, "transportista_documento_numero": "20600695771", "transportista_denominacion": "TRANSPORTES", "transportista_placa_numero": "ABC444",
        "punto_de_partida_ubigeo": "150101", "punto_de_partida_direccion": "PARTIDA", "punto_de_llegada_ubigeo": "150102", "punto_de_llegada_direccion": "LLEGADA",
        "items": [{"unidad_de_medida": "NIU", "descripcion": "BIEN", "cantidad": "1"}]})
    assert value["numero"] == 1
    assert value["serie"] == "TTT1"
    assert value["peso_bruto_total"] == 1.25
    assert value["enviar_automaticamente_al_cliente"] is False


def test_consultar_guia_is_not_advertised():
    with pytest.raises(ContractError):
        normalize({"operacion": "consultar_guia", "tipo_de_comprobante": 7, "serie": "TTT1", "numero": 1})
