# Índice vivo — módulo fiscal SUNAT

> Última actualización: 2026-12-12.
> Este archivo es el punto de entrada para no perder el hilo del módulo fiscal.
> Se actualiza al cerrar cada A.SPEC: estado, commit y siguiente corte.

## Leyenda

| Símbolo | Significado |
|---|---|
| ✅ | Cerrada: implementación, verificación y commit |
| 🟡 | Implementada y con tests locales, pero **sin commit** |
| 🟠 | Implementación parcial o evidencia/DoD pendiente |
| 🔒 | Bloqueada por dependencia externa o normativa |
| 📝 | A.SPEC redactada, pendiente de implementar |
| ⏳ | Planificada, todavía sin A.SPEC |
| 🗑️ | Obsoleta por otro cambio |

## Foco actual

**Cierre oficial 2026-12-03:** quedan cerrados facturas, boletas, guías de
remisión `09`/`31`, notas de venta y notas de crédito, con backend, UI y
verificación local. Milestone:
`https://github.com/luc444s/librefact/milestone/1`.

Fase A cerrada: notas de crédito/débito y upgrade de Greenter ya están
commiteados con evidencia live. El siguiente frente es **GRE-001** (guías de
remisión). El dominio y el transporte se unificaron en una sola A.SPEC (0059)
porque un dominio sin transporte no demuestra una verdad fiscal completa. El
tipo `31` queda bloqueado hasta cerrar XSD/reglas.

La **UI queda al final (0060)**: no se implementa frontend hasta que el backend
de 0059, 0061 y 0062 esté preparado. Por eso el orden de trabajo es
`0061 → 0062 → 0060`, aunque el corte de UI/E2E conserve el número 0060.

## Estado del frente fiscal

