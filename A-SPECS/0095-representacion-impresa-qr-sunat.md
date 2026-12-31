# A.SPEC 0095 — Limpiar representación impresa del comprobante e incorporar QR SUNAT obligatorio

> `risk: high` — Cambia la representación impresa fiscal (PDF frontend, PDF
> archivado en backend y HTML de previsualización) y agrega un código QR con
> datos fiscalmente obligatorios. Un QR mal formado o un cambio de layout que
> oculte identidad del emisor/cliente puede invalidar la representación impresa.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La representación impresa actual muestra bloques técnicos internos que no
deben aparecer en el comprobante entregado al cliente:

- `Ambiente: PRODUCTION` en el recuadro superior;
- el bloque completo **Estado SUNAT** con `Estado de transporte`, `Estado
  tributario`, `Código SUNAT`, `Descripción SUNAT`, `Código CDR`, `Descripción
  CDR` y `Ticket`;
- el bloque completo **Certificado digital** con `RUC`, `Razón social`,
  `Subject`, `Issuer`, `Serie`, `Vigente desde`, `Vigente hasta` y `Huella
  SHA-256`.

Además, la representación impresa carece del código QR obligatorio exigido por
SUNAT para comprobantes electrónicos: debe contener los 10 datos fiscales
separados por palotes `|`, terminando en `|`, siendo el último campo el
`DigestValue` (hash de la firma digital del XML firmado).

## WHAT

La representación impresa de facturas, boletas y notas de crédito/débito
(frontend HTML/PDF y PDF archivado generado por backend) ya no muestra la línea
`Ambiente`, ni el bloque `Estado SUNAT`, ni el bloque `Certificado digital`.
En su lugar, al pie del comprobante aparece un bloque **Código QR** con un QR
válido según ISO/IEC 18004 cuyo contenido tiene exactamente 10 campos separados
por `|` y termina en `|`:

```text
RUC_EMISOR|TIPO_COMPROBANTE|SERIE|NUMERO_8_DIGITOS|TOTAL|IGV|DD/MM/YYYY|TIPO_DOC_CLIENTE|NUM_DOC_CLIENTE|DIGEST_VALUE|
```

Ejemplo:

```text
10180103126|01|F001|00001278|118.00|18.00|04/12/2026|6|20123456789|AbCdEf...==|
```

El QR se genera en backend a partir del snapshot inmutable y del XML firmado
persistido, y se expone en el preview como payload + imagen PNG reutilizable por
el frontend y por el renderer PDF del backend, garantizando una única fuente de
verdad para ambos PDF.

## SCOPE

### Payload y extracción del DigestValue

- Nuevo helper backend testeable (por ejemplo en
  `plugins/ventas/facturacion/backend/services/fiscal_qr.py`) que:
  - construye el payload SUNAT con exactamente 10 campos y `|` final:
    1. RUC del emisor (11 dígitos);
    2. tipo de comprobante SUNAT: `01` factura, `03` boleta, `07` nota de
       crédito, `08` nota de débito;
    3. serie;
    4. número correlativo como 8 dígitos (`zfill(8)`);
    5. total con 2 decimales y punto decimal (IGV incluido);
    6. IGV con 2 decimales y punto decimal;
    7. fecha de emisión `dd/mm/yyyy`;
    8. tipo de documento del cliente tal como está en el snapshot;
    9. número de documento del cliente;
    10. `DigestValue` de la firma digital del XML firmado.
  - extrae `DigestValue` del XML firmado persistido buscando el elemento
    `DigestValue` sin depender del prefijo de namespace (`ds:DigestValue` u
    otro) y devuelve su texto exacto sin reformatear;
  - no confunde `DigestValue` con el SHA-256 hexadecimal del archivo XML
    (`xml_signed_hash`); el QR debe usar el `DigestValue` de la firma XML;
  - valida que el payload tenga exactamente 10 campos y `|` final;
  - si el XML firmado o `DigestValue` no existen (por ejemplo preview de un
    borrador sin XML firmado), devuelve `None` sin romper la previsualización.
