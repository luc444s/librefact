# A.SPEC 0094 — Consulta pública de comprobantes por RUC con visor PDF y descargas

> `risk: high` — Expone un endpoint público sin autenticación que consulta
> comprobantes fiscales de producción y devuelve enlaces públicos a PDF, XML y
> CDR archivados en R2. Un fallo podría filtrar comprobantes de otro ambiente o
> en estado no válido, permitir enumeración arbitraria o romper el emisor.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Los comprobantes fiscales ya se archivan en R2 con enlaces públicos opacos
`/d/{token}`, pero no existe una página pública para que un contribuyente o
cliente busque una factura/boleta por sus datos fiscales y la visualice o
descargue sin iniciar sesión en el ERP.

Hoy consultar un comprobante exige entrar a la aplicación autenticada o conocer
el enlace opaco exacto. Se necesita una URL pública
`facturacion.systutor.com/{ruc}` que abra un buscador de comprobantes, consulte
de forma rápida por RUC del emisor, tipo, serie, número y total, muestre el PDF
en un modal y ofrezca botones de descarga de CDR, XML y PDF.

## WHAT

Existe una página pública en la ruta `/{ruc}` (por ejemplo
`https://facturacion.systutor.com/20608856197`) con el título **Buscar
comprobante** y los campos **RUC del emisor** (prellenado desde la URL), **Tipo
de comprobante**, **Serie**, **Número** y **Total**, más un botón **Buscar**.

Al encontrar un comprobante de producción aceptado cuyos artefactos están
archivados, la página abre un modal con el PDF embebido y, debajo de todo, los
botones de descarga de PDF, XML y CDR. Si no existe o los datos no coinciden
(incluido el total), muestra un mensaje uniforme de "Comprobante no encontrado".

La consulta la sirve un servicio Rust nuevo `services/fiscal-public-api`
conectado en solo lectura a PostgreSQL, con índices y columnas desnormalizadas
mínimas en `fiscal_emissions` para que la búsqueda sea exacta y rápida.

## SCOPE

### Migración y persistencia mínima (Python)

- Nueva migración `plugins/ventas/migrations/0022_public_fiscal_lookup.py`:
  - `upgrade`:
    - agrega a `fiscal_emissions` las columnas `issuer_ruc VARCHAR(11)` y
      `total_amount NUMERIC(14, 2)` (nullable para no romper filas legacy);
    - backfill desde `request_payload` JSON de las filas existentes
      (`issuer.ruc` y `totals.total`), tolerando payloads nulos, inválidos o
      incompletos sin abortar la migración;
    - crea índices:
      - `ix_fiscal_emissions_public_lookup` sobre
        `fiscal_emissions (issuer_ruc, document_series, document_number)`;
      - `ix_fiscal_artifact_archives_public_lookup` sobre
        `fiscal_artifact_archives (tenant_id, entity_type, entity_id, artifact_kind)`
        con `WHERE status = 'ARCHIVED'`;
      - `ix_fiscal_credit_notes_public_lookup` sobre
        `fiscal_credit_notes (issuer_ruc, series, number)`;
      - `ix_fiscal_debit_notes_public_lookup` sobre
        `fiscal_debit_notes (issuer_ruc, series, number)`.
  - `downgrade`: elimina los cuatro índices y las dos columnas de forma
    reversible.
- Modelo `FiscalEmission` agrega `issuer_ruc: str | None` y
  `total_amount: Decimal | None`.
- Al crear una emisión en `plugins/ventas/facturacion/backend/services/emissions.py`
  se pueblan `issuer_ruc` y `total_amount` desde el mismo `payload` con el que
  se construye `request_payload`. Si faltan o son inválidos se guarda `None` y
  la emisión continúa igual que antes.

### Servicio Rust `services/fiscal-public-api`

- Crate binario Rust async-first (`Cargo.toml`, `Cargo.lock`, `src/`), usando
  `axum`, `sqlx` PostgreSQL, `serde`, `tokio`, `tracing`; sin escribir en base
  de datos.
- Configuración por entorno:
  - `LIBREFACT_DATABASE_URL` (o fallback `DATABASE_URL`), obligatoria;
  - `LIBREFACT_R2_PUBLIC_BASE_URL`, obligatoria, HTTPS, sin `/` final; se usa
    para construir `{base}/d/{public_token}`;
  - `LIBREFACT_FISCAL_PUBLIC_BIND` (default `127.0.0.1:9119`).
  - Fail-closed si falta configuración obligatoria; los logs nunca imprimen la
    URL de base de datos ni credenciales.
