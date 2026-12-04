# A.SPEC 0074 — Previsualizar documentos fiscales en blanco y negro con descarga PDF A4

> `risk: normal` — lectura fiscal inmutable, endpoints de solo lectura, UI de
> previsualización y descarga PDF A4; sin migración ni envío a SUNAT.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El detalle de emisión actual muestra datos técnicos, pero no una representación
visual del comprobante. El usuario necesita revisar facturas, boletas, notas de
crédito, notas de débito y constancias de anulación con una hoja similar a
`systutor-preview.html`, usando los datos fiscales inmutables y los datos
generados por el certificado SUNAT. También necesita descargar exactamente esa
previsualización como PDF A4 descargable.

La previsualización debe ser **blanco y negro fijo**, sin QR real ni simulado,
sin depender del tema oscuro de la aplicación y sin consultar los datos
comerciales actuales de la orden.

## WHAT

Cada documento fiscal expone una previsualización normalizada de solo lectura:

- factura/boleta → `GET /api/v1/plugins/ventas/emissions/{emission_id}/preview`;
- nota de crédito → `GET /api/v1/plugins/ventas/fiscal/notes/{note_id}/preview`;
- nota de débito → `GET /api/v1/plugins/ventas/fiscal/debit-notes/{note_id}/preview`;
- anulación → `GET /api/v1/plugins/fiscal_annulments/fiscal/annulments/{annulment_id}/preview`.

Cada respuesta incluye el documento fiscal inmutable, el emisor, cliente,
ítems, totales, referencia, estado SUNAT, datos de anulación cuando corresponda
y metadata no secreta del certificado configurado para el tenant.

El frontend construye un HTML autónomo, blanco y negro, sin QR, sin scripts y
sin recursos externos. Ese HTML se muestra dentro de un `iframe srcDoc` como
vista previa. La descarga se genera como **PDF A4 vertical (210 × 297 mm)** con
un botón **Descargar PDF**; ya no se descarga HTML.

La previsualización se integra en:

- **Detalle de emisión**, para facturas y boletas;
- **Notas de crédito**, acción **Mostrar comprobante** por nota;
- **Notas de débito**, acción **Mostrar comprobante** por nota;
- **Anulación fiscal**, botón **Ver constancia** cuando existe una anulación.

## SCOPE

### Backend: modelo de preview

- Crear un contrato Pydantic normalizado `FiscalDocumentPreviewRead` con:
  - `kind`: `invoice`, `credit_note`, `debit_note`, `annulment`;
  - `document`: serie, número, número formateado con correlativo a 8 dígitos
    (`F001-00000020`), tipo documental, fecha de emisión, moneda y ambiente;
  - `issuer`: RUC, razón social, dirección;
  - `customer`: tipo/número de documento, razón social/dirección;
  - `items`: línea, descripción, cantidad, valor unitario, subtotal, IGV,
    total, tasa y código de afectación;
  - `totals`: base gravada, IGV, total, descuento y moneda;
  - `reference`: documento afectado y motivo/código cuando aplique;
  - `status`: transporte, estado tributario, código/descripción SUNAT, CDR y
    ticket cuando existan;
  - `certificate`: RUC, razón social derivada del certificado, `subject`,
    `issuer`, `serial`, vigencia y `fingerprint_sha256`;
  - `annulment`: identificador, tipo de comunicación, fecha de generación,
    secuencia, motivo/código y estado, solo para anulaciones.
- Los modelos deben usar importes numéricos, no strings formateados.
- Las fechas de emisión se devuelven como `YYYY-MM-DD`; las fechas del
  certificado como ISO 8601.

### Backend: fuentes de datos

- Factura/boleta: `FiscalEmission.request_payload`. No usar `SalesOrder` ni
  datos actuales de la orden.
- Notas 07/08: `FiscalCreditNote.snapshot_json` / `FiscalDebitNote.snapshot_json`.
- Anulación: `FiscalAnnulment.original_snapshot_json` más las columnas de
  `FiscalAnnulment`.
- Certificado: `ConfigSunatCertificate` del tenant.
  - RUC y razón social: `ruc` y `subject` del certificado.
  - Razón social: extraer `O=`; si no existe, extraer `CN=`. El `subject`
    puede venir delimitado por `/` o por `,`; ambos formatos deben funcionar.
  - El RUC y la razón social del certificado tienen prioridad sobre el
    snapshot; la dirección sigue saliendo del snapshot.
  - Dirección del emisor: snapshot fiscal.
  - Si no hay certificado, `certificate = null` y la previsualización sigue
    funcionando con el snapshot.
- No exponer `sol_user`, contraseña, archivo `.p12`, `previous_ruc`, ruta de
  almacenamiento ni clave privada.

### Backend: comportamiento HTTP

