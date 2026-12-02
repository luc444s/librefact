# A.SPEC 0054 — Persistir y reparar líneas fiscales para notas de crédito

> `risk: high` — corrige una invariante fiscal central, materializa snapshots
> inmutables y repara datos ya emitidos. Requiere aprobación humana antes de
> integrar o desplegar.

## WHY

Las emisiones creadas después de la migración `0016` guardan
`fiscal_emissions.request_payload`, pero el flujo de emisión no crea sus filas
en `fiscal_emission_items`. El endpoint de saldo de notas de crédito exige esas
filas y falla con `Líneas fiscales originales no encontradas`. En la UI el fallo
queda oculto: desaparecen los totales y «Emitir nota de crédito» permanece
deshabilitado sin explicación.

El caso diagnosticado `FACTURA F001-7` está aceptado, tiene snapshot y totales
válidos (`13.00 = 11.02 + 1.98`), pero tiene cero líneas fiscales materializadas.

## WHAT

Garantizar que toda nueva emisión fiscal con snapshot tenga una copia inmutable
de cada línea en `fiscal_emission_items`, y reparar de forma idempotente las
emisiones existentes a las que les falten esas filas. El saldo de una factura
aceptada con líneas válidas debe poder consultarse inmediatamente y habilitar la
nota de crédito cuando exista saldo y una serie `07` activa. Si el saldo no puede
cargarse, la UI debe mostrar el error real y ofrecer reintento, nunca bloquear en
silencio.

## SCOPE

- Extraer o implementar una única rutina backend para materializar
  `FiscalEmissionItem` desde el snapshot fiscal persistido.
- Usar `Decimal` y reglas explícitas de cuantización compatibles con las
  columnas fiscales; no introducir cálculos monetarios con `float`.
- Invocar la materialización al crear una emisión nueva, antes de completar la
  operación de emisión.
- Reparar idempotentemente emisiones existentes con snapshot pero sin líneas,
  incluyendo `F001-7`, sin cambiar el comprobante ni reenviarlo a SUNAT.
- Hacer que el endpoint de balance pueda recuperar una emisión histórica
  reparable y devuelva un error explícito si el snapshot no contiene líneas.
- Mostrar en `CreditNoteSection` los estados de carga/error del balance y una
  acción de reintento.
- Pruebas backend y frontend de regresión.

## OUT OF SCOPE

- Reenviar, anular o modificar comprobantes aceptados por SUNAT.
- Cambiar los motivos o cálculos del Catálogo 09.
- Cambiar correlativos, series, certificados o credenciales SUNAT.
- Migrar en esta A.SPEC todos los importes del sistema a precisión subcéntimo.
- Notas de débito, boletas, inventario, caja, cobranza o contabilidad.
- Corregir el error independiente de redondeo observado en `F001-6`.

## CONTRACT

### Materialización

Precondiciones:

- Existe una `FiscalEmission` persistida.
- `request_payload` es JSON válido y contiene `items`.
- Cada elemento de `items` contiene los datos fiscales necesarios para una
  línea: descripción, cantidad, valor unitario, subtotal, IGV y total.

Postcondiciones:

- Existe exactamente una `FiscalEmissionItem` por posición del snapshot.
- La clave lógica `(emission_id, line_number)` no se duplica.
- Repetir la materialización no modifica ni duplica filas existentes.
- `snapshot_json` conserva la línea fuente de forma canónica y auditable.
- Cantidades, valores e importes se convierten con `Decimal(str(value))` y se
  cuantizan conforme al esquema, nunca mediante aritmética binaria `float`.

### Emisiones nuevas

Una emisión nueva materializa sus líneas en la misma transacción que crea
`fiscal_emissions`. Un fallo de materialización impide confirmar una emisión
incompleta; no se envía a SUNAT un documento cuya representación local requerida
para ajustes posteriores no pudo persistirse.

### Reparación histórica

Al solicitar balance para una emisión con snapshot y sin líneas, el backend
materializa las líneas faltantes idempotentemente en la transacción actual. Esta
reparación es exclusivamente local: no llama al adaptador ni incrementa intentos
de envío. Si `items` falta, está vacío o es inválido, responde con error de
dominio explícito y no inventa líneas.

### UI

- Mientras el balance carga, se muestra `Cargando saldo…` y el botón permanece
  deshabilitado.
- Si falla, se muestra el mensaje de error y un botón `Reintentar saldo`.
- Si carga, conserva las reglas actuales: requiere saldo positivo y serie `07`
  activa.

## INVARIANTS

