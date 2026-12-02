# A.SPEC 0058 — Proteger credenciales GRE por contribuyente y entorno

> `risk: high` — incorpora almacenamiento de un secreto OAuth2 fiscal y una
> frontera administrativa multi-tenant. Un error podría exponer credenciales o
> permitir que un tenant configure otro RUC. Requiere aprobación humana.

## WHY

GRE-001 necesita `client_id` y `client_secret` para la API REST GRE de SUNAT.
Hoy LibreFact solo configura certificado y credenciales SOL por RUC; no existe
configuración GRE, cifrado para su Client Secret, aislamiento por entorno ni un
preflight reutilizable. Guardar el secreto en base de datos, respuestas, logs o
el `CertificateStore` existente en texto claro incumpliría el contrato fiscal y
de seguridad.

## WHAT

Añadir una configuración GRE administrativa que permita al tenant dueño de un
RUC guardar, consultar el estado y eliminar `client_id`/`client_secret` para
`BETA` o `PRODUCTION`. El adaptador PHP almacenará ambos valores autenticados y
cifrados mediante libsodium, con una clave maestra externa al repositorio. La API
Python solo devolverá metadata no sensible y ofrecerá un preflight sin revelar
credenciales. Esta A.SPEC no autentica ni transmite documentos a SUNAT.

## SCOPE

- Crear en el adaptador un `GreCredentialStore` separado de
  `CertificateStore`, indexado físicamente por RUC y entorno.
- Usar `sodium_crypto_secretbox` con nonce aleatorio por escritura y clave de 32
  bytes cargada exclusivamente desde `LIBREFACT_GRE_SECRET_KEY` en base64.
- Fallar de forma cerrada con códigos estables si falta la clave, es inválida,
  no existe libsodium o el ciphertext fue alterado.
- Archivos y directorios con modos `0600`/`0700`, escritura atómica y raíz fuera
  del repositorio mediante `LIBREFACT_GRE_CREDENTIAL_STORE`; permitir el
  directorio `secrets/` ya ignorado solo como fallback local coherente con el
  almacén de certificados existente.
- Añadir endpoints internos del adaptador para guardar, consultar metadata y
  eliminar credenciales, registrando las rutas `/gre-credentials/...` en
  `services/greenter-adapter/router.php` para que el cliente Python las alcance.
  La resolución con secretos ocurre internamente mediante
  `GreCredentialStore::resolve`, sin exponer un endpoint HTTP que la serialice.
- La resolución con secretos debe ser una API de clase interna usada por tests y
  futuros componentes, no una respuesta serializable del endpoint HTTP.
- Añadir cliente, servicio, schemas y router Python bajo `configuracion`.
- Resolver el RUC exclusivamente desde `cfg_sunat_certificate` del tenant
  autenticado; el request público no acepta un RUC arbitrario.
- Aislar `BETA` y `PRODUCTION`; normalizar y rechazar cualquier otro entorno.
- Estado público mínimo: `environment`, `ruc`, `configured`, `updated_at`.
  Client ID no forma parte de la respuesta, porque incluso enmascarado es metadata
  sensible y el requisito funcional no lo necesita.
- `PUT` reemplaza atómicamente la configuración; `DELETE` es idempotente; `GET`
  y preflight no tienen efectos secundarios.
- Preflight reutilizable valida: certificado configurado para el tenant,
  certificado no vencido, certificado legible, configuración del entorno presente,
  almacén descifrable y credenciales SOL presentes. Devuelve códigos, nunca secretos.
- Registrar permisos `configuracion.gre_credentials.read` y
  `configuracion.gre_credentials.manage`.
- Pruebas de cifrado, manipulación, clave ausente, separación RUC/entorno,
  atomicidad, sanitización, permisos, tenant isolation y errores sin secretos.

## OUT OF SCOPE

- Modificar o migrar el `CertificateStore` y sus credenciales SOL existentes.
- Obtener, renovar o cachear tokens OAuth2.
- Conectar con SUNAT o validar credenciales contra la red.
- Crear guías, asignar correlativos, generar XML/ZIP/PDF/QR o tickets.
- Cambios de series, dominio GRE, ventas o frontend.
- Guardar Client Secret o clave maestra en PostgreSQL, `.env`, fixtures, logs o
  el repositorio.
- Introducir una dependencia Composer o Python nueva; libsodium debe ser una
  extensión del runtime y su ausencia debe producir un error seguro.

## CONTRACT

Precondiciones:

- El tenant tiene un certificado SUNAT configurado y por ello un RUC propio.
- Runtime de despliegue proporciona una clave aleatoria de 32 bytes como base64
  en `LIBREFACT_GRE_SECRET_KEY` y una ruta persistente segura.

Postcondiciones:

- Cada combinación `RUC + environment` tiene como máximo un blob cifrado
  autenticado y reemplazable atómicamente.
- Ni API Python ni endpoint PHP devuelven `client_id`, `client_secret`, secretos
  ni material cifrado.
- Un tenant sin el RUC correspondiente no puede leer, escribir, inferir ni
  eliminar configuración ajena.
- BETA y PRODUCTION pueden usar credenciales distintas sin colisión.
- El preflight produce `READY` solo si certificado, credenciales SOL y
  credenciales GRE del entorno son utilizables; no realiza red ni asigna
  correlativos.
