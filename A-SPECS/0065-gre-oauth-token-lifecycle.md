# A.SPEC 0065 — Ciclo de vida completo del OAuth2 de SUNAT para GRE

> `risk: high` — toca autenticación fiscal, caché de tokens, credenciales
> cifradas, reintentos de emisión y configuración del ERP. Un error puede
> reutilizar un token de otro tenant, emitir una guía duplicada o filtrar
> secretos. Requiere aprobación humana para producción.
>
> `owner: Lucas (solicitante)` — `approver: Lucas (solicitante)`, con la
> restricción explícita de que **no se autoriza ninguna emisión real contra
> SUNAT producción** dentro de este corte.

## WHY

La emisión GRE ya funciona contra el sandbox (0059/0061/0062), pero el OAuth2
está incompleto para operar de verdad:

- `GreDespatchTransport` y `GreDespatchStatus` crean un `InMemoryStore` nuevo en
  cada petición; cada emisión y cada consulta de ticket piden un token distinto
  a SUNAT. No hay caché entre peticiones, entre workers ni entre reinicios.
- El `preflight` es local: comprueba que existan certificado, usuario SOL y
  `client_id`/`client_secret` descifrables, pero **no valida las credenciales
  contra SUNAT**. Un secreto inválido solo se descubre al emitir.
- No existe refresh ni reintento ante `401`; un token vencido a mitad de un
  envío produce un error genérico.
- `GreSender` vuelve a comprimir el XML internamente, por lo que un reintento no
  puede garantizar el mismo ZIP que el primer intento.
- Los errores `400`, `401`, `403`, `429`, `5xx` y los fallos de conectividad se
  colapsan en `TRANSPORT_ERROR`, sin distinguir rechazo definitivo, rate limit
  o respuesta ambigua.
- No hay superficie en la configuración del ERP para cargar y validar las
  credenciales OAuth de GRE.

El ciclo de ejecución real del adaptador se verificó así: `start.sh` levanta
`php -S 0.0.0.0:8099 router.php` (un solo proceso, peticiones secuenciales), pero
el mismo código puede correr bajo PHP-FPM o varios workers. Por tanto la caché
en memoria del proceso **no es una estrategia válida**: se usa una caché en
disco, cifrada, con lock de archivo para single-flight entre procesos.

## WHAT

Implementar el ciclo de vida completo del token OAuth2 de SUNAT para GRE,
separando cuatro responsabilidades:

1. **UBL/firma**: sin cambios; el XML firmado se produce antes de autenticar.
2. **OAuth**: `GreTokenProvider` obtiene, cachea, invalida y refresca tokens.
3. **Transporte HTTP**: `GreCpeTransport` envía el ZIP ya construido y mapea
   errores HTTP/conectividad.
4. **Orquestación**: `GreDespatchTransport` firma, comprime, envía, reintenta una
   sola vez ante `401` con el **mismo XML, ZIP y correlativo**, y reconcilia
   respuestas ambiguas.

La verdad nueva y falsable es: **dos peticiones consecutivas para la misma
identidad fiscal usan el mismo token cacheado, un cambio de credenciales lo
invalida, y un `401` provoca exactamente una reautenticación y un reintento con
el mismo artefacto, sin consumir un nuevo correlativo.**

## SCOPE

### 1. Caché de tokens aislada y persistente

- Nuevo módulo `services/greenter-adapter/src/GreAuth/` con:
  - `GreTokenProvider` (orquestador de token, verify e invalidación).
  - `GreTokenStore` (interfaz) + `EncryptedFileTokenStore` (implementación).
  - `GreTokenFetcher` (interfaz) + `SunatTokenFetcher` (implementación con
    `Greenter\Sunat\GRE\Api\AuthApi`).
  - `GreAuthException` con códigos estables.
- Clave de caché: `sha256(tenant_id | ruc | environment | credential_version)`.
  - `tenant_id` llega desde el header `X-Librefact-Tenant` (lo envía el plugin
    Python) o desde `payload.tenant_id`; si falta, se usa `-`.
  - `credential_version` es un valor opaco generado en cada `PUT` de
    credenciales. Se guarda dentro del sobre cifrado de `GreCredentialStore`.
    Archivos viejos sin versión derivan una versión estable de `updated_at`.
