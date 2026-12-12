# A.SPEC 0084 — Omitir el vehículo en GRE 09 modalidad 01 sin indicadores

> `risk: normal` — Cambia el XML tributario de GRE Remitente para alinearlo con la
> regla SUNAT 3354. No toca autenticación, credenciales, endpoints ni producción.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La emisión sandbox `T001-9` obtuvo ticket pero fue rechazada por SUNAT/Nubefact:

```
CDR 99 — INFO: 3354 (nodo: "cac:TransportEquipment/cbc:ID" valor: "ABC444")
```

La regla 3354 de `ValidaExprRegGreRemitente-2.0.1.xsl` prohíbe
`cac:TransportEquipment/cbc:ID` cuando la modalidad es `01` (transporte público)
y no se usan los indicadores de vehículo (`M1L` o `VehiculoConductoresTransp`).

El payload Nubefact exige `transportista_placa_numero`, y el mapper GRE 09
emite siempre el vehículo cuando existe placa. Resultado: toda GRE modalidad
`01` sin esos indicadores es rechazada por 3354.

## WHAT

`GreDespatchMapper` (documento `09`) omite el `Vehicle` del XML cuando:

- `shipment.transfer_mode` es `01`, y
- `shipment.indicators` no incluye
  `SUNAT_Envio_IndicadorTrasladoVehiculoM1L` ni
  `SUNAT_Envio_IndicadorVehiculoConductoresTransp`.

En cualquier otro caso el mapeo del vehículo se mantiene igual (modalidad `02`,
`M1L`, `VehiculoConductoresTransp`).

## SCOPE

- `services/greenter-adapter/src/Gre/GreDespatchMapper.php` (solo `09`).
- Tests PHP del mapper y del XML GRE 09.

## OUT OF SCOPE

- Cambiar el contrato Nubefact (`transportista_placa_numero` sigue obligatorio).
- Cambiar GRE 31, autenticación, tokens, credenciales o endpoints.
- Cambiar validadores XSL, esquemas públicos, frontend o certificados.
- Emitir en producción.

## CONTRACT

- Con `transfer_mode = 01` y sin indicadores de vehículo, el XML no contiene
  `<cac:TransportEquipment>` aunque el payload traiga placa.
- Con `transfer_mode = 02`, el XML sigue conteniendo el vehículo.
- Con `transfer_mode = 01` e indicador `M1L` o `VehiculoConductoresTransp`, el
  XML contiene el vehículo.
- El resto del documento no cambia.

## INVARIANTS

```yaml
invariants:
  - GRE 31 conserva su mapeo actual.
  - La modalidad 02 sigue exigiendo y emitiendo vehículo y conductor.
  - Los indicadores M1L y VehiculoConductoresTransp conservan el vehículo.
  - No cambian autenticación, tokens, credenciales, series ni correlativos.
  - No se emite nada en producción durante la verificación.
  - El XML sigue siendo UBL 2.1 válido.
```

## VERIFICATION

```bash
cd services/greenter-adapter
vendor/bin/phpunit tests/GreDespatchMapperTest.php
vendor/bin/phpunit tests/GreDespatchXmlTest.php
vendor/bin/phpunit tests
php -l src/Gre/GreDespatchMapper.php
```

Además, fuera de esta A.SPEC, la integración se valida con la emisión sandbox
`T001-11` (modalidad `01`) contra `https://gre-test.nubefact.com/v1`.

## ROLLBACK

- Revertir el commit restaura la emisión incondicional del vehículo.
- No hay migración de datos ni cambios de configuración.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0084-gre-09-vehiculo-modalidad-01.md
    - A-SPECS/INDEX.md
    - services/greenter-adapter/src/Gre/GreDespatchMapper.php
    - services/greenter-adapter/tests/GreDespatchMapperTest.php
    - services/greenter-adapter/tests/GreDespatchXmlTest.php
  prohibited:
    - plugins/**
    - vendor/**
    - apps/**
    - secrets/**
    - docs/**
    - services/greenter-adapter/src/Gre/Gre31DespatchMapper.php
    - services/greenter-adapter/src/GreAuth/**
    - services/greenter-adapter/src/Http/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [XML GRE 09 modalidad 01, validación 3354]
  indirect: [modalidad 02, indicadores M1L y VehiculoConductoresTransp]
  must_not_affect: [GRE 31, autenticación, credenciales, series y correlativos, producción]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0082, 0083]
  must_compose_with: [gre, nubefact_compat]
  systemic_invariants: [UBL 2.1 válido, series y correlativos intactos, sin emisión en producción]
  composition_checks:
    - cd services/greenter-adapter && vendor/bin/phpunit tests
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de mapeo
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/Gre/GreDespatchMapper.php
```

## Traceability

- Requirement: no emitir vehículo en GRE 09 modalidad 01 sin indicadores de vehículo, para cumplir la regla SUNAT 3354.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `be49be5`
- Deployment:

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
