# A.SPEC 0087 — Ver la guía GRE en HTML y descargar PDF desde el modal

> `risk: normal` — Agrega una vista de lectura y exportación al detalle de GRE.
> No cambia emisión, XML, credenciales ni estado fiscal.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El modal de detalle de Guías de Remisión muestra estados, hashes y artefactos,
pero no permite ver la guía como documento legible ni descargarla en PDF. El
usuario debe abrir el XML o el ZIP para revisar los datos del traslado.

## WHAT

1. Nuevo endpoint `GET /gre/despatches/{document_id}/preview` que devuelve:
   - el `DespatchRead` actual, y
   - el snapshot interno de la guía (`snapshot_json`) como objeto JSON.
   Respeta permisos `gre.despatch.read`, aislamiento por tenant y `404` si no
   existe.
2. Botón **“Ver guía”** en el detalle de la guía (también dentro del modal de la
   bandeja) que abre un diálogo con la representación HTML de la guía.
3. La vista HTML muestra: cabecera (tipo 09/31, serie-correlativo, fecha,
   ambiente), emisor, destinatario/remitente, datos de traslado, vehículo(s),
   conductor(es), bienes y estado SUNAT (ticket/CDR).
4. Botón **“Descargar PDF”** en el mismo diálogo que genera y descarga un PDF
   A4 con jsPDF, sin depender de `html2canvas`.
5. Funciona con documentos en cualquier estado (borrador, enviado, aceptado o
   rechazado) mientras exista `snapshot_json`.

## SCOPE

- Endpoint y schema de preview en `plugins/gre/backend`.
- Función de API y tipos en `plugins/gre/frontend`.
- Constructor HTML y descarga PDF en `plugins/gre/frontend/guidePreview.ts`.
- Botón, diálogo y estados en `GreDetailPage.tsx`.
- Tests de contrato del endpoint.

## OUT OF SCOPE

- Cambiar la emisión, el XML, el adapter o las reglas SUNAT.
- Generar PDF en el backend.
- Nuevas dependencias npm (se usa `jspdf` existente).
- Cambiar la bandeja, filtros, series o credenciales.
- Rediseñar el detalle de GRE fuera del nuevo botón/diálogo.

## CONTRACT

- `GET /gre/despatches/{id}/preview` devuelve
  `{"document": DespatchRead, "guide": <snapshot>}`.
- Sin sesión/permiso → `401/403`; otro tenant o inexistente → `404`.
- El botón “Ver guía” aparece en el detalle y abre un diálogo sin navegar fuera
  del modal.
- El HTML escapa todos los valores y no ejecuta scripts (`iframe sandbox`).
- “Descargar PDF” descarga `GUIA-{serie}-{numero}.pdf` con los mismos datos.
- El preview no modifica el documento ni dispara emisión/consulta.
- Documentos `09` y `31` muestran sus partes correspondientes cuando existen.

## INVARIANTS

```yaml
invariants:
  - El preview es de solo lectura.
  - No se filtran datos de otro tenant.
  - No se exponen secretos, tokens ni certificados.
  - No cambia el estado fiscal ni la cola de emisión.
  - El HTML escapa contenido no confiable.
  - La descarga PDF no requiere backend ni nuevas dependencias.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/gre/tests -q
cd apps/web && npx tsc --noEmit
```

Resultado esperado: tests de GRE verdes y TypeScript sin errores.

## ROLLBACK

- Revertir el commit elimina el endpoint, el botón y la vista; no hay migración
  de datos ni cambios de estado.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0087-gre-preview-html-pdf.md
    - A-SPECS/INDEX.md
    - plugins/gre/backend/router.py
    - plugins/gre/backend/schemas.py
    - plugins/gre/tests/test_gre_api.py
    - plugins/gre/frontend/api.ts
    - plugins/gre/frontend/types.ts
    - plugins/gre/frontend/guidePreview.ts
    - plugins/gre/frontend/pages/GreDetailPage.tsx
  prohibited:
    - plugins/gre/backend/services/**
    - plugins/ventas/**
    - services/greenter-adapter/**
    - vendor/**
    - apps/**
    - secrets/**
    - docs/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [detalle de GRE, endpoint de preview, exportación PDF]
  indirect: [permisos de lectura GRE, modal de la bandeja]
  must_not_affect: [emisión GRE, XML/UBL, estados fiscales, credenciales, aislamiento tenant]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0060]
  must_compose_with: [gre]
  systemic_invariants: [solo lectura, aislamiento tenant, sin secretos]
  composition_checks:
    - .venv/bin/python -m pytest plugins/gre/tests -q
    - cd apps/web && npx tsc --noEmit
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de presentación
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/gre/frontend/guidePreview.ts
```

## Traceability

- Requirement: ver la guía GRE en HTML y descargarla en PDF desde el modal de guías de remisión.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `78c8887`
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
