from plugins.nubefact_compat.backend.services.mapper import to_gre


def test_transportista_v18_maps_authorities_related_and_secondary_resources():
    data = {"tipo_de_comprobante": 8, "serie": "VVV1", "fecha_de_emision": "01-12-2026",
        "fecha_de_inicio_de_traslado": "02-12-2026", "cliente_tipo_de_documento": 6,
        "cliente_numero_de_documento": "20600695771", "cliente_denominacion": "REMITENTE",
        "destinatario_documento_tipo": 1, "destinatario_documento_numero": "12345678", "destinatario_denominacion": "DESTINO",
        "peso_bruto_total": "1", "peso_bruto_unidad_de_medida": "KGM", "transportista_placa_numero": "ABC444",
        "tuc_vehiculo_principal": "ABC321981R", "numero_autorizacion_vehiculo_principal": "AUT-1", "entidad_emisora_vehiculo_principal": "06",
        "conductor_documento_tipo": 1, "conductor_documento_numero": "12345678", "conductor_nombre": "JORGE", "conductor_apellidos": "LOPEZ", "conductor_numero_licencia": "Q12345678",
        "punto_de_partida_ubigeo": "151021", "punto_de_partida_direccion": "PARTIDA", "punto_de_llegada_ubigeo": "211101", "punto_de_llegada_direccion": "LLEGADA",
        "sunat_envio_indicador": "03", "pagador_servicio_documento_tipo_identidad": 6, "pagador_servicio_documento_numero_identidad": "20123456789", "pagador_servicio_denominacion": "PAGADOR",
        "items": [{"unidad_de_medida": "NIU", "codigo": "1", "descripcion": "BIEN", "cantidad": "1", "partida_arancelaria": "1234567890"}],
        "documento_relacionado": [{"tipo": "01", "serie": "F001", "numero": "1"}],
        "vehiculos_secundarios": [{"placa_numero": "ABC445", "tuc": "ABC321982R", "entidad_emisora": "06"}],
        "conductores_secundarios": [{"documento_tipo": 1, "documento_numero": "87654321", "nombre": "ANA", "apellidos": "DIAZ", "numero_licencia": "Q87654321"}]}
    mapped = to_gre(data, "20123456789", "BETA")
    assert mapped["document_type"] == "31"
    assert mapped["vehicle"]["authority"] == "06"
    assert mapped["related_documents"][0] == {"type": "01", "series": "F001", "number": 1}
    assert mapped["secondary_vehicles"][0]["tuc"] == "ABC321982R"
    assert mapped["secondary_drivers"][0]["license"] == "Q87654321"
    assert mapped["payer"]["doc_number"] == "20123456789"
    assert mapped["items"][0]["normalized_good"] is True


def test_remitente_v18_maps_delivery_date_to_canonical_shipment_field():
    data = {"tipo_de_comprobante": 7, "serie": "TTT1", "fecha_de_emision": "01-12-2026",
        "fecha_de_inicio_de_traslado": "02-12-2026", "fecha_de_entrega_al_transportista": "02-12-2026",
        "cliente_tipo_de_documento": 6, "cliente_numero_de_documento": "20600695771", "cliente_denominacion": "DESTINO",
        "peso_bruto_total": "1", "peso_bruto_unidad_de_medida": "KGM", "tipo_de_transporte": "01",
        "punto_de_partida_ubigeo": "150101", "punto_de_partida_direccion": "PARTIDA",
        "punto_de_llegada_ubigeo": "150102", "punto_de_llegada_direccion": "LLEGADA",
        "items": [{"unidad_de_medida": "NIU", "descripcion": "BIEN", "cantidad": "1"}]}
    mapped = to_gre(data, "20123456789", "BETA")
    assert mapped["document_type"] == "09"
    assert mapped["shipment"]["delivery_date"] == "2026-12-02"
    assert "carrier_delivery_date" not in mapped["shipment"]


def test_remitente_v18_without_delivery_date_keeps_shipment_unchanged():
    data = {"tipo_de_comprobante": 7, "serie": "TTT1", "fecha_de_emision": "01-12-2026",
        "fecha_de_inicio_de_traslado": "02-12-2026",
        "cliente_tipo_de_documento": 6, "cliente_numero_de_documento": "20600695771", "cliente_denominacion": "DESTINO",
        "peso_bruto_total": "1", "peso_bruto_unidad_de_medida": "KGM", "tipo_de_transporte": "01",
        "punto_de_partida_ubigeo": "150101", "punto_de_partida_direccion": "PARTIDA",
        "punto_de_llegada_ubigeo": "150102", "punto_de_llegada_direccion": "LLEGADA",
        "items": [{"unidad_de_medida": "NIU", "descripcion": "BIEN", "cantidad": "1"}]}
    mapped = to_gre(data, "20123456789", "BETA")
    assert "delivery_date" not in mapped["shipment"]
    assert "carrier_delivery_date" not in mapped["shipment"]