- `FiscalDocumentPreviewRead` agrega un campo opcional `qr`:
  ```json
  {
    "payload": "RUC|TIPO|SERIE|00000001|...|DigestValue|",
    "png_base64": "<PNG en base64>"
  }
  ```
  - `qr` es `null` cuando no hay firma/DigestValue disponible;
  - para emisiones/notas finales con XML firmado persistido, `qr` está
    presente;
  - el PNG se genera en backend con una librería QR sin servicio externo
    (`segno` o equivalente puro Python) con corrección de errores estándar y
    tamaño suficiente para impresión (~30 mm).
- Integración en `document_preview.py`:
  - `emission_preview`, `credit_note_preview` y `debit_note_preview` leen el XML
    firmado persistido (`xml_path`) de la entidad y extraen el `DigestValue`;
  - los builders puros (`build_emission_preview`, `build_credit_note_preview`,
    `build_debit_note_preview`) aceptan el `DigestValue`/XML firmado como
    parámetro opcional para tests y para los caminos de generación de PDF;
  - se actualizan los caminos de generación de PDF de emisiones, notas y
    sincronización histórica (`_ensure_emission_pdf`, servicios de notas y
    `pdf_sync`) para pasar el XML firmado/DigestValue al preview antes de
    renderizar el PDF. No se modifica la firma XML ni la emisión SUNAT.

### Limpieza de la representación impresa

En `plugins/ventas/facturacion/backend/services/fiscal_pdf.py` y en
`plugins/ventas/facturacion/frontend/fiscalDocumentPreview.ts`
(`buildFiscalDocumentHtml` y `buildFiscalDocumentPdf`):

- eliminar la línea `Ambiente: ...` del recuadro superior;
- eliminar la sección/bloque **Estado SUNAT** y todas sus filas (`Estado de
  transporte`, `Estado tributario`, `Código SUNAT`, `Descripción SUNAT`,
  `Código CDR`, `Descripción CDR`, `Ticket`);
- eliminar la sección/bloque **Certificado digital** y todas sus filas (`RUC`,
  `Razón social`, `Subject`, `Issuer`, `Serie`, `Vigente desde`, `Vigente
  hasta`, `Huella SHA-256`);
- mantener la identidad fiscal del emisor en la cabecera (razón social, RUC y
  dirección del emisor) y la sección **Cliente** (incluida su `Razón social`),
  porque son datos del comprobante y no parte del bloque técnico eliminado;
- agregar al pie, después del monto en letras, un bloque **Código QR** con la
  imagen PNG del QR cuando `preview.qr` exista; en el PDF backend dibujar la
  imagen con `FPDF.image` dentro de un recuadro/espacio reservado sin cortar el
  QR al cambiar de página; en el PDF frontend insertar la imagen con jsPDF
  (`addImage`) y en el HTML usar `<img>` con `data:image/png;base64,...`;
- cuando `preview.qr` sea `null`, no dibujar un QR falso; mostrar solo el bloque
  vacío/omitirlo sin romper el resto del PDF;
- el bloque de anulación específico de constancias de anulación y los campos
  JSON internos `status`/`certificate` se conservan para compatibilidad de API
  y pantallas administrativas; solo se eliminan de la representación impresa.

### Dependencias, compatibilidad y tests

- Agregar la dependencia Python de generación QR (por ejemplo `segno`) a
  `automation/requirements.txt` y a la instalación del contenedor `app` en
  `docker/app/Dockerfile`; actualizar el lock/entorno de desarrollo si
  corresponde.
- `plugins/ventas/facturacion/frontend/api.ts` tipa `FiscalDocumentPreview.qr`
  como `{ payload: string; png_base64: string } | null`.
- Tests:
  - backend `test_document_preview.py` y/o nuevo
    `test_fiscal_pdf_qr.py`: payload exacto de 10 campos + `|` final para
    factura, boleta, nota de crédito y nota de débito; extracción de
    `DigestValue` con namespace/prefijo distinto; ausencia de XML devuelve
    `qr=None`; PNG generado es válido (firma PNG) y decodificable; preview con
    XML firmado incluye `qr.payload`;
  - frontend `fiscal-preview.test.ts`: HTML/PDF ya no contienen `Ambiente:`,
    `Estado SUNAT`, `Estado de transporte`, `Estado tributario`, `Código CDR`,
    `Descripción CDR`, `Certificado digital`, `Subject`, `Issuer`, `Vigente
    desde`, `Vigente hasta` ni `Huella SHA-256`; sigue conteniendo la identidad
    del emisor y del cliente; cuando hay `qr` se renderiza la imagen con el
    data URL y el payload es el esperado; cuando `qr` es null no se renderiza
    QR falso.

