# AGENTS.md — librefact (tutofact)

Guía operativa para aplicar ADD con un nivel de ceremonia proporcional.

## Identidad congelada del proyecto

- Nombre oficial congelado: **librefact**, con nombre de producto/marca
  **tutofact**. No renombrar el proyecto ni introducir marcas nuevas.
- Las **nuevas integraciones** (servicios externos, almacenamiento, colas,
  proveedores) se implementan en **Rust**. El backend Python existente se
  mantiene y solo se adapta lo mínimo necesario para exponer o consumir esas
  integraciones.
- Todo servicio Rust: **async-first**.
- El backend Python está en **estrangulamiento progresivo**: cada capacidad
  nueva nace en Rust y el código Python equivalente se retira cuando el
  servicio Rust lo reemplaza, hasta que el backend Python desaparezca.

## Regla principal

El pedido explícito del usuario sobre el nivel de ceremonia prevalece. Si pide
trabajar sin A.SPEC, una implementación directa está autorizada, siempre dentro
del alcance solicitado y con las verificaciones pertinentes.

Para cambios pequeños, acotados y de bajo riesgo se puede trabajar directamente.
Para cambios complejos, amplios o de mayor riesgo se recomienda el flujo ADD:
una intención -> una A.SPEC -> una implementación verificada por GENERATOR. El
agente debe informar cuando recomiende esa ceremonia, sin bloquear
innecesariamente el trabajo.

## Flujo ADD disponible: solo template + generator

Cuando se use ADD, este repo trabaja con solo dos piezas:

1. `ADD/ASPEC-TEMPLATE.md` — para definir la A.SPEC.
2. `ADD/task-tools/GENERATOR.md` — para implementarla y correr su `VERIFICATION`.

No se lanzan `SPEC-REVIEWER`, `VERIFIER`, `TRACE`, `JUDGE` ni skills de
composición. En el flujo ADD, el hilo principal define la A.SPEC con la
plantilla, lanza GENERATOR, integra el resultado y revisa el diff. Si la A.SPEC
necesita ajustes, se corrige y se vuelve a lanzar GENERATOR.

## Rutas canonicas

- Norma ADD: `ADD/SPECIFICATION.md`
- Plantilla A.SPEC (única herramienta de definición): `ADD/ASPEC-TEMPLATE.md`
- Task tool de implementación (único worker): `ADD/task-tools/GENERATOR.md`
- A.SPEC activas: `A-SPECS/`

## Enrutamiento

1. Respetar cualquier instrucción explícita del usuario sobre usar o evitar ADD.
2. Si no hay instrucción, implementar directamente los cambios pequeños y
   considerar A.SPEC/GENERATOR para los complejos o riesgosos.
3. Si se usa ADD, crear o usar una A.SPEC en `A-SPECS/` con
   `ADD/ASPEC-TEMPLATE.md` y lanzar `ADD/task-tools/GENERATOR.md` con contexto
   fresco.
4. GENERATOR ejecuta únicamente lo declarado en `change_surface.allowed`,
   respeta `prohibited`, corre `VERIFICATION` y reporta
   `IMPLEMENTED / VERIFICATION / GAPS`.
5. El hilo principal integra, revisa el diff contra la A.SPEC y cierra la
   trazabilidad.

## Regla de subagentes

Cuando se opte por el flujo ADD, solo se lanza GENERATOR, con
`Task(subagent_type=general)` y prompt igual al contenido de
`ADD/task-tools/GENERATOR.md` más el input concreto (ruta A.SPEC, comandos de
verificación, branch/target). El hilo principal integra resultados y no reenvía
el historial conversacional.