- La caché se guarda fuera de `vendor/`, por defecto en
  `secrets/gre/tokens/{tenant}/{ruc}/{environment}/`, con directorios `0700` y
  archivos `0600`. Se puede sobreescribir con `LIBREFACT_GRE_TOKEN_CACHE`
  (ruta absoluta, fuera del repositorio, igual que la regla de
  `GreCredentialStore`).
- El token se cifra con `sodium_crypto_secretbox` usando
  `LIBREFACT_GRE_TOKEN_KEY` o, si no existe, `LIBREFACT_GRE_SECRET_KEY`
  (32 bytes en base64). Si la clave no es válida, se falla cerrado con
  `TOKEN_CACHE_UNAVAILABLE`; nunca se escribe un token en claro.
- La expiración real se toma de `expires_in` devuelto por SUNAT:
  `expires_at = now + expires_in - margen`. El margen es configurable con
  `LIBREFACT_GRE_TOKEN_EXPIRY_MARGIN` (segundos, por defecto `300`). Si el
  margen es mayor o igual que `expires_in`, se usa `max(1, expires_in / 2)`.
- El reloj es inyectable para pruebas (`?callable $clock`).

### 2. Single-flight real entre procesos

- Antes de pedir un token se adquiere un lock `flock(LOCK_EX)` sobre
  `{identity}.lock`.
- Si otro proceso ya lo tiene, se espera hasta
  `LIBREFACT_GRE_TOKEN_LOCK_TIMEOUT_MS` (por defecto `10000`); al adquirirlo se
  relee la caché. Si ya hay token válido, no se llama a SUNAT.
- Al vencer el timeout se devuelve `TOKEN_LOCK_TIMEOUT`. No se bloquea la
  emisión indefinidamente.
- Al terminar (éxito o error) se libera el lock. El lock también es `0600`.

### 3. Verificación real de credenciales

- Nuevo endpoint en el adaptador:
  `POST /gre-credentials/{ruc}/{environment}/verify`.
- Fuerza una obtención fresca del token (ignora la caché, pero usa el mismo
  lock y guarda el resultado), validando `client_id`, `client_secret`, usuario
  SOL y clave SOL directamente contra SUNAT.
- Respuesta `200` con `{status: "READY"|"NOT_READY", code, environment, ruc,
  expires_at?}`. Nunca devuelve token, `client_id`, `client_secret` ni claves
  SOL.
- El `preflight` existente se mantiene local, rápido y sin llamadas externas.
- El plugin Python expone `POST /billing/gre-credentials/{environment}/verify`
  (permiso `configuracion.gre_credentials.manage`), resuelve el RUC desde el
  certificado del tenant y traduce códigos estables a HTTP 400/502 según
  corresponda, sin filtrar secretos.

### 4. Invalidación automática

- `PUT` y `DELETE` de credenciales invalidan la caché de esa identidad
  (tenant/RUC/entorno) en el adaptador.
- Importar o eliminar un certificado invalida todos los tokens del RUC, porque
  el usuario/clave SOL pueden haber cambiado.
- La rotación de credenciales cambia `credential_version`, por lo que una caché
  vieja queda inalcanzable aunque la invalidación explícita fallara.

### 5. Reintento `401` y preservación de artefactos

- `GreDespatchTransport` construye el XML, lo firma, lo valida (31) y lo
  comprime **una sola vez**.
- El envío se hace con `CpeApiInterface::enviarCpe` usando el ZIP ya construido;
  no se vuelve a comprimir para reintentar.
- Ante `401`:
  1. se invalida el token de la identidad;
  2. se pide un token nuevo;
  3. se reconstruye el cliente `CpeApi` (nunca se reutiliza el token viejo);
  4. se reenvía **el mismo `$filename`, `$signedXml` y `$zip`**;
  5. si el segundo intento falla, se propaga el error mapeado.
- El transporte no reserva correlativos; el reintento no puede consumir uno
  nuevo. Los tests deben demostrar que no hay segunda reserva ni segunda
  compresión/alteración del ZIP.

### 6. Manejo explícito de errores

Mapeo mínimo, con códigos estables y sin secretos:

| Situación | Código | `transport_status` | `tax_status` | `ambiguous` |
|---|---|---|---|---|
| `400` de CPE | código SUNAT si existe, si no `SUNAT_REJECTED` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `401` persistente tras un refresh | `INVALID_GRE_CREDENTIALS` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `403` | `SUNAT_FORBIDDEN` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `429` | `SUNAT_RATE_LIMITED` | `TRANSPORT_ERROR` | `PENDING` | `false` |
| `5xx` | `SUNAT_SERVER_ERROR` | `RECONCILING` | `UNKNOWN` | `true` |
| timeout / conectividad tras enviar | `TRANSPORT_TIMEOUT` / `TRANSPORT_UNAVAILABLE` | `RECONCILING` | `UNKNOWN` | `true` |
| credenciales/caché local no disponible | `CREDENTIALS_ERROR` / `TOKEN_CACHE_UNAVAILABLE` | `TRANSPORT_ERROR` | `PENDING` | `false` |

- Fallos del endpoint de token (antes de enviar): `INVALID_GRE_CREDENTIALS`
  (400/401/403), `GRE_AUTH_RATE_LIMITED` (429), `GRE_AUTH_UNAVAILABLE`
  (5xx/conectividad), `TOKEN_CACHE_UNAVAILABLE`, `TOKEN_LOCK_TIMEOUT`. No son
  ambiguos porque el comprobante aún no se envió.
- Timeout y respuestas ambiguas **no** se interpretan como rechazo ni autorizan
  reenvío: el documento se conserva con su XML/ZIP y se marca para conciliación.
- Los clientes HTTP usan timeouts explícitos para no colgar la emisión
  síncrona: `LIBREFACT_GRE_HTTP_TIMEOUT` (60 s),
  `LIBREFACT_GRE_HTTP_CONNECT_TIMEOUT` (10 s) y
  `LIBREFACT_GRE_AUTH_TIMEOUT` (20 s).
- El plugin Python refleja `ambiguous` en `response_json` y mantiene el bloqueo
  de reenvío (`transport_status != PENDING`). No se añaden workers ni colas:
  la conciliación sigue siendo síncrona por ticket.
- La consulta de estado también reintenta una vez ante `401` (sin reenviar).

### 7. Configuración y onboarding fiscal

- Nueva pestaña **“Credenciales GRE”** en `ConfigurationPage`:
  - selector de entorno (`BETA` / `PRODUCTION`),
  - `client_id`, `client_secret`,
  - guardar, eliminar,
  - mostrar metadata (`configured`, `updated_at`),
  - botón **Validar contra SUNAT** que llama a `verify` y muestra
    `READY`/`NOT_READY` + código,
  - al guardar, ejecuta automáticamente `verify` y muestra el resultado.
- La pestaña se muestra solo con `configuracion.gre_credentials.read`; las
  acciones de escritura/validación usan `configuracion.gre_credentials.manage`.
  La ruta y navegación de configuración conservan sus permisos existentes para
  no bloquear el acceso a series y certificados de usuarios que aún no tienen
  el permiso GRE.
- Esto integra la validación real en el onboarding fiscal: certificado → SOL →
  credenciales GRE → verificación real → preflight local listo para emitir.

### 8. Aislamiento multi-tenant

- El adaptador nunca acepta un RUC arbitrario desde el cuerpo: el plugin lo
  resuelve del certificado del tenant autenticado.
- La caché incorpora `tenant_id`, `ruc`, `environment` y
  `credential_version`; dos tenants, dos RUC, dos entornos o dos versiones de
  credenciales no comparten archivo ni lock.
- El header `X-Librefact-Tenant` se envía en todas las llamadas del plugin al
  adaptador (credenciales, verify, emit y status). Si un cliente externo lo
  omite, la identidad cae a `-` y sigue aislada por RUC/entorno/versión.

## OUT OF SCOPE

- Emitir guías reales en `SUNAT_PRODUCTION`; `LIBREFACT_GRE_ALLOW_PRODUCTION`
  sigue siendo obligatorio y este corte no ejecuta emisiones productivas.
- Cambiar el contrato UBL, builders, mappers o validadores 09/31.
- Reimplementar Greenter o modificar `vendor/`.
- Añadir Redis, bases de datos nuevas, workers, brokers o colas.
- Cambiar el flujo SOAP de facturas/boletas/notas.
- Renovar automáticamente tokens en segundo plano; la renovación ocurre en la
  petición que necesita el token.
- Caducar credenciales, gestionar usuarios SOL o rotar certificados.

