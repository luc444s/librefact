# A.SPEC 0052 — Emitir nota de crédito por API contra SUNAT beta

> `risk: high` — introduce un documento fiscal, correlativos, firma, transporte,
> conciliación y artefactos tributarios. Requiere aprobación humana y prueba real
> contra SUNAT beta.

## WHY

Librefact emite facturas y boletas, pero no puede corregir o anular sus efectos
tributarios mediante una nota de crédito SUNAT `07`. Agregar únicamente una
opción de serie produciría una capacidad falsa: la nota requiere identidad,
snapshot, referencia, reglas, artefactos, idempotencia y transporte propios.

## WHAT

Implementar el primer corte vertical de nota de crédito: una API idempotente
emite una nota `07` de anulación total sobre una factura aceptada, sin catálogos
de productos/clientes y sin efectos ERP; reutiliza certificado, firma,
almacenamiento y transporte, conserva estados de transporte y tributario
separados, soporta conciliación de timeout, expone una UI cliente y demuestra el
flujo E2E con una aceptación real de SUNAT beta.

Verdad falsable: una factura aceptada en beta puede recibir exactamente una nota
de crédito de anulación total, emitida por API y aceptada por SUNAT beta, con
XML, PDF y CDR propios, sin mutar la factura ni tocar stock, caja, almacén,
cuentas por cobrar, productos o clientes.

## SCOPE

- Introducir el núcleo fiscal común mínimo necesario para representar `01`,
  `03` y `07` sin reescribir el comprobante original.
- Agregar Catálogo SUNAT 09 versionado y habilitar en este corte el motivo de
  anulación total.
- Configurar series alfanuméricas y correlativos `07` independientes por tenant,
  RUC, entorno y serie.
- Persistir nota, referencia interna/tributaria, snapshot, líneas, totales,
  estados, idempotencia, intentos y artefactos propios.
- API de creación/emisión, consulta, descarga de artefactos y conciliación.
- Bloqueo transaccional y cómputo acumulado para impedir anulación excesiva o
  concurrente.
- Extender el adaptador Greenter para XML `07`, firma y transporte beta mediante
  el núcleo compartido.
- Generar representación PDF propia de la nota.
- UI mínima desde una factura aceptada y detalle fiscal de la nota.
- Pruebas backend, frontend, integración PostgreSQL, E2E API/UI y SUNAT beta
  real.
- Ubicar todas las migraciones en las rutas canónicas descubiertas por
  `plugins:migrate`; no crear árboles de migración paralelos bajo
  `facturacion/migrations`.
- Introducir correlativos fiscales con clave `(tenant, RUC, entorno, tipo SUNAT,
  serie)`, sin reutilizar la tabla comercial existente si esta no puede expresar
  esas dimensiones con seguridad.
- Persistir explícitamente el entorno del comprobante original y rechazar
  documentos históricos cuyo entorno no pueda demostrarse.
- Implementar un preflight sin efectos laterales que compruebe tabla, serie,
  snapshot, entorno, certificado, credenciales, conectividad y soporte de
  artefactos antes de reservar correlativo.
- Sustituir cualquier harness placeholder por una prueba API real que cree,
  consulte, concilie si corresponde y valide el CDR de la misma nota.
- El adaptador devuelve siempre el XML firmado emitido (`xml_base64`) y expone
  una operación de firma sin envío que permita reconstruir artefactos de una
  nota ya aceptada sin volver a transmitirla.
- La conciliación consulta el estado real del comprobante con el servicio SUNAT
  de consulta; nunca reenvía el documento ni consume otro correlativo.
- Si una nota fue aceptada pero perdió el XML, la reparación usa firma sin envío
  sobre el snapshot almacenado y verifica que el hash resultante coincida con el
  hash firmado registrado por SUNAT antes de persistir el artefacto.
- La respuesta de lectura expone entorno, hashes de XML/PDF/CDR y estado de
  artefactos para que la prueba beta verifique lo mismo que el operador.

