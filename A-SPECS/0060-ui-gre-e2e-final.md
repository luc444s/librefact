# A.SPEC 0060 — Operar GRE 09 y 31 desde la interfaz web

> `risk: high` — expone emisión fiscal desde UI y debe preservar correlativos,
> aislamiento e idempotencia. `approver: usuario humano solicitante`.

## WHY

Las A.SPEC 0059, 0061 y 0062 cerraron dominio, transporte, contrato, sandbox y
SFS para GRE Remitente `09` y Transportista `31`. El backend ya ofrece series,
creación, emisión, conciliación, consulta y artefactos, pero
`plugins/gre/frontend/register.ts` está vacío. El módulo no puede operarse desde
Librefact sin una UI que traduzca el contrato fiscal sin debilitarlo.

## WHAT

Implementar el frontend final del plugin GRE: navegación, bandeja, asistente de
siete pasos para `09` y `31`, revisión/preflight, emisión explícita, detalle de
estados, conciliación y descarga de XML/ZIP/CDR. El correlativo se muestra solo
después de crear/emitar y nunca es editable ni se reserva al navegar el
formulario.

## SCOPE

### Rutas y navegación

- Registrar el plugin `gre` mediante `registerPlugin`.
- Ruta `/app/gre` solo para la bandeja operativa.
- Ruta `/app/gre/nueva` para el asistente.
- Ruta `/app/gre/:id` para detalle y seguimiento, y apertura del mismo detalle
  en modal desde la bandeja sin perder filtros.
- Administración de series GRE dentro de `Configuración → Series y
  correlativos`, como sección propia, no en la bandeja operativa.
- Proteger lectura con `gre.despatch.read` y operaciones con
  `gre.despatch.manage`; series con sus permisos existentes.

### Asistente canónico

1. **Tipo y serie**: `09`/`31`, ambiente, serie compatible y fecha de emisión.
   La primera serie habilitada compatible se autoselecciona (`T###` para `09`,
   `V###` para `31`) y el usuario puede cambiarla. El correlativo se presenta
   como “se asignará al emitir”; no es input.
2. **Partes**: emisor, destinatario, remitente, transportista y participantes
   condicionales, distinguiendo roles y requisitos de `09`/`31`.
3. **Traslado**: motivo, modalidad, inicio, origen, destino, ubigeos,
   direcciones, georreferencia opcional, peso y unidad.
4. **Vehículos y conductores**: principal y hasta dos secundarios, documentos,
   placas, licencias, MTC y autorizaciones aplicables. La entidad autorizante usa
   el catálogo SUNAT D-37 con códigos de 2 caracteres (por ejemplo `06` = MTC).
5. **Bienes**: uno o más ítems con código, descripción, cantidad, unidad, GTIN,
   código SUNAT, partida e indicador normalizado opcionales.
6. **Datos condicionales**: documentos relacionados, subcontratista, pagador,
   indicadores, anotación e información aplicable al traslado.
7. **Revisión y preflight**: resumen por secciones, errores navegables y
   creación de borrador con `emit=false`. Solo un borrador creado correctamente
   habilita la acción separada **Emitir GRE**.

### Bandeja y detalle

- Filtros por tipo, estado de transporte y estado tributario. El ambiente no se
  filtra ni se elige en frontend porque es fijo de despliegue.
- Mostrar serie-correlativo, estados documental/transporte/tributario, ticket,
  CDR y timestamps sin confundirlos en un estado único.
- Detalle con línea temporal, hashes y observaciones SUNAT.
- `reconcile` disponible para documentos pendientes/desconocidos, sin reenviar.
- Descargar artefactos disponibles decodificando `content_base64` en navegador.
- Estados vacíos, carga y errores de API legibles.

### Series

- Listar y administrar series desde `Configuración → Series y correlativos`,
  junto a las series de facturación, no desde la bandeja operativa de Guías de
  Remisión.
- Las filas GRE aparecen en la misma tabla como `GRE_REMITENTE` y
  `GRE_TRANSPORTISTA`.
