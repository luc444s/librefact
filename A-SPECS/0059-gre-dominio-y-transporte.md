# A.SPEC 0059 — Dominio y transporte GRE Remitente `09`

> `risk: high` — introduce un dominio fiscal nuevo, reserva de correlativos,
> OAuth2 contra SUNAT y persistencia de artefactos tributarios. Un error puede
> duplicar correlativos, emitir una guía no deseada o filtrar credenciales.
> Requiere aprobación humana.
>
> Esta A.SPEC fusiona los dos cortes antes planificados como 0059 (dominio) y
> 0060 (transporte). Se unifican porque un dominio sin transporte no demuestra
> una verdad fiscal completa y un transporte sin dominio no puede probar
> numeración, idempotencia ni reconciliación de forma segura.

## WHY

GRE-001 exige emitir guías de remisión electrónicas. La A.SPEC 0057 demostró que
Greenter v5.5.0 ofrece modelo, builder UBL 2.1 y transporte REST para GRE
Remitente `09` (`READY_WITH_GAPS`), y que `31` sigue bloqueado. La A.SPEC 0058
dejó credenciales `client_id`/`client_secret` cifradas por RUC/entorno y un
preflight sin secretos.

Falta la pieza que convierte esas capacidades en una emisión real y auditable:
no existe dominio persistente de guías, no hay series ni correlativos GRE, no se
reserva número tras el preflight, no se firma ni se envía por OAuth2, y no se
persisten ticket, estados ni CDR. Sin este corte no se puede emitir ni reconciliar
una guía contra SUNAT beta.

## WHAT

Crear el plugin independiente `gre` y el endpoint de transporte en el adaptador
para emitir **GRE Remitente `09`** de punta a punta:

- persistir el documento, su snapshot, identidad, estados y artefactos;
- reservar atómicamente el correlativo de una serie `T###` **solo** cuando el
  preflight de la 0058 devuelve `READY`;
- construir XML UBL 2.1, firmarlo, comprimirlo y enviarlo por la API REST GRE con
  OAuth2;
- persistir ticket y consultar su estado hasta `98` (pendiente), `0` (aceptado) o
  `99` (rechazado), guardando el CDR cuando exista;
- exponer una API idempotente para crear, emitir, consultar y reconciliar guías.

El tipo `31` queda fuera de la emisión productiva de este corte.

## SCOPE

### Dominio y persistencia

- Nuevo plugin `plugins/gre` con identidad propia, sin depender de `ventas`,
  `productos`, `stock`, `crm` ni `commerce`.
- Tabla de series `gre_series` indexada por
  `(tenant_id, issuer_ruc, environment, document_type, series)` con
  `next_number` y `enabled`.
- Tabla de documentos `gre_documents` con snapshot inmutable del payload,
  identidad fiscal, estados separados y rastro de intentos.
- Tabla de artefactos o columnas equivalentes para XML, CDR, respuesta y sus
  hashes; archivos bajo `storage/sunat/gre/{ruc}/{environment}/{tipo}/{serie-numero}/`.
- Estados separados:
  - documento: `DRAFT`, `ISSUED`, `VOID`;
  - transporte: `PENDING`, `SENDING`, `SENT`, `TIMEOUT`, `RECONCILING`,
    `DELIVERED`, `TRANSPORT_ERROR`;
  - tributario: `PENDING`, `ACCEPTED`, `ACCEPTED_WITH_OBSERVATIONS`, `REJECTED`,
    `UNKNOWN`.
- Un timeout nunca se interpreta como rechazo ni autoriza crear otra guía: pasa a
  conciliación con la misma identidad e idempotency key.

### Series y correlativos

- Formato `T###` para tipo `09` y `V###` para tipo `31`; `V###` se modela pero no
  se emite en este corte.
- El RUC emisor se resuelve del certificado SUNAT del tenant autenticado; nunca
  se acepta un RUC arbitrario en el request.
- `BETA` y `PRODUCTION` comparten estructura pero nunca comparten series,
  correlativos, artefactos ni credenciales.
- Reserva atómica mediante una sola sentencia con bloqueo/`RETURNING` o
  `SELECT ... FOR UPDATE`; concurrencia real debe producir correlativos únicos y
  contiguos.
