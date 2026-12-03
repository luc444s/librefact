# A.SPEC 0063 — Unificar ventas, SUNAT y guías en un centro dinámico conmutable

> `risk: normal` — cambio solo de frontend: agrega una vista unificada y un
> switch de modo, reutilizando contratos, rutas y componentes existentes. No
> toca backend, emisión fiscal, correlativos ni persistencia.
> `owner: agente implementador` · `approver: usuario humano solicitante`.

## WHY

Hoy la operación comercial está repartida en tres pantallas inconexas
(`Ventas`, `Emisiones SUNAT`, `Guías de Remisión`). El usuario debe cambiar de
módulo para entender un mismo hecho de negocio: una venta es un comprobante sin
emitir y, al emitirse, pasa a ser un documento SUNAT; la guía es el hecho
logístico asociado. Esa fragmentación obliga a saltar entre rutas y no permite
una lectura única del estado del negocio.

## WHAT

Agregar una pantalla única **Centro de ventas** que proyecta ventas, emisiones
SUNAT, notas 07/08 y guías de remisión como un solo flujo de documentos
(`Todos`, `Ventas`, `Facturación`, `Guías`), con:

- un botón único `+ Nueva` que despliega `Nueva venta`, `Nueva factura`,
  `Nueva boleta` y `Nueva guía de remisión`;
- cards minimalistas y transparentes, con doble click (o `Enter`/`⋯`) para abrir
  el modal contextual de cada dominio;
- un **modo dinámico** (esta pantalla, por defecto) y un **modo clásico** (las
  rutas actuales), conmutables desde el sidebar;
- el resumen `N documentos · N por emitir · N con observaciones` bajo el
  subtítulo, pestañas de solo texto con contador arriba de las cards, y buscador
  debajo de las pestañas.

**No se elimina ninguna pantalla, ruta ni componente actual.** El modo clásico
sigue disponible y las rutas antiguas siguen funcionando por deep link.

## SCOPE

### Diseño de referencia (ASCII)

Wireframes aprobados por el usuario; son la referencia visual obligatoria de la
pantalla y los modales.

Pantalla única (header + pestañas arriba de cards + buscador debajo de tabs):

```text
┌────────────────────────────────────────────────────────────────────────────────┐
│  Centro de ventas                                                              │
│  Ventas, SUNAT y guías en un solo lugar          Modo [◉ Dinámico  ○ Clásico ] │
│  8 documentos · 2 por emitir · 1 con observaciones          [ +  Nueva  ▾ ]     │
├────────────────────────────────────────────────────────────────────────────────┤
│                                                                                │
│   Todos 8        Ventas 3        Facturación 3        Guías 2                  │
│   ━━━━━━━━━                                                                    │
│                                                                                │
│   ┌────────────────────────────────────────────────────────────────────────┐   │
│   │  Buscar por cliente, serie o número…                                   │   │
│   └────────────────────────────────────────────────────────────────────────┘   │
│                                                                                │
│   ┌────────────────┐ ┌────────────────┐ ┌────────────────┐ ┌────────────────┐  │
│   │ NV · S/N       │ │ F001-000123    │ │ B001-000045    │ │ 09 T001-0007   │  │
│   │ Comercial SAC  │ │ Comercial SAC  │ │ Juan Pérez     │ │ Transportes    │  │
│   │ S/ 1,180.00    │ │ S/ 3,540.00    │ │ S/   236.00    │ │ —              │  │
│   │ ● Borrador     │ │ ● Por emitir   │ │ ● Aceptada     │ │ ● Enviada      │  │
│   │ hace 2 min     │ │ hace 10 min    │ │ hace 1 h       │ │ ayer           │  │
│   └────────────────┘ └────────────────┘ └────────────────┘ └────────────────┘  │
│                                                                                │
│   ┌────────────────┐ ┌────────────────┐                                        │
│   │ 07 FC01-0009   │ │ 08 FC01-0004   │                                        │
│   │ Nota crédito   │ │ Nota débito    │                                        │
│   │ S/  -472.00    │ │ S/   118.00    │                                        │
│   │ ● Aceptada     │ │ ● Aceptada     │                                        │
│   └────────────────┘ └────────────────┘                                        │
│                                                                                │
└────────────────────────────────────────────────────────────────────────────────┘
```

Reglas visuales: pestañas de solo texto con contador y subrayado en la activa
(sin caja ni borde de tabla); resumen minimalista en el header bajo el subtítulo;
buscador inmediatamente debajo de las pestañas; cards transparentes con borde +
hover.

