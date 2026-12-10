# A.SPEC 0078 — Unificar el entorno fiscal en Configuración

> `risk: high` — Cambia la selección de destino fiscal para facturación,
> GRE y la API Nubefact-compatible. Un error podría enviar documentos al
> entorno equivocado.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Hoy existen fuentes contradictorias para decidir el entorno fiscal:

- `LIBREFACT_SUNAT_ENV` gobierna facturas/boletas/notas;
- `LIBREFACT_GRE_ENVIRONMENT` gobierna GRE;
- `nubefact_integrations.environment` gobierna parcialmente la API compatible;
- la pantalla Configuración permite escoger entornos en secciones separadas.

Esto permitió que una integración marcada `BETA` creara `B001-19509` como
`PRODUCTION` y que el adapter la bloqueara porque el endpoint era BETA. La
selección visible en Configuración debe ser la única fuente funcional de verdad
para todos los flujos fiscales de un tenant.

## WHAT

Configuración persiste un único `fiscal_environment` tenant-scoped (`BETA` o
`PRODUCTION`). Facturación, GRE y Nubefact-compatible resuelven ese valor en
cada operación y lo propagan explícitamente hasta el adapter. Las variables de
entorno dejan de seleccionar el destino; solo actúan como guardas de despliegue
(`LIBREFACT_ALLOW_PRODUCTION`) y secretos/rutas operativas.

## SCOPE

- Nueva tabla/configuración tenant-scoped `cfg_fiscal_environment` con una fila
  por tenant, valor `BETA|PRODUCTION`, auditoría (`updated_by`, timestamps) y
  default/migración segura `BETA`.
- API de Configuración:
  - `GET /api/v1/plugins/configuracion/billing/fiscal-environment`;
  - `PUT /api/v1/plugins/configuracion/billing/fiscal-environment`.
- Cambiar a `PRODUCTION` exige confirmación explícita en el request y
  `LIBREFACT_ALLOW_PRODUCTION=1`; de otro modo falla cerrado.
- Una sola selección visible en Configuración; las secciones certificado,
  credenciales GRE y Nubefact muestran/usan ese valor y no ofrecen selectores
  independientes.
- Servicio público pequeño de Configuración para resolver el entorno por
  `tenant_id`; ninguna capa de negocio lee directamente la tabla.
- Facturas, boletas, notas, anulaciones y GRE usan el entorno resuelto de
  Configuración al crear identidades, payloads, colas y artefactos.
- `NubefactIntegration.environment` se sincroniza con Configuración y deja de
  aceptar un entorno divergente. Integraciones existentes se alinean a la
  configuración tenant-scoped.
- La API Nubefact-compatible ignora/rechaza cualquier entorno aportado por el
  cliente que contradiga Configuración.
- El adapter recibe `environment` explícito en cada payload y valida/selecciona
  el endpoint correspondiente:
  - BETA → endpoint SUNAT beta;
  - PRODUCTION → endpoint SUNAT productivo + guardia
    `LIBREFACT_ALLOW_PRODUCTION=1`.
- `LIBREFACT_SUNAT_ENV` y `LIBREFACT_GRE_ENVIRONMENT` quedan deprecadas y no
  seleccionan el destino de una operación tenant-scoped.
- Preflight de Configuración informa entorno efectivo, endpoint objetivo,
  certificado y credenciales disponibles antes de guardar/emitir.
- Migración y pruebas de regresión/end-to-end local.

## OUT OF SCOPE

- Enviar documentos reales a SUNAT PRODUCTION.
- Cambiar certificados, credenciales SOL/OAuth o tokens Nubefact.
- Reintentar automáticamente `ERROR`, `PENDING` o `UNKNOWN` existentes.
- Reetiquetar `B001-19509`; permanece como intento fallido histórico.
- Permitir entornos distintos por documento dentro del mismo tenant.

## CONTRACT