## OUT OF SCOPE

- Nota de débito `08`.
- Motivos distintos de anulación total en este primer corte.
- Notas asociadas a boletas o resumen diario en este primer corte.
- Movimientos de stock, caja, almacén, pagos, contabilidad o cuentas por cobrar.
- Devolución física o lógica de ERP.
- Crear, editar o exigir productos/clientes de catálogo.
- Migrar comprobantes históricos que no tengan snapshot fiscal suficiente.
- Fallback entre beta y producción.

## CONTRACT

### Precondiciones

- El documento afectado es una factura `01` tributariamente `ACCEPTED` o
  `ACCEPTED_WITH_OBSERVATIONS`.
- Pertenece al tenant, RUC y entorno beta autenticados.
- Tiene moneda y snapshot fiscal completos.
- Existe serie `07` activa para tenant, RUC, entorno y serie seleccionada.
- La solicitud incluye `Idempotency-Key` y motivo vigente de Catálogo 09 para
  anulación total.
- Certificado y credenciales beta están configurados.
- Las migraciones canónicas de configuración y ventas están aplicadas y el
  preflight completo termina en `PASS` antes de reservar el correlativo.

### Postcondiciones

- La factura original conserva bytes, campos, totales, estado y artefactos.
- Existe una nota `07` con identidad, correlativo, snapshot y artefactos propios.
- La nota referencia internamente la factura y tributariamente su tipo, serie y
  número.
- El ajuste total equivale al saldo anulable luego de notas anteriores.
- El XML está firmado y se almacena junto al PDF y CDR propios.
- Los estados de transporte y tributario se registran por separado.
- Repetir la misma idempotency key y payload devuelve la misma nota.
- Timeout o respuesta ambigua conserva la identidad y pasa a conciliación; no
  crea otro correlativo.
- No se escriben tablas ni servicios de stock, caja, almacén, pagos, cuentas por
  cobrar, productos o clientes.

### API mínima

- `POST /api/v1/plugins/ventas/fiscal/credit-notes`
- `GET /api/v1/plugins/ventas/fiscal/notes/{note_id}`
- `GET /api/v1/plugins/ventas/fiscal/notes/{note_id}/artifacts/{kind}`
- `POST /api/v1/plugins/ventas/fiscal/notes/{note_id}/reconcile`

La creación recibe el identificador fiscal interno del comprobante afectado,
serie, motivo y sustento; emisor, receptor, moneda, líneas e importes se copian
del snapshot original y no se aceptan desde catálogos ni como sustitución del
cliente.

## INVARIANTS

```yaml
invariants:
  - La factura original es inmutable en base de datos y artefactos.
  - La nota es un documento fiscal independiente y no una SalesOrder.
  - Emitir o conciliar no invoca stock, caja, almacén, pagos, cuentas por cobrar, productos ni CRM.
  - La emisión funciona aunque no existan filas de catálogo para productos o cliente.
  - Tenant, RUC, entorno y moneda de la nota coinciden con el snapshot afectado.
  - Una referencia a documento de otro tenant se responde como inexistente y no filtra metadatos.
  - BETA y PRODUCTION tienen credenciales, correlativos, idempotencia, transporte y storage separados.
  - Idempotency-Key más hash de payload identifica una sola nota; reutilizar la clave con otro payload falla con conflicto.
  - Una nota UNKNOWN o en conciliación reserva su efecto para prevenir sobreajustes.
  - El bloqueo transaccional impide dos anulaciones totales concurrentes aceptadas sobre la misma factura.
  - XML, PDF y CDR de la nota no sobrescriben artefactos del comprobante ni de otra nota.
  - Estado de transporte y estado tributario nunca se colapsan en un único campo.
  - Un timeout no provoca reemisión con nueva serie o correlativo.
  - El motivo se valida contra una versión vigente del Catálogo SUNAT 09.
  - Ninguna prueba simulada sustituye el smoke real contra SUNAT beta para cerrar la A.SPEC.
  - plugins:migrate descubre y aplica la tabla y secuencia fiscal desde rutas canónicas.
  - Ningún archivo de migración se mantiene bajo plugins/ventas/facturacion/migrations.
  - El preflight fallido no incrementa correlativos ni crea notas.
  - Una respuesta aceptada conserva XML firmado, PDF y CDR propios con hashes verificables.
  - Todo resultado de emisión incluye el XML firmado o deja la nota en UNKNOWN, nunca en ACCEPTED sin artefacto XML.
  - Conciliar una nota UNKNOWN consulta estado y jamás invoca el envío de emisión.
  - Una nota reparada solo puede marcarse aceptada si el XML firmado reconstruido coincide con el hash aceptado por SUNAT.
```

