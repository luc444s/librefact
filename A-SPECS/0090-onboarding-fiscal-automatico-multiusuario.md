# A.SPEC 0090 — Provisionar onboarding fiscal multi-usuario por tenant

> `risk: high` — Introduce una compuerta de onboarding sobre toda la app
> autenticada, ejecuta automatización Playwright contra SUNAT con credenciales
> SOL de un tenant y persiste el certificado resultante en el almacén del
> adaptador. Un error podría bloquear tenants existentes, filtrar credenciales
> o importar un certificado al tenant equivocado.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Hoy la automatización de Playwright en `automation/` es monousuario:

- Lee una única identidad desde `automation/.env` (`RUC`, `USER`, `PASS` y
  `TUTOBOT_*`);
- Reutiliza una única sesión en `automation/state/sunat.json`;
- Guarda el certificado directamente en `secrets/sunat/<RUC>`, sin pasar por
  la API de certificados del tenant.

Por eso no puede ejecutarse para varios tenants/contribuyentes de forma
concurrente ni invocarse desde el backend para un tenant autenticado.

Además, un tenant sin certificado SUNAT entra a la aplicación normal y solo
descubre que falta configuración al intentar emitir o al abrir Configuración.
La meta de producto es que, si el tenant no tiene certificado ni usuario
secundario provisionado, el usuario autenticado vea una pantalla inicial de
bienvenida que le pida **RUC, usuario SOL y contraseña SOL**; el sistema
obtiene automáticamente el usuario secundario y el Certificado Digital
Tributario (CDT), importa el certificado al tenant y, desde ese momento, el
onboarding queda satisfecho.

## WHAT

La automatización de Playwright acepta una ejecución completamente
parametrizada por invocación (credenciales SOL, datos del usuario secundario,
directorio temporal de estado y resultado) sin leer `.env`, sesión ni almacén
globales, de modo que puede ejecutarse en paralelo para varios tenants.

El backend de `configuracion` expone un estado y una operación de onboarding
tenant-scoped. La operación invoca la automatización aislada, crea/actualiza
el usuario secundario con permisos, solicita y descarga el CDT, e importa el
P12 al tenant mediante el servicio de certificados existente. La app muestra
una pantalla inicial de bienvenida bloqueante a todo usuario autenticado de un
tenant sin certificado; al completarse la importación del certificado, la
pantalla desaparece y el resto de la aplicación queda disponible.

## SCOPE

- **Automatización multi-usuario (`automation/`)**:
  - Nuevo modo no interactivo de onboarding que recibe un JSON por `stdin` y
    escribe un JSON de resultado en un archivo temporal privado pasado por
    parámetro; nunca por argumentos de línea de comandos.
  - Payload de entrada: `ruc`, `sol_user`, `sol_password` y datos completos del
    usuario secundario (`tipo_doc`, `num_doc`, `nombres`, `apellidos`, `email`,
    `usuario`, `clave`).
  - Reutiliza los flujos existentes de login, creación/actualización de usuario
    secundario, asignación de los 15 permisos, solicitud CDT, extracción de
    enlace, descarga desde Reniec y conversión del P12.
  - Refactoriza las funciones que hoy dependen de `datos_desde_env()` o de
    `_credenciales_sesion()` para aceptar datos explícitos cuando se ejecuta en
    modo onboarding, manteniendo intacto el CLI manual existente.
  - Cada ejecución usa su propio directorio temporal (`0700`) para estado de
    Playwright, perfil de navegador/descargas y resultados; no lee ni escribe
    `automation/.env`, `automation/state/**` ni `secrets/sunat/**`.
  - Soporta dos ejecuciones concurrentes de tenants distintos sin compartir
    archivos, cookies, sesión ni variables de entorno mutables.
  - No persiste el certificado en `secrets/sunat/` en modo onboarding: devuelve
    el P12 y las credenciales necesarias al backend en el resultado temporal
    `0600`.
  - Los logs y errores de la automatización se sanean para no incluir claves.