- Para todo tenant existe exactamente un entorno fiscal efectivo.
- Tras migración, si no existía configuración explícita, el valor es `BETA`.
- Una operación creada en BETA conserva BETA en documento, payload, cola,
  adapter, consulta y artefactos; análogo para PRODUCTION.
- Ningún flujo fiscal decide el entorno leyendo
  `LIBREFACT_SUNAT_ENV`/`LIBREFACT_GRE_ENVIRONMENT`.
- Nubefact-compatible, GRE y facturación obtienen exactamente el mismo valor
  para el mismo tenant.
- El adapter nunca mezcla entorno y endpoint: mismatch falla antes del
  transporte con error estructurado y sin contactar SUNAT.
- PRODUCTION requiere configuración tenant `PRODUCTION`, confirmación humana
  persistida y `LIBREFACT_ALLOW_PRODUCTION=1`.
- Cambiar el entorno solo afecta documentos nuevos; no muta identidades ni
  estados históricos.
- La respuesta Nubefact preserva `errors` y nunca convierte un bloqueo local en
  aceptación SUNAT.

## INVARIANTS

```yaml
invariants:
  - Nunca se contacta SUNAT PRODUCTION sin doble guardia de configuración y despliegue.
  - UNKNOWN no se reenvía automáticamente.
  - Documentos históricos no cambian de environment.
  - Certificados, credenciales y tokens no se exponen en respuestas o logs.
  - Aislamiento tenant permanece intacto.
  - Series e identidades fiscales existentes permanecen compatibles.
  - La API Nubefact-compatible mantiene ruta, autenticación y forma de respuesta.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/configuracion/tests -q
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest plugins/gre/tests plugins/ventas/facturacion/tests -q
php services/greenter-adapter/vendor/bin/phpunit services/greenter-adapter/tests
npm run typecheck
.venv/bin/python scripts/fiscal-environment-consistency-check.py --expect BETA
```

## ROLLBACK

- Antes del despliegue se exportan las filas de `cfg_fiscal_environment` y las
  integraciones Nubefact afectadas.
- El downgrade elimina API/tabla nueva y restaura lectores legacy de `.env`.
- Documentos creados bajo esta A.SPEC conservan su entorno persistido; no se
  reescriben ni reenvían.
- El downgrade de migración se prueba contra una base temporal, no contra datos
  productivos.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0078-configuracion-entorno-fiscal-fuente-verdad.md
    - A-SPECS/INDEX.md
    - plugins/configuracion/**
    - plugins/nubefact_compat/**
    - plugins/gre/**
    - plugins/ventas/facturacion/**
    - plugins/fiscal_annulments/**
    - plugins/fiscal_queue/**
    - services/greenter-adapter/**
    - scripts/fiscal-environment-consistency-check.py
    - scripts/systutor-plugins-migrate.sh
  prohibited:
    - plugins/stock/**
    - plugins/commerce/**
    - plugins/crm/**
    - vendor/systutor-core/**
    - secrets/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [Configuración fiscal tenant, facturación, GRE, Nubefact-compatible, adapter]
  indirect: [colas fiscales, anulaciones, notas, artefactos, preflight]
  must_not_affect: [documentos históricos, stock, commerce, CRM, secretos, autenticación Nubefact]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0071, 0073, 0076]
  must_compose_with: [configuracion, ventas.facturacion, gre, nubefact_compat, fiscal_queue, greenter-adapter]
  systemic_invariants: [un entorno por tenant, producción con doble guardia, sin reenvío ambiguo]
  composition_checks:
    - .venv/bin/python scripts/fiscal-environment-consistency-check.py --expect BETA
    - .venv/bin/python -m pytest plugins/configuracion/tests plugins/nubefact_compat/tests plugins/gre/tests -q
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una única resolución tenant-scoped del entorno fiscal
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/configuracion/backend/fiscal_environment.py
    - plugins/configuracion/frontend/components/FiscalEnvironmentSettings.tsx
```

## Traceability

- Requirement: Configuración es la fuente de verdad del entorno para GRE y API Nubefact-compatible
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit:
- Deployment:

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