Dropdown `+ Nueva`:

```text
          ┌───────────────────────────────┐
          │  +  Nueva                  ▾  │
          └───────────────┬───────────────┘
                          │
          ┌───────────────▼──────────────────────┐
          │  🧾  Nueva venta                     │  → modal venta · tipo libre (default NV)
          │  🧾  Nueva factura                   │  → modal venta · preselecciona FACTURA
          │  🧾  Nueva boleta                    │  → modal venta · preselecciona BOLETA
          ├──────────────────────────────────────┤
          │  🚚  Nueva guía de remisión          │  → asistente GRE 7 pasos
          └──────────────────────────────────────┘
```

Anatomía de card e interacción:

```text
┌──────────────────────────────────────┐
│  NV · Sin número             [ ⋯ ]    │
│  Cliente: Comercial Andina SAC        │
│  S/ 1,180.00                          │
│  ● Borrador             hace 2 min    │
└──────────────────────────────────────┘
  click          → seleccionar
  doble click    → abrir modal contextual
  Enter / ⋯      → abrir (accesibilidad)
```

Ciclo de vida y pestaña destino:

```text
         ┌──────────────────┐      emitir SUNAT      ┌────────────────────────┐
         │      VENTAS      │ ─────────────────────▶ │   FACTURACIÓN SUNAT     │
         │ (sin emitir)     │                        │ (en SUNAT)              │
         │ NV · Fact · Bol  │                        │ pend/sending/accepted…  │
         └────────┬─────────┘                        └───────────┬────────────┘
                  │                                              │ notas 07 / 08
                  │ nueva guía                                   ▼
                  ▼                                  ┌────────────────────────┐
         ┌──────────────────┐                        │  AJUSTES (C / D)        │
         │  GUÍAS 09 / 31   │                        └────────────────────────┘
         └──────────────────┘

   NOTA_VENTA nunca cruza a SUNAT: vive siempre en Ventas.
```

Modal de creación (venta / factura / boleta):

```text
┌─ Nueva factura ────────────────────────────────────────────── Cerrar ┐
│  Tipo: [Factura ▾]        Cliente: [ Buscar por RUC/DNI…        ]    │
│ ────────────────────────────────────────────────────────────────────  │
│  Ítems                                                                │
│   #   Descripción             Cant.   P. Unit.    Total               │
│   1   Servicio mensual          1     100.00     100.00               │
│   [+ Agregar ítem]                                                    │
│ ────────────────────────────────────────────────────────────────────  │
│  Base S/ 84.75 · IGV S/ 15.25 · Total S/ 100.00                       │
│  Notas: [...........................................................] │
│                                          [ Cancelar ]  [ Crear ]      │
└───────────────────────────────────────────────────────────────────────┘
```

Modal "Acciones de pedido" (doble click card Ventas):

```text
┌─ Acciones · NV S/N · Comercial Andina SAC ─────────────────── Cerrar ┐
│  Estado: ● Borrador                                                    │
│  Acciones del pedido                                                   │
│     [ Confirmar ]      [ Cancelar ]      [ Cerrar ]                    │
│  Emisión SUNAT            (solo FACTURA/BOLETA confirmada)             │
│     [ Emitir a SUNAT ]                                                 │
└───────────────────────────────────────────────────────────────────────┘
```

Modal "Detalle de emisión" (doble click card Facturación):

```text
┌─ Detalle de emisión · F001-000123 ────────────────────────── Cerrar ┐
│  Estado: [Aceptada]     Código SUNAT: 0                              │
│  XML hash: 3f2a9c…      CDR: 0 · Aceptado                            │
│  Intentos: 1            Último intento: 02/12 10:14                  │
├──────────────────────────────────────────────────────────────────────┤
│  Notas de crédito        (formulario de una sola pantalla)           │
│    Serie 07 · Motivo · Monto/líneas · Sustento · [Emitir]            │
│  Notas de débito         (formulario de una sola pantalla)           │
├──────────────────────────────────────────────────────────────────────┤
│           [ Nota de crédito ]  [ Nota de débito ]  [ Descargar ZIP ]  │
└──────────────────────────────────────────────────────────────────────┘
```

Modal "Guía" (doble click card Guías / Nueva guía):

