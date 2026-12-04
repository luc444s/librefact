# Plan del submódulo fiscal de anulaciones

## Propósito y límites

Implementar anulaciones tributarias SUNAT para comprobantes electrónicos, separadas de las notas de crédito/débito y de cualquier cancelación comercial. Una anulación es una entidad fiscal inmutable, con identidad, ciclo de vida, artefactos y auditoría propios, vinculada al comprobante fiscal original. No modifica ni elimina el original ni revierte ventas, inventario, pagos o cuentas por cobrar.

El submódulo cubre la comunicación de baja (RA) para comprobantes que correspondan y el resumen diario (RC) de boletas, incluidas las anulaciones/correcciones que la normativa permita. Las reglas no se codifican hasta contrastarlas con documentación SUNAT vigente y registrar fuente, versión, vigencia y evidencia en una matriz normativa versionada. Los plazos, elegibilidad, tipos de documento, estados y motivos se evalúan según fecha de emisión, fecha de solicitud, entorno y estado tributario del original; no asumir una única regla para RA y RC.

## Arquitectura: reutilizar, no duplicar

- **Dominio y API:** nuevo subdominio bajo el plugin fiscal existente, no un servicio fiscal paralelo. FastAPI administra reglas, estados y persistencia. Reutilizar tenant, autorización, identidad de RUC/entorno, sesiones, configuración, certificados, storage de artefactos, auditoría y patrones de idempotencia.
- **Persistencia:** nueva entidad/tablas de anulación y artefactos, sin reutilizar `GreDocument` como si la anulación fuera un comprobante ordinario. Reutilizar el patrón de estados separados de transporte y estado fiscal, y `fiscal_jobs`/`fiscal_job_attempts` para consultas asíncronas.
- **Greenter:** ampliar el adaptador existente con DTOs/rutas mínimos RA/RC, usando `Voided`/`VoidedDetail`, `Summary`/`SummaryDetail` y `SummaryDetail::setEstado('3')`; reutilizar `$see->send()`, `$result->getTicket()`, `$see->getStatus($ticket)` y `$result->getCdrZip()`. PHP/Greenter genera, firma, transmite y consulta; no reimplementar UBL, firma ni SOAP.
- **Worker Rust:** añadir tipos de job al worker Rust/Tokio y a `fiscal_jobs` actuales. Reclama, reintenta y dispara consultas asíncronas vía executor existente; nunca mantiene un worker bloqueado esperando el ticket ni implementa reglas, XML o firma.
- **Nubefact futuro:** mantener DTOs de dominio sin nombres de proveedor y documentar el mapeo futuro a `generar_anulacion`/`consultar_anulacion`. No introducir ahora un puerto/framework genérico ni fallback automático.

```text
Cliente → FastAPI/plugin fiscal → entidad de anulación → PostgreSQL (estado fuente de verdad)
                  │                       ├─ artefactos/auditoría
                  └─ PHP/Greenter → SUNAT (RA/RC, send → ticket)
                                            ↑                  │
               executor fiscal existente ← worker Rust ← fiscal_jobs (consulta)
```

## Modelo de dominio propuesto

`FiscalAnnulment` (nombre provisional) debe incluir como mínimo:

- `id`, `tenant_id`, `issuer_ruc`, `environment` y `provider`;
- referencia obligatoria al comprobante original (`original_document_id`) y snapshot de su identidad SUNAT (tipo, serie, número, fecha y hash);
- `communication_type` (`RA` o `RC`), fecha de generación, fecha de envío y, para RC, identificación/fecha del resumen y su relación con los comprobantes incluidos;
- código de motivo y descripción conforme al catálogo/regla normativa versionados;
- idempotency key, correlation ID y hash de solicitud normalizada;
- identidad/correlativo propios e independientes del original y de las notas;
- estados de dominio, transporte y resultado SUNAT separados; ticket, códigos, observaciones y timestamps;
- referencias a XML generado y firmado, ZIP/payload transmitido cuando aplique, CDR/respuesta, ticket y sus hashes SHA-256, tamaños y ubicación;
- historial append-only de eventos/intententos, actor y origen (usuario, API, worker o reconciliación).

Restricciones en base de datos: unicidad tenant+entorno+idempotency key; identidad/correlativo único por tenant+RUC+entorno+tipo+serie; índices para jobs activos y consulta por original. Para impedir carreras, bloquear el original y comprobar elegibilidad/reservas en una transacción; las restricciones únicas son la última barrera. Un original no puede tener dos anulaciones concurrentes incompatibles. Las reglas de repetición legítima de una comunicación (p. ej. reintento/continuación de resumen) deben definirse en la matriz, no resolverse con duplicados ciegos.

El aislamiento se aplica en cada query por tenant y se verifica también en referencias entre tablas; nunca confiar solo en UUID recibido. El RUC/entorno deben coincidir entre original, entidad, credenciales y job. No almacenar secretos en payloads, logs o artefactos de diagnóstico.

## Flujos y estados

### Solicitud y preflight

