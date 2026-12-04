# A.SPEC 0071 — Exponer API compatible con Nubefact por tenant

> `risk: high` — Superficie pública fiscal, credenciales persistentes, concurrencia y migración.

## WHY

Clientes Nubefact deben poder migrar a LibreFact cambiando exclusivamente ruta y token, sin acoplar la API fiscal a ventas, inventario o movimientos comerciales.

## WHAT

SYSTUTOR expone `POST /api/v1/{integration_uuid}` y cinco operaciones Nubefact documentadas, autenticadas y aisladas por tenant, preservando semántica fiscal no ambigua, idempotencia por identidad fiscal y recuperación por consulta, sobre los dominios fiscales, Greenter y `fiscal_jobs` existentes.

## SCOPE

- Fuente contractual: `/home/lucas/Descargas/NUBEFACT DOC API JSON V1.md` v3.1, `/home/lucas/Descargas/API NUBEFACT - GUIA DE REMISIÓN.md` v1.8 y el PHP adjunto.
- Matriz auditable por operación/campo: documentado, implementado y validado; registrar inconsistencias.
- Endpoint exacto, OpenAPI, header `Authorization: Token token="TOKEN"` y compatibilidad prudente con la forma de token desnudo que aparece contradictoriamente en los manuales.
- Credenciales tenant sin expiración automática, hash SHA-256 con pepper de despliegue, selector no secreto, rotación, revocación, último uso y auditoría. El token plano se muestra una sola vez.
- Rate limiting persistente o compartido por base de datos, sin proceso/cola/dependencia nuevos.
- `generar_comprobante`, `consultar_comprobante`, `generar_anulacion`, `consultar_anulacion` y `generar_guia`.
- Factura/boleta/notas y GRE tipos Nubefact 7 (Remitente/SUNAT 09) y 8 (Transportista/SUNAT 31), incluidos condicionales, relacionados, vehículos/conductores secundarios, indicadores y campos v1.8 de diciembre 2026.
- Normalizar strings numéricos y booleanos, fechas DD-MM-YYYY, vacíos según contrato, sin alterar nombres/respuestas Nubefact.
- Reusar adaptadores y modelos fiscales. Se permite una entidad fina de integración para identidad/hash/respuesta/auditoría, pero no duplicar reglas UBL/SUNAT ni depender de ventas.
- Fixtures y pruebas contractuales, autenticación, rate limit, tenant isolation, idempotencia/conflicto, concurrencia y fallos ambiguos.
- Un E2E real en ambiente SUNAT BETA debe entrar exclusivamente por la nueva API pública y obtener aceptación fiscal demostrable (`sunat_responsecode = "0"` y CDR válido). No se cierra con mocks ni invocando directamente servicios internos.

## OUT OF SCOPE

- TXT, retenciones y percepciones como documentos independientes.
- Anulación GRE: se rechaza explícitamente; el manual exige Clave SOL en SUNAT.
- `consultar_guia`: pendiente de una etapa posterior; no se anuncia ni simula como compatible.
- PDF propio si el dominio fiscal no produce uno; nunca devolver bytes o enlaces ficticios.
- Nuevas colas, microservicios o reenvío automático de `UNKNOWN`.
- Validación productiva real contra SUNAT/Nubefact.

## CONTRACT

- La ruta UUID resuelve exactamente una integración y tenant; token, documentos, consultas y artefactos nunca cruzan tenant.
- Identidad: `(tenant, ambiente, RUC emisor, tipo SUNAT, serie, número)`. Mismo contenido devuelve la respuesta persistida/estado actual; contenido distinto devuelve `errors` y HTTP 409 sin emitir.
- Reserva y decisión idempotente son atómicas bajo concurrencia; solo un flujo puede abrir transporte.
- `PENDING` y `UNKNOWN` siguen siendo ambiguos: `aceptada_por_sunat` será `false` por compatibilidad de tipo, pero descripción/código no afirmarán rechazo. Recuperación consulta identidad/ticket; nunca reenvía.
- Aceptar una solicitud no equivale a aceptación SUNAT. GRE mantiene flujo generar/consultar en dos pasos.
- Los errores compatibles tienen clave superior `errors`; secretos no aparecen en logs, auditoría ni respuestas posteriores.
- OpenAPI declara las cinco variantes implementadas aunque compartan endpoint; la matriz registra `consultar_guia` como pendiente.