```text
┌─ Guía de remisión · 09 T001-0007 ─────────────────────────── Cerrar ┐
│  [Documento] [Transporte] [Tributario]                               │
│  Remitente · Destinatario · Partida/Llegada · Vehículo               │
│  [ XML ] [ PDF ] [ CDR ]        [ Emitir ]  [ Conciliar ]            │
└──────────────────────────────────────────────────────────────────────┘

  Nueva guía = mismo contenedor, contenido del asistente 7 pasos.
```


### Modelo de lectura unificado (frontend)

- Hook `useUnifiedFeed` que consume exclusivamente contratos existentes:
  `listOrders`, `listEmissions`, `listDespatches`, `listCreditNotes`,
  `listDebitNotes`.
- Normalizar a `UnifiedDoc` con: `id`, `source` (`sale` | `fiscal` | `gre`),
  `tab` (`ventas` | `facturacion` | `guias`), `documentType`, `label`,
  `party`, `total`, `currency`, `statusLabel`, `statusTone`, `updatedAt` y la
  referencia original (`order` / `emission` / `despatch` / `note`).
- Regla de fase (precedencia):
  - Orden `NOTA_VENTA` → pestaña `Ventas`; nunca cruza a SUNAT.
  - Orden `FACTURA`/`BOLETA` sin emisión, o cancelada/cerrada sin emisión →
    `Ventas`.
  - Orden con al menos una emisión (`PENDING`, `SENDING`, `ACCEPTED`,
    `ACCEPTED_WITH_OBSERVATIONS`, `REJECTED`, `ERROR`, `UNKNOWN`) → **deja de
    mostrarse como card de Ventas** y pasa a `Facturación` (se usa la emisión
    más reciente por `created_at`).
  - Cuándo la emisión queda **Aceptada** (`ACCEPTED` /
    `ACCEPTED_WITH_OBSERVATIONS`), la card de venta **desaparece** y el
    documento vive únicamente como card SUNAT en `Facturación`. Una orden nunca
    coexiste en `Ventas` y `Facturación`, ni se duplica en `Todos`.
  - Al emitir con éxito desde la UI se invalidan las queries de órdenes y
    emisiones para que la card se mueva de pestaña de inmediato, sin recargar.
  - Notas `07`/`08` → `Facturación`, como card propia enlazada a su emisión.
  - Guía `09`/`31` → `Guías`.
  - `Todos` = unión de las tres fuentes ordenada por `updatedAt` desc, con una
    sola card por documento (proyección fiscal si existe emisión).
- Índice de emisiones por `order_id` para evitar N+1; no se hace una llamada por
  orden.
- Exponer en modo solo lectura los importes que ya existen en el dominio:
  `total` en la emisión fiscal y `total_amount` en la venta (suma de
  `line_total`), para que todas las cards muestren su importe. No cambia
  cálculo fiscal ni persistencia.

### Centro de ventas (`/app/ventas/centro`)

- Header: título `Centro de ventas`, subtítulo, resumen bajo el subtítulo,
  switch de modo y botón `+ Nueva ▾`.
- Pestañas de solo texto con contador (`Todos · N`, `Ventas · N`,
  `Facturación · N`, `Guías · N`), seleccionables, arriba de las cards; la
  activa con subrayado. Sin caja/tabla. Persistir la pestaña en `?tab=`.
- Buscador debajo de las pestañas que filtra la pestaña activa por cliente,
  serie o número.
- Grilla de cards transparentes (`bg-transparent`, borde + hover), con chip de
  tipo, partes, monto, estado y tiempo relativo.
- Interacción: click selecciona; doble click abre el modal contextual;
  `Enter` y un botón `⋯` son equivalentes accesibles.
- Estado vacío por pestaña y contador en el resumen que respeta la pestaña
  activa.

### Botón `+ Nueva` (dropdown)

- `Nueva venta` → `NewSaleDialog` con selector de tipo, default `NOTA_VENTA`.
- `Nueva factura` → mismo diálogo preseleccionando `FACTURA`.
- `Nueva boleta` → mismo diálogo preseleccionando `BOLETA`.
- `Nueva guía de remisión` → asistente GRE (modal embebido existente).
- Opciones ocultas si faltan permisos (`ventas.order.manage` para ventas,
  `gre.despatch.manage` para guía).

### Modales contextuales por doble click

- Card de `Ventas` → `OrderActionsDialog` (confirmar/cancelar/cerrar/emitir).
- Card de `Facturación` (emisión) → `EmissionDetailDialog` (estados, artefactos,
  `Nota de crédito`, `Nota de débito`, `Descargar ZIP`).
- Card de `Facturación` (nota 07/08) → `EmissionDetailDialog` de la emisión
  afectada.