- Requiere `ventas.order.read` para emisiones y notas.
- Requiere `fiscal_annulments.documents.read` para anulaciones.
- Filtra siempre por `tenant_id`.
- Documento inexistente o de otro tenant → `404`.
- Snapshot ausente o inválido → `409` con código
  `PREVIEW_SNAPSHOT_MISSING` o `PREVIEW_SNAPSHOT_INVALID`.
- Respuesta exitosa → `200`.
- Los endpoints no escriben, no reservan correlativos, no reenvían a SUNAT y no
  tocan artefactos XML/CDR/PDF.

### Frontend: HTML autónomo

- Crear `buildFiscalDocumentHtml(preview)`.
- El HTML debe:
  - incluir `<!doctype html>`, `lang="es"`, `meta charset="utf-8"`;
  - usar CSS inline y `color-scheme: light`;
  - fijar fondo blanco y texto negro, con grises para bordes y texto
    secundario; no usar variables CSS del tema;
  - ser responsive y apto para impresión (`@media print`);
  - incluir encabezado de emisor, recuadro fiscal, cliente, tabla de ítems,
    totales e importe en letras;
  - mostrar `FACTURA ELECTRÓNICA` o `BOLETA ELECTRÓNICA` según el tipo, y
    fechas en formato `DD/MM/YYYY`;
  - incluir referencia y motivo en notas;
  - incluir datos de la comunicación, documento original y estado en
    constancias de anulación;
  - incluir un pie con los datos no secretos del certificado;
  - escapar todo texto dinámico;
  - no incluir `<script>`, recursos externos, imágenes externas, QR real ni
    placeholder de QR.
- Para anulaciones, el cuerpo principal debe ser una **constancia de
  anulación**, no una factura simulada.
- Para notas, el título debe ser **NOTA DE CRÉDITO ELECTRÓNICA** o **NOTA DE
  DÉBITO ELECTRÓNICA** y debe mostrar el documento que modifica.
- El importe en letras debe expresarse en soles con formato
  `SON: <LETRAS> CON <CENTIMOS>/100 SOLES`; si la conversión no es posible,
  usar una representación numérica legible sin inventar datos.

### Frontend: previsualización y descarga

- Crear un componente `FiscalDocumentPreview` que:
  - recibe `preview`, `loading`, `error`;
  - calcula el HTML con `buildFiscalDocumentHtml`;
  - lo muestra en `<iframe srcDoc={html} sandbox="" title="...">`;
  - usa una altura estable y scroll interno;
  - muestra estados de carga/error.
- Crear `FiscalDocumentPreviewDialog` como modal reutilizable, con:
  - ancho aproximado de 1100 px;
  - título y descripción por tipo documental;
  - botón **Descargar PDF**;
  - botón **Cerrar**.
- La descarga debe generar un PDF real en tamaño **A4 vertical**
  (`210 × 297 mm`), en blanco y negro, usando los mismos datos normalizados del
  preview. No se descarga HTML.
- El PDF debe incluir emisor, recuadro fiscal, cliente, referencia/motivo,
  ítems, totales, importe en letras, estado SUNAT y datos no secretos del
  certificado.
- Nombres de archivo:
  - factura/boleta: `<numero_formateado>.pdf`;
  - nota de crédito: `NOTA-CREDITO-<numero_formateado>.pdf`;
  - nota de débito: `NOTA-DEBITO-<numero_formateado>.pdf`;
  - anulación: `<identificador>.pdf`.
- Añadir la clase CSS `.fiscal-dialog-1100` para el modal de previsualización.

### Frontend: integración UI

- `EmissionDetailDialog`:
  - dejar de usar solo `fiscal-dialog-600`;
  - no mostrar una previsualización gigante por defecto;
  - reemplazar el botón de descarga por **Mostrar factura** o
    **Mostrar boleta**, que abre `FiscalDocumentPreviewDialog`;
  - mantener **Descargar PDF** dentro del modal de previsualización;
  - mantener el panel de estado, SUNAT, XML y acciones existentes;
  - si existe anulación, mantener el banner y añadir **Ver constancia**.
- `CreditNoteSection`:
  - si no existe ninguna nota de crédito emitida, no mostrar previsualización y
    conservar el formulario clásico;
  - añadir **Mostrar comprobante** en cada nota;
  - abrir `FiscalDocumentPreviewDialog` con `getCreditNotePreview`.
- `DebitNoteSection`:
  - si no existe ninguna nota de débito emitida, no mostrar previsualización y
    conservar el formulario clásico;
  - añadir **Mostrar comprobante** en cada nota;
  - abrir `FiscalDocumentPreviewDialog` con `getDebitNotePreview`.
- Los modales de notas de crédito y débito se amplían al mismo ancho que el
  detalle de emisión para que la hoja sea legible cuando se abra el preview.
