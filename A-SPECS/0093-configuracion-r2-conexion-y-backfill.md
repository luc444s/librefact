# A.SPEC 0093 — Probar conexión R2 y sincronizar comprobantes legacy desde Configuración

> `risk: normal` — Agrega acciones administrativas sobre el archivo externo R2
> desde la UI y una superficie HTTP interna en el servicio Rust. No modifica la
> emisión SUNAT ni sube credenciales a la app/frontend; el backfill es
> idempotente y se acota al tenant autenticado. Un fallo de estas acciones no
> debe bloquear la emisión ni exponer secretos.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La integración R2 de la A.SPEC 0092 ya archiva artefactos nuevos y permite un
backfill histórico por CLI, pero operarla depende de SSH/Docker:

- no hay forma de comprobar desde la aplicación si las credenciales y el bucket
  de Cloudflare responden;
- no hay forma de disparar la sincronización de comprobantes legacy que ya
  están en `storage/sunat/` desde la pestaña de Configuración;
- no se ve el estado de la cola (`PENDING`, `ARCHIVED`, `FAILED`, etc.) ni los
  errores para diagnosticar una configuración rota.

Un usuario con permisos fiscales necesita ver el estado, probar la conexión,
sincronizar lo pendiente de su tenant y reintentar fallidos sin depender de
comandos manuales.

## WHAT

En la pestaña **Configuración** existe una nueva pestaña **Archivo R2**
visible con `configuracion.r2_archive.read` que muestra el estado del archivo
del tenant actual y, con `configuracion.r2_archive.manage`, ofrece:

1. **Probar conexión**: ejecuta un `HEAD` autenticado al bucket R2 desde el
   servicio Rust y muestra OK/fallo, latencia y código de error saneado.
2. **Sincronizar facturas legacy**: dispara el backfill idempotente de
   artefactos presentes de facturas/boletas/notas del tenant actual y muestra
   progreso y resumen (`scanned`, `queued`, `skipped`).
3. **Reintentar fallidos**: devuelve a `PENDING` las filas `FAILED` del tenant
   actual para que el worker las vuelva a procesar.

Además, la pestaña muestra el estado de la cola del tenant, los últimos fallos
con su código/mensaje saneado y si el flag R2 está activo. Las credenciales R2
siguen viviendo únicamente en el contenedor Rust `r2-archiver`; la app Python
actúa como proxy autenticado y autorizado.

## SCOPE

### Permisos y migración del plugin Configuración

- Añadir a `plugins/configuracion/plugin.json` y
  `plugins/configuracion/backend/plugin.py`:
  - `configuracion.r2_archive.read`
  - `configuracion.r2_archive.manage`
- Nueva migración `plugins/configuracion/migrations/0011_r2_archive_permissions.py`:
  - idempotente y reversible;
  - en `upgrade`, concede ambos permisos a todos los roles `tenant_admin`
    existentes (activos o no) de todos los tenants, sin duplicar
    `role_permissions`;
  - en `downgrade`, elimina únicamente esas concesiones de `role_permissions`
    en roles `tenant_admin`.
  - Debe funcionar con los permisos ya insertados por la sincronización del
    manifiesto antes de correr la migración del plugin.
- Como `tenant_admin` recibe todos los permisos `configuracion.*` para tenants
  nuevos (política vigente de la A.SPEC 0064), los tenants creados después
  obtienen ambos permisos sin paso extra.

### Backend Python (proxy de configuración)

- Nuevo router/servicio en `plugins/configuracion/backend/` registrado desde
  `backend/plugin.py`, con prefijo
  `/api/v1/plugins/configuracion/billing/r2-archive`.