- No se reserva correlativo si el preflight no está `READY`.
- La identidad `(tenant, environment, issuer_ruc, document_type, series, number)`
  es única en base de datos.

### Preflight y secretos

- Reutilizar el preflight de 0058 (`plugins/configuracion/backend/gre_credential_services.py`)
  antes de reservar y antes de emitir.
- El adaptador resuelve `client_id`/`client_secret` internamente con
  `GreCredentialStore::resolve` y las credenciales SOL con `CertificateStore`.
- Ningún request, response, log, excepción ni artefacto contiene secretos.

### Transporte

- Endpoint interno del adaptador `POST /gre/despatches/emit`: construye, firma,
  comprime y envía; devuelve ticket, hash del XML, hash del ZIP y estado inicial
  sin CDR.
- Endpoint interno `POST /gre/despatches/status`: consulta el ticket y devuelve
  código, descripción, observaciones y CDR si existe; nunca reenvía.
- Uso de `Greenter\Api\ApiFactory`, `Greenter\Api\GreSender`,
  `Greenter\Xml\Builder\DespatchBuilder` y la firma existente del adaptador.
- Mapeo de estados: `98` pendiente, `0` aceptado, `99` rechazado; cualquier otro
  valor queda `UNKNOWN` y requiere revisión.
- CDR y respuesta cruda se guardan con escritura atómica y permisos `0600`/`0700`.

### API del plugin

- `POST /gre/series` y `GET /gre/series` para configurar y listar series.
- `POST /gre/despatches` para crear y reservar; `emit: true` puede emitir en la
  misma llamada.
- `POST /gre/despatches/{id}/emit` para emitir una guía ya reservada.
- `POST /gre/despatches/{id}/reconcile` para consultar ticket y actualizar
  estados sin reenviar.
- `GET /gre/despatches` y `GET /gre/despatches/{id}` con metadata no sensible.
- `GET /gre/despatches/{id}/artifacts/{kind}` para descargar XML o CDR.
- Idempotencia por header `Idempotency-Key`, único por tenant y entorno.
- Permisos: `gre.series.read`, `gre.series.manage`, `gre.despatch.read`,
  `gre.despatch.manage`.

## OUT OF SCOPE

- Emitir GRE Transportista `31`; el tipo `31` responde con error estable
  `GRE_31_NOT_READY`.
- Frontend, UI de configuración o emisión.
- PDF, QR impreso, representación gráfica o tickets físicos.
- Baja/anulación, contingencia o GRE por evento (siguen `UNSUPPORTED` en 0057).
- Efectos en ventas, stock, caja, cobranza, contabilidad o catálogos ERP.
- Modificar el `CertificateStore`, sus credenciales SOL o el `GreCredentialStore`.
- Modificar facturas `01`, boletas `03`, notas `07/08` o sus series.
- Cambiar `cfg_document_series` o las tablas fiscales de `ventas`.
- Agregar dependencias Composer o Python; descargar XSD oficiales.
- Emitir contra producción; este corte es beta-only.
- Guardar secretos, certificados, tokens o CDR reales en el repositorio.

## CONTRACT

Precondiciones:

- El tenant tiene certificado SUNAT y credenciales GRE del entorno configuradas
  por la 0058.
- Existe al menos una serie `T###` habilitada para `09` en el entorno elegido.
- Greenter v5.5.0 está instalado y libre de dependencias nuevas.

Postcondiciones:

- Cada guía emitida tiene una identidad fiscal única y un correlativo reservado
  exactamente una vez, aun bajo concurrencia.
- Si el preflight no está `READY`, no se crea documento, no se reserva número y
  no se llama a SUNAT.
- Una emisión aceptada conserva XML firmado, ZIP enviado, ticket, CDR y hashes
  verificables.
- Un reintento idempotente devuelve el mismo documento y nunca reenvía ni consume
  otro correlativo.
- La reconciliación consulta el ticket sin reenviar y actualiza el estado
  tributario con `0`, `99` o `UNKNOWN`.
