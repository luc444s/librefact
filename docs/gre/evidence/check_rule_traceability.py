#!/usr/bin/env python3
"""Valida la matriz de trazabilidad GRE 31 contra las reglas oficiales extraídas.

Comprueba que existan exactamente 278 reglas, que cada fila corresponda a una
regla de ``gre-031-rules.csv`` y que los estados y referencias de prueba sean
honestos y verificables en el repositorio.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRACEABILITY = ROOT / "gre-031-rule-traceability.csv"
RULES = ROOT / "gre-031-rules.csv"
ALLOWED = {"VERIFIED", "PENDING", "NOT_APPLICABLE", "REST_ONLY"}
EXPECTED_RULES = 278
REPO_ROOT = ROOT.parents[2]


def load(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    errors: list[str] = []
    if not TRACEABILITY.is_file():
        print(f"ERROR: no existe {TRACEABILITY}", file=sys.stderr)
        return 1
    if not RULES.is_file():
        print(f"ERROR: no existe {RULES}", file=sys.stderr)
        return 1

    rules = load(RULES)
    rows = load(TRACEABILITY)

    if len(rules) != EXPECTED_RULES:
        errors.append(f"gre-031-rules.csv tiene {len(rules)} reglas, se esperaban {EXPECTED_RULES}")
    if len(rows) != EXPECTED_RULES:
        errors.append(f"la matriz tiene {len(rows)} filas, se esperaban {EXPECTED_RULES}")

    ids = [row.get("rule_id", "") for row in rows]
    if len(ids) != len(set(ids)):
        errors.append("rule_id duplicado en la matriz")
    if [rule.get("field") for rule in rules] != [row.get("field") for row in rows]:
        errors.append("las filas de la matriz no siguen el orden/campo de gre-031-rules.csv")
    if [rule.get("codigo_error") for rule in rules] != [row.get("codigo_error") for row in rows]:
        errors.append("los códigos de error de la matriz no coinciden con las reglas oficiales")

    statuses = Counter(row.get("status", "") for row in rows)
    for status in statuses:
        if status not in ALLOWED:
            errors.append(f"estado no permitido: {status!r}")

    for row in rows:
        if row.get("status") == "VERIFIED":
            reference = (row.get("test_reference") or "").strip()
            if not reference:
                errors.append(f"{row.get('rule_id')}: VERIFIED sin test_reference")
                continue
            for item in reference.split(";"):
                path = (REPO_ROOT / item.strip()).resolve()
                if not path.exists():
                    errors.append(f"{row.get('rule_id')}: referencia inexistente {item.strip()}")
        elif row.get("status") in {"PENDING", "REST_ONLY", "NOT_APPLICABLE"}:
            if (row.get("test_reference") or "").strip():
                errors.append(f"{row.get('rule_id')}: {row.get('status')} no debe declarar test_reference")

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    print(
        "GRE 31 traceability OK: "
        + ", ".join(f"{status}={statuses.get(status, 0)}" for status in sorted(ALLOWED))
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