- `FiscalAnnulmentSection`:
  - al obtener/crear una anulación, permitir abrir su constancia;
  - la constancia usa `getFiscalAnnulmentPreview`.
- Los modales anidados usan `zIndexClassName="fiscal-dialog-overlay-top"`.

### Frontend: cliente API

Añadir tipos y funciones:

- `FiscalDocumentPreview` y subtipos;
- `getEmissionPreview(id)`;
- `getCreditNotePreview(noteId)`;
- `getDebitNotePreview(noteId)`;
- `getFiscalAnnulmentPreview(annulmentId)`.

## OUT OF SCOPE

- Generar, codificar o renderizar QR.
- Descargar XML, CDR o ZIP desde la previsualización.
- Modificar, reenviar, reconciliar o anular documentos.
- Cambiar totales, bases, IGV, series, correlativos o snapshots.
- Usar datos actuales de `SalesOrder` para reconstruir el comprobante.
- Cambios de esquema o migraciones.
- Cambios en el adaptador Greenter, worker SUNAT, Nubefact, GRE o colas.
- Exponer secretos o metadatos privados del certificado.
- Rediseñar la previsualización con temas de color distintos a blanco/negro.

## CONTRACT

Precondiciones:

- Existe una emisión, nota o anulación del tenant autenticado.
- El usuario tiene el permiso correspondiente.
- El documento tiene snapshot fiscal persistido; para anulaciones,
  `original_snapshot_json` está disponible.
- El certificado puede existir o no.

Postcondiciones:

- Cada endpoint devuelve un preview normalizado sin modificar la base de datos.
- El preview de factura/boleta usa el payload fiscal inmutable.
- El preview de nota usa el snapshot de la nota.
- El preview de anulación muestra la constancia y el documento original.
- Los datos del certificado aparecen cuando existe, sin secretos.
- La previsualización es un HTML autónomo, blanco y negro y sin QR.
- La descarga genera un PDF real A4 vertical con los datos previsualizados.
- F001-20 se previsualiza con emisor, cliente, ítem, totales y estado reales.
- La nota de crédito y la nota de débito existentes se previsualizan desde sus
  listados.
- RA-20261204-003 se previsualiza como constancia de anulación aceptada.

## INVARIANTS

```yaml
invariants:
  - los endpoints de preview son de solo lectura y no hacen commit de datos
  - factura/boleta usa FiscalEmission.request_payload y no SalesOrder
  - notas usan snapshot_json y anulaciones usan original_snapshot_json
  - no se crea, modifica ni reenvía ningún documento fiscal
  - no se reserva correlativo ni se abre transporte SUNAT
  - todo acceso está aislado por tenant y permiso
  - no se exponen sol_user, contraseñas, .p12, previous_ruc ni clave privada
  - el certificado es opcional; su ausencia no rompe la previsualización
  - el HTML no contiene QR, scripts, recursos externos ni placeholder de QR
  - el HTML es blanco y negro fijo e independiente del tema de la app
  - el PDF descargado es A4 vertical (210 x 297 mm) y blanco y negro
  - el PDF usa los mismos datos normalizados que la previsualización
  - los documentos existentes y sus acciones fiscales siguen funcionando
  - los nombres de archivo no contienen rutas ni caracteres peligrosos
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
.venv/bin/python -m pytest plugins/fiscal_annulments/tests -q
cd apps/web && npx tsc --noEmit
cd apps/web && node node_modules/vitest/vitest.mjs run src/fiscal-preview.test.ts
cd /home/lucas/Proyectos/librefact && git diff --check
```

Verificación manual en la app local:

1. Abrir **Detalle de emisión** de `FACTURA F001-20`.
2. Confirmar que se ve la hoja blanca/negra con `ARMAS QUEZADA TITO MILTON`,
   RUC `10180103126`, cliente `CLIENTE BETA PRUEBA`, ítem
   `PRUEBA 0073 DOMINIO FISCAL` y total `S/ 1.18`.
3. Confirmar que no aparece QR ni placeholder de QR.
4. Abrir **Mostrar factura**, usar **Descargar PDF** y abrirlo fuera de la
   app: debe ser A4 vertical y contener los mismos datos del preview.
5. Abrir **Mostrar comprobante** de la nota de crédito existente.
6. Abrir **Mostrar comprobante** de la nota de débito existente.
7. Abrir **Ver constancia** de `RA-20261204-003` y descargar su PDF.
8. Confirmar que el detalle de emisión sigue mostrando estado, SUNAT, XML y
   acciones existentes.

### Resultado de verificación local (2026-12-04)