1. Recibir referencia al comprobante, tipo de comunicación y motivo/sustento permitido.
2. Resolver el original dentro del tenant autenticado y verificar snapshot, RUC, entorno, tipo, estado aceptado, elegibilidad, plazo y regla de motivo con la versión normativa aplicable.
3. Determinar ruta RA o inclusión/acción RC sin convertir una boleta en una baja RA por conveniencia. Rechazar operaciones fuera de plazo o ambiguas antes de reservar número/transmitir.
4. Normalizar la petición y validar idempotency key. Repetición de la misma intención devuelve la misma entidad; una clave idéntica con payload distinto es conflicto.
5. Bloquear el original y persistir entidad, reserva/correlativo y evento de auditoría atómicamente. No se reserva correlativo antes de un preflight `READY`.

### Preparación, firma y transmisión

1. Construir el payload fiscal exclusivamente desde snapshots fiscales persistidos y reglas versionadas.
2. Generar XML/paquete con Greenter; validar estructura, datos y referencias antes de firmar.
3. Persistir XML previo (si se conserva), XML firmado y hash **antes** de transmitir, siguiendo el patrón existente de persistencia pre-transporte.
4. Enviar una sola vez por entidad lógica. Persistir respuesta, ticket y evidencia en cuanto estén disponibles; si SUNAT devuelve ticket, crear el job de consulta dentro de la misma transacción que registra el ticket.
5. La aceptación de la solicitud y la aceptación fiscal son eventos distintos. Recibir ticket solo confirma admisión/procesamiento: persistirlo durablemente y crear job de consulta atómicamente. Solo resultado fiscal concluyente cambia el estado fiscal del original/anulación; el estado de aceptación original siempre se preserva.

### Conciliación asíncrona y ambigüedad

Estados sugeridos (ajustar a vocabulario existente): `DRAFT`, `PREPARED`, `SENDING`, `SENT`, `PENDING`, `ACCEPTED`, `ACCEPTED_WITH_OBSERVATIONS`, `REJECTED`, `UNKNOWN`, `MANUAL_REVIEW`. Transporte es dimensión separada (`PENDING/SENDING/SENT/TIMEOUT/ERROR`). Transiciones solo hacia adelante salvo reconciliación explícita auditada.

- Rust consulta exclusivamente el ticket/identidad de la anulación; el job incluye tenant, entorno, RUC, entity ID, ticket esperado y hash esperado, nunca credenciales.
- Timeout, conexión caída o respuesta perdida después de enviar no significan rechazo ni autorizan regenerar/transmitir otro documento. Marcar `UNKNOWN`, encolar conciliación/consulta permitida y, si no hay consulta concluyente, pasar a `MANUAL_REVIEW`.
- Reintentar consultas con backoff+jitter, lease y recuperación de jobs vencidos. No mantener locks DB durante llamadas remotas.
- Respuesta tardía o duplicada es idempotente: no degrada un estado terminal aceptado/rechazado; cualquier contradicción queda auditada y en revisión.
- Si el canal no permite consultar el resultado, declarar esa limitación operativa expresamente; no simular consulta ni recuperar por reenvío.

## Normativa y compatibilidad

Crear primero una **matriz normativa versionada** con enlaces/documentos oficiales SUNAT, fecha de verificación y reglas testables para:

- comprobantes y contribuyentes elegibles para RA y RC;
- ventanas/plazos, zona horaria y fecha que inicia el cómputo;
- estados previos requeridos, reglas de aceptación y motivos/códigos;
- composición, envío, ticket, consulta, respuestas, CDR y efectos de aceptar/rechazar;
- límites y tratamiento de anulaciones parciales, duplicadas y fuera de plazo.

Una fuente no disponible o regla discutida es un bloqueo de implementación, no un valor por defecto. Registrar el conjunto de pruebas normativas de cada versión. En particular, no inferir que las reglas de nota de crédito (07) implementan baja RA/RC: son mecanismos diferentes.

Mantener el contrato interno de dominio independiente del proveedor, sin crear todavía un framework de adaptadores. El mapeo futuro Nubefact será `generar_anulacion` → envío y `consultar_anulacion` → consulta, sujeto a confirmar contrato y semántica. Nunca cambiar proveedor automáticamente tras resultado ambiguo.