- **Backend `configuracion`**:
  - Migración `0010_fiscal_onboarding.py` con tabla
    `cfg_fiscal_onboarding` (una fila por tenant) con `tenant_id` único, `ruc`,
    `sol_user`, `secondary_user`, `status` (`RUNNING`, `COMPLETED`, `FAILED`),
    `last_error_code`, `last_error_message`, `started_at`, `completed_at`,
    `created_at`, `updated_at`. Sin contraseñas ni secretos.
  - Modelo/servicio/runner/router nuevos en `plugins/configuracion/backend/`.
  - Runner que resuelve el intérprete de automatización
    (`LIBREFACT_AUTOMATION_PYTHON`, luego `automation/.venv/bin/python`, luego
    `sys.executable`), crea un directorio temporal `0700`, pasa el payload por
    `stdin`, aplica timeout configurable, lee el resultado y limpia el
    directorio temporal en `finally`.
  - Configuración de despliegue para la identidad del usuario secundario:
    - `LIBREFACT_ONBOARDING_SECONDARY_TIPO_DOC` (default `1`),
    - `LIBREFACT_ONBOARDING_SECONDARY_DNI` (obligatorio),
    - `LIBREFACT_ONBOARDING_SECONDARY_NOMBRES` y
      `LIBREFACT_ONBOARDING_SECONDARY_APELLIDOS` (obligatorios si el tipo de
      documento no es DNI),
    - `LIBREFACT_ONBOARDING_SECONDARY_EMAIL` (opcional; si falta se usa el
      email del usuario autenticado),
    - `LIBREFACT_ONBOARDING_SECONDARY_USER` (8 caracteres),
    - `LIBREFACT_ONBOARDING_SECONDARY_PASS` (8–12 caracteres del alfabeto
      aceptado por SUNAT).
    Se validan las mismas reglas que `datos_desde_env()`; si la configuración
    está ausente o es inválida, la operación falla cerrada sin invocar
    Playwright.
  - `GET /api/v1/plugins/configuracion/billing/onboarding` (usuario
    autenticado del tenant): devuelve `required`, `status`,
    `certificate_configured`, `secondary_user_configured`, `ruc`, `sol_user`,
    `secondary_user`, `last_error_code`, `last_error_message` y
    `completed_at`. `required` es `true` exactamente cuando el tenant no tiene
    fila en `cfg_sunat_certificate`.
  - `POST /api/v1/plugins/configuracion/billing/onboarding` (permiso
    `configuracion.certificate.manage`): recibe `{ruc, sol_user, sol_password}`,
    valida `ruc` de 11 dígitos y campos no vacíos, responde con el estado del
    onboarding.
    - Si el tenant ya tiene certificado, responde `200` sin ejecutar
      automatización ni tocar SUNAT (idempotente).
    - Si ya hay una ejecución `RUNNING` vigente para el tenant, responde `409
      ONBOARDING_IN_PROGRESS` sin lanzar una segunda automatización.
    - Registra/actualiza la fila como `RUNNING` y confirma antes de invocar el
      runner; al terminar:
      - éxito: importa el P12 con `import_certificate()` existente (mismos
        locks, validación de RUC único, compensación y metadata) y marca
        `COMPLETED` junto con el certificado; `secondary_user` queda
        registrado;
      - fallo de automatización, timeout, configuración inválida, error del
        adaptador o RUC ya propiedad de otro tenant: marca `FAILED` con código
        y mensaje saneados, sin fila de certificado nueva y sin exponer
        secretos; devuelve error HTTP estructurado (`400`, `409`, `502` o
        `504` según corresponda).
    - Una fila `RUNNING` más antigua que el timeout más un margen de gracia
      puede considerarse abandonada y reemplazarse por un nuevo intento.
    - `sol_password` solo vive en memoria durante la petición y el subproceso;
      nunca se persiste, loguea, audita, devuelve ni pasa por `argv`.
  - Reutiliza el endpoint existente del adaptador vía `import_certificate()`;
    no escribe directamente en el volumen `secrets/sunat`.