## VERIFICATION

Los nombres concretos de archivos de prueba pueden ajustarse durante la
implementación, pero estos comandos y capacidades deben existir al cierre:

```bash
cd /home/lucas/Proyectos/librefact

# Backend, dominio, API, aislamiento e idempotencia.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_api.py \
  plugins/ventas/facturacion/tests/test_credit_note_concurrency_postgres.py \
  plugins/ventas/facturacion/tests/test_credit_note_tenant_isolation.py \
  plugins/ventas/facturacion/tests/test_credit_note_idempotency.py -q

# Migraciones canónicas, secuencia fiscal y preflight sin efectos laterales.
npm run plugins:migrate
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_migrations.py \
  plugins/ventas/facturacion/tests/test_credit_note_sequence.py \
  plugins/ventas/facturacion/tests/test_credit_note_preflight.py -q
test ! -d plugins/ventas/facturacion/migrations

# Demuestra ausencia de dependencias de catálogos y efectos ERP.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_catalog_independence.py \
  plugins/ventas/facturacion/tests/test_credit_note_no_erp_side_effects.py -q

# Artefactos, firma sin envío, consulta de estado y reparación sin reemisión.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_artifacts.py \
  plugins/ventas/facturacion/tests/test_credit_note_reconcile_no_resend.py \
  plugins/ventas/facturacion/tests/test_credit_note_repair_accepted.py -q

# Adaptador: mapping, XML 07, referencia, firma, rechazo, timeout y conciliación.
cd services/greenter-adapter
vendor/bin/phpunit \
  tests/CreditNoteMapperTest.php \
  tests/CreditNoteXmlTest.php \
  tests/CreditNoteTransportTest.php \
  tests/CreditNoteReconciliationTest.php
cd ../..

# Frontend y contrato API.
npm run typecheck
npm --prefix apps/web test -- --run credit-note

# E2E local API/UI con navegador y PostgreSQL real.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest tests/e2e/test_credit_note_full_flow.py -q

# SUNAT beta REAL: obligatorio, sin mocks y sin skip para aprobar la A.SPEC.
# Requiere credenciales/certificado beta, factura beta aceptada y variables
# documentadas por el test. Debe crear una nota nueva e inspeccionar su CDR.
LIBREFACT_SUNAT_ENV=BETA \
LIBREFACT_REQUIRE_LIVE_SUNAT=1 \
LIBREFACT_LIVE_INVOICE_ID=61ebd2a1-b2d5-4c2f-a46f-4cb9c6aca608 \
LIBREFACT_LIVE_CREDIT_NOTE_SERIES=F001 \
LIBREFACT_API_URL=http://localhost:8000 \
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_sunat_beta_live.py -q -s

# Prohibición estructural de acoplamientos ERP en el nuevo dominio.
test -z "$(grep -R -E 'plugins\.(stock|crm|productos)|pos_|stk_|accounts_receivable|cash_' \
  plugins/ventas/facturacion/backend/credit_notes \
  --include='*.py')"
```

La evidencia de beta debe registrar, sin secretos: ID interno, tipo `07`, serie,
correlativo, hash XML, estado de transporte, estado tributario, código CDR y
hash del ZIP CDR.

