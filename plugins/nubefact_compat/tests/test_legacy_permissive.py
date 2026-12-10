import copy

import pytest

from plugins.nubefact_compat.backend.services.contract import ContractError, normalize


LEGACY = {
    "operacion": "generar_comprobante",
    "tipo_de_comprobante": "2",
    "serie": "985948954",
    "numero": "8",
    "fecha_de_emision": "2026-12-09T00:00:00",
    "cliente_tipo_de_documento": "-",
    "cliente_numero_de_documento": "00000000",
    "cliente_denominacion": "PUBLICO GENERAL",
    "enviar_automaticamente_a_la_sunat": "S",
    "items": [None, {}, {"descripcion": "ITEM", "cantidad": "1,5", "valor_unitario": "", "total": "2,00"}],
    "campo_desconocido": "se conserva",
}


def test_legacy_permissive_coerces_shape_and_preserves_external_identity():
    value = normalize(LEGACY, profile="legacy_permissive")
    assert value["serie"] == "985948954"
    assert value["_external_series"] == "985948954"
    assert value["fecha_de_emision"] == "09-12-2026"
    assert value["cliente_tipo_de_documento"] == 0
    assert value["enviar_automaticamente_a_la_sunat"] is True
    assert value["items"] == [{"descripcion": "ITEM", "cantidad": 1.5, "valor_unitario": 0, "total": 2}]
    assert value["campo_desconocido"] == "se conserva"


def test_explicit_strict_profile_rejects_legacy_series():
    strict_shape = copy.deepcopy(LEGACY)
    strict_shape["fecha_de_emision"] = "09-12-2026"
    strict_shape["enviar_automaticamente_a_la_sunat"] = "false"
    strict_shape["items"] = [{"descripcion": "ITEM", "cantidad": "1", "total": "2"}]
    with pytest.raises(ContractError, match="serie debe tener cuatro caracteres"):
        normalize(strict_shape, profile="strict")


def test_integrations_default_to_legacy_profile():
    from plugins.nubefact_compat.backend.models import NubefactIntegration
    from plugins.nubefact_compat.backend.router import CredentialCreate

    assert NubefactIntegration.__table__.c.compat_mode.default.arg == "legacy_permissive"
    assert CredentialCreate(issuer_ruc="20123456789").compat_mode == "legacy_permissive"


@pytest.mark.parametrize("raw,expected", [("", False), (None, False), ("0", False), ("1", True), ("S", True), ("N", False)])
def test_legacy_permissive_boolean_table(raw, expected):
    payload = copy.deepcopy(LEGACY)
    payload["enviar_automaticamente_al_cliente"] = raw
    assert normalize(payload, profile="legacy_permissive")["enviar_automaticamente_al_cliente"] is expected
