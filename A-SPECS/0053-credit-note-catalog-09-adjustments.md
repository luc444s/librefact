# A.SPEC 0053 — Ajustes de nota de crédito según Catálogo 09

> `risk: high` — amplía el documento fiscal `07` con motivos, cálculo tributario,
> control acumulado por línea y transporte. Requiere aprobación humana y pruebas
> reales en SUNAT beta.

## WHY

Hoy la nota de crédito solo permite anulación total (`01`). No se puede corregir
una descripción, aplicar un descuento, devolver parcialmente, disminuir el valor
ni corregir condiciones de pago de una factura ya emitida. Implementar solo el
selector de motivo produciría notas inválidas o sobreajustes.

## WHAT

Ampliar el módulo de notas de crédito para emitir los motivos `01–07`, `09` y
`13` del Catálogo SUNAT 09. Cada motivo se clasifica en un mecanismo de ajuste:
reversión completa, corrección descriptiva, descuento global, descuento por
ítem, devolución total/parcial, disminución de valor o corrección de cuotas. El
backend calcula impuestos y totales con `Decimal`, valida saldos acumulados por
documento y por línea bajo bloqueo transaccional, y nunca confía en importes del
frontend.

## SCOPE

- Catálogo 09 versionado con vigencia y reglas declarativas para los códigos
  implementados.
- Nuevas tablas/columnas para líneas fiscales originales, líneas ajustadas,
  efecto monetario, correcciones descriptivas y condiciones de pago.
- Migración canónica en `plugins/ventas/migrations` que:
  - crea `fiscal_emission_items` y backfill determinista desde el snapshot de
    emisiones existentes;
  - agrega efecto monetario y metadatos de ajuste a `fiscal_credit_notes`.
- API de creación ampliada para los motivos, con idempotencia.
- Cálculo tributario con `Decimal` (base, IGV, total) y distribución
  proporcional con ajuste de residuo por línea.
- Validación por motivo, comprobante afectado y afectación tributaria.
- Control acumulado monetario y por línea (cantidades e importes), incluyendo
  notas `PENDING`, `UNKNOWN` y aceptadas.
- Adaptador Greenter: XML `07` con motivo, líneas y totales ajustados; soporte
  de corrección de cuotas cuando el comprobante original sea crédito.
- UI para elegir motivo, capturar monto/porcentaje o líneas/cantidades,
  correcciones descriptivas y condiciones de pago, mostrando saldos y errores
  del backend.
- Pruebas backend, frontend, adaptador, concurrencia y E2E.

## OUT OF SCOPE

- Nota de débito `08`.
- Motivos `08` (bonificación), `10`, `11`, `12`.
- Notas sobre boletas en este corte.
- Stock, inventario, almacenes, caja, pagos, cobranza o contabilidad.
- Productos o clientes de catálogo.
- Modificar el comprobante original.

## CONTRACT

### Entrada normalizada

```json
{
  "affected_document_id": "id",
  "series": "F001",
  "reason_code": "09",
  "reason": "sustento",
  "amount": "10.00",
  "percentage": "5.00",
  "lines": [
    { "source_item_id": "id", "quantity": "1", "amount": "10.00" }
  ],
  "description_corrections": [
    { "source_item_id": "id", "description": "nueva descripción" }
  ],
  "payment_terms": {
    "installments": [{ "number": 1, "amount": "118.00", "due_date": "2027-01-15" }]
  }
}
```

Los campos no aplicables al motivo deben rechazarse. `series` debe ser una serie
activa `NOTA_CREDITO` del tenant.

### Mecanismos y reglas

| Código | Mecanismo | Obligatorio | Efecto monetario |
|---|---|---|---|
| 01 | Reversión completa | nada adicional | saldo total restante |
| 02 | Reversión completa por RUC | nada adicional | saldo total restante |
| 03 | Corrección descriptiva | `description_corrections` | 0 |
| 04 | Descuento global | `amount` o `percentage` | monto calculado |
| 05 | Descuento por ítem | `lines[].amount` | suma de líneas |
| 06 | Devolución total | `lines` con todas las cantidades | valor total de líneas |
| 07 | Devolución parcial | `lines[].quantity` | valor de cantidades |
| 09 | Disminución de valor | `amount` | monto calculado |
| 13 | Corrección de cuotas | `payment_terms.installments` | 0 |

Reglas adicionales:

- `01` y `02` exigen que el saldo restante sea exactamente el total afectado
  pendiente y consumen todo el saldo.
- `03` exige al menos una corrección, no cambia importes y no consume saldo
  monetario.
- `04`: si llega porcentaje, se calcula sobre el valor de venta del comprobante;
  si llega monto, se interpreta como total con IGV. No se aceptan ambos.
- `05`: cada monto por línea es con IGV; debe asignarse a un `source_item_id`.
- `06`: todas las cantidades restantes de todas las líneas; no admite cantidades
  parciales.
- `07`: cantidades positivas y no mayores al saldo por línea.
- `09`: disminución monetaria; no admite líneas ni porcentaje.
- `13`: solo factura a crédito con cuotas; la nota tiene total 0 y reemplaza el
  cronograma. Si la factura no modela crédito/cuotas, responde `422`.
- La suma de efectos monetarios de notas reservadas no puede superar el total
  del comprobante.
- La suma de cantidades devueltas por línea no puede superar la cantidad
  original.
- Los importes se calculan con `Decimal` y `ROUND_HALF_UP` a 2 decimales; la
  distribución global usa el método de mayor residuo para que la suma por línea
  coincida exactamente con el total.
- La afectación tributaria (`10`, `20`, `30`, etc.) determina si hay IGV.
- Ningún importe del cliente se usa como total final.