- **Frontend (`apps/web/src/features/onboarding/`)**:
  - Compuerta en el layout autenticado que consulta el estado de onboarding
    tras el bootstrap de auth.
  - Si `required=true`, reemplaza el layout normal por una pantalla inicial de
    bienvenida full-screen con el formulario **RUC**, **Usuario SOL** y
    **Contraseña SOL** (tipo password), mensaje explicativo, estado de carga
    mientras se ejecuta la provisión y errores claros reintentables.
  - No muestra la navegación normal mientras el tenant esté pendiente de
    onboarding.
  - Al completarse con éxito limpia la contraseña del formulario, invalida
    `configuracionKeys.certificate` y el estado de onboarding, y deja ver la
    aplicación normal.
  - Si el estado está cargando, muestra el estado de carga ya existente del
    shell; si la consulta falla (por ejemplo plugin deshabilitado, red caída o
    404), **no** bloquea ni cierra la sesión: conserva el comportamiento actual
    de la app y solo bloquea cuando una respuesta exitosa indica
    `required=true`.
  - Cliente API y tipos en `apps/web/src/features/onboarding/api.ts`.

- **Despliegue local/Docker**:
  - `docker/app/Dockerfile` copia `automation/` (sin `.venv`, `state` ni
    `.env`), instala `playwright` y Firefox con dependencias del sistema.
  - `docker-compose.yml` y `.env.example` documentan y cablean las variables
    `LIBREFACT_ONBOARDING_*`, timeout e intérprete; no agregan secretos al
    repositorio.
  - `docker/app/nginx.conf` amplía `proxy_read_timeout`/`proxy_send_timeout`
    para cubrir el timeout de onboarding.

## OUT OF SCOPE

- Cambiar el flujo manual de carga/eliminación/listado de certificados
  (`PUT/GET/DELETE /billing/certificate`) o su UI en Configuración.
- Pedir en la pantalla de bienvenida datos del usuario secundario (DNI,
  nombres, email, usuario/clave del bot); esa identidad sigue viniendo de la
  configuración de despliegue.
- Registro público de nuevos tenants/usuarios, login con RUC/SOL en la app, o
  cambios al kernel de autenticación/tenants (`vendor/systutor-core`).
- Colas, brokers, Redis, workers nuevos o backend asíncrono con polling; la
  operación de onboarding es síncrona con timeout acotado.
- Reintentos automáticos ante captcha/2FA de SUNAT, recuperación automática de
  contraseñas SOL, o eliminación de usuarios secundarios/requests ya creados en
  SUNAT.
- Emisión de comprobantes, cambios al entorno fiscal, GRE, Nubefact, stock,
  ventas u otros plugins.
- Obtener credenciales de API SUNAT (`credenciales-api`) como parte del
  onboarding.
- Notificaciones por WhatsApp, correo o descargas directas al navegador del
  usuario.
- Commitear `automation/.env`, `automation/state/**` ni `secrets/**`.

## CONTRACT

Precondiciones:

- Existe un usuario activo autenticado con `tenant_id` válido.
- El plugin `configuracion` está habilitado y sus migraciones aplicadas.
- Para `POST`, el usuario tiene `configuracion.certificate.manage`.
- Para que el onboarding pueda ejecutarse, la configuración
  `LIBREFACT_ONBOARDING_SECONDARY_*` es válida y el intérprete de automatización
  con Playwright/Firefox está disponible.
- El adaptador de certificados está disponible para importar el P12.

Postcondiciones y verdades nuevas:

1. Un tenant sin fila en `cfg_sunat_certificate` tiene
   `GET /billing/onboarding` con `required=true` y `status` `PENDING` si nunca
   intentó, o el último estado registrado (`FAILED`/`RUNNING`) si aplica.
2. Un tenant con certificado existente (manual o por onboarding) tiene
   `required=false` y nunca es bloqueado por la compuerta.
3. Tras un `POST` exitoso, el tenant tiene exactamente una fila en
   `cfg_sunat_certificate` para el RUC indicado, el almacén del adaptador tiene
   el certificado importado y `cfg_fiscal_onboarding.status='COMPLETED'` con
   `secondary_user` no vacío.
4. Dos tenants distintos pueden ejecutar onboarding concurrentemente sin
   compartir sesión, cookies, archivos temporales ni credenciales de Playwright.
5. Un segundo `POST` del mismo tenant mientras hay un `RUNNING` vigente
   devuelve `409` y no lanza Playwright.
