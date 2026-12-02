# A.SPEC 0055 — Emitir nota de débito y demostrar aceptación SUNAT beta

> `risk: high` — introduce el documento tributario `08`, Catálogo 10,
> correlativos, cálculo incremental, firma, transporte, artefactos y una prueba
> destructiva real contra SUNAT beta. Requiere aprobación humana.

## WHY

Librefact ya puede emitir facturas y notas de crédito, pero no puede incrementar
tributariamente el valor de una factura mediante una nota de débito SUNAT. Un
ajuste interno o un XML local no es suficiente: la capacidad solo existe si una
factura nueva y su nota `08` atraviesan el servicio real de SUNAT beta y ambas
obtienen CDR aceptado.

## WHAT

Implementar el corte vertical completo de nota de débito SUNAT `08` para los
motivos oficiales `01` (intereses por mora), `02` (aumento en el valor) y `03`
(penalidades u otros conceptos) del Catálogo 10: prueba real primero, dominio y
API backend, XML/firma/transporte Greenter, artefactos, UI y E2E.

Verdad falsable: una prueba live crea primero una factura nueva, la envía y
demuestra su aceptación por SUNAT beta; luego crea sobre esa misma factura una
nota de débito `08`, la envía y demuestra su aceptación mediante CDR código `0`,
con XML/PDF/CDR propios y sin modificar la factura ni producir efectos ERP.

## SCOPE

- Escribir primero el test live SUNAT beta completo factura → nota `08`; debe
  fallar antes de implementar la capacidad y no puede aceptar una factura
  preexistente como sustituto del flujo.
- Catálogo 10 versionado con códigos `01`, `02` y `03` y reglas declarativas.
- Serie configurable `NOTA_DEBITO`/`08`, activa y con correlativo fiscal
  independiente por tenant, RUC, entorno, tipo y serie.
- Modelo fiscal independiente para cabecera, líneas incrementales, snapshot,
  referencia, estados, intentos, idempotencia y artefactos de nota de débito.
- Cálculo backend con `Decimal`: base incremental, IGV incremental y total;
  distribución de residuo determinista por líneas.
- API para crear/listar/leer, consultar balance/contexto, descargar artefactos,
  conciliar resultado incierto y reparar artefactos sin reenvío.
- Adaptador Greenter para mapear, generar, firmar y enviar XML UBL DebitNote
  tipo `08` a SUNAT beta y devolver XML firmado y CDR.
- PDF propio y storage separado del comprobante y de notas `07`.
- UI desde factura aceptada para elegir serie, motivo, sustento, monto y/o líneas,
  mostrar base/IGV/total calculados, estados y descargas.
- Pruebas unitarias, API, PostgreSQL, frontend, adaptador, E2E local y live beta.
- Migraciones únicamente en rutas canónicas descubiertas por `plugins:migrate`.

## OUT OF SCOPE

- Producción SUNAT; el despliegue inicial queda restringido a beta.
- Notas de débito sobre boletas o resúmenes diarios.
- Motivos futuros distintos de `01`, `02` y `03`.
- Modificar, reemitir o reemplazar el comprobante afectado.
- Intereses financieros compuestos, cronogramas de deuda o motor de cobranza.
- Stock, almacén, caja, pagos, cuentas por cobrar, contabilidad o asientos.
- Crear o exigir productos/clientes de catálogo.
- Cambiar reglas existentes de notas de crédito `07`.

## CONTRACT

### Orden obligatoria de implementación y evidencia

1. Crear `test_debit_note_sunat_beta_live.py` antes del código productivo.
2. El test obtiene autenticación y configuración desde variables de entorno.
3. Crea un pedido/factura nuevo con datos únicos y monto pequeño positivo.
4. Emite la factura a SUNAT beta, espera/consulta resultado y exige CDR `0`.
5. Usa el ID de esa emisión como `affected_document_id`; no admite un ID de
   factura proporcionado externamente para omitir los pasos 3–4.
6. Crea una nota `08` motivo `02`, espera/consulta y exige CDR `0`.
7. Verifica identidad, referencia, importes, hashes y descarga de artefactos de
   ambos documentos. Registra evidencia sin secretos.
8. Solo después se implementan backend, frontend y E2E local.