- Endpoints:
  - `GET /status` — requiere `configuracion.r2_archive.read`:
    - `enabled`: bool derivado de `LIBREFACT_R2_ARCHIVE_ENABLED` con la misma
      semántica del servicio Rust (`1/true/yes/on` y `0/false/no/off`; valor
      inválido se reporta como deshabilitado con `config_error: true`);
    - `public_base_url_configured`: bool sin exponer la URL;
    - `counts`: conteo por `status` (`pending`, `running`, `retry_wait`,
      `archived`, `failed`, `cancelled`, `total`) de
      `fiscal_artifact_archives` **filtrado por `tenant_id` del contexto**;
    - `failures`: hasta 10 filas `FAILED` del tenant ordenadas por
      `updated_at DESC` con `id`, `entity_type`, `entity_id`, `artifact_kind`,
      `document_type`, `series`, `number`, `error_code`, `error_message`,
      `updated_at`; nunca `source_path` ni secretos.
  - `POST /check` — requiere `configuracion.r2_archive.manage`:
    - si R2 está deshabilitado responde `409` con código
      `R2_ARCHIVING_DISABLED`;
    - llama al servicio Rust (`LIBREFACT_R2_CONTROL_URL`, default
      `http://r2-archiver:9118`) vía HTTP interno con timeout acotado (máx.
      10 s);
    - responde `200` con `{ok, checked_at, latency_ms, error_code, message}`;
    - si el servicio Rust no responde devuelve `503` con código
      `R2_CONTROL_UNAVAILABLE`; si responde mal, `502`
      `R2_CONTROL_INVALID_RESPONSE`;
    - nunca devuelve ni registra credenciales, endpoint S3, bucket o URLs
      firmadas.
  - `POST /backfill` — requiere `configuracion.r2_archive.manage`:
    - si R2 está deshabilitado responde `409 R2_ARCHIVING_DISABLED`;
    - envía al servicio Rust el `tenant_id` del contexto autenticado
      (nunca un tenant tomado del body/query);
    - responde `202` con `{status: "RUNNING"}` o `409
      BACKFILL_IN_PROGRESS` si ya hay uno corriendo;
    - servicio Rust caído → `503 R2_CONTROL_UNAVAILABLE`.
  - `GET /backfill/status` — requiere `configuracion.r2_archive.read`:
    - proxy de `GET /admin/backfill/status` del servicio Rust;
    - responde `{status: "IDLE"|"RUNNING"|"COMPLETED"|"FAILED",
      started_at, finished_at, summary, error_code, message}`;
    - si Rust no responde, `200` con `status: "UNAVAILABLE"` para no romper la
      carga de la pestaña (el resto de `GET /status` sigue funcionando).
  - `POST /retry-failed` — requiere `configuracion.r2_archive.manage`:
    - si R2 está deshabilitado responde `409 R2_ARCHIVING_DISABLED`;
    - actualiza únicamente filas `FAILED` del tenant actual a `PENDING`,
      `attempt_count=0`, `available_at=now()`, `locked_by=NULL`,
      `locked_until=NULL`, `last_error_code=NULL`, `last_error_message=NULL`,
      `updated_at=now()`;
    - responde `200` con `{requeued: n}`.
- Todas las respuestas usan schemas Pydantic y la autorización se aplica en la
  API (no solo en la UI).

### Servicio Rust `services/r2-archiver`

- Extender el servidor HTTP interno existente (`health.rs` o módulo nuevo de
  control) manteniendo `/live` y `/ready` sin cambios de contrato:
  - `POST /admin/check-connection`:
    - realiza `HEAD /{bucket}` firmado con SigV4 y timeout de conexión/lectura
      de hasta 5 s, usando el cliente S3 ya configurado;
    - `200` con `{ok: true, checked_at, latency_ms}` si responde 2xx;
    - `200` con `{ok: false, checked_at, latency_ms: null, error_code,
      message}` si responde 401/403/404/5xx, timeout o error de red;
    - mapea errores a códigos estables (`R2_UNAUTHORIZED`, `R2_NOT_FOUND`,
      `R2_TIMEOUT`, `R2_UNREACHABLE`, `R2_HTTP_<status>`) sin incluir
      credenciales, endpoint, bucket ni firma.
  - `POST /admin/backfill`:
    - cuerpo `{tenant_id}` validado no vacío;
    - si ya hay un backfill en curso responde `409` con código
      `BACKFILL_IN_PROGRESS`;
    - lanza en segundo plano el backfill acotado a ese `tenant_id` y responde
      `202 {status: "RUNNING"}`;
    - estado en memoria compartida (`IDLE`/`RUNNING`/`COMPLETED`/`FAILED`) con
      `started_at`, `finished_at`, `summary` y `error_code/message` saneados;
      un reinicio del proceso vuelve a `IDLE` y las filas `PENDING` siguen
      siendo procesadas por el worker.
  - `GET /admin/backfill/status`: devuelve el estado y resumen JSON descrito.