- Card de `Guías` → `GreDetailDialog` (detalle + emitir/conciliar/artefactos).
- `Nueva guía` → `GreNewDialog` (asistente de siete pasos embebido).

### Modo dinámico / clásico

- Store `useUiModeStore` (zustand, mismo patrón que `useAuthStore`) con valores
  `dynamic` (default) y `classic`, persistido en `localStorage`
  (`systutor.ui.mode`).
- Switch en el pie del sidebar, junto al selector de tema.
- `dynamic`: la navegación muestra `Centro de ventas` y oculta las entradas
  `Ventas`, `Emisiones SUNAT` y `Guías de Remisión`.
- `classic`: muestra las tres entradas actuales y oculta `Centro de ventas`.
- Todas las rutas siguen registradas en ambos modos; el switch solo filtra la
  navegación y la pantalla de aterrizaje.

### Reutilización y refactor mínimo

**Regla de reutilización (obligatoria):** el Centro de ventas **no define
modales propios ni variantes**. Todos sus modales son los modales clásicos de la
app, extraídos a componentes compartidos y usados por ambos modos. La pantalla
clásica y la dinámica montan exactamente los mismos componentes: una sola fuente
de verdad de UI y lógica, sin duplicar formularios ni acciones.

- Extraer el formulario de creación de `OrdersPanel` a `NewSaleDialog`
  (props: `open`, `initialDocumentType`, `onClose`, `onCreated`); `OrdersPanel`
  sigue usándolo.
- Extraer el diálogo de acciones de `SalesOrdersPage` a `OrderActionsDialog`;
  `SalesOrdersPage` sigue usándolo.
- Extraer el diálogo de detalle de `EmisionesPage` a `EmissionDetailDialog`;
  `EmisionesPage` sigue usándolo.
- Reutilizar `GreNewPage embedded` y `GreDetailPage embedded`; resolver los
  componentes GRE vía `usePluginFrontendRuntime().routes` para respetar plugin
  habilitado y permisos; si GRE no está disponible, ocultar pestaña y acciones.
- Reutilizar `CreditNoteSection` y `DebitNoteSection` (ya de una sola pantalla).
- Queda prohibido crear variantes de modal dentro de `center/**` o copiar el
  JSX de un modal existente; si falta una capacidad, se extiende el componente
  compartido con props, no se clona.

### Accesibilidad y responsive

- `role="tablist"`/`aria-selected`, navegación `←/→`, foco visible.
- Cards operables por teclado; doble click no es el único camino.
- Grilla responsive de 1 a 4 columnas según ancho.

## OUT OF SCOPE

- Cambios de backend, routers, servicios, modelos o migraciones.
- Cambios de lógica fiscal, emisión, correlativos, idempotencia o conciliación.
- Eliminar o redirigir las rutas clásicas.
- Persistir el modo por usuario en backend (se usa `localStorage`).
- Nuevas dependencias npm o un sistema de diseño nuevo.
- Cambios en los plugins `gre`, `crm`, `stock` o `configuracion` más allá de
  consumir sus exports/registro existentes.

## CONTRACT

Precondiciones:

- Usuario autenticado con `ventas.order.read` (base del centro) y, según
  dominio, `gre.despatch.read` / `gre.despatch.manage`.
- Plugins `ventas` y, opcionalmente, `gre` habilitados.
- Contratos de listado existentes disponibles.

Postcondiciones:

- Existe `/app/ventas/centro` que muestra el flujo unificado con las cuatro
  pestañas y counts correctos.
- El modo `dynamic` es el default y `classic` reproduce la navegación actual.
- `+ Nueva` abre el diálogo de venta con el tipo correcto y el asistente GRE.
- Doble click/`Enter`/`⋯` abre el modal correcto por tipo de card.
- Ninguna ruta existente deja de funcionar.
- Emitir, conciliar y descargar siguen usando los componentes y contratos
  actuales, sin lógica nueva.

## INVARIANTS