- Crear series `T###` para `09` y `V###` para `31`, con siguiente número y
  habilitación, usando permisos existentes.
- Editar una serie GRE existente solo permite avanzar el correlativo y cambiar
  su habilitación; tipo y serie son inmutables.
- No editar directamente correlativos de documentos.

### Ambiente GRE

- El ambiente no se elige en el frontend. Se fija en `.env` del backend con
  `LIBREFACT_GRE_ENVIRONMENT` y el API lo expone como solo lectura.
- Valores válidos: `BETA`, `PRODUCTION`, `LOCAL_MOCK`, `NUBEFACT_SANDBOX`,
  `SUNAT_PRODUCTION`; un valor inválido cae a `BETA`.
- `SUNAT_PRODUCTION` debe mostrar advertencia y no habilitar emisión ficticia ni
  fallback.

### Diseño y accesibilidad

- Reutilizar estilos/patrones actuales; sin dependencia npm nueva.
- Responsive para desktop y móvil.
- Labels explícitos, navegación por teclado, mensajes asociados al campo y
  botones con estados disabled/loading.
- Ambiente visible donde corresponde como dato de configuración (detalle),
  nunca editable ni filtrable por operación. `SUNAT_PRODUCTION` debe mostrar
  advertencia y no habilitar emisión ficticia ni fallback.

### Pruebas

- Contrato del cliente API: rutas, payload, `Idempotency-Key`, emisión,
  conciliación y artefactos.
- Mapeo de los siete pasos a `DespatchCreate` para `09` y `31`.
- Reglas condicionales, series y correlativo no editable.
- Registro de rutas/navegación/permisos.
- Regresión build y tests del frontend y backend GRE existente.

### Prerrequisito de runtime

- Alinear `plugins/configuracion/plugin.json` con los permisos GRE ya
  registrados por su backend (`configuracion.gre_credentials.read/manage`),
  para que el plugin de configuración fiscal no falle por permisos no
  declarados. No cambiar routers, UI ni lógica de Configuración.

## OUT OF SCOPE

- Cambiar routers de dominio, servicios, modelos o migraciones backend. La
  excepción mínima es un endpoint de solo lectura `/gre/config` que expone el
  ambiente fijado por despliegue.
- Permitir que el frontend elija el ambiente GRE.
- Credenciales/certificados: siguen en Configuración existente.
- Producción SUNAT real o emisión con datos ficticios.
- Baja, contingencia, GRE por evento o cambios a 0059/0061.
- Nuevas dependencias npm o un sistema de diseño nuevo. Se permite un ajuste
  puntual del componente `Alert` del shell para usar tokens del tema.
- Integrar productos, ventas, stock o CRM como fuentes obligatorias.

## CONTRACT

Precondiciones:

- Plugin GRE habilitado y usuario con permisos.
- Backend 0059/0061 disponible.
- `LIBREFACT_GRE_ENVIRONMENT` definido en `.env`; series y
  credenciales/preflight configurados fuera del formulario.

Postcondiciones:

- Un usuario autorizado puede crear, emitir, consultar, conciliar y descargar
  una GRE `09` o `31` desde UI usando exclusivamente contratos existentes.
- Crear/revisar un borrador no muestra ni inventa correlativo.
- Emitir es una acción explícita posterior a creación exitosa.
- Timeout/UNKNOWN ofrece conciliación, no reenvío.
- Secretos nunca se solicitan ni renderizan en este frontend.

## INVARIANTS