- `backfill.rs`: añadir ejecución filtrada por tenant
  (`run_backfill_for_tenant(pool, storage, max_attempts, Some(tenant_id))` o
  equivalente) que aplique `WHERE tenant_id = $1` en `fiscal_emissions`,
  `fiscal_credit_notes` y `fiscal_debit_notes`. El modo CLI `backfill` sin
  filtro conserva el comportamiento global actual.
- El bind por defecto del servidor HTTP sigue siendo `127.0.0.1:9118`; en
  Docker Compose el servicio `r2-archiver` lo expone solo en la red interna
  (`LIBREFACT_R2_HEALTH_BIND=0.0.0.0:9118`, sin `ports:` publicados) y `app`
  recibe `LIBREFACT_R2_CONTROL_URL=http://r2-archiver:9118`.
- Logs estructurados para `r2_connection_check` y `r2_manual_backfill` sin
  secretos, contenido de archivos ni URLs firmadas.

### Frontend Configuración

- Nueva pestaña **Archivo R2** en
  `plugins/configuracion/frontend/pages/ConfigurationPage.tsx`, añadida solo si
  el usuario tiene `configuracion.r2_archive.read` (los permisos actuales de la
  ruta/navegación siguen siendo los de Configuración; el backend vuelve a
  autorizar cada endpoint).
- Nuevo componente `R2ArchiveSettings.tsx` y tipos/API en
  `plugins/configuracion/frontend/`:
  - muestra aviso si R2 está deshabilitado (`enabled=false`) o configuración
    inválida;
  - tarjetas de conteo de la cola del tenant (`Pendientes`, `En proceso`,
    `Reintento`, `Archivados`, `Fallidos`);
  - estado de backfill con polling cada 2 s mientras está `RUNNING`; al
    terminar muestra `scanned/queued/skipped` y refresca contadores;
  - botón **Probar conexión** visible/activo solo con
    `configuracion.r2_archive.manage`; muestra resultado OK con latencia o
    fallo con código/mensaje saneado;
  - botón **Sincronizar facturas legacy** visible/activo solo con
    `configuracion.r2_archive.manage`; deshabilitado mientras hay backfill
    `RUNNING`;
  - botón **Reintentar fallidos** visible/activo solo con
    `configuracion.r2_archive.manage`; deshabilitado si `failed=0`; muestra
    cantidad reencolada;
  - lista de últimos fallos (código, tipo, serie/número, fecha) sin rutas
    locales;
  - errores de API mostrados con `Alert`, sin perder estado.
- Función pura de presentación/etiquetas testable desde
  `apps/web/src/r2-archive-settings.test.ts`.

### Documentación y despliegue

- `docker-compose.yml`:
  - `r2-archiver`: `LIBREFACT_R2_HEALTH_BIND: ${LIBREFACT_R2_HEALTH_BIND_DOCKER:-0.0.0.0:9118}`
    (o valor fijo `0.0.0.0:9118`) y sin `ports:`;
  - `app`: `LIBREFACT_R2_CONTROL_URL: ${LIBREFACT_R2_CONTROL_URL:-http://r2-archiver:9118}`;
  - mantener `app` y `r2-archiver` en la red `default` interna.
- `.env.example`: documentar `LIBREFACT_R2_CONTROL_URL` solo si se sobrescribe
  y aclarar que el binding del contenedor debe ser accesible en la red interna.
- `docker/README.md`: actualizar la sección R2 con la pestaña Configuración,
  los botones, la diferencia entre backfill por tenant desde UI y backfill
  global por CLI, y que reiniciar el servicio pierde el estado en memoria del
  último backfill pero no las filas de outbox.

## OUT OF SCOPE

- Cambiar la emisión SUNAT, la generación de PDF/XML/CDR o la lógica de subida
  del worker (`pipeline`, `queue`, claves, leases).
- Guardar credenciales R2 en la base de datos o editarlas desde la UI.
- Eliminar objetos de R2, cambiar lifecycle del bucket o descargar artefactos.
- Reintentar automáticamente fallos permanentes ni distinguir causa en el
  reintento manual.