| A.SPEC | Tema | Estado | Evidencia / commit | Siguiente acción |
|---|---|---|---|---|
| 0050 | Certificado SUNAT y credenciales SOL desde Settings | ✅ | `48fdc06` | Ninguna |
| 0051 | Eliminar plugin `productos` | ✅ | `48fdc06` | Ninguna |
| 0052 | Nota de crédito `07` por API contra beta | ✅ | `0b3175b`, `a6126e6`, `a02d447`; CDR `0` | Ninguna |
| 0053 | Ajustes de nota de crédito según Catálogo 09 | ✅ | `0b3175b`, `a6126e6`, `a02d447`; CDR `0` | Ninguna |
| 0054 | Persistir y reparar líneas fiscales | ✅ | `0b3175b`, `a6126e6`, `a02d447` | Re-ejecutar chequeo operacional `F001-7` si se habilita en otra BD |
| 0055 | Nota de débito `08` contra beta | ✅ | `0b3175b`, `a6126e6`, `a02d447`; CDR `0` | Ninguna |
| 0056 | Upgrade Greenter 5.5 | ✅ | `9c88001`; live 01/07/08 aceptados | Ninguna |
| 0057 | Auditoría GRE vs Greenter 5.5 | ✅ | `bb62eee`; matriz en `docs/gre/` | Usar matriz para 0059+ |
| 0058 | Credenciales GRE cifradas por RUC/entorno | ✅ | `39278f1`, metadata `1d06c0b` | Servir de base a 0059 |
| 0059 | Dominio + transporte GRE Remitente `09` | ✅ | Implementación local + sandbox Nubefact; `SANDBOX_VALIDATED` | Ninguna |
| 0063 | Centro de ventas unificado con modo dinámico conmutable | 📝 | A.SPEC en `A-SPECS/0063-centro-ventas-modo-dinamico.md` | Implementar |
| 0065 | Ciclo de vida OAuth2 de SUNAT para GRE: caché cifrada, single-flight, verify real, reintento 401 idempotente y pestaña de configuración | 🟡 | Implementación local + tests PHP/Python/TS; pendiente de commit | Revisar diff y commitear |
| 0071 | API pública compatible con Nubefact por tenant | 🟡 | Suites locales completas + factura pública SUNAT BETA aceptada/CDR válido; pendiente de commit | Revisar diff y commitear |
| 0072 | Implementar `consultar_guia` compatible con Nubefact | 🟡 | Implementación local + suites compatibilidad 38/38 y GRE/cola 65/65; pendiente de commit | Revisar diff y commitear |
| 0073 | Integrar comprobantes Nubefact en el dominio fiscal y eliminar `nubefact_requests` | ✅ | Suites 203/203 + tsc; F001-20 aceptada y RA-20261204-003 aceptada en SUNAT BETA; commit `67bf19b` | Cierre de trazabilidad |
| 0075 | Cargar clave maestra GRE y persistir secretos fiscales entre releases | 🟡 | Implementación y verificación local completas; pendiente de commit | Revisar y commitear |
| 0076 | Laxitud de compatibilidad Nubefact para sistema legacy (series y campos) | 📝 | A.SPEC en `A-SPECS/0076-nubefact-laxitud-legacy.md` | Implementar |
| 0077 | Verificar retrocompatibilidad Nubefact contra la API real | 📝 | A.SPEC en `A-SPECS/0077-nubefact-compat-tests-api.md` (requiere 0076) | Implementar tras 0076 |
| 0078 | Unificar el entorno fiscal tenant en Configuración | 📝 | A.SPEC en `A-SPECS/0078-configuracion-entorno-fiscal-fuente-verdad.md` | Implementar |
| 0080 | Compartir credenciales GRE entre los alias BETA/NUBEFACT_SANDBOX | 🟡 | Implementación y verificación local completas; pendiente de commit | Revisar y commitear |
| 0081 | Usar las credenciales SOL públicas MODDATOS en el sandbox GRE de Nubefact | 🟡 | Implementación y verificación local completas; pendiente de commit | Revisar y commitear |
| 0082 | Emitir la fecha de entrega de bienes al transportista en GRE 09 | ✅ | `7a90d4b`; sandbox `T001-10` aceptada con CDR `0` (regla 3617 resuelta) | Ninguna |
| 0083 | Emitir el transportista (CarrierParty) en GRE 09 | ✅ | `be49be5`; sandbox `T001-9` eliminó la regla 2558 | Ninguna |
| 0084 | Omitir el vehículo en GRE 09 modalidad 01 sin indicadores | ✅ | `be49be5`; sandbox `T001-10` aceptada con CDR `0` | Ninguna |
| 0085 | Respetar series y correlativos del ERP con creación automática segura | ✅ | `2a4cba9`; `F005-777` aceptada en BETA con CDR `0`; `F005.next_number=778` y `F001` intacta | Ninguna |
| 0086 | Ignorar el carrier legacy en GRE 09 modalidad 02 | ✅ | `70bbaa8`; `T002-30` aceptada con CDR `0` usando el payload legacy con transportista | Ninguna |
| 0087 | Ver la guía GRE en HTML y descargar PDF desde el modal | ✅ | `78c8887`; endpoint preview + iframe sandbox + jsPDF; pytest GRE y tsc OK | Ninguna |
| 0088 | Reenvío manual de una GRE rechazada o con error de transporte | ✅ | `60cd7ce`; `T002-29` (rechazada por 3347) reenviada y aceptada con CDR `0` | Ninguna |
| 0090 | Onboarding fiscal automático multi-usuario por tenant (Playwright aislado, certificado y compuerta UI) | ✅ | `93a24c8`; backend, automatización, UI con espera animada, tests locales y preflight | Desplegar y validar onboarding real | 
| 0091 | Preflight de despliegue del onboarding fiscal y documentación operativa | ✅ | `93a24c8`; `scripts/onboarding-deploy-check.py`, tests y documentación Docker | Desplegar y validar onboarding real |
| 0092 | Archivar comprobantes fiscales en Cloudflare R2 con servicio Rust por slug de tenant | 📝 | A.SPEC en `A-SPECS/0092-archivar-comprobantes-cloudflare-r2-rust.md` | Implementar |
| 0093 | Probar conexión R2 y sincronizar comprobantes legacy desde Configuración | 📝 | A.SPEC en `A-SPECS/0093-configuracion-r2-conexion-y-backfill.md` | Implementar |
| 0094 | Consulta pública de comprobantes por RUC con visor PDF, descargas y reCAPTCHA v3 | ✅ | `60cca70`; servicio Rust `fiscal-public-api`, página pública y tests | Desplegar |
| 0095 | Limpiar representación impresa del comprobante e incorporar QR SUNAT obligatorio | 📝 | A.SPEC en `A-SPECS/0095-representacion-impresa-qr-sunat.md` | Implementar |