- Endpoints:
  - `GET /live` → `200`.
  - `GET /ready` → comprueba `SELECT 1` en PostgreSQL; `200` o `503`.
  - `GET /api/v1/public/fiscal/search` con query:
    - `ruc` obligatorio: exactamente 11 dígitos numéricos;
    - `tipo` obligatorio: uno de `01`, `03`, `07`, `08`;
    - `serie` obligatorio: 4 caracteres alfanuméricos, se normaliza a
      mayúsculas;
    - `numero` obligatorio: entero positivo de hasta 8 dígitos;
    - `total` obligatorio: decimal positivo con hasta 2 decimales (se compara
      en centavos contra `total_amount`/`total`, sin flotantes).
  - Validación inválida → `400` JSON
    `{ "code": "INVALID_QUERY", "message": "..." }` sin consultar la base.
  - Búsqueda exacta:
    - tipos `01`/`03` buscan en `fiscal_emissions` con
      `document_type` `'FACTURA'`/`'BOLETA'`, `environment = 'PRODUCTION'`,
      estado `ACCEPTED` o `ACCEPTED_WITH_OBSERVATIONS`, RUC/serie/número/total
      exactos y un artefacto `PDF` `ARCHIVED` del mismo tenant/entidad;
    - tipos `07`/`08` buscan en `fiscal_credit_notes`/`fiscal_debit_notes` con
      `environment = 'PRODUCTION'`, `tax_status` en
      `ACCEPTED`/`ACCEPTED_WITH_OBSERVATIONS`, RUC/serie/número/total exactos y
      un artefacto `PDF` `ARCHIVED` del mismo tenant/entidad;
    - nunca devuelve borradores, pendientes, rechazados, BETA ni filas sin PDF
      archivado;
    - una sola fila como máximo.
  - Éxito → `200` JSON:
    ```json
    {
      "document_type": "01",
      "document_type_label": "Factura",
      "series": "F001",
      "number": 123,
      "total": "118.00",
      "pdf_url": "https://fiscal.systutor.com/d/<token32hex>",
      "xml_url": "https://fiscal.systutor.com/d/<token32hex>",
      "cdr_url": "https://fiscal.systutor.com/d/<token32hex>"
    }
    ```
    `xml_url` y `cdr_url` son `null` si esos artefactos no están `ARCHIVED`;
    `pdf_url` siempre existe en una respuesta `200`. Las URLs solo se construyen
    con tokens de 32 hexadecimales y la base HTTPS configurada; nunca se exponen
    `tenant_id`, `entity_id`, `source_path`, claves internas de R2 ni datos de
    otro tenant.
  - No encontrado → `404` JSON
    `{ "code": "DOCUMENT_NOT_FOUND", "message": "Comprobante no encontrado" }`
    sin distinguir el motivo.
  - Error de base → `503` JSON
    `{ "code": "SERVICE_UNAVAILABLE", "message": "Servicio no disponible" }`
    sin detalles internos.
  - Respuestas con `Cache-Control: no-store`.
- Tests Rust: validación de parámetros, construcción segura de URLs, y
  contrato HTTP con un repositorio falso (éxito 200 con tres links, links
  nulos, 404, 400 y 503) sin requerir PostgreSQL real.

### Frontend público

- Ruta pública `/{ruc}` fuera de `/app`, sin autenticación, agregada en
  `apps/web/src/app/router.tsx`. No debe interferir con `/`, `/login` ni `/app`.
- Nuevo componente `apps/web/src/features/public/FiscalLookupPage.tsx` y
  helpers puros en `apps/web/src/features/public/fiscalLookup.ts`:
  - diseño independiente del tema autenticado (colores neutros explícitos),
    responsive y accesible;
  - título **Buscar comprobante**;
  - campos etiquetados exactamente: **RUC del emisor**, **Tipo de comprobante**,
    **Serie**, **Número**, **Total**;
  - RUC prellenado desde el parámetro `{ruc}` de la URL; si la URL no tiene un
    RUC de 11 dígitos se muestra validación clara;
  - select de tipo con opciones `01` Factura, `03` Boleta, `07` Nota de
    crédito, `08` Nota de débito; serie en mayúsculas; número y total
    numéricos;
  - botón **Buscar** que llama a
    `GET /api/v1/public/fiscal/search` con los parámetros indicados y estado
    de carga/errror;
  - validación cliente alineada con el backend antes de llamar a la API;
  - al recibir `200`, abre un modal con el PDF embebido (`iframe` o `embed`
    con `title`) y debajo del todo los botones **Descargar PDF**,
    **Descargar XML** y **Descargar CDR**; los ausentes se muestran
    deshabilitados como "No disponible"; los links usan
    `target="_blank"` y `rel="noopener noreferrer"`;
  - `404` muestra "Comprobante no encontrado"; otros errores muestran mensaje
    genérico sin romper la página.
