# A.SPEC 0072 — Implementar `consultar_guia` compatible con Nubefact

> `risk: high` — superficie pública fiscal, consulta con conciliación SUNAT y
> artefactos reales. `owner: agente implementador` · `approver: Lucas (humano
> solicitante)`.

## WHY

La A.SPEC 0071 dejó `consultar_guia` explícitamente fuera de alcance como gap
aprobado. Sin ella, un cliente Nubefact puede llamar `generar_guia`, recibir
`PENDING`, pero no puede completar el flujo de dos pasos que exige el manual GRE
v1.8 para obtener estado, XML y CDR. La API queda incompleta para guías de
remisión.

## WHAT

`POST /api/v1/{integration_uuid}` acepta la sexta operación documentada,
`consultar_guia`, para tipos Nubefact 7 (SUNAT 09) y 8 (SUNAT 31):

- resuelve la identidad fiscal `(tenant, ambiente, RUC emisor, tipo SUNAT,
  serie, número)` ya reservada por `generar_guia`;
- si la guía tiene ticket y aún no está en estado final, concilia contra SUNAT
  sin reenviar;
- devuelve una respuesta compatible Nubefact con estado, ticket, descripción,
  observaciones y artefactos reales disponibles (XML ZIP y CDR); nunca inventa
  PDF, enlaces ni QR;
- una guía inexistente responde `404` con `{"errors": ...}`.

## SCOPE

- Agregar `consultar_guia` a las operaciones normalizadas.
- Validar que solo los tipos `7` y `8` usen operaciones GRE y que la serie
  respete el prefijo `T`/`V` según el tipo, tanto al generar como al consultar.
- Reutilizar el registro `NubefactRequest` y el `GreDocument` delegado; no se
  crear documentos ni se reservan correlativos al consultar.
- Conciliar con `plugins.gre.backend.services.documents.reconcile_document`
  únicamente si hay ticket y el estado fiscal no es final.
- Responder con `aceptada_por_sunat`, `sunat_description`, `sunat_note`,
  `sunat_responsecode`, `sunat_soap_error`, `sunat_ticket_numero`,
  `xml_zip_base64`, `cdr_zip_base64`, `pdf_zip_base64` y los campos de enlace
  vacíos cuando no existan.
- Actualizar matriz de compatibilidad, OpenAPI y README del plugin.
- Agregar tests de contrato y de orquestación para la consulta GRE.

### Contrato de respuesta (campos variables)

```text
tipo_de_comprobante, serie, numero
enlace, enlace_del_pdf, enlace_del_xml, enlace_del_cdr   -> "" (sin hosting público)
aceptada_por_sunat                                      -> true solo ACCEPTED / ACCEPTED_WITH_OBSERVATIONS
sunat_description                                       -> cdr_description o descripción de estado
sunat_note                                              -> observaciones CDR unidas, o null
sunat_responsecode                                      -> cdr_code solo en estado concluyente
sunat_soap_error                                        -> "" (sin error de transporte en consulta)
sunat_ticket_numero                                     -> ticket GRE o ""
pdf_zip_base64                                          -> null (GRE no produce PDF)
xml_zip_base64                                          -> base64 del ZIP XML real, o null
cdr_zip_base64                                          -> base64 del CDR real, o null
```

## OUT OF SCOPE

- Generar PDF de GRE, QR impreso o alojamiento público de artefactos.
- Anulación GRE (sigue prohibida).
- Nuevas migraciones o cambios de esquema.
- Consultar guías que no fueron creadas por esta API (`domain_id` ausente).
- Reenviar una guía durante la consulta.
- Validación live nueva contra SUNAT/Nubefact.

## CONTRACT

Precondiciones:

- Integración Nubefact autenticada y con rate limit vigente.
- Existencia previa de un `NubefactRequest` con `domain_kind = GRE` y
  `domain_id` apuntando a un `GreDocument` del mismo tenant.

Postcondiciones:

- `normalize({"operacion": "consultar_guia", ...})` acepta tipo `7`/`8`.
- La consulta devuelve estado y artefactos reales del `GreDocument`.
- La consulta no crea documentos, no reserva correlativo y no abre transporte.
- Si la conciliación falla o no hay ticket, se devuelve el último estado
  conocido como `PENDING`/`UNKNOWN`, nunca se reenvía.
- `generar_guia` conserva su comportamiento y respuesta.

## INVARIANTS

```yaml
invariants:
  - generar_guia conserva su respuesta inicial PENDING y su ticket
  - consultar_guia nunca reenvía ni emite documentos
  - solo tipos 7/8 aceptan operaciones GRE y solo series T/V válidas
  - una guía inexistente o de otro tenant devuelve 404
  - UNKNOWN/PENDING nunca se reportan como rechazo
  - no se agregan migraciones ni se altera el esquema
  - no se crean PDF, enlaces ni QR ficticios
  - aislamiento por tenant y ambiente se mantiene
  - las otras cinco operaciones Nubefact siguen funcionando
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest plugins/gre/tests plugins/fiscal_queue/tests -q
git diff --check
```

## ROLLBACK

Quitar `consultar_guia` de `OPERATIONS` y de la rama de ejecución; las demás
operaciones y datos persisten. No hay migración que revertir. Revertir docs y
tests de la operación es suficiente para restaurar el estado de 0071.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0072-consultar-guia-nubefact.md
    - A-SPECS/INDEX.md
    - docs/nubefact-compatibility-matrix.md
    - docs/openapi/nubefact-compatibility.yaml
    - plugins/nubefact_compat/**
  prohibited:
    - plugins/nubefact_compat/migrations/**
    - plugins/gre/**
    - plugins/fiscal_annulments/**
    - plugins/fiscal_queue/**
    - plugins/ventas/**
    - plugins/stock/**
    - services/**
    - vendor/**
    - apps/web/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [API pública Nubefact, operación consultar_guia, respuesta GRE]
  indirect: [dominio GRE, conciliación SUNAT, artefactos fiscales]
  must_not_affect: [generar_guia, anulaciones, comprobantes, cola fiscal, esquema, otros plugins]
```

## Composition

```yaml
composition:
  requires_aspecs: [0071, 0059, 0061]
  must_compose_with: [gre, fiscal_queue]
  systemic_invariants: [consulta sin reenvío, aislamiento tenant, artefactos reales]
  composition_checks:
    - .venv/bin/python -m pytest plugins/nubefact_compat/tests plugins/gre/tests plugins/fiscal_queue/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: la consulta GRE vive en el orquestador de compatibilidad y reutiliza el dominio GRE
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: [plugins/nubefact_compat/backend/services/orchestrator.py]
```

## Traceability

- Requirement: cerrar el gap aprobado de `consultar_guia` solicitado el 2026-12-04.
- owner: OpenCode / implementación LibreFact
- approver: Lucas (aprobación humana requerida antes de producción)
- Commit: pendiente
- Deployment: deshabilitada por defecto hasta migración, pepper y tokens tenant

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed (2026-12-04: compatibilidad 38/38; GRE/cola 65/65, 2 skips condicionados)
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