6. Un segundo tenant que intenta registrar un RUC ya poseído por otro tenant no
   importa ni sobrescribe nada y recibe `409 RUC_ALREADY_OWNED`; su onboarding
   no queda `COMPLETED`.
7. Un fallo de automatización, timeout o error del adaptador deja el onboarding
   en `FAILED`, no crea/actualiza certificado del tenant y permite un reintento
   posterior.
8. Ninguna respuesta, error, log, auditoría, fila de BD ni línea de comando
   contiene `sol_password` ni contraseñas del usuario secundario.
9. El modo manual del CLI de `automation` sigue funcionando con `.env` y
   `automation/state/sunat.json` sin cambios de comportamiento observable.
10. El downgrade de la migración elimina `cfg_fiscal_onboarding` sin alterar
    `cfg_sunat_certificate` ni datos de otros tenants; upgrade y downgrade se
    ejecutan en el check de verificación.

## INVARIANTS

```yaml
invariants:
  - Un tenant con certificado existente nunca es bloqueado por la pantalla de onboarding.
  - La pantalla de onboarding solo bloquea ante una respuesta exitosa con required=true; errores de red o plugin deshabilitado preservan el acceso actual.
  - Ninguna contraseña SOL ni clave de usuario secundario se persiste, loguea, audita, devuelve o pasa por argv; solo circula en memoria/stdin/archivo temporal 0600 y se limpia.
  - El onboarding solo se marca COMPLETED si el certificado fue importado al tenant mediante import_certificate y existe en el almacén del adaptador.
  - Un RUC pertenece a un solo tenant; conflicto entre tenants devuelve 409 sin escritura en adaptador ni metadata.
  - Un tenant solo puede tener una ejecución de onboarding activa; reintentos no duplican usuario secundario ni pisan archivos de otra ejecución.
  - Las ejecuciones concurrentes de tenants distintos están aisladas por directorio temporal, sesión Playwright, proceso y variables; no comparten automation/.env, state/sunat.json ni secrets/sunat.
  - La automatización en modo onboarding no lee ni modifica automation/.env, automation/state/** ni secrets/sunat/**.
  - El CLI manual existente de automation mantiene sus comandos y comportamiento.
  - El flujo manual de certificados (GET/PUT/DELETE y CertificateDialog) mantiene contrato, permisos y aislamiento tenant.
  - El aislamiento tenant, auth, permisos y respuestas del kernel y del resto de plugins no cambian.
  - No se contacta SUNAT PRODUCTION para emitir comprobantes ni se altera la lógica fiscal de emisión/GRE/Nubefact.
```

## VERIFICATION

```bash
# Backend configuracion: onboarding, certificados y migración upgrade/downgrade
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest plugins/configuracion/tests -q

# Contratos de automatización (aislamiento, payload/resultado, redacción, concurrencia simulada)
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest automation/tests -q

# Frontend: helpers/componente de compuerta y formulario
npm --prefix apps/web run test

# Typecheck del frontend
npm run typecheck

# Compilación de módulos Python tocados
.venv/bin/python -m py_compile automation/*.py plugins/configuracion/backend/*.py

# Verificación explícita de migración: el test puede ejecutarse solo
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/configuracion/tests/test_onboarding_migration.py -q
```

Los tests de backend deben cubrir como mínimo: estado `required` sin
certificado y `false` con certificado; `POST` exitoso con runner falso + cliente
de adaptador falso importando el P12 y marcando `COMPLETED`; idempotencia sin
segunda invocación; `409` por ejecución en curso y por RUC de otro tenant;
fallo/timeout dejando `FAILED` sin certificado; sanitización de errores; que
`sol_password` no aparezca en respuestas, logs, filas ni argumentos; aislamiento
entre dos tenants; upgrade y downgrade de la migración. Los tests de
automatización deben cubrir el contrato JSON, el uso de directorios temporales
aislados, que no se leen/escriben `.env`/`state`/`secrets` globales y la
redacción de errores. Los tests de frontend deben cubrir que solo
`required=true` bloquea y que el formulario valida 11 dígitos y campos no
vacíos.