**Gate de capacidad:** `services/greenter-adapter/composer.json` declara `greenter/greenter: ^5.5`. Antes de implementar, verificar lockfile y firmas reales de la versión instalada. Referencias: [usage](https://greenter.dev/usage/), [WS](https://greenter.dev/packages/ws/), [XML](https://greenter.dev/packages/xml/) y [baja](https://fe-primer.greenter.dev/docs/baja/). Probar si `getStatus($ticket)` consulta tickets RA y RC, y si SUNAT BETA lo permite. No confundir esta operación con la consulta individual existente por RUC/tipo/serie/número; si no hay evidencia en BETA, marcar capacidad `NOT_VERIFIED`/`NOT_RUN`, nunca PASS.

## Plan por cortes

1. **Descubrimiento normativo y capacidad:** confirmar fuentes vigentes, escenarios RA/RC, límites del sandbox BETA real, capacidades concretas de Greenter instalado y contrato/protocolos. Actualizar matriz técnica y ADR; ningún código de regla inventado.
2. **Dominio y persistencia:** entidad independiente, migración reversible, secuencia/correlativos, idempotencia, aislamiento tenant, auditoría/eventos y storage/hashes; pruebas de concurrencia y permisos.
3. **Adaptador Greenter:** DTOs/rutas mínimos, mapeo a modelos nativos, `send`, ticket, CDR y consulta por ticket si la capacidad se confirma. Reusar autenticación, certificados, firma, SOAP, transporte y almacenamiento existentes.
4. **API y orquestación:** solicitudes, preflight, consulta de estado/artefactos con autorización, estados separados y job atómico con persistencia del ticket.
5. **Worker Rust y recuperación:** ampliar tipos/entity allowlists de `plugins/fiscal_queue` y Rust worker existentes; reutilizar claim/lease/backoff/executor, sin workers bloqueados. Probar restart/timeout sin reenvío.
6. **SUNAT BETA real + Fiscal Chaos Suite:** ejecución explícitamente habilitada, aislada y con evidencia original. Ampliar generadores, proxy, informes e invariantes específicas (abajo). El self-test sintético nunca cuenta como evidencia SUNAT.
7. **Compatibilidad Nubefact y operación:** implementar el segundo adaptador solo cuando el contrato se valide; runbook, métricas, revisión manual y política de retención/restauración de XML/CDR/tickets.

Cada corte debe tener su A.SPEC propia y gates de verificación antes del siguiente; no es un cambio monolítico. Producción queda fuera hasta cumplir evidencia, revisión normativa y autorización operativa explícita.

## Extensión de Fiscal Chaos Suite

Agregar perfiles separados para `RA`, `RC` y combinados, sin cambiar los perfiles actuales de facturas/notas. El perfil beta verifica en primer lugar que SUNAT BETA realmente admita la operación; si no, se reporta `UNSUPPORTED/NOT_RUN`, nunca `PASS`. Aplicar rate limit global, datos/series únicos y base aislada ya existentes. Preservar request/response SOAP y CDR reales, incluso ante pérdida de respuesta, con secretos redactados.

Invariantes nuevas, bloqueantes para `PASS`:

1. **No reenvío ambiguo:** aceptación aguas arriba + respuesta perdida/timeout nunca causa una segunda transmisión; solo consulta/conciliación o `MANUAL_REVIEW`.
2. **Unicidad e idempotencia:** solicitudes repetidas con misma key/payload producen una entidad/correlativo y a lo sumo un envío lógico; misma key con payload diferente da conflicto.
3. **Referencia e inmutabilidad:** anulación siempre enlaza al original correcto; no altera snapshot, estado fiscal ni artefactos del original por sí sola.
4. **Elegibilidad temporal:** casos límite antes/en fecha/después de cada plazo versionado producen la decisión esperada; concurrencia no permite evadir el plazo ni reservar correlativo en rechazo.
5. **Aislamiento multi-tenant:** tenant A no puede leer, consultar, anular ni obtener artefactos/jobs de tenant B, aunque adivine IDs; jobs y artefactos no cruzan RUC/entorno.
6. **Correlativos independientes:** RA/RC no colisionan entre sí, con 01/03/07/08 ni entre tenants/entornos; rollback no reutiliza una identidad ya transmitida.
7. **Artefactos íntegros:** XML firmado, payload/ZIP, CDR/respuesta y ticket conservan hash reproducible; una respuesta tardía no reemplaza evidencia previa.
8. **Worker al menos una vez, efecto idempotente:** kill/restart, lease expirado, jobs duplicados y respuestas fuera de orden no duplican transmisión ni regresan estados terminales.
9. **Separación de mecanismos:** crear una anulación no crea NC, no cancela una venta y no genera mutaciones comerciales; crear NC no equivale a RA/RC.
10. **Reglas de RC:** serialización/agrupación, asociación de ítems y concurrencia respetan el resumen diario y su política normativa; no perder ni duplicar comprobantes al reconstruir un resumen tras crash.

Self-test inyectará respuestas sintéticas para todos los fallos anteriores; BETA real validará únicamente escenarios admitidos por el servicio y reportará evidencia/limitaciones por separado. Para aceptación, cero fallas en invariantes críticos, evidencia persistida y ningún `UNKNOWN` presentado falsamente como rechazo o aceptación.

## Criterios de salida

- Matriz normativa revisada con reglas y tests trazables a fuente vigente.
- Contratos Greenter probados; generación y firma verificables; transmisión y consulta verificadas en SUNAT BETA real cuando el endpoint lo soporte.
- Pruebas de tenant, concurrencia, idempotencia, artefactos, recuperación y plazos pasan en CI/self-test.
- Chaos Suite reporta cada invariante y diferencia claramente evidencia sintética, BETA real y `NOT_RUN`.
- Runbook define revisión manual, retención de evidencia, reintentos seguros y prohibición de reenvío ante ambigüedad.
- No hay dependencia nueva de infraestructura ni duplicación del pipeline fiscal/worker existente.
