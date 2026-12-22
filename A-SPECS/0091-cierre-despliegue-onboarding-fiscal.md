# A.SPEC 0091 — Verificar despliegue del onboarding fiscal y documentar operación

> `risk: normal` — Agrega un preflight de despliegue de solo lectura, su test y
> documentación operativa; no cambia el flujo de onboarding ni datos de
> producción. Una verificación falsamente positiva sí podría ocultar una
> configuración incompleta.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

La A.SPEC 0090 dejó implementado el onboarding fiscal automático
multi-usuario, pero cerrar un despliegue sigue dependiendo de verificaciones
manuales dispersas:

- validar a mano que `LIBREFACT_ONBOARDING_SECONDARY_*` cumple las reglas;
- confirmar que el intérprete configurado puede importar Playwright y tiene
  Firefox instalado;
- comprobar que el adaptador de certificados responde;
- comprobar que la migración `0010` de `configuracion` está aplicada;
- comprobar que el contenedor `app` tiene salida HTTPS hacia SUNAT y Reniec;
- recordar el rebuild y la configuración de red `egress` al desplegar.

Sin un preflight reproducible, es fácil desplegar con una variable vacía, una
imagen sin navegador o sin egress y enterarse recién cuando un usuario completa
la pantalla de bienvenida.

## WHAT

Existe un script de preflight de despliegue `scripts/onboarding-deploy-check.py`
que verifica en modo solo lectura la configuración, el runtime de automatización,
el adaptador, la migración del plugin y (opcionalmente) la conectividad HTTPS
hacia SUNAT/Reniec, sin autenticarse ni crear usuarios ni certificados.

La imagen `app` incluye el script y `docker/README.md` documenta las variables,
la red `egress`, el rebuild/despliegue, el comando de preflight y la prueba
manual real de onboarding.

## SCOPE

- Nuevo `scripts/onboarding-deploy-check.py`:
  - CLI con flags `--json`, `--skip-network`, `--timeout` (segundos, default
    10; debe ser positivo).
  - Checks independientes que reportan `PASS`/`FAIL` y salida `0` solo si todos
    pasan (`1` si alguno falla); sin efectos de escritura:
    1. `config`: valida la identidad secundaria con la misma función
       `load_secondary_identity()` de `plugins.configuracion.backend.onboarding_services`
       usando un email de relleno, sin persistir ni imprimir valores.
    2. `automation-runtime`: resuelve el intérprete con
       `resolve_automation_python()` y ejecuta un subproceso de verificación que
       importa Playwright y comprueba que el ejecutable de Firefox exista, sin
       lanzar el navegador ni hacer llamadas de red.
    3. `adapter`: consulta el adaptador vía `certificate_client.get_certificate`
       para un RUC sintético inexistente (`00000000000`), aceptando `None`
       (404) como alcanzable; reporta unavailable si no responde.
    4. `database`: si existe `SYSTUTOR_DATABASE_URL` o
       `LIBREFACT_DATABASE_URL`, conecta en solo lectura y verifica que
       `cfg_fiscal_onboarding` exista (`to_regclass`/inspección de tablas según
       motor); falla si la migración `0010` no está aplicada. No imprime la URL
       ni credenciales.
    5. `network` (salvo `--skip-network`): realiza GET HTTPS con timeout a
       `https://e-menu.sunat.gob.pe/` y `https://cdt.reniec.gob.pe/`; considera
       alcanzable una respuesta HTTP recibida aunque sea 3xx/4xx, y falla ante
       DNS/TLS/timeout. No envía credenciales ni sigue redirects con datos
       sensibles.
  - Salida legible por defecto y JSON (`--json`) con lista de checks
    `{name, ok, detail}`; nunca incluye valores de variables de entorno,
    contraseñas ni secretos.
  - Código de utilidades exportable para tests; `main(argv)` devuelve 0/1.
- Nuevo test `tests/test_onboarding_deploy_check.py`:
  - carga el módulo del script por ruta;
  - prueba cada check con dobles/monkeypatch: configuración válida e inválida
    sin filtrar la clave, runtime presente/ausente, adaptador OK/caído,
    migración aplicada/ausente, red OK/fallo, `--skip-network`, `--json` y
    códigos de salida;
  - verifica que ningún detalle de salida contiene las contraseñas usadas en el
    entorno de prueba.
- `docker/app/Dockerfile`: copia `scripts/onboarding-deploy-check.py` a
  `/app/scripts/onboarding-deploy-check.py`.
- `docker/README.md`: sección “Onboarding fiscal automático” que documenta:
  - variables `LIBREFACT_ONBOARDING_SECONDARY_*`,
    `LIBREFACT_ONBOARDING_TIMEOUT_SECONDS` y `LIBREFACT_AUTOMATION_PYTHON`;
  - que `app` debe pertenecer a `default` + `egress` para alcanzar SUNAT y
    Reniec;
  - rebuild/redeploy completo (`docker compose up -d --build` o
    `--force-recreate app greenter-adapter sunat-worker`) y aplicación de la
    migración `0010` al arrancar;
  - comando de preflight:
    `docker compose exec app python /app/scripts/onboarding-deploy-check.py`;
  - prueba manual real: tenant sin certificado, usuario con
    `configuracion.certificate.manage`, completar RUC/usuario SOL/contraseña SOL
    y confirmar certificado en Configuración.
