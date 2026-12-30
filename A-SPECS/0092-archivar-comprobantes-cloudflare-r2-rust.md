# A.SPEC 0092 — Archivar comprobantes fiscales en Cloudflare R2 con servicio Rust

> `risk: high` — Agrega almacenamiento externo de artefactos fiscales en
> Cloudflare R2, una tabla de outbox y un servicio Rust con acceso a la base y
> al volumen de artefactos. Un fallo podría perder archivos, mezclar tenants,
> exponer secretos o subir ZIP/artefactos corruptos. La emisión SUNAT no debe
> degradarse en ningún caso.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Hoy los artefactos fiscales (XML firmado, CDR y PDF) se persisten únicamente
en el volumen local `storage/sunat/`. Eso impide:

- tener una copia durable y externa de todas las facturas/boletas y notas;
- aislar los archivos por cliente/tenant en un bucket;
- recuperar artefactos si se pierde o recrea el volumen local;
- avanzar hacia un backend de almacenamiento implementado en Rust, conforme a
  la política de identidad congelada del proyecto (`librefact` / `tutofact` y
  estrangulamiento progresivo del backend Python).

Cloudflare R2 es compatible con S3 y permite un bucket único con prefijos por
cliente. La integración debe ser una capacidad Rust nueva y no bloquear la
emisión fiscal existente.

## WHAT

Existe un flag `LIBREFACT_R2_ARCHIVE_ENABLED` (desactivado por defecto) que
habilita la archivación asíncrona de los artefactos fiscales **PDF, XML y CDR**
en Cloudflare R2, particionados por el `slug` del tenant:

```text
{prefix}/{tenant_slug}/{environment}/{issuer_ruc}/{document_type}/{series}-{number}/{artifact}/{filename}
```

Ejemplo:

```text
tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/pdf/20608856197-01-F001-00000123.pdf
tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/xml/20608856197-01-F001-00000123.xml
tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/cdr/20608856197-01-F001-00000123.cdr.xml
```

El CDR se sube como **XML extraído del ZIP** de SUNAT, nunca como `.zip`; el
contenido almacenado en R2 es siempre PDF, XML o CDR XML individuales.

Además, el modal de detalle de cada emisión (`EmissionDetailDialog`) muestra
**links públicos** a los tres artefactos archivados: PDF, XML firmado y CDR.
Los links se construyen con la URL pública del bucket R2
(`LIBREFACT_R2_PUBLIC_BASE_URL`) y la clave del objeto archivado, y solo se
exponen cuando el artefacto está en estado `ARCHIVED`.

El backend Python solo adapta lo mínimo: persiste el PDF de facturas/boletas,
expone los links públicos en la lectura de emisiones y registra filas de
outbox cuando el flag está activo. La integración con R2 (lectura de outbox,
extracción de CDR, hash, `PUT` S3, reintentos, backfill) vive en un nuevo
servicio Rust `services/r2-archiver`.

## SCOPE

### Flag y configuración

- `LIBREFACT_R2_ARCHIVE_ENABLED` (default `false`): acepta
  `1/true/yes/on` y `0/false/no/off` sin distinguir mayúsculas; cualquier otro
  valor se considera inválido y el servicio Rust falla cerrado.
- Cuando el flag está apagado:
  - Python no inserta filas de outbox;
  - `r2-archiver` no inicia ni realiza llamadas de red (sale con código 0 y
    un log estructurado `r2_archiver_disabled`);
  - no se exige ninguna variable de R2.
- Cuando el flag está encendido, son obligatorias:
  - `LIBREFACT_R2_ENDPOINT` (endpoint S3 de la cuenta R2, sin path);
  - `LIBREFACT_R2_BUCKET`;
  - `LIBREFACT_R2_ACCESS_KEY_ID`;
  - `LIBREFACT_R2_SECRET_ACCESS_KEY`;
  - `LIBREFACT_R2_PUBLIC_BASE_URL` (obligatoria con el flag activo): URL
    HTTPS pública del bucket/dominio R2 (por ejemplo
    `https://pub-xxxx.r2.dev` o `https://facturas.tudominio.com`), sin path
    final `/`; se usa para construir los links públicos de los artefactos
    archivados en la app;
  - opcionales: `LIBREFACT_R2_REGION` (default `auto`),
    `LIBREFACT_R2_PREFIX` (default `tutofact`), `LIBREFACT_R2_CONCURRENCY`
    (default `4`), `LIBREFACT_R2_POLL_INTERVAL_MS` (default `1000`),
    `LIBREFACT_R2_LEASE_SECONDS` (default `60`),
    `LIBREFACT_R2_MAX_ATTEMPTS` (default `8`),
    `LIBREFACT_R2_HEALTH_BIND` (default `127.0.0.1:9118`, sin exponer
    públicamente).