> **Estado del worktree:** 0065 está implementada y verificada localmente en el
> worktree, pendiente de revisión y commit. Los siguientes cortes deben partir
> de ese commit.

## Ruta para terminar el módulo

### Fase A — Consolidar notas de crédito y débito

- [x] Commitear 0056 (Greenter 5.5) por separado; es prerrequisito de todo.
- [x] Commitear 0052/0053/0054 y marcar DoD.
- [x] Cerrar 0055: frontend, E2E y DoD; la evidencia live `08` ya existe.
- [x] Registrar evidencia live de 0052/0053 contra SUNAT beta.
- [x] Actualizar `docs/credit-debit-notes.md`.
- [ ] Verificación operacional de reparación de `F001-7` en la BD local.
- [ ] Etapa 2 de notas (opcional): devolución parcial, corrección descriptiva,
      condiciones de pago.

### Fase B — GRE-001, corte por corte

| Corte | Objetivo | Depende de | Estado |
|---|---|---|---|
| 0059 | **Dominio + transporte GRE Remitente `09`**: modelo, persistencia, series `T###`/`V###`, reserva atómica de correlativo tras `preflight READY`, OAuth2, envío, ticket, polling `98/99/0`, CDR, conciliación e idempotencia | 0057, 0058 | ✅ |
| 0061 | GRE Transportista `31` (backend) | 0059; evidencia 0061 | ✅ |
| 0062 | **E2E GRE 31 con aceptación SFS 2.6 headless** | 0059, 0061 | ✅ `e325724` |
| 0060 | **UI GRE + E2E final**: asistente 09/31, series, emisión, consulta, conciliación y artefactos | 0059, 0061, 0062 | ✅ |

> La antigua separación 0059 (dominio) + 0060 (transporte) quedó fusionada en la
> 0059. La UI se movió al final (0060) porque no se implementa frontend sin
> backend preparado. Por decisión del approver, 0062 cierra primero la evidencia
> SFS E2E de GRE 31; baja, contingencia y GRE por evento vuelven al backlog sin
> número asignado. Orden de ejecución: `0059 → 0061 → 0062 → 0060`.
>
> **0061 reabierta, implementada y validada en sandbox:** evidencia oficial,
> matriz de 278 reglas y auditoría de Greenter en `docs/gre/evidence/` y
> `docs/gre/gre-031-greenter-audit.md`. A.SPEC en
> `A-SPECS/0061-gre-transportista-31.md`. `STRUCTURAL_READY` ✅,
> `CONTRACT_VALIDATED` ✅, `SANDBOX_VALIDATED` ✅ (09 y 31 con CDR `0` en
> Nubefact). `SUNAT_BETA_VALIDATED` es `NOT_APPLICABLE`; `SFS_VALIDATED` ✅
> (positivo `02`, negativo `06`/`1051`, evidencia 0062). Solo queda
> `PRODUCTION_VALIDATED` (operación real autorizada). Producción deshabilitada.

Reglas para estos cortes:

- No reservar correlativo antes de `preflight READY`.
- `LOCAL_MOCK`, `NUBEFACT_SANDBOX` y `SUNAT_PRODUCTION` aislados por RUC; sin fallback.
- El dominio GRE no depende de catálogos de `productos`, `ventas` ni `stock`.
- No serializar secretos en respuestas, logs ni artefactos.
- `09` se implementa con `READY_WITH_GAPS`; `31` no se declara listo sin XSD.

### Fase C — Cierre fiscal restante

- [📝] [0069 — Plan del submódulo fiscal de anulaciones](0069-plan-fiscal-annulments.md) → blueprint en `docs/fiscal-annulments-plan.md`; no implementa runtime. Requiere validar normativa vigente y capacidad de tickets RA/RC en SUNAT BETA antes de los cortes de implementación.
- [📝] [0070 — Implementar anulaciones fiscales RA y RC](0070-implementar-anulaciones-fiscales-ra-rc.md) → MVP backend end-to-end sobre Greenter, `fiscal_jobs` y worker Rust existentes; producción bloqueada hasta evidencia BETA.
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