- Errores y excepciones usan mensajes sanitizados sin valores recibidos.

## INVARIANTS

```yaml
invariants:
  - certificado firma y credenciales SOL existentes conservan su contrato y tests
  - facturas 01 boletas 03 notas 07 y 08 no cambian su emision
  - ningun secreto GRE aparece en respuestas logs excepciones metadata o git
  - BETA y PRODUCTION permanecen aislados para el mismo RUC
  - un tenant solo opera sobre el RUC resuelto desde su certificado
  - GET y preflight no escriben archivos ni base de datos
  - no se llama a SUNAT ni se crean tokens documentos series o correlativos
  - ninguna dependencia nueva es agregada
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact/services/greenter-adapter
php -r 'exit(function_exists("sodium_crypto_secretbox") ? 0 : 1);'
vendor/bin/phpunit tests/GreCredentialStoreTest.php
vendor/bin/phpunit tests/GreCredentialEndpointContractTest.php
vendor/bin/phpunit tests/CertificateStoreTest.php
vendor/bin/phpunit tests/CertificateEndpointContractTest.php

cd /home/lucas/Proyectos/librefact
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/configuracion/tests/test_gre_credentials.py \
  plugins/configuracion/tests/test_certificate_service.py \
  plugins/configuracion/tests/test_certificate_concurrency_postgres.py -q
.venv/bin/python - <<'PY'
from pathlib import Path
paths = [
    Path('services/greenter-adapter/tests/GreCredentialStoreTest.php'),
    Path('services/greenter-adapter/tests/GreCredentialEndpointContractTest.php'),
    Path('plugins/configuracion/tests/test_gre_credentials.py'),
]
for path in paths:
    text = path.read_text()
    assert 'REAL_GRE_CLIENT_SECRET' not in text
PY
git diff --check -- A-SPECS/0058-proteger-credenciales-gre.md plugins/configuracion services/greenter-adapter/router.php services/greenter-adapter/src/GreCredential services/greenter-adapter/src/Http/GreCredentialEndpoint.php services/greenter-adapter/tests/GreCredentialStoreTest.php services/greenter-adapter/tests/GreCredentialEndpointContractTest.php
```

Revisión manual obligatoria del diff: confirmar que solo fixtures sintéticos
aparecen en tests, que no existan valores que parezcan credenciales reales y que
`client_id` y `client_secret` sean inventados sin reutilizar identificadores de
un contribuyente o aplicación real.

## ROLLBACK

- Deshabilitar primero las rutas públicas GRE y conservar la clave maestra.
- Revertir los archivos de esta A.SPEC. No hay migración de base de datos.
- Los blobs cifrados pueden conservarse fuera del repositorio para auditoría o
  eliminarse por RUC/entorno mediante el endpoint antes de revertir.
- Nunca eliminar la clave maestra mientras existan blobs que deban recuperarse.
- El rollback no afecta certificados, credenciales SOL ni documentos fiscales.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0058-proteger-credenciales-gre.md
    - plugins/configuracion/backend/gre_credential_client.py
    - plugins/configuracion/backend/gre_credential_schemas.py
    - plugins/configuracion/backend/gre_credential_services.py
    - plugins/configuracion/backend/gre_credential_router.py
    - plugins/configuracion/backend/plugin.py
    - plugins/configuracion/tests/test_gre_credentials.py
    - services/greenter-adapter/router.php
    - services/greenter-adapter/src/GreCredential/**
    - services/greenter-adapter/src/Http/GreCredentialEndpoint.php
    - services/greenter-adapter/tests/GreCredentialStoreTest.php
    - services/greenter-adapter/tests/GreCredentialEndpointContractTest.php
  prohibited:
    - services/greenter-adapter/src/Certificate/**
    - services/greenter-adapter/src/Http/CertificateEndpoint.php
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/vendor/**
    - plugins/configuracion/backend/certificate_*.py
    - plugins/configuracion/migrations/**
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - apps/**
    - storage/**
    - secrets/**
    - archivos .env claves tokens certificados o credenciales reales
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - configuracion administrativa GRE
    - almacenamiento cifrado del Client Secret
    - permisos del plugin configuracion
  indirect:
    - preflight usado antes de futuras emisiones GRE
    - despliegue debe proporcionar clave maestra y volumen persistente
  must_not_affect:
    - certificados credenciales SOL firma y facturacion existente
    - base de datos migraciones series y correlativos
    - ventas stock CRM commerce frontend y transporte SUNAT
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0057-auditar-gre-sunat-greenter-5-5.md
  must_compose_with:
    - futuro dominio GRE y reserva de correlativos
    - futuro transporte OAuth2 GRE
  systemic_invariants:
    - el dominio futuro solo reserva correlativo despues de preflight READY
    - el transporte futuro obtiene secretos internamente sin serializarlos en respuestas o persistencia documental
  composition_checks:
    - preflight separa tenant RUC y environment sin conexiones externas
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/GreCredential/
    - plugins/configuracion/backend/gre_credential_services.py
```

## Traceability

- Requirement: GRE-001 §7 — credenciales Client ID/Secret cifradas, aisladas y nunca expuestas; preflight previo a numeración
- owner: OpenCode main thread
- approver: Lucas
- Commit: `39278f1`
- Deployment: requiere provisionar `LIBREFACT_GRE_SECRET_KEY` y volumen persistente antes de habilitar rutas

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