- Configuración inválida o credenciales ausentes con el flag activo hacen
  fallar el arranque de `r2-archiver` sin imprimir valores secretos.

### Modelo y persistencia (Python mínimo)

- Migración nueva `plugins/ventas/migrations/0020_fiscal_artifact_archives.py`:
  - tabla `fiscal_artifact_archives`:
    - `id VARCHAR(36) PK`;
    - `tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id)`;
    - `entity_type VARCHAR(24) NOT NULL` en
      `('FISCAL_EMISSION','CREDIT_NOTE','DEBIT_NOTE')`;
    - `entity_id VARCHAR(36) NOT NULL`;
    - `environment VARCHAR(16) NOT NULL` en `('BETA','PRODUCTION')`;
    - `issuer_ruc VARCHAR(11) NOT NULL` con check de 11 dígitos;
    - `document_type VARCHAR(2) NOT NULL` (`01`,`03`,`07`,`08`);
    - `series VARCHAR(4) NOT NULL`, `number INTEGER NOT NULL`;
    - `artifact_kind VARCHAR(4) NOT NULL` en `('PDF','XML','CDR')`;
    - `source_path TEXT NOT NULL`, `source_hash VARCHAR(64) NOT NULL`,
      `source_size BIGINT NOT NULL`;
    - `status VARCHAR(16) NOT NULL DEFAULT 'PENDING'` en
      `('PENDING','RUNNING','RETRY_WAIT','ARCHIVED','FAILED','CANCELLED')`;
    - `attempt_count INTEGER NOT NULL DEFAULT 0`,
      `max_attempts INTEGER NOT NULL DEFAULT 8`;
    - `available_at TIMESTAMPTZ NOT NULL DEFAULT now()`,
      `locked_by VARCHAR(128)`, `locked_until TIMESTAMPTZ`;
    - `bucket VARCHAR(255)`, `object_key TEXT`, `etag VARCHAR(255)`,
      `archived_size BIGINT`, `archived_at TIMESTAMPTZ`;
    - `last_error_code VARCHAR(64)`, `last_error_message TEXT`;
    - `created_at`, `updated_at TIMESTAMPTZ NOT NULL`;
    - única por `(tenant_id, entity_type, entity_id, artifact_kind)`;
    - índices de claim `(status, available_at)` y de lease
      `(locked_until)`.
  - columnas `pdf_path TEXT`, `pdf_hash VARCHAR(64)` en `fiscal_emissions`.
  - `downgrade()` revierte tabla y columnas; falla si hay filas en estados
    activos (`PENDING`, `RUNNING`, `RETRY_WAIT`) para no perder trabajo.
- Modelo SQLAlchemy `FiscalArtifactArchive` y servicio Python mínimo
  `plugins/ventas/facturacion/backend/services/artifact_archive.py`:
  - `enqueue(emission|note, kind, path, hash, size)` inserta/actualiza la fila
    en `PENDING` solo si el flag está activo; si el hash cambió (reparación)
    actualiza `source_*` y vuelve a `PENDING`.
  - `enqueue_emission_artifacts(db, emission)` registra `PDF`, `XML` y `CDR`
    existentes; `enqueue_note_artifacts(db, note)` hace lo mismo para notas de
    crédito/débito.
  - No contiene cliente S3, credenciales ni lógica de extracción de ZIP.
- Generación y persistencia del PDF de factura/boleta:
  - al quedar un `FiscalEmission` en estado final con evidencia (`ACCEPTED`,
    `ACCEPTED_WITH_OBSERVATIONS` o `REJECTED`, igual que las notas), el backend
    persiste un PDF local determinista en
    `storage/sunat/pdf/{ruc}/{doc_type}/{serie}-{numero}/{ruc}-{doc_type}-{serie}-{numero}.pdf`,
    calcula `pdf_hash` SHA-256 y actualiza `pdf_path`/`pdf_hash`.
  - La generación es un renderer backend mínimo desde el snapshot inmutable y
    el preview existente; no requiere navegador ni servicios externos.
    Si el PDF falta al momento de encolar, no se crea fila hasta que exista.