## ROLLBACK

- Reversible por despliegue y migración.
- `0010_fiscal_onboarding.py` define `downgrade()` que ejecuta
  `DROP TABLE IF EXISTS cfg_fiscal_onboarding`; el check de VERIFICATION lo
  ejecuta sobre base temporal y confirma que `cfg_sunat_certificate` permanece
  intacta.
- Revertir el commit restaura la UI sin compuerta, retira los endpoints nuevos
  y devuelve `automation/` a su CLI monousuario; los certificados ya importados
  en el adaptador y en `cfg_sunat_certificate` siguen siendo válidos y
  utilizables por el flujo manual existente.
- Ejecuciones fallidas o abandonadas pueden dejar un usuario secundario o una
  solicitud CDT creados en SUNAT; no se intenta compensación automática en
  SUNAT. Se documentan en la UI/errores y se reintentan de forma idempotente
  (el usuario secundario existente se modifica en lugar de duplicarse).
- Antes de desplegar se respalda la tabla `cfg_sunat_certificate` y el volumen
  `fiscal_secrets`; el rollback no borra certificados ni almacenes del
  adaptador.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0090-onboarding-fiscal-automatico-multiusuario.md
    - A-SPECS/INDEX.md
    - automation/**
    - plugins/configuracion/**
    - apps/web/src/**
    - docker/app/Dockerfile
    - docker/app/nginx.conf
    - docker-compose.yml
    - .env.example
  prohibited:
    - automation/.env
    - automation/state/**
    - secrets/**
    - vendor/systutor-core/**
    - services/**
    - plugins/ventas/**
    - plugins/gre/**
    - plugins/stock/**
    - plugins/commerce/**
    - plugins/crm/**
    - plugins/fiscal_queue/**
    - plugins/fiscal_annulments/**
    - plugins/nubefact_compat/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - automatización Playwright (modo onboarding y refactor de funciones dependientes de env)
    - plugin configuracion (tabla/migración/API/servicio de onboarding)
    - layout autenticado del frontend (compuerta y pantalla de bienvenida)
    - imagen Docker de la app y variables de despliegue
  indirect:
    - importación de certificados al adaptador y metadata cfg_sunat_certificate
    - flujo manual de certificados y Configuración
    - sesión de login y rutas autenticadas de la app
    - CLI manual de automation
  must_not_affect:
    - certificados existentes y su flujo manual GET/PUT/DELETE
    - emisión fiscal, GRE, Nubefact y colas fiscales
    - aislamiento tenant, autenticación y permisos del kernel
    - archivos de secretos y estado local no versionados
    - otros plugins y el CLI manual de automation
```

## Composition

```yaml
composition:
  requires_aspecs: [0050, 0078]
  must_compose_with: [configuracion, greenter-adapter, apps/web]
  systemic_invariants:
    - completar onboarding equivale a certificado importado en el tenant
    - secretos SOL/clave nunca persistidos ni expuestos
    - automatización aislada por tenant y sin estado global compartido
  composition_checks:
    - PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest plugins/configuracion/tests -q
    - PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest automation/tests -q
    - npm --prefix apps/web run test
    - npm run typecheck
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una ejecución de onboarding aislada por tenant y un único servicio de importación de certificados
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - automation/onboarding.py
    - automation/tests/
    - plugins/configuracion/backend/onboarding_models.py
    - plugins/configuracion/backend/onboarding_schemas.py
    - plugins/configuracion/backend/onboarding_runner.py
    - plugins/configuracion/backend/onboarding_services.py
    - plugins/configuracion/backend/onboarding_router.py
    - plugins/configuracion/migrations/0010_fiscal_onboarding.py
    - apps/web/src/features/onboarding/FiscalOnboardingGate.tsx
    - apps/web/src/features/onboarding/WelcomeOnboardingForm.tsx
    - apps/web/src/features/onboarding/api.ts
```

## Traceability

- Requirement: Onboarding fiscal automático para cualquier tenant con RUC/usuario SOL/contraseña, con Playwright multi-usuario aislado y sin credenciales hardcodeadas.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: 93a24c8461dfb372c1adcd8b52218cb655a4fbd2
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