## INVARIANTS

```yaml
invariants:
  - Las APIs existentes bajo /api/v1/plugins permanecen compatibles.
  - UNKNOWN nunca dispara reemisión automática ni se clasifica REJECTED.
  - fiscal_jobs y el worker Rust existente siguen siendo la única cola/worker fiscal.
  - No se crean ventas, pedidos, stock, caja ni movimientos comerciales.
  - GRE no ofrece anulación por esta API.
  - Credenciales SOL/GRE/certificados y tokens API nunca se serializan en claro.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest plugins/gre/tests plugins/fiscal_queue/tests -q
php services/greenter-adapter/vendor/bin/phpunit services/greenter-adapter/tests
.venv/bin/python -m pytest vendor/systutor-core/tests -q
.venv/bin/python scripts/nubefact-public-api-e2e.py --environment BETA --require-accepted
```

## ROLLBACK

Deshabilitar el plugin corta la API y revocar tokens corta acceso. Ejecutar downgrade de su migración elimina únicamente tablas de integración tras respaldo; documentos fiscales subyacentes permanecen. Revertir la extensión genérica de montaje absoluto del SDK solo tras deshabilitar el plugin.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0071-api-compatibilidad-nubefact.md
    - A-SPECS/INDEX.md
    - docs/nubefact-compatibility-matrix.md
    - docs/openapi/nubefact-compatibility.yaml
    - plugins/nubefact_compat/**
    - plugins/gre/**
    - plugins/fiscal_annulments/**
    - plugins/fiscal_queue/**
    - services/greenter-adapter/**
    - services/sunat-worker/**
    - scripts/nubefact-public-api-e2e.py
    - scripts/systutor-plugins-migrate.sh
    - vendor/systutor-core/src/systutor/sdk/context.py
    - vendor/systutor-core/src/systutor/core/lifecycle.py
    - vendor/systutor-core/tests/test_plugin_runtime_completion.py
    - vendor/systutor-core/README.md
  prohibited:
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/commerce/**
    - plugins/configuracion/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [API pública fiscal, tokens tenant, documentos fiscales, plugin SDK]
  indirect: [Greenter, GRE, anulaciones, fiscal_jobs, worker Rust]
  must_not_affect: [rutas plugin existentes, ventas, inventario, clasificación UNKNOWN, credenciales fiscales]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0061, 0070]
  must_compose_with: [gre, fiscal_annulments, fiscal_queue, greenter-adapter]
  systemic_invariants: [una sola cola fiscal, consulta sin reenvío, aislamiento tenant]
  composition_checks:
    - python -m pytest plugins/nubefact_compat/tests plugins/gre/tests plugins/fiscal_queue/tests -q
    - .venv/bin/python scripts/nubefact-public-api-e2e.py --environment BETA --require-accepted
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: separar contrato, normalización, autenticación, orquestación y presentación
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: [plugins/nubefact_compat/backend/services]
```

## Traceability

- Requirement: API compatible Nubefact solicitada el 2026-12-04.
- owner: OpenCode / implementación LibreFact
- approver: Lucas (aprobación humana requerida antes de producción)
- Commit: pendiente
- Deployment: deshabilitada por defecto hasta migración, pepper y tokens tenant

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed (2026-12-04: 28 compat; 65 GRE/queue; 169 PHP; 67 core; public BETA accepted with valid CDR)
- [x] Rollback / compensation is honest (queue downgrade rejects incompatible rows before transactional DDL)
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
