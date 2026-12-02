# Índice vivo — módulo fiscal SUNAT

> Última actualización: 2026-12-02.
> Este archivo es el punto de entrada para no perder el hilo del módulo fiscal.
> Se actualiza al cerrar cada A.SPEC: estado, commit y siguiente corte.

## Leyenda

| Símbolo | Significado |
|---|---|
| ✅ | Cerrada: implementación, verificación y commit |
| 🟡 | Implementada y con tests locales, pero **sin commit** |
| 🟠 | Implementación parcial o evidencia/DoD pendiente |
| 🔒 | Bloqueada por dependencia externa o normativa |
| ⏳ | Planificada, todavía sin A.SPEC |
| 🗑️ | Obsoleta por otro cambio |

## Foco actual

Terminar el módulo fiscal en dos frentes:

1. **Cerrar notas de crédito/débito** (0052–0056) que ya tienen código y tests,
   pero siguen sin commit y con evidencia live pendiente donde aplique.
2. **Implementar GRE-001** (guías de remisión) por cortes: dominio, transporte,
   vertical `09` y UI. El tipo `31` queda bloqueado hasta cerrar XSD/reglas.

## Estado del frente fiscal

| A.SPEC | Tema | Estado | Evidencia / commit | Siguiente acción |
|---|---|---|---|---|
| 0050 | Certificado SUNAT y credenciales SOL desde Settings | 🟠 | Spec sin commit; trabajo en worktree | Confirmar estado real y commitear o cerrar |
| 0051 | Eliminar plugin `productos` | 🟠 | Spec sin commit; cambios en worktree | Confirmar migración y commitear |
| 0052 | Nota de crédito `07` por API contra beta | 🟡 | Código en `src/CreditNote`; PHPUnit local OK | Commit + evidencia live beta + DoD |
| 0053 | Ajustes de nota de crédito según Catálogo 09 | 🟡 | Cambios en configuracion/ventas; tests locales OK | Commit + evidencia live + DoD |
| 0054 | Persistir y reparar líneas fiscales | 🟡 | Código y migración presentes | Commit + verificación de migración |
| 0055 | Nota de débito `08` contra beta | 🟠 | Live `08` aceptada (CDR 0); código sin commit | Cerrar frontend/E2E y commitear |
| 0056 | Upgrade Greenter 5.5 | 🟡 | DoD completo; live 01/07/08 aceptados; composer sin commit | Commit del upgrade y su spec |
| 0057 | Auditoría GRE vs Greenter 5.5 | ✅ | `bb62eee`; matriz en `docs/gre/` | Usar matriz para 0059+ |
| 0058 | Credenciales GRE cifradas por RUC/entorno | ✅ | `39278f1`, metadata `1d06c0b` | Servir de base a 0059 |

> **Riesgo inmediato:** las implementaciones de 0052–0056 están sin commit. Antes
> de abrir nuevos cortes hay que commitearlas para no perder trabajo ni mezclar
> diffs.

## Ruta para terminar el módulo

### Fase A — Consolidar notas de crédito y débito

- [ ] Commitear 0056 (Greenter 5.5) por separado; es prerrequisito de todo.
- [ ] Commitear 0052/0053/0054 y marcar DoD.
- [ ] Cerrar 0055: frontend, E2E y DoD; la evidencia live `08` ya existe.
- [ ] Registrar evidencia live pendiente de 0052/0053 contra SUNAT beta.
- [ ] Actualizar `docs/credit-debit-notes.md` si algún contrato cambió.
- [ ] Etapa 2 de notas (opcional): devolución parcial, corrección descriptiva,
      condiciones de pago.

### Fase B — GRE-001, corte por corte

| Corte | Objetivo | Depende de | Estado |
|---|---|---|---|
| 0059 | Dominio GRE: modelo, persistencia, series `T001`/`V001`, reserva atómica de correlativo tras `preflight READY`, estados separados | 0057, 0058 | ⏳ |
| 0060 | Transporte GRE: OAuth2, envío, ticket, polling `98/99/0`, CDR, conciliación e idempotencia | 0059 | ⏳ |
| 0061 | Vertical GRE Remitente `09` E2E contra SUNAT beta | 0060 | ⏳ |
| 0062 | UI de configuración GRE (credenciales + preflight) y emisión de guías | 0059/0060 | ⏳ |
| 0063 | GRE Transportista `31` | XSD/reglas oficiales | 🔒 |

Reglas para estos cortes:

- No reservar correlativo antes de `preflight READY`.
- BETA y PRODUCTION aislados por RUC.
- El dominio GRE no depende de catálogos de `productos`, `ventas` ni `stock`.
- No serializar secretos en respuestas, logs ni artefactos.
- `09` se implementa con `READY_WITH_GAPS`; `31` no se declara listo sin XSD.

### Fase C — Cierre fiscal restante

- [ ] Resumen diario / transporte de boletas cuando la normativa lo exija.
- [ ] Baja, contingencia y GRE por evento (hoy `UNSUPPORTED` en la matriz).
- [ ] Documentar operación y rollback de cada artefacto fiscal.

## Gaps conocidos (de 0057)

- No hay XSD oficial ni set de reglas SUNAT versionado localmente.
- `31` tiene capacidad estructural en Greenter, pero no conformidad demostrada.
- Faltan flujos de baja, contingencia y GRE por evento.
- La firma productiva GRE y el QR impreso requieren validación aparte.
- El despliegue de 0058 exige `LIBREFACT_GRE_SECRET_KEY` y volumen persistente.

## Historial fuera del foco fiscal

Las A.SPEC 0001–0051 cubren la base Greenter/SUNAT, la importación y evolución
de plugins ERP, POS (luego eliminado), productos, stock, ventas y herramientas
deterministas. Su detalle histórico está en `A-SPECS/TODO.md` y en cada archivo
`A-SPECS/00xx-*.md`.

## Cómo mantener este índice

1. Al cerrar una A.SPEC, actualizar su fila con el commit real.
2. Si una implementación queda sin commit, marcarla 🟡 y no abrir el siguiente
   corte sin decidir si se consolida.
3. Al crear una A.SPEC nueva, agregarla a la fase que corresponda.
4. Si cambia la matriz normativa, actualizar `docs/gre/gre-001-normative-matrix.md`
   y reflejar el impacto aquí.