- Historial persistente de checks/backfills entre reinicios o auditoría nueva
  distinta de logs estructurados.
- Backfill global disparado desde la UI o acceso cross-tenant.

## CONTRACT

Precondiciones:

- `configuracion` habilitado y migración `0011` aplicada.
- Para acciones efectivas, `LIBREFACT_R2_ARCHIVE_ENABLED=true` y R2 configurado
  correctamente en `r2-archiver`; `app` conoce `LIBREFACT_R2_CONTROL_URL`.
- El actor está autenticado en un tenant y la API valida
  `configuracion.r2_archive.read` o `.manage` según la operación.

Postcondiciones:

- `GET /status` devuelve conteos únicamente del tenant del actor y fallos
  saneados; con flag apagado responde `200` con `enabled=false` y conteos
  reales de la tabla (o cero si está vacía).
- `POST /check` devuelve un resultado de conectividad real al bucket emitido
  por Rust, sin secretos ni endpoint/bucket en la respuesta.
- `POST /backfill` encola únicamente artefactos locales del tenant del actor,
  de forma idempotente, y su progreso es consultable hasta `COMPLETED` o
  `FAILED`.
- `POST /retry-failed` solo modifica filas `FAILED` del tenant del actor.
- Un segundo `POST /backfill` concurrente no crea dos ejecuciones simultáneas.
- Con flag apagado, `check`, `backfill` y `retry-failed` responden `409` y no
  realizan llamadas de red ni escrituras.

## INVARIANTS

```yaml
invariants:
  - La emisión SUNAT y los endpoints existentes de emisiones/notas conservan su contrato y no dependen de las acciones administrativas R2.
  - Fallos, timeouts o indisponibilidad de `r2-archiver` nunca bloquean la emisión ni el resto de la pestaña Configuración.
  - Ningún endpoint, log, respuesta o UI expone `LIBREFACT_R2_ACCESS_KEY_ID`, `LIBREFACT_R2_SECRET_ACCESS_KEY`, `LIBREFACT_R2_ENDPOINT`, bucket, URLs firmadas ni rutas locales `source_path`.
  - Aislamiento estricto por tenant: status, fallos, backfill y retry-failed solo operan sobre filas del `tenant_id` del contexto; el tenant nunca se toma de body/query del cliente.
  - Las rutas backend exigen permisos: read para status/backfill-status y manage para check/backfill/retry-failed; sin permiso responden 401/403 aunque la UI se haya manipulado.
  - El backfill sigue siendo idempotente: no duplica filas por la clave única ni re-sube objetos cuyo hash coincide; no reenvía documentos a SUNAT.
  - `/live` y `/ready` conservan su comportamiento; el servidor de control no se publica al host desde Compose.
  - Con el flag R2 apagado no hay llamadas de red a R2 desde la app ni desde el worker y las acciones responden 409.
  - La tabla `fiscal_artifact_archives` y el worker existente conservan su esquema y semántica de estados/leases.
```

## VERIFICATION

```bash
# Backend Python: endpoints, permisos, aislamiento, flag apagado y migración
pytest plugins/configuracion/tests/test_r2_archive_api.py \
       plugins/configuracion/tests/test_r2_archive_migration.py -q
./.venv/bin/ruff check plugins/configuracion

# Rust: check-connection, control server, backfill filtrado por tenant
cargo test --manifest-path services/r2-archiver/Cargo.toml --locked

# Frontend: tab condicionada por permisos, botones, estados y polling
cd apps/web && npx vitest run src/r2-archive-settings.test.ts
cd apps/web && npx tsc --noEmit

# Composición Docker
docker compose config
# Manual con stack levantado y R2 activo:
#   abrir Configuración > Archivo R2
#   Probar conexión -> ok=true,latency_ms
#   Sincronizar facturas legacy -> status RUNNING y luego COMPLETED con summary
#   Verificar en BD filas ARCHIVED del tenant actual y que no cambian filas de otro tenant
docker compose logs --tail=100 r2-archiver app
```

## ROLLBACK

- Revertir el commit reintroduce la UI/API anterior; la migración `0011` se
  revierte con el downgrade del plugin `configuracion` (elimina las concesiones
  de los dos permisos en roles `tenant_admin`).
