# A.SPEC 0083 — Emitir el transportista (CarrierParty) en GRE 09

> `risk: normal` — Cambia el XML tributario de GRE Remitente. No toca
> autenticación, credenciales, endpoints ni producción.
> `owner: agent implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Tras corregir la regla 3617, la emisión sandbox `T001-8` obtuvo ticket pero fue
rechazada por SUNAT/Nubefact:

```
CDR 99 — INFO: 2558 (nodo: "/" valor: "")
```

La regla 2558 de `ValidaExprRegGreRemitente-2.0.1.xsl` exige
`cac:Shipment/cac:ShipmentStage/cac:CarrierParty/cac:PartyIdentification/cbc:ID`
cuando la modalidad es `01` (transporte público) y no se usa el indicador M1L.

El mapper Nubefact ya publica `payload.carrier` desde los campos
`transportista_documento_*`, pero `GreDespatchMapper` de GRE 09 no lo consume;
solo `Gre31DespatchMapper` arma un `Transportist`. Por eso el XML no incluye
`CarrierParty`.

## WHAT

`GreDespatchMapper` (documento `09`) traduce `payload.carrier` a un
`Greenter\Model\Despatch\Transportist` y lo asigna con
`Shipment::setTransportista()` cuando el carrier trae documento:

- `tipoDoc` ← `carrier.doc_type`
- `numDoc` ← `carrier.doc_number`
- `rznSocial` ← `carrier.name`
- `nroMtc` ← `carrier.mtc` si está presente

Greenter serializa ese objeto como
`cac:Shipment/cac:ShipmentStage/cac:CarrierParty`.

## SCOPE

- `services/greenter-adapter/src/Gre/GreDespatchMapper.php` (solo `09`).
- Tests PHP del mapper y del XML GRE 09.

## OUT OF SCOPE

- Cambiar el mapper Nubefact (ya expone `carrier`).
- Cambiar GRE 31, autenticación, tokens, credenciales, endpoints o validadores.
- Cambiar esquemas públicos, frontend o certificados.
- Emitir en producción.

## CONTRACT

- Si `payload.carrier` tiene `doc_type` y `doc_number` no vacíos, el mapper GRE
  09 llama `setTransportista()` con esos valores.
- El XML contiene `<cac:CarrierParty>` con
  `<cac:PartyIdentification><cbc:ID schemeID="…">…</cbc:ID></cac:PartyIdentification>`.
- Si `carrier` no está presente o está vacío, el XML no agrega `CarrierParty`
  (sin cambios para payloads que no lo usan).
- `carrier.mtc`, si viene, se refleja en `nroMtc`.

## INVARIANTS

```yaml
invariants:
  - GRE 31 conserva su mapeo actual.
  - La emisión sin carrier no cambia.
  - No cambian autenticación, tokens, credenciales ni endpoints.
  - No se alteran series, correlativos, firmas ni estados de documentos.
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
`T001-9` contra `https://gre-test.nubefact.com/v1`.

## ROLLBACK

- Revertir el commit elimina `CarrierParty` del XML GRE 09.
- No hay migración de datos ni cambios de configuración.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0083-gre-09-carrier-party.md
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
  direct: [XML GRE 09, validación 2558, emisión sandbox]
  indirect: [emisión GRE 31, payloads sin carrier]
  must_not_affect: [autenticación, credenciales, GRE 31, series y correlativos, producción]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0082]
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

- Requirement: incluir el transportista (CarrierParty) en el XML GRE 09 para cumplir la regla SUNAT 2558 en modalidad 01.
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