## ROLLBACK

- Deshabilitar primero los endpoints de creación manteniendo lectura,
  conciliación y descarga para documentos ya emitidos.
- Revertir frontend y rutas de creación.
- No borrar notas, correlativos, XML, PDF, CDR, intentos ni auditoría emitidos.
- Las migraciones deben ofrecer downgrade estructural solo para entornos sin
  notas; si existen documentos, el downgrade debe detenerse y exigir
  conservación/auditoría.
- Revocar el worker de transporte sin convertir estados inciertos en rechazados.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/configuracion/backend/**
    - plugins/configuracion/frontend/**
    - plugins/configuracion/migrations/**
    - plugins/configuracion/tests/**
    - plugins/ventas/facturacion/backend/**
    - plugins/ventas/facturacion/frontend/**
    - plugins/ventas/facturacion/tests/**
    - plugins/ventas/migrations/**
    - plugins/ventas/backend/plugin.py
    - plugins/ventas/frontend/register.ts
    - plugins/ventas/plugin.json
    - services/greenter-adapter/src/**
    - services/greenter-adapter/tests/**
    - tests/e2e/test_credit_note_full_flow.py
    - apps/web/src/credit-note.test.ts
    - apps/web/src/index.css
  prohibited:
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - plugins/pos/**
    - plugins/ventas/backend/services/orders.py
    - plugins/ventas/backend/models.py
    - plugins/ventas/facturacion/migrations/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - documentos fiscales 07
    - series y correlativos fiscales
    - firma, transporte, conciliación y artefactos SUNAT
    - API y UI de notas de crédito
  indirect:
    - configuración de certificado beta
    - historial fiscal de facturas afectadas
    - almacenamiento tributario
  must_not_affect:
    - comprobante original y sus artefactos
    - ventas y pedidos
    - stock y almacenes
    - caja, pagos y cuentas por cobrar
    - productos y clientes
    - entorno producción
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0050-sunat-certificate-configuration.md
  must_compose_with:
    - núcleo existente de firma y certificado
    - almacenamiento y descarga CDR
    - transporte SUNAT beta
    - factura fiscal aceptada con snapshot independiente de catálogos
  systemic_invariants:
    - una nota usa la identidad tributaria original sin mutarla
    - el mismo documento atraviesa timeout y conciliación sin duplicarse
    - beta y producción permanecen aislados
  composition_checks:
    - prueba E2E completa desde factura aceptada hasta CDR 07
    - smoke real contra SUNAT beta con LIBREFACT_REQUIRE_LIVE_SUNAT=1
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/credit_notes/
    - plugins/ventas/facturacion/frontend/credit-notes/
    - services/greenter-adapter/src/CreditNote/
```

## Traceability

- Requirement: primera nota de crédito fiscal API-first con aceptación SUNAT beta
- owner: Lucas
- approver: Lucas
- Commit: `0b3175b` (raíz), `a6126e6` (ventas), `a02d447` (web)
- Deployment: SUNAT beta antes de cualquier habilitación en producción
- Live evidence (SUNAT beta):
  - Note ID: `00e82055-9b2f-498e-b7d8-b03f6248cd7a`
  - Document: `07 F001-1`, affected `01 F001-5`
  - CDR code: `0` — "La Nota de Credito numero F001-1, ha sido aceptada"
  - Observation: `4092` commercial name format (informative)
  - Transport: `DELIVERED`; Tax: `ACCEPTED_WITH_OBSERVATIONS`
  - XML SHA-256: `5b0cdb2e6f0ace41b9e812e6370997f124fea41c0353af9f442a5f85697a9375`
  - CDR SHA-256: `0317d0289f439d76347a765df092b5d557fd3cae1415b083877b14853e69f098`
  - Fiscal sequence `07/F001` remains `next_number = 2` after artifact repair (no re-emission).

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
- [x] SUNAT beta live test accepted with CDR evidence