- Los cambios del servidor HTTP interno y el filtro por tenant del backfill son
  aditivos: apagar `LIBREFACT_R2_ARCHIVE_ENABLED=false` o retirar el servicio
  `r2-archiver` deja la app operativa sin archivo R2 y las acciones UI
  devuelven 409/503 saneado.
- No hay borrado de objetos en R2 ni migración de datos de negocio; las filas
  de outbox existentes se conservan.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/configuracion/plugin.json
    - plugins/configuracion/backend/plugin.py
    - plugins/configuracion/backend/router.py
    - plugins/configuracion/backend/r2_archive_router.py
    - plugins/configuracion/backend/r2_archive_schemas.py
    - plugins/configuracion/backend/r2_archive_client.py
    - plugins/configuracion/backend/r2_archive_services.py
    - plugins/configuracion/migrations/0011_r2_archive_permissions.py
    - plugins/configuracion/frontend/pages/ConfigurationPage.tsx
    - plugins/configuracion/frontend/components/R2ArchiveSettings.tsx
    - plugins/configuracion/frontend/api.ts
    - plugins/configuracion/frontend/types.ts
    - plugins/configuracion/tests/test_r2_archive_api.py
    - plugins/configuracion/tests/test_r2_archive_migration.py
    - apps/web/src/r2-archive-settings.test.ts
    - services/r2-archiver/src/control.rs
    - services/r2-archiver/src/health.rs
    - services/r2-archiver/src/lib.rs
    - services/r2-archiver/src/main.rs
    - services/r2-archiver/src/s3.rs
    - services/r2-archiver/src/backfill.rs
    - services/r2-archiver/src/config.rs
    - services/r2-archiver/src/worker.rs
    - services/r2-archiver/tests/archiver_integration.rs
    - services/r2-archiver/tests/control_api.rs
    - docker-compose.yml
    - .env.example
    - docker/README.md
    - A-SPECS/INDEX.md
  prohibited:
    - services/r2-archiver/src/pipeline.rs
    - services/r2-archiver/src/queue.rs
    - services/r2-archiver/src/key.rs
    - services/r2-archiver/src/storage.rs
    - plugins/ventas/facturacion/frontend/components/EmissionDetailDialog.tsx
    - vendor/systutor-core/src/systutor/api/v1/core/services/tenants.py
    - secrets/
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - plugins/configuracion (permisos, backend proxy, UI de configuración)
    - services/r2-archiver (servidor HTTP interno y backfill)
    - docker-compose.yml (red interna y variables de control)
  indirect:
    - plugins/ventas/facturacion/backend/services/artifact_archive.py (tabla outbox leída/actualizada)
    - apps/web (build del frontend y test de presentación)
  must_not_affect:
    - emisión SUNAT y endpoints de emisiones/notas
    - worker de archivado existente (pipeline, claves, leases, reintentos)
    - links públicos del modal de emisión
    - aislamiento multi-tenant
    - secretos R2 y healthchecks existentes
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0092
  must_compose_with:
    - 0092
  systemic_invariants:
    - Las acciones administrativas R2 reutilizan el outbox y el worker de la A.SPEC 0092 sin duplicar lógica de subida.
    - El filtro por tenant del backfill coincide con la clave de tenant usada por la tabla fiscal_artifact_archives.
  composition_checks:
    - Emitir una factura de prueba con R2 activo, luego ejecutar Sincronizar facturas legacy y verificar que no duplica filas ni objetos.
    - Ejecutar POST /check con credenciales válidas e inválidas y confirmar que no se filtran secretos en respuesta ni logs.
    - Confirmar con dos tenants que status/fallos/backfill/retry-failed no cruzan datos ni encolan artefactos ajenos.
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/configuracion/backend/r2_archive_*.py
    - plugins/configuracion/frontend/components/R2ArchiveSettings.tsx
    - services/r2-archiver/src/control.rs
```

## Traceability

- Requirement: botón con permisos para comprobar conexión a Cloudflare R2 en Configuración; botón para sincronizar facturas legacy del servidor; estado/resumen de la cola y reintento de fallidos como valor adicional.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit:
- Deployment:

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