```yaml
invariants:
  - una reparación local nunca reenvía ni altera el estado fiscal del comprobante SUNAT
  - request_payload y las líneas fiscales ya persistidas permanecen inmutables
  - la materialización repetida no crea duplicados por emission_id y line_number
  - los cálculos y reservas existentes de notas de crédito conservan sus reglas Catálogo 09
  - el aislamiento por tenant se mantiene en balance, emisión y reparación
  - correlativos y secuencias de factura y nota de crédito no cambian
  - las notas de crédito ya emitidas y sus artefactos XML PDF CDR no se modifican
```

## VERIFICATION

1. Prueba unitaria de materialización desde payload con una y varias líneas,
   comprobando precisión, numeración y snapshot.
2. Prueba de idempotencia: dos invocaciones producen el mismo conjunto sin
   duplicados ni mutaciones.
3. Prueba del flujo `emit_order`: una emisión nueva persiste sus líneas antes de
   llamar o completar el adaptador; si la materialización falla, no se llama al
   adaptador.
4. Prueba de balance histórico: una emisión con snapshot y cero líneas se repara
   y devuelve total, base, IGV, saldo y líneas correctos.
5. Prueba negativa: snapshot sin `items` devuelve error explícito y no crea
   datos sintéticos.
6. Prueba de no reenvío: reparar no llama `adapter_client.emit_document`, no
   cambia `status` ni `attempt_count`.
7. Prueba frontend para carga, error visible/reintento y habilitación posterior.
8. Ejecutar:

```bash
.venv/bin/pytest -q plugins/ventas/facturacion/tests
npm --prefix apps/web test -- --run src/credit-note.test.ts
npm --prefix apps/web run build
```

9. Verificación operacional en la base local diagnosticada:

```sql
SELECT count(*)
FROM fiscal_emission_items
WHERE emission_id = '944cfb67-5efb-48cf-87d8-ffd69bd929a4';
```

Debe ser igual al número de elementos de `request_payload::jsonb->'items'`, y la
consulta de balance para `F001-7` debe devolver `13.00`, `11.02`, `1.98` y saldo
positivo sin reenviar el comprobante.

## ROLLBACK

- Revertir el código de materialización automática, reparación y presentación
  de errores.
- Las filas reparadas no se eliminan durante rollback: son copias auditables del
  snapshot fiscal original y eliminarlas reintroduciría la inconsistencia.
- Si se detecta una materialización incorrecta, detener emisión/notas de crédito,
  identificar filas por `emission_id`, comparar contra `request_payload` y
  corregir mediante una migración compensatoria auditada; nunca editar
  comprobantes ni reenviarlos automáticamente.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/ventas/facturacion/backend/services/emission_items.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/credit_notes/service.py
    - plugins/ventas/facturacion/backend/credit_notes/router.py
    - plugins/ventas/facturacion/frontend/components/CreditNoteSection.tsx
    - plugins/ventas/facturacion/tests/**
    - apps/web/src/credit-note.test.ts
    - plugins/ventas/migrations/0017_repair_missing_fiscal_emission_items.py
  prohibited:
    - services/greenter-adapter/**
    - plugins/ventas/backend/models.py
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/facturacion/backend/credit_notes/calculation.py
    - plugins/configuracion/**
    - cambios de esquema fuera de una migracion canonica de ventas
    - reenvio automatico de comprobantes SUNAT
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - persistencia de emisiones fiscales y sus lineas inmutables
    - consulta de saldo para notas de credito
    - estado y errores del boton Emitir nota de credito
    - reparacion local de emisiones historicas sin lineas
  indirect:
    - creacion y calculo posterior de notas de credito Catálogo 09
    - despliegues que ejecuten la migracion de reparacion
  must_not_affect:
    - transporte y estado SUNAT de facturas ya emitidas
    - correlativos de facturas y notas de credito
    - calculos Catálogo 09 existentes
    - aislamiento multi-tenant
    - artefactos XML PDF CDR existentes
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0053-credit-note-catalog-09-adjustments.md
  must_compose_with:
    - A-SPECS/0052-emit-credit-note-api-beta.md
  systemic_invariants:
    - toda nota de credito referencia lineas fiscales inmutables del comprobante afectado
    - ninguna reparacion local provoca un segundo envio SUNAT
  composition_checks:
    - ejecutar la suite completa de facturacion y notas de credito
    - verificar balance y apertura del formulario sobre una factura creada despues de 0016
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/emission_items.py
```

## Traceability

- Requirement: una factura nueva aceptada debe permitir nota de crédito y nunca quedar bloqueada por ausencia de líneas fiscales internas
- owner: Lucas
- approver: Lucas
- Commit: `0b3175b` (raíz), `a6126e6` (ventas), `a02d447` (web)
- Verification note: suite local de ventas y web ejecutada; la comprobación operacional de `F001-7` no se re-ejecutó en este pase.
- Deployment: ejecutar migración canónica de ventas y verificar F001-7 antes de habilitar emisión de notas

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
