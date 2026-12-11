# A.SPEC 0079 — Actualizar el centro de ventas en tiempo real y cerrar sesión ante 401 SSE

> `risk: normal` — Cambia el comportamiento de autenticación del stream SSE y
> añade invalidación automática del feed de ventas. No toca transporte fiscal ni
> identidades SUNAT.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El centro de ventas solo se actualiza por acción del usuario o al recargar. Hoy
el único topic SSE en uso es `fiscal.annulments`, por lo que una factura o
boleta recién emitida no aparece automáticamente en otras sesiones del mismo
tenant.

Además, cuando el token del navegador deja de ser válido, el stream
`/api/v1/core/realtime/events` entra en un bucle de reconexión cada 3 segundos
que nunca fuerza el cierre de sesión. El servidor registra un 401 recurrente y
la UI queda aparentemente "viva" con una sesión inválida.

## WHAT

1. El stream SSE del shell corta la reconexión ante `401`/`403`, emite el evento
   de sesión no autorizada y el shell autenticado cierra la sesión local,
   limpiando la caché de queries y volviendo al login.
2. El centro de ventas se suscribe una sola vez al stream tenant-scoped sin
   filtrar por topic y refresca sus queries cuando cambian emisiones fiscales,
   anulaciones o pedidos relacionados. Una factura/boleta emitida en otra
   sesión del mismo tenant aparece sin recargar la página.
3. La vista inicial del feed en modo dinámico es `list` cuando no existe una
   preferencia guardada. Si el usuario ya eligió `cards` o `list`, se respeta su
   elección persistida.

## SCOPE

- `vendor/systutor-shell/src/api/realtime.ts`:
  - `topic` pasa a ser opcional; sin topic, el stream recibe todos los eventos
    del tenant.
  - Ante `401`/`403`, despacha `AUTH_UNAUTHORIZED_EVENT` y termina el bucle de
    reconexión. Errores de red o `5xx` siguen reintentando.
- `apps/web/src/features/auth/RequireAuth.tsx`:
  - escucha `AUTH_UNAUTHORIZED_EVENT`;
  - ejecuta `clearClientSession(queryClient)`.
- `plugins/ventas/facturacion/backend/services/events.py` (nuevo):
  - topic `fiscal.emissions`;
  - helper `notify_emission_change(...)` basado en `systutor.kernel.realtime.publish`.
- `plugins/ventas/facturacion/backend/services/emissions.py`:
  - publicar evento al crear o cambiar una emisión, antes del commit que
    corresponde;
  - cubrir emisión nueva, reintento y reconciliación.
- `plugins/ventas/frontend/center/useUnifiedFeed.ts`:
  - una única suscripción SSE por componente;
  - invalidar `ventas/orders`, `ventas/emissions`, `ventas/credit-notes`,
    `ventas/debit-notes`, `fiscal-annulments` y `gre/despatches` cuando el
    evento corresponda;
  - invalidar el feed completo al reconectar (`onOpen`).
- `plugins/ventas/frontend/center/CentroVentasPage.tsx`:
  - default `list` en ausencia de preferencia guardada.
- `plugins/ventas/facturacion/tests/test_emission_events.py` (nuevo):
  - verificar que el helper publica el topic y payload esperados.

## OUT OF SCOPE

- Ingesta de facturas externas por correo, webhook o consulta SUNAT.
- Nuevos endpoints HTTP de realtime o cambios al contrato de
  `/api/v1/core/realtime/events`.
- Realtime para facturas de proveedor del módulo compras.
- Cambios en el transporte fiscal, cola durable o estados SUNAT.
- Reemplazar PostgreSQL LISTEN/NOTIFY por Redis.
- Persistir preferencias de vista en backend.

## CONTRACT

- Sin topic, `subscribeSystutorEvents` consume todos los eventos del tenant y
  sigue enviando `Authorization` cuando existe token.
- Un `401`/`403` del stream produce exactamente una transición a sesión no
  autenticada; no se reintenta con el mismo token.
- Un error de red o un `5xx` mantiene el comportamiento de reintento actual.
- Al crear una emisión, reintentarla o reconciliarla, se publica un evento
  tenant-scoped en el topic `fiscal.emissions` dentro de la misma transacción;
  si la transacción se revierte, no se notifica.
- El evento contiene solo identificadores y estado, nunca XML, payload fiscal ni
  secretos.
- El feed refresca sin recarga completa y sin polling.
- La primera visita al modo dinámico muestra `list`; una preferencia guardada
  `cards` o `list` prevalece.

## INVARIANTS

```yaml
invariants:
  - El stream SSE sigue siendo tenant-scoped y nunca entrega eventos de otro tenant.
  - Los eventos solo se observan después del commit de la transacción que los origina.
  - Un token inválido no genera reconexiones indefinidas.
  - Errores transitorios de red no cierran la sesión.
  - Las rutas, permisos y respuestas de emisiones fiscales no cambian.
  - La emisión SUNAT no se reenvía ni se altera por publicar un evento.
  - La preferencia de vista guardada por el usuario se respeta.
```

## VERIFICATION

```bash
PYTHONPATH=. .venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_emission_events.py -q
PYTHONPATH=. .venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
npm run typecheck
cd vendor/systutor-core && ../../.venv/bin/python -m pytest tests/test_health.py tests/test_concurrency.py -q
cd vendor/systutor-core && ../../.venv/bin/python -m ruff check app/main.py src/systutor/core/concurrency.py tests/test_health.py
```

## ROLLBACK

- Revertir el commit restaura el filtro por topic y el bucle de reconexión
  anterior.
- No hay migraciones ni cambios de datos. Los eventos publicados son efímeros.
- La vista guardada en `localStorage` no se modifica al revertir; solo cambia el
  default cuando no existe preferencia.

## Change Surface

```yaml
change_surface:
  allowed:
    - vendor/systutor-shell/src/api/realtime.ts
    - apps/web/src/features/auth/RequireAuth.tsx
    - plugins/ventas/facturacion/backend/services/events.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/frontend/center/useUnifiedFeed.ts
    - plugins/ventas/frontend/center/CentroVentasPage.tsx
    - plugins/ventas/facturacion/tests/test_emission_events.py
  prohibited:
    - plugins/fiscal_queue/**
    - services/greenter-adapter/**
    - services/sunat-worker/**
    - docker/**
    - docker-compose.yml
    - .env
    - .env.example
    - vendor/systutor-core/src/systutor/kernel/realtime/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - stream SSE del shell
    - autenticación de la SPA
    - centro de ventas dinámico
    - servicio de emisiones fiscales de ventas
  indirect:
    - invalidación de queries del feed
    - eventos Postgres NOTIFY
  must_not_affect:
    - emisión y transporte SUNAT
    - estados y artefactos de emisiones
    - aislamiento tenant del stream
    - facturas de proveedor de compras
    - cola fiscal y worker Rust
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with: []
  systemic_invariants: []
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/events.py
```

## Traceability

- Requirement: actualización automática del centro de ventas, cierre de sesión ante SSE 401 y vista lista por defecto en modo dinámico.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `9ebcc10`
- Deployment: pendiente de despliegue en producción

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