- Integración de colas en los puntos de persistencia existentes:
  - emisión: XML firmado, CDR y PDF de emisión;
  - notas de crédito/débito: XML, CDR y PDF;
  - el encolado ocurre en la misma transacción de base que persiste el
    artefacto; un fallo del encolado no revierte ni bloquea la emisión ni el
    resultado SUNAT (se registra log estructurado y se reintenta en el
    siguiente flush/backfill).
  - el borrado BETA existente (`emission_purge`) elimina o cancela las filas
    de outbox de los artefactos purgados.

### Links públicos en el modal de emisión

- `FiscalEmissionRead` agrega `public_links`:
  ```json
  {
    "pdf": "https://public-bucket/...pdf",
    "xml": "https://public-bucket/...xml",
    "cdr": "https://public-bucket/...cdr.xml"
  }
  ```
  Cada valor es `null` si el flag está apagado, el artefacto no está
  `ARCHIVED` o no tiene `object_key`. Los links se construyen en el backend
  como `{LIBREFACT_R2_PUBLIC_BASE_URL}/{object_key}` (sin doble slash, con
  segmentos de clave codificados de forma segura y sin incluir secretos ni
  firmas). Si la variable pública no está configurada, los links son `null`
  (no se rompe la lectura de emisiones).
- La lectura de emisiones (`GET /emissions`, `GET /emissions/{id}`,
  `POST /emissions/{id}/retry`, `POST /orders/{id}/emit-sunat` y
  `GET /orders/{id}/emissions`) completa `public_links` consultando
  `fiscal_artifact_archives` por `(tenant_id, entity_type='FISCAL_EMISSION',
  entity_id)` y filtrando `status='ARCHIVED'`; nunca mezcla filas de otro
  tenant.
- `EmissionDetailDialog` muestra una sección "Enlaces públicos" con los tres
  links (`PDF`, `XML firmado`, `CDR`) como anchors `target="_blank"` y
  `rel="noopener noreferrer"`; los ausentes se muestran deshabilitados como
  "No disponible". Debe verse también en facturas y boletas en estado
  `ACCEPTED`, `ACCEPTED_WITH_OBSERVATIONS` o `REJECTED` cuando existan.
- `plugins/ventas/facturacion/frontend/api.ts` extiende el tipo
  `FiscalEmission` con `public_links` y un helper puro
  `publicArtifactLinks()`/constantes para renderizar; test frontend en
  `apps/web/src/fiscal-public-links.test.ts` valida labels, hrefs, `null` y
  atributos de seguridad.

### Servicio Rust `services/r2-archiver`

- Crate binario Rust (`Cargo.toml`, `Cargo.lock`, `src/`), sin modificar
  `services/sunat-worker`:
  - usa SQLx PostgreSQL y un cliente S3 compatible con R2 (`aws-sdk-s3` con
    endpoint personalizado o cliente S3 equivalente); TLS obligatorio.
  - binario `r2-archiver` con subcomandos:
    - modo worker por defecto: reclama filas `PENDING`/`RETRY_WAIT` con
      `FOR UPDATE SKIP LOCKED`, lease renovable, concurrencia acotada y
      apagado ordenado por `SIGINT`/`SIGTERM`;
    - `backfill`: escanea emisiones y notas existentes, calcula hash/tamaño
      local y crea/actualiza filas de outbox de forma idempotente para
      artefactos presentes (XML, CDR, PDF). Respeta el flag; con flag apagado
      sale sin escribir.
  - Resolución de clave:
    - obtiene `slug` desde `tenants.id = tenant_id` en base, nunca desde
      payload/archivo;
    - normaliza `environment` (`BETA`/`PRODUCTION`) y `document_type` fiscal
      (`01`/`03`/`07`/`08`);
    - `{prefix}/{slug}/{environment}/{ruc}/{doc_type}/{series}-{number}/{pdf|xml|cdr}/{filename}`
      con `number` formateado a 8 dígitos solo en el nombre del archivo si el
      nombre local ya lo incluye; la clave debe ser determinista.
  - Validación antes de subir:
    - la ruta local se resuelve dentro de `storage/sunat/` y no admite
      traversal;
    - SHA-256 y tamaño del archivo local deben coincidir con la fila; si no,
      la fila pasa a `FAILED` con `SOURCE_HASH_MISMATCH` y no se sube;
    - `XML`: se sube tal cual con `content-type: application/xml`;
    - `PDF`: cabecera `%PDF-` válida y `content-type: application/pdf`;
    - `CDR`: se lee el ZIP local, se extrae el XML del CDR (preferentemente
      `R-*.xml`, si no el único `.xml`), se valida XML básico y se sube el XML
      extraído con `content-type: application/xml`, clave `.cdr.xml`; nunca
      se sube el ZIP ni se guarda un objeto `.zip`.
  - `PUT` idempotente con metadatos (`tenant-id`, `tenant-slug`, `issuer-ruc`,
    `document-type`, `series`, `number`, `artifact-kind`, `source-sha256`).
    Si el objeto ya existe con el mismo hash/tamaño, se considera archivado
    sin duplicar; si difiere, se sobrescribe solo cuando el hash local sea el
    esperado por la fila.
  - Errores transitorios (red, 5xx, 429, timeout) -> `RETRY_WAIT` con backoff
    exponencial y jitter, hasta `max_attempts`; luego `FAILED` con código
    saneado. Error de archivo/validación -> `FAILED` sin reintento ciego.
  - Al éxito actualiza `status='ARCHIVED'`, `bucket`, `object_key`, `etag`,
    `archived_size`, `archived_at` y limpia locks/errores.
  - Logs JSON estructurados con `archive_id`, `tenant_id`, `issuer_ruc`,
    `artifact_kind`, `object_key`, `status`; nunca credenciales, contenido de
    archivos ni URLs firmadas.
  - Healthcheck HTTP local `/ready` que valida conexión a DB y configuración
    (sin llamar a R2 por request).