## OUT OF SCOPE

- Cambiar la firma digital del XML, el transporte SUNAT, el CDR o la emisión.
- Cambiar el formato del QR para Guías de Remisión Electrónicas (GRE) o
  incluir URLs de SUNAT; en comprobantes el último campo es `DigestValue`.
- Implementar ticket/impresora térmica física; solo representación PDF/HTML.
- Regenerar automáticamente todos los PDFs históricos en R2 al desplegar; se
  reutiliza el mecanismo existente de sincronización/regeneración de PDFs.
- Eliminar campos `status`/`certificate` del contrato JSON del preview o de
  pantallas administrativas.
- Cambiar el diseño visual de secciones no solicitadas (cabecera, cliente,
  detalle, totales).

## CONTRACT

Precondiciones:

- Existe `FiscalDocumentPreviewRead` con snapshot fiscal válido y, para el QR,
  XML firmado persistido con `DigestValue`.
- `segno` (o librería QR equivalente) disponible en backend y frontend recibe
  `qr.png_base64` del backend.

Postcondiciones:

- La representación impresa (HTML/PDF frontend y PDF backend) no contiene
  `Ambiente`, bloque `Estado SUNAT` ni bloque `Certificado digital`.
- Todo comprobante final con XML firmado incluido en el preview renderiza un QR
  cuyo payload tiene 10 campos, separador `|`, `|` final y último campo igual
  al `DigestValue` del XML firmado.
- El PDF archivado generado tras la emisión y el PDF descargado/previsualizado
  en frontend producen el mismo payload QR y muestran el mismo QR.
- La API JSON conserva `status` y `certificate` para compatibilidad.

## INVARIANTS

```yaml
invariants:
  - La emisión SUNAT, la firma XML, el envío al adaptador, la persistencia del XML/CDR y el archivado R2 no cambian su comportamiento ni su resultado.
  - El QR contiene exactamente 10 campos separados por | y termina en |; el último campo es el DigestValue extraído del XML firmado, nunca el SHA-256 del archivo ni un hash inventado.
  - Los montos del QR usan el total e IGV del snapshot con 2 decimales y punto decimal; la fecha usa dd/mm/yyyy; el número usa 8 dígitos con ceros a la izquierda.
  - El PDF/HTML conserva la identidad fiscal del emisor en cabecera y la sección Cliente; solo se eliminan los campos técnicos listados en SCOPE.
  - Preview sin XML firmado no rompe la UI ni inventa un QR; simplemente omite el bloque QR.
  - Las URLs/enlaces públicos de R2, descargas PDF/XML/CDR y demás endpoints existentes conservan su contrato.
  - Los tests de preview existentes se actualizan solo para los campos nuevos; no se cambian contratos de status/certificate en JSON.
```

## VERIFICATION

Ejecutar exactamente, en este orden:

1. `cd /home/lucas/Proyectos/librefact && .venv/bin/ruff check plugins/ventas/facturacion/backend/services/document_preview.py plugins/ventas/facturacion/backend/services/fiscal_pdf.py plugins/ventas/facturacion/backend/services/fiscal_qr.py plugins/ventas/facturacion/backend/services/emissions.py plugins/ventas/facturacion/backend/services/pdf_sync.py plugins/ventas/facturacion/backend/credit_notes/service.py plugins/ventas/facturacion/backend/debit_notes/service.py plugins/ventas/facturacion/backend/schemas/preview.py plugins/ventas/facturacion/tests/test_document_preview.py plugins/ventas/facturacion/tests/test_fiscal_pdf_qr.py`
2. `cd /home/lucas/Proyectos/librefact && .venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_document_preview.py plugins/ventas/facturacion/tests/test_fiscal_pdf_qr.py plugins/ventas/facturacion/tests/test_r2_archive_outbox.py -q`
3. `cd /home/lucas/Proyectos/librefact/apps/web && npm test -- --run src/fiscal-preview.test.ts`
4. `cd /home/lucas/Proyectos/librefact/apps/web && npm run build`
5. `cd /home/lucas/Proyectos/librefact && docker compose config >/dev/null`