El test puede quedar `skip` por defecto para desarrollo, pero con
`LIBREFACT_REQUIRE_LIVE_SUNAT=1` cualquier prerrequisito ausente es `FAIL`, y no
se permite mock, fixture aceptada ni resultado sintético.

### Precondiciones fiscales

- Documento afectado: factura SUNAT tipo `01`, del tenant autenticado, estado
  `ACCEPTED` o `ACCEPTED_WITH_OBSERVATIONS`, entorno `BETA`, snapshot y líneas
  fiscales completos.
- RUC, receptor, moneda y referencia provienen del snapshot original.
- Serie `08` activa, certificado vigente, credenciales SOL y adaptador accesible.
- `Idempotency-Key` obligatorio.
- Motivo vigente del Catálogo 10.

### Entrada API

`POST /api/v1/plugins/ventas/fiscal/debit-notes`

```json
{
  "affected_document_id": "uuid-emision-factura",
  "series": "F001",
  "reason_code": "02",
  "reason": "AUMENTO EN EL VALOR",
  "amount": "11.80",
  "lines": [
    {"source_item_id": "uuid-linea-fiscal", "amount": "11.80"}
  ]
}
```

- `amount` y `lines[].amount` son incrementos brutos con IGV cuando la línea es
  gravada; no representan el nuevo total de la factura.
- Debe enviarse exactamente una modalidad: monto global o líneas.
- La UI no envía base ni IGV confiables; el backend los deriva usando la
  afectación y tasa fiscal de las líneas originales.

### Catálogo 10

| Código | Descripción oficial | Mecanismo mínimo |
|---|---|---|
| `01` | Intereses por mora | cargo global distribuido proporcionalmente |
| `02` | Aumento en el valor | cargo global o por líneas |
| `03` | Penalidades u otros conceptos | cargo global sustentado |

Cada nota persiste código, descripción, versión de catálogo y mecanismo. Las
reglas futuras no reinterpretan documentos históricos.

### Cálculo tributario

- Toda aritmética monetaria usa `Decimal`; `float` queda prohibido en cálculo.
- Se conserva precisión interna y se cuantiza a centavos solo en límites
  fiscales/persistencia definidos.
- Para líneas gravadas se deriva base e IGV del incremento bruto de forma
  determinista y se asigna cualquier residuo de centavo a una línea estable.
- Para cada línea y documento:

```text
total_incremental = taxable_incremental + igv_incremental
suma(lineas.total) = totals.total
suma(lineas.taxable) = totals.taxable
suma(lineas.igv) = totals.igv
```

- Importes deben ser positivos, finitos y representables; cero, negativos,
  NaN, infinitos y campos incompatibles se rechazan antes de reservar número.

### Identidad, idempotencia y concurrencia

- Tipo SUNAT fijo `08`.
- Correlativo independiente con clave `(tenant, RUC, entorno, 08, serie)`.
- Misma idempotency key + mismo payload devuelve la misma nota.
- Misma clave + payload distinto responde conflicto.
- El preflight ocurre antes de reservar correlativo.
- Timeout conserva identidad en `UNKNOWN`; conciliación consulta SUNAT y nunca
  reenvía ni consume otro número.

### XML y transporte SUNAT

- XML UBL DebitNote válido con `cbc:ID`, `cbc:IssueDate`, moneda,
  `cac:DiscrepancyResponse` (referencia, código Catálogo 10 y sustento),
  `cac:BillingReference` al `01 serie-número`, líneas incrementales, impuestos y
  `cac:RequestedMonetaryTotal` consistentes.
- Firma digital con certificado configurado y envío real mediante Greenter.
- Aceptación requiere respuesta tributaria y CDR código `0`; HTTP exitoso por sí
  solo no basta.
- XML firmado, PDF y CDR se almacenan con hashes SHA-256 y rutas propias.

### API de lectura y operación

- `GET /api/v1/plugins/ventas/fiscal/debit-notes`
- `GET /api/v1/plugins/ventas/fiscal/debit-notes/{note_id}`
- `GET /api/v1/plugins/ventas/fiscal/debit-notes/{note_id}/artifacts/{xml|pdf|cdr}`
- `POST /api/v1/plugins/ventas/fiscal/debit-notes/{note_id}/reconcile`
- `POST /api/v1/plugins/ventas/fiscal/debit-notes/{note_id}/repair-artifacts`

