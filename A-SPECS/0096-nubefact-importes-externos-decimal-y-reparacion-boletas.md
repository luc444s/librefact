# A.SPEC 0096 — Transportar importes externos de Nubefact con Decimal y reparar boletas en ERROR

> `risk: high` — Cambia la validación fiscal del adaptador, el cálculo/serialización de importes de compatibilidad Nubefact y ejecuta una reparación de datos sobre emisiones reales en `ERROR`.
>
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

En producción, 69 boletas de la integración Nubefact quedaron en `ERROR` con el mensaje engañoso `[Errno 2] No such file or directory: '/app/services/greenter-adapter'` aunque el adaptador respondió HTTP 400 en pocos milisegundos. Los rechazos reales fueron:

- 68 casos con `cliente_tipo_de_documento=1` y `cliente_numero_de_documento="VARIOS"` (6 caracteres), aunque el XML/SUNAT usa el DNI genérico de 8 dígitos `00000000`.
- 2 casos con importes incoherentes enviados por el sistema externo (`total != total_gravada + total_igv`), incluido `B001-126212` con diferencia nominal de un céntimo que el validador en `float` evaluó como `0.010000000000001563 > 0.01`.

El sistema externo es la fuente de verdad de los importes: tutofact debe transportar los importes declarados por el externo sin recalcularlos ni rechazarlos por coherencia aritmética; si SUNAT no los acepta, el CDR se devuelve al externo. La única normalización admitida es de formato documental (`"VARIOS"` → `"00000000"`). Además, la aritmética monetaria del camino Nubefact debe dejar de usar `float` y usar `Decimal`.

## WHAT

Las boletas de la API compatible Nubefact aceptan `cliente_numero_de_documento` `"VARIOS"` o `"00000000"` como DNI genérico y lo emiten siempre como `"00000000"`; los importes declarados por el externo (`items[].igv`, `items[].total`, `total_gravada`, `total_igv`, `total`) se conservan sin recálculo ni validación aritmética y se transportan al XML; la aritmética monetaria del camino Nubefact usa `Decimal`; y las emisiones `ERROR` existentes de boletas por `"VARIOS"` quedan con payload normalizado y reintentables por el flujo existente.

## SCOPE

- Aceptar en boletas (`tipo_de_comprobante=2`) y notas de boleta el DNI `"VARIOS"`/`"00000000"` y normalizarlo a `"00000000"` en el payload enviado al adaptador y en el XML.
- Eliminar la validación aritmética de totales en el adaptador: no rechazar por `total != taxable + igv` ni por `item.total != unit_value * quantity - discount + igv`. Mantener validaciones estructurales: campos obligatorios, tipos numéricos, cantidades positivas, serie/documento/RUC/fecha válidos, moneda PEN, entorno válido.
- Permitir `totals.total = 0` (operaciones gratuitas) sin rechazo estructural.
- Usar `Decimal` en `nubefact_compat` (`contract.py`, `legacy.py`, `mapper.py`, `order_bridge.py`, `orchestrator.py`) y en la construcción del payload fiscal (`sales_mapper.py`, `emissions.py`) para transportar exactamente los importes declarados por el externo.
- No recalcular ni sustituir los importes proporcionados por el externo al armar el payload del adaptador; usar `total_gravada`, `total_igv`, `total` e `items[].igv`/`items[].total` recibidos cuando estén presentes.
- Mantener la idempotencia/replay de `nubefact_compat` compatible con la representación Decimal.
- Añadir una migración de datos que normalice `request_payload` de la emisión y `customer_document_number` del pedido para boletas `ERROR` afectadas por `"VARIOS"`, conservando su correlativo y estado `ERROR` para reintento controlado.
- No crear servicios ni workers nuevos. Si la implementación requiriera un ejecutable nuevo, deberá ser un binario Rust y quedar incluido en `.github/workflows/rust-binaries.yml`; no se permite nueva lógica de negocio en un servicio Python nuevo.

## OUT OF SCOPE

- Cambiar la política de `UNKNOWN`/`REJECTED`/`ACCEPTED` o reenviar automáticamente estados ambiguos.
- Recalcular impuestos o corregir importes incoherentes enviados por el externo.
- Enviar automáticamente las boletas reparadas a SUNAT desde la migración.
- Cambiar el contrato de facturas (RUC 6/11 dígitos), notas de crédito/débito, GRE o anulaciones.
- Refactorizar el frontend o el worker Rust.
- Migrar toda la contabilidad de ventas fuera del camino Nubefact a `Decimal`.

## CONTRACT

- Para `generar_comprobante` tipo boleta (`tipo_de_comprobante=2`), `cliente_tipo_de_documento=1` acepta `cliente_numero_de_documento` `"VARIOS"` (sin distinguir mayúsculas/espacios externos) y `"00000000"`; ambos se emiten como `"00000000"`.
- El adaptador acepta payloads válidos estructuralmente aunque `totals.total != totals.taxable + totals.igv` o un `item.total` no sea igual a `unit_value * quantity - discount + igv`; esos valores se conservan en el XML.
- El payload del adaptador usa los importes declarados por el externo cuando están presentes; si un importe no viene, solo entonces se completa según la regla existente.
- La aritmética monetaria del camino Nubefact se realiza con `Decimal` cuantizado con `ROUND_HALF_UP` a la escala monetaria (2 decimales para importes, 4 para valor unitario); en la frontera JSON se serializa como número JSON, no como string.
- La migración normaliza `.request_payload` de `fiscal_emissions` (`document_type='BOLETA'`, `status='ERROR'`, `customer.document_number='VARIOS'`/`customer.document_type='1'`) reemplazando el número por `"00000000"`, y actualiza `ventas_orders.customer_document_number` de los pedidos asociados. Mantiene `status='ERROR'` y el correlativo.
- Tras la migración, el payload normalizado de una emisión reparada pasa la validación del adaptador y puede reintentarse mediante `POST /api/v1/plugins/ventas/emissions/{id}/retry` o `retry_emission`.