## CONTRACT

Precondiciones:

- Existe certificado y credenciales SOL para el RUC del tenant.
- Existe `client_id`/`client_secret` cifrados para `(ruc, environment)`.
- `LIBREFACT_GRE_SECRET_KEY` (o `LIBREFACT_GRE_TOKEN_KEY`) es válida.
- El entorno es uno de `BETA`, `PRODUCTION`, `LOCAL_MOCK`,
  `NUBEFACT_SANDBOX`, `SUNAT_PRODUCTION`; los endpoints reales solo se usan en
  los entornos SUNAT/Nubefact configurados.

Postcondiciones observables:

1. `POST /gre-credentials/{ruc}/{env}/verify` devuelve `READY` solo si SUNAT
   entrega un token; un `client_secret` inválido devuelve `NOT_READY` con
   `INVALID_GRE_CREDENTIALS`.
2. Dos llamadas consecutivas a `emit` para la misma identidad reutilizan el
   token: el fetcher se invoca una vez mientras el token no expire.
3. Un `401` en el primer envío produce exactamente una reautenticación y un
   segundo `enviarCpe` con el mismo `filename`, el mismo XML firmado y el mismo
   ZIP.
4. Un timeout o `5xx` no produce un segundo envío automático y conserva
   `xml_base64`/`zip_base64` en la respuesta.
5. `PUT`/`DELETE` de credenciales y cambio de certificado invalidan la caché;
   la siguiente emisión pide token nuevo.
6. Los archivos de caché no contienen el token en claro.
7. `preflight` no realiza llamadas de red.

## INVARIANTS

```yaml
invariants:
  - id: INV-01-ubl-independent
    statement: "El XML UBL y la firma no cambian; el transporte recibe el XML firmado ya construido."
    test: "git diff --name-only $BASE_SHA -- services/greenter-adapter/src/Xml services/greenter-adapter/src/Gre/GreDespatchXmlBuilder.php services/greenter-adapter/src/Gre/GreDespatchMapper.php services/greenter-adapter/src/Gre/Gre31DespatchBuilder.php services/greenter-adapter/src/Gre/Gre31DespatchMapper.php services/greenter-adapter/src/Gre/Gre31XmlValidator.php services/greenter-adapter/src/Gre/Gre31SignatureVerifier.php | wc -l"
  - id: INV-02-no-vendor
    statement: "No se modifica vendor/ ni se añaden dependencias."
    test: "git diff --name-only $BASE_SHA -- services/greenter-adapter/vendor services/greenter-adapter/composer.json services/greenter-adapter/composer.lock | wc -l"
  - id: INV-03-preflight-local
    statement: "El preflight existente sigue sin llamadas externas y sin side effects."
    test: "composer test --working-dir services/greenter-adapter -- --filter GreCredentialEndpointContractTest"
  - id: INV-04-no-secret-leak
    statement: "Tokens, client_secret y claves SOL no aparecen en respuestas, logs ni archivos de caché en claro."
    test: "grep checks + tests de no filtración"
  - id: INV-05-no-new-correlative
    statement: "El reintento 401 no reserva correlativo ni genera un documento nuevo."
    test: "GreDespatchTransportOAuthTest::testRetries401OnceWithSameArtifacts"
  - id: INV-06-same-artifacts
    statement: "El reintento usa el mismo XML firmado y el mismo ZIP."
    test: "GreDespatchTransportOAuthTest::testRetries401OnceWithSameArtifacts"
  - id: INV-07-ambiguous-preserved
    statement: "Timeout/5xx no reenvían y preservan XML/ZIP; el documento queda para conciliación."
    test: "GreDespatchTransportOAuthTest + plugins/gre/tests"
  - id: INV-08-tenant-isolation
    statement: "La caché y el lock están aislados por tenant, RUC, entorno y versión de credenciales."
    test: "GreTokenProviderTest::testIsolatesTenantRucEnvironmentAndCredentialVersion"
  - id: INV-09-flow1-flow2
    statement: "La emisión sigue siendo síncrona y el flujo de facturas/notas por SOAP no cambia."
    test: "suite completa + git diff de src/Sunat y src/CreditNote/DebitNote"
```

## VERIFICATION

Ejecutar desde la raíz del repo, con `BASE_SHA=$(git rev-parse HEAD)` registrado
antes de editar:

```bash
(cd services/greenter-adapter && composer validate --strict)
composer test --working-dir services/greenter-adapter
.venv/bin/python -m pytest plugins/configuracion/tests/test_gre_credentials.py -q
.venv/bin/python -m pytest plugins/gre/tests -q
.venv/bin/python -m pytest plugins/configuracion/tests -q
(cd apps/web && npx tsc --noEmit)
! grep -RnE "var_dump|print_r|error_log|file_put_contents.*(token|secret)" services/greenter-adapter/src/GreAuth services/greenter-adapter/src/Http/GreCredentialEndpoint.php
test "$(git diff --name-only "$BASE_SHA" -- services/greenter-adapter/vendor | wc -l)" -eq 0
test "$(git diff --name-only "$BASE_SHA" -- services/greenter-adapter/src/Xml services/greenter-adapter/src/Gre/GreDespatchXmlBuilder.php services/greenter-adapter/src/Gre/GreDespatchMapper.php services/greenter-adapter/src/Gre/Gre31DespatchBuilder.php services/greenter-adapter/src/Gre/Gre31DespatchMapper.php services/greenter-adapter/src/Gre/Gre31XmlValidator.php services/greenter-adapter/src/Gre/Gre31SignatureVerifier.php | wc -l)" -eq 0
```

Además, pruebas obligatorias nuevas:

- `GreTokenProviderTest`: caché persistente entre instancias; expiración real con
  margen; rotación de credenciales; aislamiento tenant/RUC/entorno/versión;
  invalidación por RUC; verify fuerza token nuevo; el archivo no contiene el
  token en claro; lock single-flight con dos procesos (`pcntl_fork`, skip si no
  está disponible).
- `GreDespatchTransportOAuthTest`: 401 → un refresh y un reintento con mismo
  XML/ZIP/filename; 400/403/429/5xx/timeout/conectividad mapeados; sin segundo
  envío en ambiguos; sin secretos en la respuesta.
- `GreCredentialEndpointVerifyTest`: verify OK, verify rechazado, PUT/DELETE
  invalidan, no se serializan secretos, tenant header aislado.
- `plugins/configuracion/tests/test_gre_credentials.py`: servicio y router de
  verify, propagación del header de tenant, errores sin eco de secretos.
- Prueba de plugin GRE: un resultado `ambiguous` no se reenvía y deja el
  documento en conciliación.
- Prueba de frontend: typecheck y, si existe infraestructura de test, render de
  la pestaña con guardar/validar.

## ROLLBACK

Reversible por código; no hay migraciones ni cambios de esquema.

1. Revertir el commit de 0065.
2. Borrar la caché de tokens:
   `rm -rf secrets/gre/tokens` (o el valor de `LIBREFACT_GRE_TOKEN_CACHE`).
3. Reiniciar el adaptador para descartar estado en memoria.
4. Las credenciales y certificados existentes no se tocan; el flujo 0059 vuelve
   a pedir token por petición como antes.