### Estados

La nota conserva `transport_status` y `tax_status` separados. Una nota con
efecto monetario reserva su importe desde `PENDING/UNKNOWN` hasta conciliación.

## INVARIANTS

```yaml
invariants:
  - El comprobante original y sus líneas fiscales son inmutables.
  - Cada línea ajustada referencia una línea fiscal original; nunca un producto.
  - Emitir o conciliar no toca stock, inventario, almacenes, caja, pagos, cobranza ni contabilidad.
  - La emisión funciona sin productos ni clientes registrados.
  - Tenant, RUC, entorno y moneda coinciden con el comprobante afectado.
  - Un motivo no aplicable o un campo fuera de contrato responde 422 sin consumir correlativo.
  - Los totales se recalculan en backend con Decimal.
  - La suma de notas reservadas nunca excede el total ni las cantidades por línea.
  - Dos notas concurrentes no pueden sobreajustar el mismo comprobante.
  - La corrección descriptiva no altera base, IGV ni total.
  - La corrección de cuotas no altera el total del comprobante.
  - Notas desconocidas reservan efecto hasta conciliación.
  - Idempotency-Key más hash de payload identifica una sola nota.
  - BETA y PRODUCTION permanecen aislados.
  - Nunca se emite una segunda nota por timeout; se concilia.
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact

PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_catalog09.py \
  plugins/ventas/facturacion/tests/test_credit_note_decimal_calculation.py \
  plugins/ventas/facturacion/tests/test_credit_note_line_accumulation.py \
  plugins/ventas/facturacion/tests/test_credit_note_reason_validation.py \
  plugins/ventas/facturacion/tests/test_credit_note_concurrency_postgres.py \
  plugins/ventas/facturacion/tests/test_credit_note_api.py \
  plugins/ventas/facturacion/tests/test_credit_note_idempotency.py -q

npm run plugins:migrate
npm run typecheck
npm --prefix apps/web test -- --run credit-note

cd services/greenter-adapter
vendor/bin/phpunit tests/CreditNoteMapperTest.php tests/CreditNoteXmlTest.php tests/CreditNoteTransportTest.php
cd ../..

test -z "$(grep -R -E 'plugins\.(stock|crm|productos)|pos_|stk_|accounts_receivable|cash_' \
  plugins/ventas/facturacion/backend/credit_notes --include='*.py')"

# Live SUNAT beta: una nota representativa (07 o 09) contra factura beta con saldo.
LIBREFACT_SUNAT_ENV=BETA LIBREFACT_REQUIRE_LIVE_SUNAT=1 \
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_credit_note_partial_sunat_beta_live.py -q -s
```

La prueba beta debe aportar evidencia de: motivo, líneas, total acreditado,
estado tributario, CDR y ausencia de cambios en el comprobante original.

## ROLLBACK

- Deshabilitar creación de los nuevos motivos conservando lectura, conciliación y
  descarga de notas existentes.
- Revertir UI y validaciones nuevas.
- No borrar notas, líneas ajustadas, XML, PDF, CDR ni auditoría.
- Downgrade estructural solo si no existen notas nuevas.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/ventas/facturacion/backend/credit_notes/**
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/facturacion/backend/schemas/**
    - plugins/ventas/facturacion/backend/services/**
    - plugins/ventas/facturacion/frontend/**
    - plugins/ventas/facturacion/tests/**
    - plugins/ventas/migrations/**
    - services/greenter-adapter/src/CreditNote/**
    - services/greenter-adapter/src/Http/**
    - services/greenter-adapter/src/Validation/**
    - services/greenter-adapter/tests/**
    - apps/web/src/credit-note.test.ts
  prohibited:
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - plugins/pos/**
    - plugins/ventas/backend/services/orders.py
    - plugins/ventas/backend/models.py
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - notas de crédito 07
    - cálculo tributario y artefactos
    - saldos por documento y por línea
  indirect:
    - historial fiscal de facturas
    - series y correlativos 07
  must_not_affect:
    - comprobante original
    - stock, almacenes, caja, pagos, cobranza
    - productos y clientes
    - producción
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0052-emit-credit-note-api-beta.md
  must_compose_with:
    - artefactos XML/PDF/CDR y conciliación existentes
    - certificado y transporte SUNAT beta
  systemic_invariants:
    - el efecto acumulado por línea y total nunca excede el comprobante
    - una corrección no monetaria no consume saldo
  composition_checks:
    - E2E de nota parcial con descarga de artefactos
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
    - services/greenter-adapter/src/CreditNote/
```

## Traceability

- Requirement: corregir o reducir el valor de un comprobante emitido con Catálogo 09
- owner: Lucas
- approver: Lucas
- Commit: `0b3175b` (raíz), `a6126e6` (ventas), `a02d447` (web)
- Deployment: SUNAT beta antes de producción
- Live evidence (SUNAT beta):
  - Note ID: `7ad67255-44d2-4b98-8657-44082ebc5f5c`
  - Document: `07 F001-2`, reason `09`, affected `01 F001-4`
  - Total: `1.00`, CDR `0` — accepted
  - Transport `DELIVERED`; tax `ACCEPTED_WITH_OBSERVATIONS`
  - XML SHA-256: `2f2040b08b29bd496c0be2c32504d1e223df44ad490c48e7d95e9c2f880369eb`
  - CDR SHA-256: `38f27faba852ae77214f89c385c4f0fadefdd499174ff2ac1783f6c7ca2c10fc`
  - Original F001-4 unchanged (status `ACCEPTED`, XML hash `5685e037…`)
  - Sequence `07/F001` advanced once to `3`; idempotent retry reused the same note.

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
- [x] SUNAT beta evidence recorded