- Empaquetado y operación:
  - `docker/r2-archiver/Dockerfile` multietapa Rust + runtime slim con
    `ca-certificates`;
  - servicio `r2-archiver` en `docker-compose.yml`, unido a `default` y
    `egress`, con `backend_storage:/app/storage:ro`, `depends_on: db`, y las
    variables `LIBREFACT_DATABASE_URL` y `LIBREFACT_R2_*`;
  - healthcheck y reinicio `unless-stopped`;
  - no publica puertos al host.
- Documentación:
  - `.env.example` con el flag y variables R2 comentadas;
  - `docker/README.md` con operación, permisos del token R2 (Object Read &
    Write limitado al bucket), backfill, verificación y rollback;
  - `services/r2-archiver/README.md` con variables, arquitectura y comandos.
- Tests:
  - Python: outbox con flag on/off, unicidad/idempotencia, hash cambiado,
    integración en emisión/notas, PDF de emisión, purga BETA, migración
    upgrade/downgrade.
  - Rust: resolución de claves con slug, normalización de nombres, extracción
    de CDR XML desde ZIP (y rechazo de ZIP corrupto/sin XML), validación de
    hash/tamaño/ruta, `PUT` contra doble S3/fake store, reintentos/backoff,
    lease y `SKIP LOCKED`, backfill idempotente, flag apagado sin red.
  - `docker compose config` válido con el nuevo servicio.

## OUT OF SCOPE

- Cambiar los endpoints de descarga autenticada existentes (siguen sirviendo
  desde local); las URLs públicas de R2 son enlaces directos adicionales
  mostrados en el modal.
- Links públicos en modales de notas de crédito/débito o anulaciones (solo se
  muestran en el modal de emisión de facturas/boletas en este corte).
- Presigned URLs, control de acceso por usuario a los links públicos o
  protección de scraping del bucket público; el bucket público debe
  configurarse explícitamente en Cloudflare.
- Borrado, lifecycle, versionado o retención de objetos en R2 (se documenta la
  política recomendada, no se implementa).
- Elegir bucket por tenant; se usa un bucket único con prefijo por `slug`.
- Migrar a R2 notas de venta, GRE, anulaciones u otros documentos fuera de
  `FISCAL_EMISSION`, `CREDIT_NOTE`, `DEBIT_NOTE`.
- Flag por tenant en base; el flag es global por despliegue.
- Cambiar el transporte SUNAT, el adaptador Greenter, la cola `fiscal_jobs` o
  la lógica de emisión/reconciliación.
- Escribir el nuevo integrador en Python o agregar SDK S3 al backend Python.

## CONTRACT

Precondiciones:

- El flag y la configuración R2 se leen de entorno; con flag apagado no hay
  llamadas a R2 ni filas nuevas de outbox.
- Toda fila de outbox referencia un tenant existente, una entidad fiscal
  existente y un artefacto local dentro de `storage/sunat/`.
