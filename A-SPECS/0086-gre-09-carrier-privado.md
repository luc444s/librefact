# A.SPEC 0086 — Ignorar el carrier legacy en GRE 09 modalidad 02

> `risk: normal` — Cambia el XML tributario de GRE Remitente para tolerar
> payloads legacy. No toca autenticación, credenciales, endpoints ni producción.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El ERP legacy envía siempre `transportista_documento_tipo/numero/denominacion`
aunque el traslado sea privado (`tipo_de_transporte = "02"`). El mapper GRE 09
convierte esos campos en `cac:CarrierParty` con `schemeID="6"`, y SUNAT rechaza
la guía con la regla 3347 porque en modalidad `02` `CarrierParty/ID/@schemeID`
debe estar ausente.

La emisión `T002-28` obtuvo ticket y fue rechazada exactamente por eso:

```
CDR 99 — INFO : 3347 (nodo: "cbc:ID/schemeID" valor: "6")
```

Se requiere compatibilidad legacy máxima: aceptar el payload tal como lo manda
el ERP y emitir el XML correcto, sin obligar al cliente a cambiar.

## WHAT

`GreDespatchMapper` (documento `09`) emite `CarrierParty` únicamente cuando
`shipment.transfer_mode` es `01` (transporte público). Para cualquier otra
modalidad, incluida `02` (privado), ignora `payload.carrier` y no asigna
`Transportist`.

El resto del mapeo (vehículo, conductor, partida, llegada, bienes, fecha de
entrega) no cambia.

## SCOPE

- `services/greenter-adapter/src/Gre/GreDespatchMapper.php` (solo `09`).
- Tests PHP del mapper y del XML GRE 09.

## OUT OF SCOPE

- Cambiar el mapper Nubefact (`to_gre` sigue publicando `carrier`).
- Cambiar GRE 31, autenticación, tokens, credenciales o endpoints.
- Validar o corregir el RUC del destinatario (regla 2555).
- Cambiar reglas SUNAT/UBL o validadores XSL.
- Cambiar esquemas públicos, frontend o certificados.
- Emitir en producción.

## CONTRACT

- Modalidad `01` con `payload.carrier` válido → el XML conserva
  `cac:CarrierParty` (necesario para la regla 2558).
- Modalidad `02` con `payload.carrier` → el XML **no** contiene
  `cac:CarrierParty`, aunque el payload legacy traiga transportista.
- Modalidad `02` conserva vehículo y conductor.
- Si no hay carrier, el comportamiento no cambia.
- El XML sigue siendo UBL 2.1 válido.

## INVARIANTS

```yaml
invariants:
  - GRE 31 conserva su mapeo actual.
  - La modalidad 01 sigue emitiendo CarrierParty cuando viene en el payload.
  - Vehículo, conductor, partida, llegada y bienes no cambian.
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

Además, fuera de esta A.SPEC, se valida con la emisión sandbox `T002-29`
usando el mismo payload legacy de `T002-28`.

## ROLLBACK

- Revertir el commit restaura la emisión de `CarrierParty` en modalidad `02`.
- No hay migración de datos ni cambios de configuración.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0086-gre-09-carrier-privado.md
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
  direct: [XML GRE 09 modalidad 02, validación 3347, emisión sandbox]
  indirect: [modalidad 01, payloads legacy con transportista]
  must_not_affect: [GRE 31, autenticación, credenciales, series y correlativos, producción]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0083, 0084]
  must_compose_with: [gre, nubefact_compat]
  systemic_invariants: [UBL 2.1 válido, compatibilidad legacy, sin emisión en producción]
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

- Requirement: aceptar payloads legacy con transportista en modalidad 02 sin emitir CarrierParty, para cumplir la regla SUNAT 3347.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `70bbaa8`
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
