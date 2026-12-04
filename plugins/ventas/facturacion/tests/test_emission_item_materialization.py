import json
from types import SimpleNamespace

import pytest

from plugins.ventas.facturacion.backend.services import emission_items


class FakeSession:
    def __init__(self):
        self.rows = []

    def scalars(self, _statement):
        return list(self.rows)

    def add(self, row):
        self.rows.append(row)

    def flush(self):
        pass


def emission(items):
    return SimpleNamespace(id="emission-1", tenant_id="tenant-1", request_payload=json.dumps({"items": items}))


def test_materializes_precise_canonical_lines_and_is_idempotent():
    db = FakeSession()
    source = [
        {"description": "Uno", "quantity": "1.23456", "unit_value": "10.123456789", "subtotal": "12.50", "igv": "2.25", "total": "14.75"},
        {"description": "Dos", "quantity": 1, "unit_value": 2, "subtotal": 2, "igv": 0.36, "total": 2.36},
    ]
    first = emission_items.materialize(db, emission=emission(source))
    second = emission_items.materialize(db, emission=emission(source))
    assert first == second and len(db.rows) == 2
    assert [row.line_number for row in first] == [1, 2]
    assert str(first[0].quantity) == "1.2346"
    assert str(first[0].unit_value) == "10.12345679"
    assert first[0].snapshot_json == json.dumps(source[0], sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@pytest.mark.parametrize("items", [None, [], [{"description": "incompleta"}]])
def test_rejects_snapshots_without_valid_lines(items):
    db = FakeSession()
    with pytest.raises(ValueError, match="líneas|incompleta"):
        emission_items.materialize(db, emission=emission(items))
    assert db.rows == []