- El slug del tenant es único y se resuelve desde la base por `tenant_id`.

Postcondiciones:

- Con flag encendido, cada artefacto PDF/XML/CDR persistido de emisiones y
  notas tiene una fila de outbox que el worker Rust lleva a `ARCHIVED` o a
  `FAILED` con error visible, sin bloquear la emisión.
- En R2 existen objetos individuales PDF, XML y CDR XML bajo
  `{prefix}/{slug}/{environment}/{ruc}/{doc_type}/{series}-{number}/{artifact}/`;
  no existe ningún objeto `.zip` generado por este flujo.
- El estado `ARCHIVED` registra bucket, clave, etag, tamaño y timestamp; el
  hash local se verificó antes de subir.
- El modal de detalle de cada emisión muestra los links públicos de PDF, XML
  firmado y CDR cuando sus artefactos están `ARCHIVED`; los links son URLs
  HTTPS construidas con `LIBREFACT_R2_PUBLIC_BASE_URL` + `object_key` y no
  revelan credenciales ni incluyen objetos `.zip`.
- `backfill` es idempotente: ejecutarlo dos veces no duplica filas ni objetos
  y no re-sube artefactos ya archivados con el mismo hash.

## INVARIANTS

```yaml
invariants:
  - La emisión, el envío SUNAT y la reconciliación existentes no cambian su resultado ni latencia por causa de R2; un R2 caído solo afecta el estado de archivado.
  - Con LIBREFACT_R2_ARCHIVE_ENABLED apagado no se crean filas de outbox ni se realiza ninguna llamada de red a R2.
  - Los archivos locales de storage/sunat siguen siendo la fuente de verdad operativa y nunca se modifican por el archivador.
  - El XML firmado y el XML del CDR subidos conservan byte a byte el contenido original (el CDR es el XML extraído del ZIP, sin reformatear).
  - Ningún objeto se sube bajo el prefijo de un tenant distinto; el slug se obtiene de tenants por tenant_id.
  - Ningún objeto subido por este flujo es un ZIP; PDF, XML y CDR XML tienen content-type y validación de firma/formato.
  - Las credenciales R2, el contenido de artefactos y las URLs firmadas nunca aparecen en logs, base de datos ni respuestas.
  - Los links públicos del modal solo apuntan a objetos ARCHIVED del mismo tenant y su construcción no requiere credenciales R2 ni bloquea la API si falta LIBREFACT_R2_PUBLIC_BASE_URL.
  - La tabla de outbox no mezcla entidades ni tenants y respeta unicidad por tenant/entidad/artefacto.
  - La migración nueva es reversible y su downgrade se ejecuta en verificación.
```

## VERIFICATION

Ejecutar exactamente, en este orden:

1. `cd /home/lucas/Proyectos/librefact && .venv/bin/ruff check plugins/ventas/facturacion plugins/ventas/migrations tests`
2. `cd /home/lucas/Proyectos/librefact && .venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_r2_archive_outbox.py plugins/ventas/facturacion/tests/test_r2_archive_integration.py plugins/ventas/facturacion/tests/test_r2_archive_migration.py -q`
3. `cd /home/lucas/Proyectos/librefact && cargo test --manifest-path services/r2-archiver/Cargo.toml --locked`
4. `cd /home/lucas/Proyectos/librefact && cargo build --release --manifest-path services/r2-archiver/Cargo.toml --locked`
5. `cd /home/lucas/Proyectos/librefact && docker compose config >/dev/null`
6. `cd /home/lucas/Proyectos/librefact/apps/web && npm test -- --run src/fiscal-public-links.test.ts`
7. `cd /home/lucas/Proyectos/librefact/apps/web && npm run build`
8. Ejecutar el downgrade y re-upgrade de la migración `0020` sobre base temporal dentro de `test_r2_archive_migration.py` (incluido en el comando 2) y verificar que falla con filas activas y luego que el segundo upgrade restaura tabla/columnas.

Los tests Rust deben usar un fake S3/HTTP local o doble de traits; no deben
llamar a Cloudflare real ni requerir credenciales reales. La prueba manual con
bucket real queda documentada como paso de despliegue, no como verificación
de este corte.

## ROLLBACK

1. Apagar `LIBREFACT_R2_ARCHIVE_ENABLED` (o retirar el servicio
   `r2-archiver` del compose) detiene nuevas subidas sin afectar la emisión.