- Un tenant no puede leer, emitir, reconciliar ni descargar artefactos de otro.
- BETA y PRODUCTION no comparten series, correlativos, tickets ni CDR.
- Ni la API ni el adaptador devuelven `client_id`, `client_secret`, credenciales
  SOL, tokens ni material cifrado.

## INVARIANTS

```yaml
invariants:
  - facturas 01 boletas 03 y notas 07 08 conservan emisión series y artefactos sin cambios
  - cfg_document_series y las tablas fiscales de ventas no se modifican
  - el preflight de 0058 sigue sin efectos secundarios y sin secretos
  - ningun correlativo GRE se reserva antes de preflight READY
  - un timeout o UNKNOWN no autoriza reenvio ni nueva guía
  - BETA y PRODUCTION permanecen aislados para el mismo RUC
  - un tenant solo opera sobre el RUC resuelto desde su certificado
  - no hay efectos en stock ventas caja ni catálogos ERP
  - no se agregan dependencias ni se versionan secretos certificados tokens o vendor
  - el tipo 31 no se emite en este corte
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact/services/greenter-adapter
composer show greenter/greenter | grep -E 'versions.*v5\.5\.0'
vendor/bin/phpunit tests/GreDespatchMapperTest.php
vendor/bin/phpunit tests/GreDespatchXmlTest.php
vendor/bin/phpunit tests/GreDespatchTransportTest.php
vendor/bin/phpunit tests/GreDespatchStatusTest.php
vendor/bin/phpunit tests/GreDespatchEndpointContractTest.php
vendor/bin/phpunit tests/GreCredentialStoreTest.php
vendor/bin/phpunit tests/CertificateStoreTest.php

cd /home/lucas/Proyectos/librefact
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/gre/tests -q
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/configuracion/tests/test_gre_credentials.py -q

# Downgrade real de las tablas nuevas sobre una base temporal.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/gre/tests/test_gre_migrations.py -q

# Live SUNAT beta: crea una guía 09 nueva, obtiene ticket y exige CDR 0.
LIBREFACT_REQUIRE_LIVE_SUNAT=1 \
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/gre/tests/test_gre_sunat_beta_live.py -q -s

# Higiene del corte.
.venv/bin/python - <<'PY'
from pathlib import Path
paths = list(Path('plugins/gre').rglob('*.py')) + list(Path('services/greenter-adapter/src/Gre').rglob('*.php'))
for path in paths:
    text = path.read_text()
    assert 'REAL_GRE_CLIENT_SECRET' not in text
    assert 'BEGIN PRIVATE KEY' not in text
    assert 'BEGIN CERTIFICATE' not in text
PY
git diff --check -- A-SPECS/0059-gre-dominio-y-transporte.md plugins/gre scripts/systutor-plugins-migrate.sh services/greenter-adapter/router.php services/greenter-adapter/src/Gre services/greenter-adapter/src/Http/GreDespatchEndpoint.php services/greenter-adapter/tests
test -z "$(git diff --name-only -- services/greenter-adapter/composer.json services/greenter-adapter/composer.lock plugins/ventas plugins/stock plugins/crm plugins/commerce apps/web)"
```

Revisión manual obligatoria:

- Confirmar que los tests usan RUC, series, tickets y CDR sintéticos.
- Confirmar que ningún artefacto de una guía aceptada se borra o reescribe.
- Confirmar que la prueba live registra identidad, ticket, estados, CDR y hashes
  sin credenciales ni tokens.

## ROLLBACK

- Deshabilitar primero las rutas `/gre/**` y `/gre/despatches/**`; conservar
  tablas, secuencias, XML, ticket y CDR para auditoría.
- Revertir el código del plugin y del adaptador. No borrar documentos aceptados.
- El downgrade de tablas solo se permite si no existen guías emitidas; si existen,
  falla de forma cerrada y exige exportación/archivo previo.