```yaml
invariants:
  - las rutas actuales ventas/pedidos, ventas/emisiones, gre y gre/nueva siguen registradas y funcionales
  - no se modifica backend ni lógica fiscal, de emisión, correlativos o idempotencia
  - el modo dinámico es solo una proyección de lectura; no crea ni altera documentos
  - un comprobante con emisión se muestra en Facturación y sin emisión en Ventas, sin duplicarse en Todos
  - una venta emitida y aceptada en SUNAT desaparece de Ventas y solo existe como card SUNAT en Facturación; nunca coexiste en ambas pestañas
  - NOTA_VENTA nunca aparece en Facturación
  - emitir, reintentar, conciliar y descargar usan los componentes/contratos existentes
  - el centro reutiliza los modales clásicos extraídos y las pantallas clásicas siguen usándolos; no se duplica UI ni lógica de venta, emisión o GRE
  - permisos existentes siguen protegiendo lectura y gestión; opciones sin permiso se ocultan
  - plugin GRE deshabilitado oculta pestaña Guías y acciones GRE sin romper la pantalla
  - no se agregan dependencias npm ni se altera el shell fuera de navegación y modo
  - build y tests de frontend existentes siguen pasando
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact/apps/web
npx tsc --noEmit
node node_modules/vitest/vitest.mjs run

cd /home/lucas/Proyectos/librefact
node apps/web/node_modules/vitest/vitest.mjs run apps/web/src/ventas-center.test.ts
git diff --check
test -z "$(git diff --name-only -- plugins/ventas/backend/models.py plugins/ventas/migrations plugins/gre/backend plugins/gre/migrations plugins/gre/frontend plugins/crm plugins/stock plugins/configuracion services apps/web/package.json apps/web/package-lock.json)"
```

Revisión manual obligatoria:

- Confirmar que `/app/ventas/centro` muestra las cuatro pestañas con counts y que
  `Todos` no duplica documentos.
- Confirmar que un comprobante emitido aparece solo en Facturación y uno sin
  emitir solo en Ventas; `NOTA_VENTA` nunca en Facturación.
- Confirmar que el switch cambia la navegación sin romper deep links a las rutas
  clásicas.
- Confirmar que `+ Nueva` abre venta/factura/boleta con el tipo correcto y guía
  con el asistente.
- Confirmar doble click, `Enter` y `⋯` abren el modal correcto por card.
- Confirmar que el buscador filtra la pestaña activa por cliente/serie/número.
- Confirmar que con GRE deshabilitado la pestaña Guías y las acciones GRE no
  aparecen y el resto funciona.

## ROLLBACK

Quitar el ítem de navegación `Centro de ventas`, la ruta `ventas/centro`, el
store/switch de modo y los archivos nuevos de `center/**`; restaurar el sidebar
y los tres componentes extraídos a su estado previo. Las rutas clásicas ya
existían, por lo que no requieren compensación de datos.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0063-centro-ventas-modo-dinamico.md
    - A-SPECS/INDEX.md
    - plugins/ventas/frontend/**
    - plugins/ventas/facturacion/frontend/**
    - plugins/ventas/backend/schemas/orders.py
    - plugins/ventas/backend/routers/orders.py
    - plugins/ventas/backend/services/orders.py
    - plugins/ventas/facturacion/backend/schemas/orders.py
    - apps/web/src/features/shell/**
    - apps/web/src/shared/layout/Sidebar.tsx
    - apps/web/src/ventas-center.test.ts
    - apps/web/src/index.css
  prohibited:
    - plugins/ventas/backend/models.py
    - plugins/ventas/migrations/**
    - plugins/gre/**
    - plugins/crm/**
    - plugins/stock/**
    - plugins/configuracion/**
    - services/**
    - apps/web/package.json
    - apps/web/package-lock.json
```

## Blast Radius

```yaml
blast_radius:
  direct: [navegación del shell, nueva pantalla Centro de ventas, componentes de venta/facturación extraídos]
  indirect: [flujo comercial diario desde la UI, acceso a modales de emisión y GRE]
  must_not_affect: [backend y migraciones, lógica fiscal y emisión, rutas clásicas, plugin GRE, otros plugins, dependencias npm]
```

## Composition

```yaml
composition:
  requires_aspecs: [0055, 0060]
  must_compose_with: [0060]
  systemic_invariants: [permisos existentes, plugin enablement, contratos API existentes]
  composition_checks: [frontend build, frontend tests, regresión GRE frontend]
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: separar modelo de lectura normalizado, presentación de cards y modales reutilizados
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/frontend/center/**
    - plugins/ventas/frontend/pages/**
    - plugins/ventas/facturacion/frontend/components/**
    - apps/web/src/features/shell/**
```

## Traceability

- Requirement: unificar ventas, facturación SUNAT y guías en un centro dinámico conmutable con modo clásico.
- owner: agente implementador
- approver: usuario humano solicitante
- Commit: pendiente al integrar
- Deployment: frontend local; sin cambios de backend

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