- `.env.example`: comentario breve que apunta al preflight y a la red `egress`.
- `A-SPECS/INDEX.md`: fila de la 0091.

## OUT OF SCOPE

- Cambiar el flujo de onboarding, sus endpoints, modelos, migración o la
  automatización Playwright implementados por 0090.
- Ejecutar autenticación real en SUNAT, crear usuarios/requests/certificados o
  descargar CDT desde el preflight o los tests.
- Guardar secretos reales en `.env.example` o en archivos versionados.
- Cambiar `docker-compose.yml`, `nginx.conf` o el runtime fuera de copiar el
  script en la imagen.
- Reescribir el README general del repo o documentación ajena al despliegue.
- Usar servicios externos, dependencias nuevas de Python/Node o modificar
  `vendor/systutor-core`.

## CONTRACT

Precondiciones:

- El script se ejecuta desde la raíz del repo o dentro de la imagen `app` con
  `PYTHONPATH` apuntando al repo y `vendor/systutor-core/src`.
- Para el check `database` hay una URL de base configurada; sin URL el check
  falla explícitamente indicando configuración faltante, sin ocultar el fallo.
- `--timeout` es un entero/float positivo; un valor inválido termina con error
  de uso distinto de cero.

Postcondiciones:

- `python scripts/onboarding-deploy-check.py --json` devuelve JSON válido con
  los cinco checks (`config`, `automation-runtime`, `adapter`, `database`,
  `network`) o cuatro si se usa `--skip-network`.
- Exit `0` equivale a todos los checks ejecutados en `ok=true`; cualquier
  `ok=false` produce exit `1` y el detalle seguro del fallo.
- El script no modifica base de datos, archivos, configuración SUNAT ni
  almacenes de certificados.
- Ninguna salida (texto o JSON) contiene `LIBREFACT_ONBOARDING_SECONDARY_PASS`,
  `LIBREFACT_ONBOARDING_SECONDARY_DNI` ni URLs de base con credenciales.
- El check de runtime comprueba Playwright y el ejecutable de Firefox sin
  abrir navegador; el check de red no envía credenciales.

## INVARIANTS

```yaml
invariants:
  - El preflight es estrictamente de solo lectura y no contacta endpoints de autenticación/creación de SUNAT.
  - Un fallo de configuración, runtime, adaptador, migración o red devuelve exit 1 y nunca se reporta como PASS.
  - Ningún secreto ni contraseña aparece en stdout, stderr o JSON del preflight o sus tests.
  - El flujo de onboarding 0090, sus endpoints, su migración y la automatización no cambian de comportamiento.
  - Los tests existentes de configuracion, automation y frontend siguen pasando.
  - La imagen app conserva el arranque actual y suma el script de preflight sin instalar dependencias nuevas.
  - La documentación refleja las variables reales y la necesidad de egress; no inventa pasos manuales obligatorios que el entrypoint ya realiza.
```

## VERIFICATION

```bash
# Tests del preflight y contrato de salida
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest tests/test_onboarding_deploy_check.py -q

# Ayuda y compilación del script
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python scripts/onboarding-deploy-check.py --help
.venv/bin/python -m py_compile scripts/onboarding-deploy-check.py

# Composición Docker sigue válida (incluye red egress de app)
docker compose config --quiet

# Regresiones de los módulos tocados por 0090
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest plugins/configuracion/tests automation/tests -q
npm --prefix apps/web run test
npm run typecheck
```

## ROLLBACK

- Revertir el commit elimina el script, su test y la sección documental; no hay
  cambios de esquema, migración ni datos.
- Retirar la línea `COPY scripts/onboarding-deploy-check.py` del Dockerfile
  restaura la imagen anterior.
- El preflight no deja estado ni artefactos en el entorno al ejecutarse.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0091-cierre-despliegue-onboarding-fiscal.md
    - A-SPECS/INDEX.md
    - scripts/onboarding-deploy-check.py
    - tests/test_onboarding_deploy_check.py
    - docker/app/Dockerfile
    - docker/README.md
    - .env.example
  prohibited:
    - automation/.env
    - automation/state/**
    - secrets/**
    - vendor/systutor-core/**
    - docker-compose.yml
    - docker/app/nginx.conf
    - plugins/configuracion/**
    - apps/web/**
    - services/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - script de preflight de despliegue
    - imagen Docker app (copia de un script estático)
    - documentación de despliegue Docker
    - .env.example (comentario)
  indirect:
    - operación de despliegue del onboarding fiscal
  must_not_affect:
    - flujo y API de onboarding 0090
    - certificados, adaptador y datos de tenants
    - automatización Playwright y CLI manual
    - frontend y autenticación
    - compose y nginx
```

## Composition

```yaml
composition:
  requires_aspecs: [0090]
  must_compose_with: [configuracion, automation, docker]
  systemic_invariants:
    - preflight de solo lectura y sin secretos
    - despliegue reproducible con red egress y evidencia de migración/runtime
  composition_checks:
    - PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest tests/test_onboarding_deploy_check.py plugins/configuracion/tests automation/tests -q
    - docker compose config --quiet
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: un script de preflight pequeño, determinista y de solo lectura
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - scripts/onboarding-deploy-check.py
    - tests/test_onboarding_deploy_check.py
```

## Traceability

- Requirement: Cerrar el despliegue del onboarding fiscal con un preflight reproducible, documentación operativa y sin cambios de comportamiento.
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
