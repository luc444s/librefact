# A.SPEC 0097 — Reintentar automáticamente emisiones ERROR previas al transporte desde el worker SUNAT

> `risk: high` — El worker pasa a disparar reintentos de emisiones reales hacia SUNAT; un filtro demasiado amplio podría reenviar documentos ambiguos.
>
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Tras el incidente de `greenter-adapter`, 69 boletas quedaron en `ERROR` con el mensaje `[Errno 2] No such file or directory: '/app/services/greenter-adapter'`. La migración `0006` normalizó sus payloads, pero siguen en `ERROR` y el `sunat-worker` solo reconcilia `UNKNOWN`. El operador necesita que el worker reintente automáticamente esos fallos que ocurrieron **antes del transporte** (nunca llegaron a SUNAT), sin tocar `UNKNOWN` ni reenvíos ambiguos.

## WHAT

El `sunat-worker` invoca periódicamente un endpoint interno autenticado con token de worker que reintenta, en lotes acotados, únicamente emisiones `ERROR` de factura/boleta con `attempt_count = 1`, sin CDR, cuyo `sunat_error_message` corresponda a fallo previo al transporte del adaptador Greenter (`/app/services/greenter-adapter` o `No se pudo contactar al adaptador fiscal`). El reintento usa el flujo existente `retry_emission`; el worker registra el conteo y tolera errores HTTP sin caerse.

## SCOPE

- Endpoint interno `POST /api/v1/plugins/fiscal_queue/internal/fiscal-jobs/retry-pre-transport` en `plugins/fiscal_queue/backend/router.py`, protegido por `X-Fiscal-Worker-Token` con la misma validación que los demás endpoints internos.
- Servicio en `plugins/ventas/facturacion/backend/services/emissions.py` para seleccionar y reintentar el lote elegible, con `FOR UPDATE SKIP LOCKED` o selección segura equivalente, límite configurable por env `LIBREFACT_FISCAL_PRETRANSPORT_RETRY_BATCH` (default 5, máximo 20).
- Filtro estricto: `status='ERROR'`, `document_type IN ('FACTURA','BOLETA')`, `attempt_count = 1`, `cdr_zip_path IS NULL`, `cdr_response_code IS NULL`, `sunat_error_message` coincide con fallo previo al transporte del adaptador. Nunca selecciona `UNKNOWN`, `ACCEPTED`, `REJECTED`, `SENDING` ni CDR existente.
- Cada emisión se procesa con `retry_emission`; un fallo en una no impide continuar con las demás; se hace `commit` por emisión o por lote de forma consistente.
- El worker Rust (`services/sunat-worker/src/client.rs` y `runner.rs`) llama al nuevo endpoint en cada ciclo del sweeper (después de `sweep`), registra `retried` y tolera HTTP/transporte fallido como advertencia.
- Tests Python y Rust para autenticación, filtro, límite de lote, no selección de UNKNOWN/CDR/attempt_count>1, y parseo/log del cliente worker.

## OUT OF SCOPE

- Reenviar `UNKNOWN`, `REJECTED`, `ACCEPTED` o emisiones con CDR.
- Crear un nuevo `job_type` en `fiscal_queue` o una nueva cola/migración de jobs.
- Cambiar reglas de negocio fiscales, validadores del adaptador, Nubefact o frontend.
- Añadir binarios Rust nuevos o cambiar `.github/workflows/rust-binaries.yml`.
- Reintentar notas de crédito/débito, GRE o anulaciones.

## CONTRACT

- Endpoint `POST .../internal/fiscal-jobs/retry-pre-transport`:
  - Sin `X-Fiscal-Worker-Token` válido → 401/503 como los endpoints internos existentes.
  - Respuesta 200 `{ "retried": <int>, "failed": <int> }` (o equivalente documentado en el test).
  - Procesa como máximo el límite configurado por llamada; con 0 elegibles devuelve `retried=0, failed=0`.
  - Solo selecciona emisiones `ERROR` de `FACTURA`/`BOLETA`, `attempt_count=1`, sin CDR/response code y con mensaje de error previo al transporte del adaptador (`% /app/services/greenter-adapter` o prefijo `No se pudo contactar al adaptador fiscal`).
  - No modifica emisiones que no cumplan el filtro.
- `sunat-worker` llama al endpoint en cada tick del sweeper existente; si falla, sigue operando el resto del ciclo.
- El reintento conserva la identidad fiscal (serie/correlativo/payload) y delega en `retry_emission`; no duplica la lógica de emisión en Rust.

## INVARIANTS

```yaml
invariants:
  - "El worker sigue sin generar XML, firmar ni hablar directo con SUNAT; solo dispara el flujo app existente."
  - "UNKNOWN nunca se reenvía automáticamente."
  - "Emisiones ACCEPTED, REJECTED, SENDING o con CDR existente no se tocan."
  - "Solo se reintentan errores previos al transporte con attempt_count=1."
  - "El endpoint interno exige token de worker; sin token no expone datos ni acciones."
  - "No se crean nuevos binarios Rust ni migraciones de jobs."
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/fiscal_queue/tests plugins/ventas/facturacion/tests -q
cargo test --locked --manifest-path services/sunat-worker/Cargo.toml
git diff --check
```

## ROLLBACK

- Revertir el commit elimina el endpoint y la llamada del worker; las emisiones que ya se hayan reintentado conservan su estado fiscal real (ACCEPTED/REJECTED/ERROR/UNKNOWN) y no se revierten.
- No hay migración de esquema ni cambio de datos irreversible.

## Change Surface

```yaml
change_surface:
  allowed:
    - plugins/fiscal_queue/backend/router.py
    - plugins/fiscal_queue/backend/services/**
    - plugins/fiscal_queue/tests/**
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/tests/**
    - services/sunat-worker/src/client.rs
    - services/sunat-worker/src/runner.rs
    - services/sunat-worker/tests/**
  prohibited:
    - plugins/fiscal_queue/backend/models.py
    - plugins/nubefact_compat/**
    - plugins/gre/**
    - plugins/fiscal_annulments/**
    - services/greenter-adapter/**
    - services/sunat-worker/Cargo.lock
    - .github/workflows/**
    - secrets/**
    - .env
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - worker SUNAT (sweeper)
    - endpoint interno fiscal_queue
    - emisiones ERROR previas al transporte
  indirect:
    - adaptador Greenter (reintentos de firma/envío)
    - worker sweeper latency
  must_not_affect:
    - emisiones UNKNOWN
    - emisiones REJECTED/ACCEPTED
    - notas de crédito/débito
    - GRE y anulaciones
    - plugins/nubefact_compat/**
```

## Composition

```yaml
composition:
  requires_aspecs:
    - 0096
  must_compose_with:
    - 0096
  systemic_invariants:
    - "El reintento depende de la normalización de payloads de 0096/migración 0006."
    - "El worker no emite directamente; delega en retry_emission de app."
  composition_checks:
    - "Una emisión ERROR con mensaje FileNotFound de greenter-adapter y attempt_count=1 es seleccionada y reintentada."
    - "La misma emisión con status UNKNOWN o CDR existente no es seleccionada."
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/fiscal_queue/backend/router.py
    - services/sunat-worker/src/
```

## Traceability

- Requirement: el worker SUNAT debe reintentar automáticamente las boletas/facturas que quedaron en ERROR por fallo previo al transporte del adaptador Greenter, sin tocar UNKNOWN ni reenviar ambiguos.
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