- Test frontend `apps/web/src/fiscal-lookup.test.ts` para validación,
  construcción de query y presentación/seguridad de links.

### Despliegue y documentación

- `docker/fiscal-public-api/Dockerfile` multietapa Rust + runtime slim con
  `ca-certificates` y `curl`.
- `docker-compose.yml`: servicio `fiscal-public-api` en la red `default`
  (sin `egress` ni puertos publicados), `depends_on db`, variables de base y
  `LIBREFACT_R2_PUBLIC_BASE_URL`, bind `0.0.0.0:9119`, healthcheck `/ready`.
  `app` puede alcanzarlo por DNS interno del compose sin bloquear su arranque
  si el servicio falla.
- `docker/app/nginx.conf`: `location ^~ /api/v1/public/fiscal/` proxea al
  servicio Rust interno resolviendo DNS de Docker de forma dinámica, con
  timeouts acotados y sin alterar las rutas `/api/` existentes.
- `apps/web/vite.config.ts`: proxy de desarrollo para
  `/api/v1/public/fiscal` hacia `http://127.0.0.1:9119` (configurable por
  `VITE_FISCAL_PUBLIC_API_TARGET`) antes del proxy `/api`.
- `.env.example` y `docker/README.md` documentan variables, operación,
  despliegue de `fiscal-public-api` y rollback.

## OUT OF SCOPE

- Login, permisos o sesiones en la página pública.
- Búsqueda por cliente, fechas, razón social, listados paginados o descarga de
  ZIP del CDR.
- Exponer comprobantes BETA, pendientes, rechazados o sin autorización SUNAT.
- Generar PDFs o subir artefactos a R2; se consumen enlaces ya `ARCHIVED`.
- Cambiar `r2-archiver`, `sunat-worker`, `greenter-adapter` o la lógica de
  emisión SUNAT.
- Servir directamente binarios desde PostgreSQL o desde `storage/sunat`.
- RUC distinto al de la ruta para préstamo de comprobantes entre emisores.

## CONTRACT

Precondiciones:

- Migración `0022` aplicada y columnas backfilleadas para emisiones nuevas.
- `LIBREFACT_R2_PUBLIC_BASE_URL` configurada con la URL pública HTTPS de los
  objetos archivados en R2.
- Existen filas `ARCHIVED` de `PDF` (y opcionalmente `XML`/`CDR`) en
  `fiscal_artifact_archives` para el comprobante.

Postcondiciones:

- `GET /api/v1/public/fiscal/search` con los cinco campos exactos devuelve solo
  un comprobante de producción aceptado y sus URLs públicas opacas.
- Un total incorrecto o cualquier campo distinto devuelve `404` uniforme.
- La página `/{ruc}` abre sin autenticación, muestra el buscador, y ante un
  resultado abre el modal con PDF y los tres botones de descarga debajo.
- La búsqueda usa índices/columnas desnormalizadas y no requiere escanear
  `request_payload` en tiempo de consulta.

## INVARIANTS

```yaml
invariants:
  - La emisión SUNAT, reconciliación, generación de PDF y archivado R2 conservan su comportamiento y contrato; un fallo de la consulta pública nunca los bloquea.
  - La consulta pública solo devuelve documentos environment=PRODUCTION con estado fiscal aceptado (ACCEPTED o ACCEPTED_WITH_OBSERVATIONS) y con PDF ARCHIVED.
  - La consulta exige coincidencia exacta de RUC, tipo, serie, número y total; no permite listar ni enumerar resultados.
  - La respuesta y los logs nunca exponen tenant_id, entity_id, rutas locales, credenciales de base, configuración S3/R2, claves internas ni datos de otro tenant.
  - Las URLs de artefactos solo se construyen con LIBREFACT_R2_PUBLIC_BASE_URL HTTPS y tokens de 32 hexadecimales; no se inventan URLs para artefactos no ARCHIVED.
  - La página pública no requiere ni altera la sesión autenticada existente; las rutas /, /login y /app mantienen su comportamiento.
  - La migración 0022 es reversible y su downgrade elimina solo columnas e índices propios sin tocar datos fiscales existentes.
  - Los cambios de emisión para poblar issuer_ruc/total_amount son aditivos y toleran payloads incompletos sin cambiar el resultado de la emisión.
  - El proxy nginx de la consulta pública no altera el enrutamiento ni los timeouts de /api existentes.
```

## VERIFICATION

Ejecutar exactamente, en este orden:

1. `cd /home/lucas/Proyectos/librefact && .venv/bin/ruff check plugins/ventas/migrations/0022_public_fiscal_lookup.py plugins/ventas/facturacion/backend/models.py plugins/ventas/facturacion/backend/services/emissions.py plugins/ventas/facturacion/tests/test_public_fiscal_lookup_migration.py`
2. `cd /home/lucas/Proyectos/librefact && .venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_public_fiscal_lookup_migration.py plugins/ventas/facturacion/tests/test_r2_archive_outbox.py -q`
3. `cd /home/lucas/Proyectos/librefact && cargo test --manifest-path services/fiscal-public-api/Cargo.toml --locked`
4. `cd /home/lucas/Proyectos/librefact && cargo build --release --manifest-path services/fiscal-public-api/Cargo.toml --locked`
5. `cd /home/lucas/Proyectos/librefact && docker compose config >/dev/null`
6. `cd /home/lucas/Proyectos/librefact/apps/web && npm test -- --run src/fiscal-lookup.test.ts`
7. `cd /home/lucas/Proyectos/librefact/apps/web && npm run build`
8. El test de migración debe ejecutar upgrade, insertar emisiones con payload válido/inválido, verificar backfill e índices, ejecutar downgrade y re-upgrade sobre PostgreSQL temporal; incluido en el comando 2.

## ROLLBACK

1. Retirar la ruta pública de nginx y el servicio `fiscal-public-api` de Compose
   detiene inmediatamente la exposición pública sin afectar la emisión.
2. Ejecutar el downgrade de la migración `0022` elimina columnas e índices de
   consulta; no borra emisiones, notas ni artefactos.
3. Revertir el commit retira la ruta `/{ruc}`, el componente público, el
   servicio Rust y la documentación. Los objetos R2 archivados se conservan.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0094-consulta-publica-comprobantes-ruc.md
    - A-SPECS/INDEX.md
    - plugins/ventas/migrations/0022_public_fiscal_lookup.py
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/tests/test_public_fiscal_lookup_migration.py
    - services/fiscal-public-api/Cargo.toml
    - services/fiscal-public-api/Cargo.lock
    - services/fiscal-public-api/README.md
    - services/fiscal-public-api/src/**
    - services/fiscal-public-api/tests/**
    - docker/fiscal-public-api/Dockerfile
    - docker/app/nginx.conf
    - docker-compose.yml
    - docker/README.md
    - .env.example
    - apps/web/src/features/public/FiscalLookupPage.tsx
    - apps/web/src/features/public/fiscalLookup.ts
    - apps/web/src/fiscal-lookup.test.ts
    - apps/web/src/app/router.tsx
    - apps/web/vite.config.ts
  prohibited:
    - services/r2-archiver/**
    - services/sunat-worker/**
    - services/greenter-adapter/**
    - plugins/fiscal_queue/**
    - plugins/fiscal_annulments/**
    - plugins/ventas/facturacion/frontend/**
    - plugins/ventas/facturacion/backend/routers/**
    - plugins/ventas/facturacion/backend/services/artifact_archive.py
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - vendor/systutor-core/**
    - vendor/systutor-shell/**
    - secrets/**
    - automation/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - Nueva ruta pública /{ruc} en SPA
    - Nuevo servicio Rust fiscal-public-api y proxy nginx
    - Columnas/índices de búsqueda en fiscal_emissions y migración 0022
    - Poblado mínimo de issuer_ruc/total_amount al crear emisiones
  indirect:
    - Docker Compose, Dockerfile app/nginx y proxy Vite de desarrollo
    - Documentación operativa y .env.example
  must_not_affect:
    - Emisión SUNAT, reconciliación y persistencia de artefactos existentes
    - Servicio r2-archiver, sunat-worker y greenter-adapter
    - Autenticación, rutas /login y /app, y shell autenticado
    - Aislamiento multi-tenant y contrato de endpoints autenticados
    - Enrutamiento y timeouts existentes de /api en nginx y Vite
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0092
  must_compose_with:
    - 0092
  systemic_invariants:
    - La consulta pública reutiliza los tokens públicos opacos y estados ARCHIVED definidos por 0092/0021; no crea un segundo mecanismo de publicación.
    - El backend nuevo de consulta pública se implementa en Rust y no agrega lógica de negocio nueva al backend Python.
  composition_checks:
    - Verificar que las URLs devueltas por fiscal-public-api usan exactamente {LIBREFACT_R2_PUBLIC_BASE_URL}/d/{public_token}.
    - Verificar que un comprobante con artefacto PENDING (no ARCHIVED) no aparece en la búsqueda pública.
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/fiscal-public-api/src/
    - apps/web/src/features/public/
    - plugins/ventas/migrations/0022_public_fiscal_lookup.py
```

## Traceability

- Requirement: página pública facturacion.systutor.com/{ruc} con búsqueda rápida de comprobantes por RUC del emisor, tipo, serie, número y total; modal con PDF y botones de descarga CDR, XML y PDF; backend nuevo en Rust.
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
