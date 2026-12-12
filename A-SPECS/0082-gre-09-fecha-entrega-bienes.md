# A.SPEC 0082 — Emitir la fecha de entrega de bienes al transportista en GRE 09

> `risk: normal` — Cambia el XML tributario de GRE Remitente y el mapeo del
> payload Nubefact. No toca autenticación, endpoints, credenciales ni
> producción.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La emisión sandbox `T001-7` obtuvo ticket pero fue rechazada por SUNAT/Nubefact:

```
CDR 99 — INFO: 3617 (nodo: "/" valor: "")
```

La regla 3617 de `ValidaExprRegGreRemitente-2.0.1.xsl` exige
`cac:Shipment/cac:ShipmentStage/cac:LoadingTransportEvent/cbc:OccurrenceDate`
cuando la modalidad de traslado es `01` (transporte público).

El mapper Nubefact lee `fecha_de_entrega_al_transportista` pero lo publica como
`shipment.carrier_delivery_date`, campo que ningún mapper GRE consume. Solo
`Gre31DespatchMapper` usa `shipment.delivery_date` para llamar a
`setFecEntregaBienes()`; el mapper de GRE 09 lo ignora. Por eso el XML emitido
no incluye el nodo obligatorio.

## WHAT

1. El mapper Nubefact publica `fecha_de_entrega_al_transportista` en el campo
   canónico `shipment.delivery_date` (fecha ISO `YYYY-MM-DD`).
2. `GreDespatchMapper` (documento `09`) traduce `shipment.delivery_date` a
   `Shipment::setFecEntregaBienes()`, que Greenter serializa como
   `cac:LoadingTransportEvent/cbc:OccurrenceDate`.
3. Los tests demuestran el campo mapeado y el nodo XML presentes.

## SCOPE

- `plugins/nubefact_compat/backend/services/mapper.py` (`to_gre`).
- `services/greenter-adapter/src/Gre/GreDespatchMapper.php` (solo `09`).
- Tests Python del mapper Nubefact y tests PHP del mapper/XML GRE 09.

## OUT OF SCOPE

- Cambiar autenticación, tokens, `MODDATOS`, preflight o credenciales.
- Cambiar `Gre31DespatchMapper` (ya soporta `delivery_date`).
- Cambiar reglas SUNAT, validadores XSL o endpoints.
- Cambiar esquemas públicos, frontend o certificados.
- Emitir en producción.

## CONTRACT

- Si el payload Nubefact incluye `fecha_de_entrega_al_transportista`, el mapper
  lo normaliza a `YYYY-MM-DD` y lo coloca en `shipment.delivery_date`.
- El mapper GRE 09 llama `setFecEntregaBienes()` exactamente cuando
  `shipment.delivery_date` está presente y no vacío.
- El XML de una GRE 09 con `delivery_date` contiene
  `<cac:LoadingTransportEvent><cbc:OccurrenceDate>…</cbc:OccurrenceDate></cac:LoadingTransportEvent>`.
- Si `delivery_date` no está presente, el XML no agrega el nodo (sin cambios
  para modalidades que no lo requieren).
- El payload puede seguir incluyendo claves extra sin efecto.

## INVARIANTS

```yaml
invariants:
  - GRE 31 conserva su mapeo actual de delivery_date.
  - La emisión sin fecha_de_entrega_al_transportista no cambia.
  - No cambian autenticación, tokens, credenciales ni endpoints.
  - No se alteran series, correlativos, firmas ni estados de documentos.
  - No se emite nada en producción durante la verificación.
  - El XML sigue siendo UBL 2.1 válido.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
cd services/greenter-adapter
vendor/bin/phpunit tests/GreDespatchMapperTest.php
vendor/bin/phpunit tests/GreDespatchXmlTest.php
vendor/bin/phpunit tests
php -l src/Gre/GreDespatchMapper.php
```

Además, fuera de esta A.SPEC, la integración se valida con la emisión sandbox
`T001-8` contra `https://gre-test.nubefact.com/v1`.

## ROLLBACK

- Revertir el commit restaura `carrier_delivery_date` y elimina el nodo
  `LoadingTransportEvent` de GRE 09.
- No hay migración de datos ni cambios de configuración.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0082-gre-09-fecha-entrega-bienes.md
    - A-SPECS/INDEX.md
    - plugins/nubefact_compat/backend/services/mapper.py
    - plugins/nubefact_compat/tests/test_gre_v18_mapper.py
    - services/greenter-adapter/src/Gre/GreDespatchMapper.php
    - services/greenter-adapter/tests/GreDespatchMapperTest.php
    - services/greenter-adapter/tests/GreDespatchXmlTest.php
  prohibited:
    - plugins/gre/**
    - plugins/configuracion/**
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
  direct: [mapper Nubefact GRE, XML GRE 09, emisión sandbox de guías]
  indirect: [emisión GRE 31, validación XSL 3617]
  must_not_affect: [autenticación GRE, credenciales, GRE 31, series y correlativos, producción]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0081]
  must_compose_with: [gre, nubefact_compat]
  systemic_invariants: [UBL 2.1 válido, series y correlativos intactos, sin emisión en producción]
  composition_checks:
    - .venv/bin/python -m pytest plugins/nubefact_compat/tests -q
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
    - plugins/nubefact_compat/backend/services/mapper.py
    - services/greenter-adapter/src/Gre/GreDespatchMapper.php
```

## Traceability

- Requirement: incluir la fecha de entrega de bienes al transportista en el XML GRE 09 para cumplir la regla SUNAT 3617.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `7a90d4b`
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
