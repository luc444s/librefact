from __future__ import annotations

import json
from pathlib import Path

import pytest

from plugins.nubefact_compat.backend.services.contract import ContractError, normalize


FIXTURES = Path(__file__).parent / "fixtures" / "legacy"


def cases():
    return [(path.stem, json.loads(path.read_text(encoding="utf-8"))) for path in sorted(FIXTURES.glob("*.json"))]


@pytest.mark.parametrize("name,payload", cases(), ids=lambda value: value if isinstance(value, str) else None)
def test_legacy_corpus_normalizes_declared_irregular_shapes(name, payload):
    value = normalize(payload, profile="legacy_permissive")
    assert value["_external_series"] == payload["serie"], name
    assert value["serie"] == payload["serie"], name
    assert value["fecha_de_emision"] == "09-12-2026", name
    assert value["cliente_tipo_de_documento"] == 0, name
    assert all(isinstance(item, dict) and item for item in value["items"]), name
    assert value["sunat_transaction"] == payload["sunat_transaction"], name


@pytest.mark.parametrize("raw,expected", [("", False), (None, False), ("0", False), ("1", True), ("S", True), ("N", False)])
def test_legacy_boolean_coercion_table(raw, expected):
    payload = cases()[0][1]
    payload["enviar_automaticamente_al_cliente"] = raw
    assert normalize(payload, profile="legacy_permissive")["enviar_automaticamente_al_cliente"] is expected


@pytest.mark.parametrize("raw,expected", [(None, 0), ("", 0), ("1,50", 1.5), ("1.234,50", 1234.5), ("1,234.50", 1234.5)])
def test_legacy_numeric_coercion_table(raw, expected):
    payload = cases()[0][1]
    payload["total"] = raw
    assert normalize(payload, profile="legacy_permissive")["total"] == expected


def test_strict_profile_still_rejects_legacy_shape():
    with pytest.raises(ContractError, match="debe tener formato DD-MM-YYYY|serie debe tener cuatro caracteres"):
        normalize(cases()[0][1], profile="strict")
