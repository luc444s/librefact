# A.SPEC 0069 — Definir el plan del submódulo fiscal de anulaciones

> `risk: normal` — Documento de arquitectura para un flujo fiscal con consecuencias externas. No implementa ni transmite anulaciones.

## WHY

LibreFact aún no tiene un plan de implementación para anulaciones fiscales RA/RC. Este flujo debe distinguirse de notas de crédito y cancelaciones comerciales, y debe usar correctamente el estado asíncrono de SUNAT sin duplicar el núcleo fiscal existente.

## WHAT

Establecer un plan técnico trazable para implementar solicitudes y consultas de anulaciones RA/RC, respetando los límites FastAPI/PostgreSQL, PHP/Greenter y Rust/Tokio existentes, e identificando explícitamente los gates normativos y de capacidad real de SUNAT BETA.

## SCOPE

- Crear `docs/fiscal-annulments-plan.md` como blueprint de dominio, secuencia de implementación y aceptación.
- Inspeccionar y reflejar la arquitectura existente: plugin fiscal, `fiscal_jobs`, Rust worker, adaptador Greenter y persistencia de artefactos.
- Definir la entidad fiscal independiente relacionada al comprobante original, idempotencia, multi-tenancy, correlativos, auditoría, XML/CDR/ticket/hash y tratamiento de ambigüedades.
- Incorporar capacidades nativas Greenter: `Voided`/`VoidedDetail`, `Summary`/`SummaryDetail`, estado `3`, envío, ticket, consulta por ticket y CDR; exigir validación contra la versión instalada y SUNAT BETA.
- Incluir normativa como gate de descubrimiento versionado, integración Nubefact futura y propuesta de invariantes para Fiscal Chaos Suite.
- Registrar esta A.SPEC en `A-SPECS/INDEX.md` como plan redactado, no como implementación cerrada.

## OUT OF SCOPE

- Código de dominio/API, migraciones, cambios al worker o adaptador, pruebas contra SUNAT, UI y ejecución de caos.
- Afirmar plazos/motivos normativos sin fuente oficial actual verificada.
- Implementar abstracción multi-proveedor, integrar Nubefact, modificar notas de crédito o cancelar operaciones comerciales.
- Declarar soporte real de RA/RC en SUNAT BETA sin evidencia específica de consulta por ticket.

## CONTRACT

- Existe un plan autocontenido en `docs/fiscal-annulments-plan.md` que permite dividir el trabajo posterior en A.SPECs implementables.
- El plan deja claro que recibir ticket no equivale a aceptación fiscal, el estado aceptado original permanece intacto y nunca se reenvía automáticamente un envío ambiguo.
- La arquitectura del plan reutiliza PostgreSQL, cola `fiscal_jobs`, worker Rust/Tokio y adaptador PHP/Greenter actuales; no propone nueva infraestructura ni workers bloqueados.
- Las reglas normativas y la consulta `getStatus($ticket)` para RA/RC en SUNAT BETA quedan sujetas a evidencia antes de implementar.

## INVARIANTS

```yaml
invariants:
  - id: PLAN-NO-CODE
    statement: Esta A.SPEC solo crea/modifica documentación de planificación; no cambia runtime ni contratos desplegados.
    verification: git diff --name-only solo contiene A-SPECS/0069-plan-fiscal-annulments.md, A-SPECS/INDEX.md y docs/fiscal-annulments-plan.md.
  - id: PLAN-NO-INFRA
    statement: El plan no introduce un servicio, cola, broker o worker fiscal paralelo.
    verification: Revisión del blueprint confirma reutilización explícita de fiscal_jobs, executor y worker Rust.
  - id: PLAN-DOMAIN-SEPARATION
    statement: El plan no confunde anulación fiscal con nota de crédito ni cancelación comercial.
    verification: El blueprint define entidad/ciclo de vida fiscal independiente y excluye efectos comerciales.
```

## VERIFICATION

```bash
git diff --check
git diff --name-only
grep -nE 'Voided|VoidedDetail|SummaryDetail|setEstado|send\(\)|getTicket|getStatus\(\$ticket\)|getCdrZip' docs/fiscal-annulments-plan.md
grep -nE 'fiscal_jobs|Rust|FastAPI|Greenter|UNKNOWN|no reenvío|SUNAT BETA' docs/fiscal-annulments-plan.md
```

Revisar manualmente que la matriz normativa no invente plazos y que capacidad Greenter/BETA se trate como gate no demostrado.

## ROLLBACK

Revertir únicamente los tres artefactos documentales de esta A.SPEC. No hay migraciones ni efectos runtime.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0069-plan-fiscal-annulments.md
    - A-SPECS/INDEX.md
    - docs/fiscal-annulments-plan.md
  prohibited:
    - plugins/**
    - services/**
    - scripts/**
    - vendor/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - documentación fiscal y backlog de A.SPECs
  indirect:
    - planificación de futuros cambios de dominio, adaptador y worker
  must_not_affect:
    - API y datos runtime
    - emisión fiscal existente de documentos y notas
    - jobs y workers fiscales desplegados
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with: []
  systemic_invariants: []
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: Documentar un plan coherente y ejecutable sin diseñar un segundo núcleo fiscal.
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: []
```

## Traceability

- Requirement: Planificar submódulo fiscal de anulaciones LibreFact con RA/RC, Greenter, Rust worker, normativa y caos.
- owner: Solicitante / equipo fiscal LibreFact
- approver: Pendiente de designación para los cortes de implementación
- Commit:
- Deployment: No aplica; documentación de planificación.

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [ ] Verification passed
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
