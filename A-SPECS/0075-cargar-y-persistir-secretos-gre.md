# A.SPEC 0075 — Cargar y persistir secretos GRE en runtime

> `risk: high` — cambia el arranque del adaptador fiscal, la disponibilidad de
> secretos cifrados y el almacenamiento persistente usado en despliegues. Un
> error puede impedir toda emisión o volver irrecuperables credenciales GRE.

## WHY

En producción, PanelTutor monta `/run/librefact/runtime.env` y el archivo contiene
una `LIBREFACT_GRE_SECRET_KEY` válida, pero `greenter-entrypoint.sh` no la exporta
antes de iniciar PHP. El proceso normal no puede descifrar el `GreCredentialStore`
y termina reportando `CREDENTIALS_ERROR`; al cargar manualmente esa misma clave,
`GreCredentialStore::resolve()` funciona.

Además, `./secrets:/app/secrets` depende del directorio de cada release. Un
redespliegue puede conservar metadata en PostgreSQL y perder los archivos reales
de certificados y credenciales, produciendo estados contradictorios como una UI
con certificado activo y un adaptador sin material de firma.

## WHAT

Hacer que el adaptador cargue de manera selectiva y verificable la clave maestra
GRE montada por el runtime, y que certificados y credenciales cifradas residan en
un volumen Docker persistente con migración idempotente desde el bind legado. Al
terminar, un redespliegue conserva el material fiscal y el adaptador solo arranca
si dispone de una clave GRE válida, sin exportar otros secretos de `runtime.env`.

## SCOPE

- Antes de iniciar PHP, leer únicamente `LIBREFACT_GRE_SECRET_KEY` desde
  `/run/librefact/runtime.env` cuando la variable no esté ya definida.
- No ejecutar `source`, `.`, `eval` ni exportar el archivo completo.
- Dar precedencia absoluta a una `LIBREFACT_GRE_SECRET_KEY` explícita, incluso si
  `runtime.env` contiene otro valor.
- Admitir sintaxis exacta `LIBREFACT_GRE_SECRET_KEY=<base64>` y rechazar líneas
  ambiguas, duplicadas, vacías o mal formadas sin imprimir su contenido.
- Validar antes de iniciar PHP que la clave decodifica estrictamente a 32 bytes;
  fallar cerrado con un mensaje sanitizado y código distinto de cero si falta o
  es inválida.
- Sustituir `./secrets:/app/secrets` por un volumen nombrado persistente compartido:
  lectura/escritura para `greenter-adapter` y solo lectura para `app`.
- Proveer una fuente legacy de solo lectura y migrar de forma idempotente
  `sunat/` y `gre/` al volumen nombrado durante el arranque, sin sobrescribir
  archivos existentes y conservando modos `0700`/`0600`.
- La ausencia del bind legado debe ser válida en instalaciones nuevas.
- Mantener `default` como red interna y `egress` exclusivamente en
  `greenter-adapter`.
- Verificar que el preflight real usa `GreCredentialStore::resolve()` y devuelve
  un código específico y no sensible cuando falta la clave, es inválida o no
  descifra el blob. Si el contrato actual ya lo cumple, fijarlo mediante tests sin
  reescribir producción innecesariamente.
- Documentar despliegue, migración, comprobación y rollback operacional.

## OUT OF SCOPE

- Rotar, regenerar, mostrar o registrar `LIBREFACT_GRE_SECRET_KEY`.
- Cambiar `client_id`, `client_secret`, usuario SOL, contraseña SOL o certificado.
- Modificar cifrado, formato o versionado de blobs de `GreCredentialStore`.
- Cambiar OAuth2, firma XML, transporte SUNAT, dominio GRE o correlativos.
- Otorgar egress a `app`, `db` o `sunat-worker`.
- Cargar cualquier otra variable presente en `runtime.env`.
- Copiar secretos reales al repositorio, fixtures, logs o imágenes Docker.

## CONTRACT

Precondiciones:

- El runtime monta `/run/librefact/runtime.env` como archivo de solo lectura o
  proporciona `LIBREFACT_GRE_SECRET_KEY` explícitamente.
- La clave válida es base64 estricto de exactamente 32 bytes.
- En upgrades, el bind legado puede estar disponible de solo lectura durante la
  primera migración; instalaciones nuevas pueden no tenerlo.

Postcondiciones:

- El proceso PHP recibe exactamente una `LIBREFACT_GRE_SECRET_KEY` validada.
- Una variable explícita nunca es reemplazada por el archivo montado.
- Ninguna otra entrada de `runtime.env` se incorpora al ambiente del adaptador.
- Una clave ausente o inválida impide iniciar PHP y no revela material sensible.
- La migración nunca sobrescribe un secreto ya presente en el volumen destino.
- Certificados y blobs GRE sobreviven a recrear los contenedores.
- `preflight` solo devuelve `READY` si las credenciales GRE pueden resolverse.
- Solo `greenter-adapter` dispone de salida a internet en runtime.

## INVARIANTS