```yaml
invariants:
  - backend GRE services modelos y migraciones no cambian; solo se agrega un endpoint de configuración de solo lectura
  - correlativo no es editable ni se inventa antes de respuesta backend
  - creación y emisión son acciones separadas y explícitas
  - UNKNOWN o timeout nunca dispara reenvío automático
  - el ambiente GRE se fija en .env del backend y el frontend no lo elige
  - ambientes permanecen visibles aislados y sin fallback a producción
  - secretos certificados y credenciales no se solicitan ni renderizan
  - permisos existentes protegen lectura gestión y series
  - ventas stock CRM configuración y demás plugins no cambian
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact
npm --prefix apps/web test -- --run
npm --prefix apps/web run build
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest plugins/gre/tests -q
git diff --check -- A-SPECS/0060-ui-gre-e2e-final.md A-SPECS/INDEX.md plugins/gre apps/web/src/gre-frontend.test.ts
test -z "$(git diff --name-only -- plugins/gre/migrations services/greenter-adapter plugins/gre/backend/services plugins/gre/backend/models.py plugins/ventas plugins/stock plugins/crm plugins/configuracion/backend plugins/configuracion/migrations apps/web/package.json apps/web/package-lock.json)"
```

Revisión manual obligatoria:

- Confirmar los siete pasos y campos condicionales de `09`/`31`.
- Confirmar que correlativo no existe como input.
- Confirmar que no existe selector ni edición de ambiente GRE en el frontend;
  el ambiente efectivo lo fija `.env` y lo reporta el API.
- Confirmar que las series GRE aparecen en la tabla de Series y correlativos
  como `GRE_REMITENTE` / `GRE_TRANSPORTISTA`.
- Confirmar que ambiente y estados separados son visibles.
- Confirmar que no hay secretos en DOM, errores ni descargas.
- Confirmar que emitir y conciliar no se confunden con reenviar.

## ROLLBACK

Retirar registro, páginas, cliente, endpoint `/gre/config` y pruebas asociadas;
documentos, series, tickets y artefactos permanecen intactos.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0060-ui-gre-e2e-final.md
    - A-SPECS/INDEX.md
    - plugins/gre/frontend/**
    - apps/web/src/gre-frontend.test.ts
    - plugins/gre/backend/config.py
    - plugins/gre/backend/router.py
    - plugins/gre/backend/schemas.py
    - plugins/gre/tests/test_gre_api.py
    - plugins/configuracion/plugin.json
    - plugins/configuracion/frontend/pages/ConfigurationPage.tsx
    - plugins/configuracion/frontend/pages/DocumentSeriesPage.tsx
    - vendor/systutor-shell/src/ui/alert.tsx
  prohibited:
    - plugins/gre/backend/services/**
    - plugins/gre/backend/models.py
    - plugins/gre/backend/migrations/**
    - services/greenter-adapter/**
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/crm/**
    - plugins/configuracion/backend/**
    - plugins/configuracion/frontend/** excepto pages/ConfigurationPage.tsx
    - plugins/configuracion/migrations/**
    - apps/web/package.json
    - apps/web/package-lock.json
```

## Blast Radius

```yaml
blast_radius:
  direct: [frontend GRE, navegación GRE, consumo API GRE]
  indirect: [operación fiscal 09 y 31 desde navegador]
  must_not_affect: [backend GRE, correlativos, producción SUNAT, otros plugins, shell]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0061, 0062]
  must_compose_with: [0059, 0061]
  systemic_invariants: [idempotencia, aislamiento tenant ambiente, producción deshabilitada]
  composition_checks: [frontend build, frontend tests, backend GRE regression]
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: separar cliente API tipos estado del formulario y páginas
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/gre/frontend/api.ts
    - plugins/gre/frontend/types.ts
    - plugins/gre/frontend/form/**
    - plugins/gre/frontend/pages/**
    - plugins/gre/frontend/components/**
```

## Traceability

- Requirement: operar GRE 09 y 31 con asistente web de siete pasos y cierre final del módulo.
- owner: agente implementador
- approver: usuario humano solicitante
- Commit: cierre 2026-12-03 en `master` (ver historial)
- Deployment: frontend local; sandbox solo mediante backend configurado; producción deshabilitada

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

Smoke local completado: el plugin `gre` está habilitado, el rol `admin` posee
los permisos GRE y de credenciales, la navegación muestra
`Ventas → Guías de Remisión`, `/app/gre` carga la bandeja sin errores y
`/app/gre/nueva` muestra el asistente de siete pasos.