- `plugins/ventas/facturacion/tests`: `132 passed, 7 skipped`.
- `plugins/fiscal_annulments/tests`: `11 passed, 1 skipped`.
- `cd apps/web && npx tsc --noEmit`: OK.
- `cd apps/web && node node_modules/vitest/vitest.mjs run`: `51 passed`.
- `cd apps/web && npm run build`: OK, con chunk diferido de `jspdf`.
- `git diff --check`: OK.
- Despliegue local: `app` y `greenter-adapter` reconstruidos y saludables.
- Verificación visual/manual del PDF: pendiente de revisión del usuario.

## ROLLBACK

Revertir los endpoints de preview y los componentes de UI. Como no hay
migración ni escritura fiscal, el rollback es un revert de código y no requiere
compensación de datos. Los snapshots y documentos existentes permanecen
intactos.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/ventas/facturacion/backend/schemas/preview.py
    - plugins/ventas/facturacion/backend/schemas/__init__.py
    - plugins/ventas/facturacion/backend/services/document_preview.py
    - plugins/ventas/facturacion/backend/routers/emissions.py
    - plugins/ventas/facturacion/backend/credit_notes/router.py
    - plugins/ventas/facturacion/backend/debit_notes/router.py
    - plugins/fiscal_annulments/backend/preview.py
    - plugins/fiscal_annulments/backend/router.py
    - plugins/ventas/facturacion/tests/test_document_preview.py
    - plugins/fiscal_annulments/tests/test_annulment_preview.py
    - plugins/ventas/facturacion/frontend/api.ts
    - plugins/ventas/facturacion/frontend/fiscalDocumentPreview.ts
    - plugins/ventas/facturacion/frontend/components/FiscalDocumentPreview.tsx
    - plugins/ventas/facturacion/frontend/components/FiscalDocumentPreviewDialog.tsx
    - plugins/ventas/facturacion/frontend/components/EmissionDetailDialog.tsx
    - plugins/ventas/facturacion/frontend/components/CreditNoteSection.tsx
    - plugins/ventas/facturacion/frontend/components/DebitNoteSection.tsx
    - plugins/ventas/facturacion/frontend/components/FiscalAnnulmentSection.tsx
    - plugins/ventas/frontend/center/CentroVentasPage.tsx
    - apps/web/src/index.css
    - apps/web/src/fiscal-preview.test.ts
    - apps/web/package.json
    - apps/web/package-lock.json
    - apps/web/tsconfig.json
    - apps/web/vite.config.ts
  prohibited:
    - plugins/ventas/backend/models.py
    - plugins/ventas/facturacion/backend/models.py
    - plugins/fiscal_annulments/backend/models.py
    - plugins/configuracion/backend/certificate_models.py
    - plugins/configuracion/backend/certificate_services.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/credit_notes/service.py
    - plugins/ventas/facturacion/backend/debit_notes/service.py
    - plugins/fiscal_annulments/backend/services/annulments.py
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - services/**
    - docker/**
    - plugins/nubefact_compat/**
    - plugins/gre/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - detalle de emisión fiscal
    - listado de notas de crédito
    - listado de notas de débito
    - constancia de anulación
  indirect:
    - permiso ventas.order.read
    - permiso fiscal_annulments.documents.read
    - configuración del certificado SUNAT
  must_not_affect:
    - emisión, reenvío y reconciliación SUNAT
    - anulación fiscal y su transporte
    - series y correlativos
    - snapshots fiscales y sus hashes
    - XML, CDR, PDF y ZIP existentes
    - credenciales y secretos del certificado
    - Centro de ventas y sus acciones existentes
    - módulos Nubefact y GRE
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0073-nubefact-dominio-fiscal-existente.md
  must_compose_with: []
  systemic_invariants:
    - el dominio fiscal existente sigue siendo la única fuente de verdad
  composition_checks:
    - abrir F001-20 y verificar que el preview coincide con su snapshot fiscal
    - abrir RA-20261204-003 y verificar que la constancia referencia F001-20
    - confirmar que las acciones fiscales existentes no cambian de comportamiento
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/document_preview.py
    - plugins/fiscal_annulments/backend/preview.py
    - plugins/ventas/facturacion/frontend/fiscalDocumentPreview.ts
```

## Traceability

- Requirement: previsualización fiscal blanco/negro con datos de certificado, sin QR y descarga PDF A4 para facturas, notas y anulaciones.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `bf4c539`
- Deployment: local; `app` y `greenter-adapter` reconstruidos y saludables; sin migración de datos.

## Definition of Done

- [ ] Objective satisfied
- [ ] Scope respected
- [ ] Contract satisfied
- [ ] Independent falsable truth exists now
- [ ] Invariants preserved
- [ ] Verification passed
- [ ] Rollback / compensation is honest
- [ ] Composition checks passed when applicable
- [ ] No unrelated changes
- [ ] Structural constraints respected
- [ ] Traceability established