- No eliminar `LIBREFACT_GRE_SECRET_KEY` mientras existan credenciales cifradas.
- El rollback no afecta certificados, credenciales SOL, facturas, boletas, notas
  ni series existentes.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0059-gre-dominio-y-transporte.md
    - plugins/gre/**
    - docs/gre/gre-transport-contract.md
    - scripts/systutor-plugins-migrate.sh
    - services/greenter-adapter/router.php
    - services/greenter-adapter/src/Gre/**
    - services/greenter-adapter/src/Http/GreDespatchEndpoint.php
    - services/greenter-adapter/tests/GreDespatch*.php
    - services/greenter-adapter/tests/GreTransport*.php
    - services/greenter-adapter/tests/fixtures/gre_despatch_*.json
  prohibited:
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/vendor/**
    - services/greenter-adapter/src/Certificate/**
    - services/greenter-adapter/src/GreCredential/**
    - plugins/configuracion/**
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - apps/web/**
    - storage/sunat/**
    - secrets/**
    - .env archivos claves tokens certificados o credenciales reales
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - nuevo dominio fiscal gre
    - series y correlativos GRE
    - transporte OAuth2 REST contra SUNAT
    - almacenamiento de XML ticket y CDR GRE
  indirect:
    - preflight de credenciales 0058 usado como compuerta
    - registro de plugins y migraciones
    - despliegue debe provisionar storage persistente
  must_not_affect:
    - facturas 01 boletas 03 y notas 07 08
    - cfg_document_series y tablas fiscales de ventas
    - certificados y credenciales SOL existentes
    - credenciales GRE cifradas de 0058
    - stock ventas caja crm commerce y catálogos ERP
    - frontend y apps web
    - dependencias Composer o Python
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0057-auditar-gre-sunat-greenter-5-5.md
    - A-SPECS/0058-proteger-credenciales-gre.md
  must_compose_with:
    - futuro vertical E2E de GRE Remitente 09
    - futura UI de configuración y emisión GRE
    - futuro GRE Transportista 31 solo con XSD y reglas oficiales
  systemic_invariants:
    - el dominio nunca reserva correlativo antes de preflight READY
    - el transporte obtiene secretos internamente y no los serializa
    - conciliar nunca reenvía ni consume un nuevo correlativo
  composition_checks:
    - preflight NOT_READY bloquea creación emisión y reserva
    - un reintento idempotente devuelve la misma identidad sin llamar al adaptador
    - la reconciliación de un ticket 98 no crea documentos ni correlativos
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/gre/backend/
    - plugins/gre/backend/services/
    - services/greenter-adapter/src/Gre/
```

## Traceability

- Requirement: GRE-001 — dominio persistente y transporte OAuth2 de GRE Remitente `09`
- owner: OpenCode main thread
- approver: Lucas
- Commit: `39278f1` (credenciales), `f356a00` (dominio/transporte), `958d385` (sandbox)
- Deployment: SUNAT beta únicamente; requiere `LIBREFACT_GRE_SECRET_KEY`, volumen
  persistente y preflight READY antes de habilitar rutas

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
- [x] GRE Remitente `09` aceptada por el sandbox Nubefact con ticket, CDR `0` y hashes registrados
- [x] `31` implementada y validada en sandbox; rechazo de no soportado retirado por 0061

## Actualización de criterios de validación — 2026-12-02

SUNAT confirmó que no existe ambiente beta para la nueva GRE REST. Por tanto:

- `SUNAT_BETA_VALIDATED` queda como `NOT_APPLICABLE`.
- La validación externa se hace contra el sandbox público de Nubefact
  (`https://gre-test.nubefact.com/v1`), con credenciales y datos de prueba.
- Se distinguen `LOCAL_MOCK`, `NUBEFACT_SANDBOX` y `SUNAT_PRODUCTION`; no hay
  fallback de sandbox a producción.
- Evidencia: `docs/gre/evidence/nubefact-sandbox-evidence.json` y
  `docs/gre/evidence/run_nubefact_sandbox.php`.

Estados:

| Nivel | Estado |
|---|---|
| `STRUCTURAL_READY` | ✅ |
| `CONTRACT_VALIDATED` | ✅ |
| `SFS_VALIDATED` | ⚠️ no ejecutado headless |
| `SANDBOX_VALIDATED` | ✅ 09 y 31 con CDR `0` |
| `SUNAT_BETA_VALIDATED` | `NOT_APPLICABLE` |
| `PRODUCTION_VALIDATED` | ❌ pendiente de operación real |