La caché es descartable: si se pierde, el peor caso es un token nuevo. No hay
replay peligroso porque los tokens no se persisten en claro y los documentos
fiscales no se modifican.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0065-gre-oauth-token-lifecycle.md
    - A-SPECS/INDEX.md
    - docs/gre/gre-oauth-token-lifecycle.md
    - services/greenter-adapter/README.md
    - services/greenter-adapter/router.php
    - services/greenter-adapter/src/GreAuth/
    - services/greenter-adapter/src/Gre/GreDespatchTransport.php
    - services/greenter-adapter/src/Gre/GreDespatchStatus.php
    - services/greenter-adapter/src/Gre/GreErrorMapper.php
    - services/greenter-adapter/src/Gre/GreCpeTransport.php
    - services/greenter-adapter/src/Gre/GreCpeClientFactory.php
    - services/greenter-adapter/src/GreCredential/GreCredentialStore.php
    - services/greenter-adapter/src/Http/GreCredentialEndpoint.php
    - services/greenter-adapter/src/Http/CertificateEndpoint.php
    - services/greenter-adapter/src/Support/RequestContext.php
    - services/greenter-adapter/tests/
    - plugins/configuracion/backend/gre_credential_client.py
    - plugins/configuracion/backend/gre_credential_services.py
    - plugins/configuracion/backend/gre_credential_router.py
    - plugins/configuracion/backend/gre_credential_schemas.py
    - plugins/configuracion/tests/test_gre_credentials.py
    - plugins/configuracion/frontend/api.ts
    - plugins/configuracion/frontend/types.ts
    - plugins/configuracion/frontend/components/GreCredentialSettings.tsx
    - plugins/configuracion/frontend/pages/ConfigurationPage.tsx
    - plugins/configuracion/frontend/register.tsx
    - plugins/gre/backend/services/documents.py
    - plugins/gre/backend/services/adapter_client.py
    - plugins/gre/tests/
  prohibited:
    - services/greenter-adapter/vendor/
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/src/Xml/
    - services/greenter-adapter/src/CreditNote/
    - services/greenter-adapter/src/DebitNote/
    - services/greenter-adapter/src/Sunat/
    - services/greenter-adapter/src/Gre/GreDespatchXmlBuilder.php
    - services/greenter-adapter/src/Gre/GreDespatchMapper.php
    - services/greenter-adapter/src/Gre/Gre31DespatchBuilder.php
    - services/greenter-adapter/src/Gre/Gre31DespatchMapper.php
    - services/greenter-adapter/src/Gre/Gre31XmlValidator.php
    - services/greenter-adapter/src/Gre/Gre31SignatureVerifier.php
    - services/greenter-adapter/src/Gre/Gre31Despatch.php
    - plugins/gre/backend/services/series.py
    - plugins/gre/migrations/
    - plugins/ventas/
    - secrets/
    - .env
    - .env.*
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - services/greenter-adapter/src/GreAuth
    - services/greenter-adapter/src/Gre/GreDespatchTransport.php
    - services/greenter-adapter/src/Gre/GreDespatchStatus.php
    - services/greenter-adapter/src/Http/GreCredentialEndpoint.php
    - plugins/configuracion/backend/gre_credential_*
    - plugins/configuracion/frontend
  indirect:
    - plugins/gre/backend/services/documents.py
    - plugins/gre/tests
  must_not_affect:
    - services/greenter-adapter/src/Xml
    - services/greenter-adapter/src/Gre/GreDespatchXmlBuilder.php
    - services/greenter-adapter/src/Gre/GreDespatchMapper.php
    - services/greenter-adapter/src/Gre/Gre31DespatchBuilder.php
    - services/greenter-adapter/src/Gre/Gre31DespatchMapper.php
    - services/greenter-adapter/src/Gre/Gre31XmlValidator.php
    - services/greenter-adapter/src/Gre/Gre31SignatureVerifier.php
    - services/greenter-adapter/src/Sunat
    - services/greenter-adapter/src/CreditNote
    - services/greenter-adapter/src/DebitNote
    - services/greenter-adapter/vendor
    - plugins/gre/backend/services/series.py
    - plugins/ventas
```

## Composition

```yaml
composition:
  requires_aspecs: ["0058", "0059", "0061"]
  must_compose_with: []
  systemic_invariants:
    - "La emisión GRE permanece síncrona y sin nuevos servicios de infraestructura."
    - "El preflight local sigue siendo la única compuerta antes de reservar correlativo."
  composition_checks:
    - "POST /gre-credentials/{ruc}/{env}/verify no cambia el contrato de preflight."
    - "La suite 0059/0061/0062 sigue verde."
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/GreAuth
    - services/greenter-adapter/src/Gre
    - plugins/configuracion/backend
    - plugins/configuracion/frontend/components
```

## Traceability

- Requirement: “terminar el OAuth2 de SUNAT para GRE con caché persistente,
  single-flight, invalidación, verify real, reintento 401 idempotente, errores
  explícitos y pestaña de configuración”.
- owner: Lucas (solicitante)
- approver: Lucas (solicitante), sin autorización de emisión productiva
- Commit: pendiente al integrar
- Deployment: `LIBREFACT_GRE_SECRET_KEY` (o `LIBREFACT_GRE_TOKEN_KEY`),
  `LIBREFACT_GRE_TOKEN_CACHE` opcional, `LIBREFACT_GRE_TOKEN_EXPIRY_MARGIN`
  opcional, volumen persistente para `secrets/gre`. Sin migración de BD.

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
- [ ] Structural constraints respected
- [ ] Traceability established