```yaml
invariants:
  - ningun valor secreto aparece en stdout stderr logs tests git o respuestas HTTP
  - una LIBREFACT_GRE_SECRET_KEY explicita conserva precedencia sobre runtime.env
  - runtime.env no se ejecuta ni exporta variables distintas de LIBREFACT_GRE_SECRET_KEY
  - la migracion legacy nunca sobrescribe archivos existentes en el volumen persistente
  - certificados y secretos conservan modos 0600 y directorios 0700
  - el formato cifrado y la criptografia de GreCredentialStore no cambian
  - certificado firma usuario SOL y contraseña SOL existentes siguen siendo legibles
  - app db y sunat-worker permanecen sin egress
  - facturas boletas notas anulaciones y GRE conservan sus contratos funcionales
  - no cambian base de datos migraciones series correlativos ni APIs publicas
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact

# Tests shell automatizados del entrypoint: archivo válido, precedencia explícita,
# ausencia, base64 inválido, longitud inválida, duplicados y no exportar otra clave.
sh docker/greenter-adapter/tests/entrypoint_test.sh

# Contrato de descifrado y preflight, incluidos INVALID_SECRET_KEY y blob corrupto.
cd services/greenter-adapter
vendor/bin/phpunit tests/GreCredentialStoreTest.php tests/GreCredentialEndpointContractTest.php

cd /home/lucas/Proyectos/librefact
docker compose config --quiet
docker compose build greenter-adapter

# Prueba de composición en un proyecto Docker aislado: sembrar legacy, arrancar,
# comprobar copia sin overwrite, permisos, recrear y comprobar persistencia.
sh docker/greenter-adapter/tests/persistence_test.sh

# Solo el adaptador pertenece a egress; todos conservan default.
docker compose config --format json | python3 -c '
import json,sys
c=json.load(sys.stdin); s=c["services"]
assert "egress" in s["greenter-adapter"]["networks"]
for name in ("app","db","sunat-worker"):
    assert "egress" not in s[name].get("networks",{})
assert c["networks"]["default"]["internal"] is True
'

git diff --check -- \
  A-SPECS/0075-cargar-y-persistir-secretos-gre.md \
  A-SPECS/INDEX.md docker-compose.yml docker/greenter-adapter
```

La prueba de persistencia debe usar exclusivamente secretos sintéticos, eliminar
sus contenedores/volúmenes al finalizar y demostrar que un archivo preexistente
en destino conserva contenido, propietario y permisos. La revisión manual del
diff debe confirmar que no se añadió ningún valor real ni impresión de la clave.

## ROLLBACK

- Antes del cambio, respaldar fuera del release el bind legado y conservar la
  clave maestra; no eliminar ninguno mientras existan blobs cifrados.
- Detener el adaptador antes de copiar datos para evitar escrituras concurrentes.
- Para rollback, restaurar el compose anterior y copiar de vuelta `sunat/` y
  `gre/` desde el volumen nombrado hacia un bind seguro vacío. No sobrescribir un
  bind existente: comparar primero inventario y hashes.
- Restaurar permisos `0700`/`0600`, montar el bind anterior y recrear el
  adaptador. Verificar `resolve()` y preflight antes de reanudar emisiones.
- La reversión de red no debe retirar el egress requerido por SUNAT.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0075-cargar-y-persistir-secretos-gre.md
    - A-SPECS/INDEX.md
    - docker-compose.yml
    - docker/greenter-adapter/entrypoint.sh
    - docker/greenter-adapter/tests/**
    - services/greenter-adapter/tests/GreCredentialEndpointContractTest.php
  prohibited:
    - services/greenter-adapter/src/GreCredential/GreCredentialStore.php
    - services/greenter-adapter/src/GreAuth/**
    - services/greenter-adapter/src/Gre/**
    - services/greenter-adapter/src/Certificate/**
    - plugins/**
    - apps/**
    - services/sunat-worker/**
    - migrations/**
    - secrets/**
    - archivos .env claves tokens certificados o credenciales reales
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - arranque de greenter-adapter
    - provision de LIBREFACT_GRE_SECRET_KEY
    - persistencia de certificados y credenciales GRE
    - topologia Docker de secretos y egress
  indirect:
    - disponibilidad de firma y transporte fiscal tras redespliegues
    - preflight GRE y verificacion de credenciales
  must_not_affect:
    - confidencialidad de todos los secretos runtime
    - precedencia de variables explicitas
    - formato cifrado de GreCredentialStore
    - certificados y credenciales SOL existentes
    - aislamiento de red de app db y sunat-worker
    - contratos fiscales y APIs publicas
    - base de datos migraciones series y correlativos
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0058-proteger-credenciales-gre.md
    - A-SPECS/0065-gre-oauth-token-lifecycle.md
  must_compose_with:
    - despliegues PanelTutor que montan /run/librefact/runtime.env
    - docker-compose con default interna y egress exclusivo del adaptador
  systemic_invariants:
    - la misma clave usada para cifrar permanece disponible para descifrar tras redespliegues
    - el material fiscal persistente y su clave maestra tienen ciclos de vida independientes pero coordinados
  composition_checks:
    - proceso PHP recibe la clave selectiva y preflight resuelve el blob cifrado
    - recrear contenedores conserva certificado credenciales SOL y blob GRE
    - solo greenter-adapter alcanza internet y mantiene acceso a app por default
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - docker/greenter-adapter/entrypoint.sh
    - docker/greenter-adapter/tests/
```

## Traceability

- Requirement: corregir CREDENTIALS_ERROR causado por clave montada pero no exportada y evitar pérdida de material fiscal entre releases
- owner: OpenCode main thread
- approver: Lucas
- Commit: pendiente
- Deployment: requiere respaldo previo, imagen nueva, migración idempotente y verificación de resolve/preflight antes de habilitar tráfico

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
- [ ] Traceability established
