# Operación del worker SUNAT

## Mecanismos

| Mecanismo | Identidad de consulta | Job | Ticket |
|---|---|---|---|
| GRE | tenant, RUC, entorno y ticket | `GRE_TICKET_STATUS` | Sí |
| Factura | RUC, tipo, serie y número originales | `INVOICE_RECONCILIATION` | No |
| Boleta | RUC, tipo, serie y número originales | `RECEIPT_RECONCILIATION` | No |
| Nota de crédito | identidad fiscal original | `CREDIT_NOTE_RECONCILIATION` | No |
| Nota de débito | identidad fiscal original | `DEBIT_NOTE_RECONCILIATION` | No |

GRE es el único mecanismo con ticket implementado. Todo mecanismo futuro se
considera `UNSUPPORTED` hasta tener job, executor y contrato no emisor.

## Consulta CDR por entorno

SUNAT publica `billConsultService` solo en producción. En beta no existe un
servicio equivalente: una consulta posterior devuelve `UNKNOWN` con
`CONSULT_UNAVAILABLE_IN_BETA`, no un rechazo fiscal. En beta la aceptación se
prueba únicamente con el CDR devuelto por la emisión original. Un error HTTP,
timeout o fallo de transporte nunca se convierte en `REJECTED`; permanece
`UNKNOWN` y, si se agotan los intentos, termina en `MANUAL_REVIEW` sin
reemisión.

En producción la conciliación sí consulta `billConsultService` con la identidad
fiscal original y solo una respuesta con CDR verificable puede cerrar el job.

## Endpoints y límites

El bind predeterminado `127.0.0.1:9108` expone `GET /live`, `GET /ready` y
`GET /metrics`. No acepta comandos fiscales. Readiness prueba PostgreSQL sin
reclamar jobs. Las métricas no usan RUC, XML ni payload como labels.

Configurar concurrencia global, por identidad, batch, pool, timeout, lease,
heartbeat y grace mediante las variables `LIBREFACT_FISCAL_WORKER_*`. El pool
debe superar concurrencia más conexiones de coordinación. El kill switch
`LIBREFACT_FISCAL_WORKER_CLAIMS_ENABLED=false` detiene claims sin tocar jobs.

## Alertas

- readiness caída durante 2 minutos: revisar PostgreSQL, red y pool;
- job disponible más antiguo > 15 minutos o backlog creciente 10 minutos;
- cualquier lease vencido sostenido 5 minutos;
- ratio de outcomes técnicos > 20% durante 10 minutos;
- cualquier `DEAD`, o `MANUAL_REVIEW` sin atender durante 30 minutos;
- pool SQLx > 85% durante 5 minutos.

Los logs solo incluyen IDs técnicos, tenant, entorno, tipo y correlación. No se
registran RUC completos, secretos, certificados, tokens, XML/CDR o payloads.

## Despliegue, incidentes y rollback

1. Aplicar migraciones, dimensionar PostgreSQL y verificar secretos fuera de
   logs. Desplegar una réplica con claims apagados; validar endpoints/dashboard.
2. Habilitar claims gradualmente y luego réplicas adicionales. Verificar que el
   advisory lock limita cada `(tenant, RUC, entorno)` sin mantener una
   transacción durante HTTP.
3. Ante incidente, apagar claims, esperar el grace o leases, conservar backlog
   y usar la atención manual autenticada. Nunca reenviar un `UNKNOWN`.
4. Para rollback, exportar primero acciones/archivos. No bajar migraciones con
   historial ni revertir CDR o estados fiscales ya concluyentes.

Retención: valor recomendado 365 días; se ejecuta tenant por tenant, en batches
acotados y primero en `dry_run`. Solo `COMPLETED`/`CANCELLED` fuera de ventana
se archivan con hash y resumen sanitizado antes de borrar detalle. Nunca se
purgan activos, `MANUAL_REVIEW` o `DEAD`.

Las pruebas de caos cubren muerte tras claim, lease/heartbeat, caída temporal de
API/PostgreSQL, respuesta inválida y shutdown con backlog usando PostgreSQL real.
Toda validación automática simula SUNAT. Producción requiere aprobación humana,
documento autorizado y monitoreo activo; este runbook no autoriza emisiones.