Las respuestas separan `transport_status` y `tax_status` y exponen entorno,
referencia, totales, código CDR, hashes y presencia de artefactos.

## INVARIANTS

```yaml
invariants:
  - la factura original y sus XML PDF CDR permanecen inmutables
  - una nota 08 es documento fiscal independiente y nunca una SalesOrder
  - tenant RUC entorno receptor moneda y referencia proceden de la factura afectada
  - beta y produccion no comparten correlativos idempotencia transporte ni storage
  - estado de transporte y estado tributario permanecen separados
  - timeout o conciliacion nunca reenvian ni consumen otro correlativo
  - ACCEPTED exige XML firmado y CDR codigo 0 persistidos
  - XML PDF CDR de 08 no sobrescriben artefactos de 01 ni 07
  - emitir 08 no escribe stock caja pagos cobranza contabilidad productos ni CRM
  - el flujo funciona sin filas de catalogo de producto o cliente
  - referencias entre tenants se responden como inexistentes
  - ningun mock sustituye factura nueva y nota 08 aceptadas por SUNAT beta
  - todas las identidades e importes fiscales se calculan del lado servidor
  - las capacidades existentes de factura y nota 07 siguen pasando sus pruebas
```

## VERIFICATION

Los tests se crean y ejecutan en este orden:

```bash
cd /home/lucas/Proyectos/librefact

# 1. LIVE REAL PRIMERO. Debe crear factura nueva y luego nota 08.
LIBREFACT_SUNAT_ENV=BETA \
LIBREFACT_REQUIRE_LIVE_SUNAT=1 \
LIBREFACT_LIVE_DEBIT_NOTE_SERIES=F001 \
LIBREFACT_API_URL=http://localhost:8000 \
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_debit_note_sunat_beta_live.py -q -s

# 2. Backend, dominio, API, Decimal, idempotencia, tenant y no efectos ERP.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_debit_note_calculation.py \
  plugins/ventas/facturacion/tests/test_debit_note_api.py \
  plugins/ventas/facturacion/tests/test_debit_note_idempotency.py \
  plugins/ventas/facturacion/tests/test_debit_note_tenant_isolation.py \
  plugins/ventas/facturacion/tests/test_debit_note_no_erp_side_effects.py -q

# 3. Migracion, secuencia, concurrencia, artefactos y conciliacion sin reenvio.
npm run plugins:migrate
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_debit_note_migrations.py \
  plugins/ventas/facturacion/tests/test_debit_note_sequence.py \
  plugins/ventas/facturacion/tests/test_debit_note_concurrency_postgres.py \
  plugins/ventas/facturacion/tests/test_debit_note_artifacts.py \
  plugins/ventas/facturacion/tests/test_debit_note_reconcile_no_resend.py -q

# 4. Adaptador: mapping, XML 08, firma, transporte, rechazo y timeout.
cd services/greenter-adapter
vendor/bin/phpunit \
  tests/DebitNoteMapperTest.php \
  tests/DebitNoteXmlTest.php \
  tests/DebitNoteTransportTest.php \
  tests/DebitNoteReconciliationTest.php
cd ../..

# 5. Frontend y build.
npm --prefix apps/web test -- --run debit-note
npm --prefix apps/web run build

# 6. E2E local backend + frontend + PostgreSQL real.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest tests/e2e/test_debit_note_full_flow.py -q

# 7. Regresion fiscal existente.
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest plugins/ventas/facturacion/tests -q

test ! -d plugins/ventas/facturacion/migrations
test -z "$(grep -R -E 'plugins\.(stock|crm|productos)|pos_|stk_|accounts_receivable|cash_' \
  plugins/ventas/facturacion/backend/debit_notes --include='*.py')"
```

Variables adicionales requeridas por el live test (token, cliente, ítem, serie
de factura u otras entradas operativas) deben validarse con nombres explícitos
al inicio del test. Con `LIBREFACT_REQUIRE_LIVE_SUNAT=1`, su ausencia falla.

Evidencia obligatoria sin secretos: IDs internos, `01 serie-número`, `08
serie-número`, referencia, importes, estados, códigos y descripciones CDR, hash
XML y hash CDR de ambos documentos.