2. Para retirar la integración: drenar/limpiar filas activas de
   `fiscal_artifact_archives`, ejecutar downgrade de la migración `0020` y
   revertir modelos, encolado Python, Dockerfile, compose, docs y tests.
3. Los objetos ya subidos a R2 se conservan intactos por defecto; su borrado
   requiere un procedimiento manual/lifecycle con el token R2. No hay replay
   fiscal: el archivado solo copia artefactos inmutables y nunca reenvía a
   SUNAT.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0092-archivar-comprobantes-cloudflare-r2-rust.md
    - A-SPECS/INDEX.md
    - plugins/ventas/migrations/0020_fiscal_artifact_archives.py
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/facturacion/backend/services/artifact_archive.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/credit_notes/service.py
    - plugins/ventas/facturacion/backend/debit_notes/service.py
    - plugins/ventas/facturacion/backend/services/emission_purge.py
    - plugins/ventas/facturacion/backend/routers/emissions.py
    - plugins/ventas/facturacion/backend/routers/orders.py
    - plugins/ventas/facturacion/backend/schemas/orders.py
    - plugins/ventas/facturacion/backend/schemas/__init__.py
    - plugins/ventas/facturacion/frontend/api.ts
    - plugins/ventas/facturacion/frontend/components/EmissionDetailDialog.tsx
    - plugins/ventas/facturacion/frontend/fiscalPublicLinks.ts
    - apps/web/src/fiscal-public-links.test.ts
    - plugins/ventas/facturacion/tests/test_r2_archive_outbox.py
    - plugins/ventas/facturacion/tests/test_r2_archive_integration.py
    - plugins/ventas/facturacion/tests/test_r2_archive_migration.py
    - services/r2-archiver/Cargo.toml
    - services/r2-archiver/Cargo.lock
    - services/r2-archiver/README.md
    - services/r2-archiver/src/**
    - services/r2-archiver/tests/**
    - docker/r2-archiver/Dockerfile
    - docker/README.md
    - docker-compose.yml
    - .env.example
  prohibited:
    - services/sunat-worker/**
    - services/greenter-adapter/**
    - vendor/systutor-core/**
    - plugins/fiscal_queue/**
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - plugins/ventas/facturacion/backend/fiscal_status.py
    - secrets/**
    - automation/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - Persistencia local de PDF de facturas/boletas y metadata de emisiones
    - Tabla de outbox y servicio Python de encolado
    - Nuevo servicio Rust r2-archiver y su contenedor
    - Docker Compose y variables de entorno
  indirect:
    - Flujo de emisión/aceptación de comprobantes y notas
    - Purga de documentos BETA
    - Volumen backend_storage compartido en solo lectura
  must_not_affect:
    - Resultado y latencia de la emisión/transporte SUNAT y reconciliación
    - Aislamiento multi-tenant y claves de storage existentes
    - Contenido byte a byte de XML firmado y CDR XML
    - Confidencialidad de credenciales y archivos fiscales
  - Contrato existente de descargas autenticadas y endpoints de emisión (solo se agrega `public_links`)
  - Servicio sunat-worker, cola fiscal_jobs y adaptador Greenter
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with:
    - A.SPEC 0029 (almacenamiento local de CDR)
    - A.SPEC 0068 (persistencia de XML firmado antes del transporte)
    - A.SPEC 0090 (multi-tenant y certificados por tenant)
  systemic_invariants:
    - La emisión fiscal sigue siendo independiente de R2.
    - Toda integración nueva se implementa en Rust; Python solo registra outbox y genera el PDF local mínimo.
    - El slug del tenant es la partición canónica en R2.
    - R2 solo recibe PDF, XML y CDR XML individuales, nunca ZIP.
  composition_checks:
    - .venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_emissions_cdr_storage.py plugins/ventas/facturacion/tests/test_credit_note_artifacts.py plugins/ventas/facturacion/tests/test_debit_note_artifacts.py plugins/ventas/facturacion/tests/test_emission_purge.py -q
    - cargo test --manifest-path services/sunat-worker/Cargo.toml --locked
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/r2-archiver/src/
    - plugins/ventas/facturacion/backend/services/artifact_archive.py
```

## Traceability

- Requirement: guardar todas las facturas en Cloudflare R2 particionadas por tenant usando el slug; almacenar PDF, XML y CDR separados (sin ZIP); mostrar links públicos de PDF, XML firmado y CDR en el modal de cada factura; integrar en Rust; congelar identidad librefact (tutofact) y estrangulamiento progresivo de Python.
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