## ROLLBACK

1. Revertir el commit restaura el layout anterior de `fiscal_pdf.py`,
   `fiscalDocumentPreview.ts`, `document_preview.py`, schemas y tests, y retira
   la dependencia QR.
2. Los XML firmados, CDR, emisiones y objetos R2 existentes no se modifican; los
   PDFs históricos ya archivados conservan su contenido previo hasta que se
   ejecute una regeneración de PDFs.
3. Si la dependencia QR se agrega solo al contenedor `app` y a
   `automation/requirements.txt`, el rollback de la imagen restaura el entorno
   anterior sin migraciones de base de datos.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0095-representacion-impresa-qr-sunat.md
    - A-SPECS/INDEX.md
    - plugins/ventas/facturacion/backend/services/fiscal_qr.py
    - plugins/ventas/facturacion/backend/services/document_preview.py
    - plugins/ventas/facturacion/backend/services/fiscal_pdf.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/services/pdf_sync.py
    - plugins/ventas/facturacion/backend/credit_notes/service.py
    - plugins/ventas/facturacion/backend/debit_notes/service.py
    - plugins/ventas/facturacion/backend/schemas/preview.py
    - plugins/ventas/facturacion/backend/schemas/__init__.py
    - plugins/ventas/facturacion/frontend/api.ts
    - plugins/ventas/facturacion/frontend/fiscalDocumentPreview.ts
    - plugins/ventas/facturacion/tests/test_document_preview.py
    - plugins/ventas/facturacion/tests/test_fiscal_pdf_qr.py
    - apps/web/src/fiscal-preview.test.ts
    - automation/requirements.txt
    - docker/app/Dockerfile
  prohibited:
    - services/**
    - plugins/fiscal_queue/**
    - plugins/fiscal_annulments/**
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - plugins/ventas/facturacion/backend/services/artifact_archive.py
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/migrations/**
    - plugins/ventas/facturacion/frontend/components/**
    - apps/web/src/features/public/**
    - vendor/systutor-core/**
    - vendor/systutor-shell/**
    - secrets/**
    - automation/*.py
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - Representación impresa HTML/PDF en frontend
    - Renderer PDF backend y PDF archivado en R2
    - Preview fiscal backend y tipos frontend
    - Dependencia QR del contenedor app
  indirect:
    - Generación/sincronización de PDFs de emisiones y notas
    - Tests existentes de preview fiscal
  must_not_affect:
    - Emisión SUNAT, firma XML, transporte, CDR y reconciliación
    - Servicio r2-archiver, sunat-worker y greenter-adapter
    - Contrato JSON existente de status/certificate y endpoints autenticados
    - Página pública de consulta, reCAPTCHA y enlaces públicos R2
    - Multi-tenant, migraciones y almacenamiento de XML/CDR
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0092
  must_compose_with:
    - 0092
  systemic_invariants:
    - El PDF archivado en R2 y el PDF descargado/previsualizado en frontend comparten el mismo payload QR generado en backend.
    - La regeneración de PDFs existente debe producir un PDF con el layout limpio y QR sin modificar los XML/CDR originales.
  composition_checks:
    - Verificar que un comprobante con XML firmado persistido produce el mismo payload QR en `document_preview` backend y en el HTML/PDF frontend.
    - Verificar que la regeneración de PDF de una emisión existente no cambia el hash del XML firmado ni el CDR.
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/fiscal_qr.py
    - plugins/ventas/facturacion/backend/services/fiscal_pdf.py
    - plugins/ventas/facturacion/frontend/fiscalDocumentPreview.ts
```

## Traceability

- Requirement: eliminar del PDF de la factura los campos técnicos (`Ambiente: PRODUCTION`, bloque de certificado digital y bloque de estado SUNAT/CDR) y agregar el código QR obligatorio de SUNAT con 10 campos separados por `|` terminando en `|`, último campo `DigestValue` de la firma del XML.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: pendiente
- Deployment: pendiente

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