## ROLLBACK

- Deshabilitar creación `08`, conservando lectura, descarga y conciliación de
  documentos ya emitidos.
- Retirar entrada UI y rutas de creación sin borrar documentos fiscales.
- Nunca borrar ni reutilizar correlativos, snapshots, XML, PDF, CDR o auditoría.
- El downgrade estructural se detiene si existen notas `08`; se conserva la
  información para cumplimiento tributario.
- Estados `UNKNOWN` quedan conciliables; rollback no los convierte en rechazados.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0055-emit-debit-note-sunat-beta.md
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
    - apps/web/src/debit-note.test.ts
    - apps/web/src/index.css
    - tests/e2e/test_debit_note_full_flow.py
  prohibited:
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - plugins/pos/**
    - plugins/ventas/backend/services/orders.py
    - plugins/ventas/backend/models.py
    - plugins/ventas/facturacion/migrations/**
    - cambios destructivos sobre tablas o artefactos fiscales existentes
    - credenciales certificados tokens o secretos en codigo tests logs o commits
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - documento SUNAT 08 y Catalogo 10
    - series correlativos calculo XML firma transporte CDR y storage
    - API UI y pruebas de notas de debito
    - test live que crea una factura beta real
  indirect:
    - configuracion de series y certificado SUNAT
    - factura afectada como referencia inmutable
    - adaptador fiscal compartido
  must_not_affect:
    - emision existente de facturas y boletas
    - notas de credito 07
    - comprobantes y artefactos historicos
    - pedidos ventas stock almacenes caja pagos cobranza y contabilidad
    - productos clientes y CRM
    - entorno SUNAT produccion
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0050-sunat-certificate-configuration.md
    - A-SPECS/0054-persist-and-repair-fiscal-emission-items.md
  must_compose_with:
    - A-SPECS/0052-emit-credit-note-api-beta.md
    - nucleo existente de factura firma Greenter transporte y CDR
  systemic_invariants:
    - 01 07 y 08 mantienen identidades correlativos y artefactos independientes
    - toda nota referencia un snapshot fiscal inmutable del mismo tenant RUC y entorno
    - conciliacion consulta y nunca duplica documentos fiscales
  composition_checks:
    - factura nueva aceptada y nota 08 referenciada aceptada en SUNAT beta
    - regresion completa de facturas y notas 07
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/debit_notes/
    - plugins/ventas/facturacion/frontend/debit-notes/
    - services/greenter-adapter/src/DebitNote/
```

## Traceability

- Requirement: emitir nota de débito 08 Catálogo 10 sobre una factura nueva y demostrar aceptación real de ambos documentos por SUNAT beta
- owner: Lucas
- approver: Lucas
- Commit: `0b3175b` (raíz), `a6126e6` (ventas), `a02d447` (web)
- Deployment: solo SUNAT beta hasta aprobación humana de evidencia live
- Live evidence SUNAT beta (2026-12-02): factura `a776be78-04d7-48ee-8501-183794d916e3`, `01 F001-10`, ACCEPTED, CDR `0`, XML SHA-256 `88c90f8c2b1689ff2143ceb523a262fb849856b320a59647ff94b4a4b130663c`, CDR SHA-256 `a588d33b0da7c272e773b10bfccbec52e6edda59128a23f1598d8382e697820a`; nota `ee4f9456-6c7d-44b4-9672-ecd1ce5294a7`, `08 F001-2`, referencia `F001-10`, total PEN 1.18, ACCEPTED, CDR `0`, XML SHA-256 `fc0fb74f4fe3b0e8cdd070773f9b08aa8400a8a59ad1d984dc37edfaef1c2510`, CDR SHA-256 `51b2927d64e4d0b4eed719b2fbd38a6f42b1c4478d2902bc1a75eff6161e54b4`. Sin secretos.

## Definition of Done

- [x] El test live se escribió antes del código productivo
- [x] Factura nueva aceptada por SUNAT beta con CDR `0`
- [x] Nota de débito `08` aceptada por SUNAT beta con CDR `0`
- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed
- [x] Rollback / compensation is honest
- [x] Composition checks passed
- [x] Backend, frontend y E2E completos
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability y evidencia live establecidas