## INVARIANTS

```yaml
invariants:
  - "Las facturas siguen exigiendo cliente tipo 6 y número de 11 dígitos."
  - "Las series, correlativos, pedidos y stock no cambian de identidad ni de numeración."
  - "UNKNOWN sigue sin reenviarse automáticamente; REJECTED/CDR no se reconcilia como aceptado."
  - "El adaptador no contacta SUNAT durante las pruebas de validación/firma."
  - "Los secretos y certificados nunca se incluyen en respuestas, logs ni migraciones."
  - "La API compatible Nubefact conserva sus claves de respuesta y auditoría sin secretos."
  - "No se crearán nuevos servicios Python; cualquier ejecutable nuevo es Rust y se compila en Actions."
  - "Los importes declarados por el externo no se modifican por redondeo ni recálculo interno."
```

## VERIFICATION

```bash
cd services/greenter-adapter && vendor/bin/phpunit tests
.venv/bin/python -m pytest plugins/nubefact_compat/tests plugins/ventas/facturacion/tests -q
git diff --check
```

## ROLLBACK

- Revertir el commit restaura validadores, mapeo y migración.
- La migración de datos es de normalización textual reversible: puede guardar respaldo lógico en la propia migración (o hacer `VARIOS` → `00000000` y documentar que la reversión no es necesaria porque `00000000` es el valor fiscal canónico). No cambia estados fiscales ni envía documentos; las emisiones reparadas siguen en `ERROR` hasta que el operador reintente.
- Si se requiere compensar, actualizar en la tabla `fiscal_emissions`/`ventas_orders` solo registros con `document_type='BOLETA'`, `status='ERROR'` y payload normalizado.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/nubefact_compat/backend/services/contract.py
    - plugins/nubefact_compat/backend/services/legacy.py
    - plugins/nubefact_compat/backend/services/mapper.py
    - plugins/nubefact_compat/backend/services/order_bridge.py
    - plugins/nubefact_compat/backend/services/orchestrator.py
    - plugins/nubefact_compat/migrations/0006_repair_error_boletas_varios.py
    - plugins/nubefact_compat/tests/**
    - plugins/ventas/facturacion/backend/services/sales_mapper.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - plugins/ventas/facturacion/tests/**
    - services/greenter-adapter/src/Http/EmitDocumentEndpoint.php
    - services/greenter-adapter/src/Validation/EmitDocumentPayloadValidator.php
    - services/greenter-adapter/src/Mapping/EmitDocumentRequestMapper.php
    - services/greenter-adapter/src/Mapping/EmitDocumentGreenterMapper.php
    - services/greenter-adapter/tests/**
    - .github/workflows/rust-binaries.yml
    - services/fiscal-repair/**
  prohibited:
    - plugins/fiscal_queue/**
    - plugins/fiscal_annulments/**
    - plugins/gre/**
    - plugins/stock/**
    - services/sunat-worker/**
    - services/greenter-adapter/vendor/**
    - plugins/nubefact_compat/migrations/0001-0005*
    - secrets/**
    - .env
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - API compatible Nubefact (generar_comprobante)
    - Validación/firma del adaptador Greenter
    - payloads de emisiones de boletas ERROR
  indirect:
    - Pedidos creados desde Nubefact
    - Reintentos de emisiones ERROR
    - Reconciliación del worker sobre emisiones existentes
  must_not_affect:
    - plugins/fiscal_queue/**
    - plugins/fiscal_annulments/**
    - plugins/gre/**
    - plugins/stock/**
    - services/sunat-worker/**
    - facturas con RUC de 11 dígitos
    - estados UNKNOWN/REJECTED finales
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0071
    - 0076
  must_compose_with:
    - 0071
    - 0076
  systemic_invariants:
    - "La compatibilidad Nubefact sigue siendo una capa delgada sobre el dominio fiscal existente."
    - "Greenter/adaptador no construye transporte durante validación/firma."
    - "El worker Rust no emite ni reenvía comprobantes."
  composition_checks:
    - "Un fixture Nubefact de boleta con cliente_numero_de_documento='VARIOS' produce payload adapter/XML con '00000000'."
    - "Un fixture con total incoherente no es rechazado por el validador del adaptador y sus importes llegan intactos al XML."
    - "El payload normalizado de una emisión ERROR de boleta pasa el validador del adaptador."
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/nubefact_compat/backend/services/
    - plugins/ventas/facturacion/backend/services/
    - services/greenter-adapter/src/
```

## Traceability

- Requirement: aceptar boletas con DNI `VARIOS`/`00000000`, no recalcular ni validar aritméticamente importes externos, usar Decimal en el camino Nubefact, reparar boletas `ERROR` afectadas y mantener el no reenvío de `UNKNOWN`; sin nuevos servicios Python (nuevos ejecutables solo Rust vía Actions).
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: pendiente
- Deployment: pendiente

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
