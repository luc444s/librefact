# Prueba de caos fiscal — SUNAT BETA

`scripts/fiscal-chaos-suite.sh` ejecuta una prueba de caos fiscal integral
contra SUNAT BETA usando una base PostgreSQL aislada y un proxy local que
limita **globalmente** la emisión a **un documento cada 10 segundos**.

No modifica la base `librefact` ni los datos de producción. En modo `beta`
solo envía al endpoint oficial `e-beta.sunat.gob.pe`.

## Comandos

### 1. Validar el arnés (sin SUNAT)

```bash
./scripts/fiscal-chaos-suite.sh self-test -v
```

Usa un upstream SOAP sintético local. El informe queda marcado como
`SYNTHETIC_SELF_TEST` y **no** es evidencia fiscal.

### 2. Smoke focalizado: notas de crédito/débito contra boleta

```bash
export FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1
./scripts/fiscal-chaos-suite.sh beta --boleta-note-smoke -v
```

Emite **1 boleta** a SUNAT BETA y, si queda `ACCEPTED`, emite **1 nota de
crédito 07** y **1 nota de débito 08** contra esa misma boleta usando serie
`B###` y referencia SUNAT `03`. Cierra con el invariante crítico
`boleta_notes_sunat_beta_aceptadas`.

### 3. Corrida pequeña de 40 documentos (recomendada ahora)

```bash
export FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1
./scripts/fiscal-chaos-suite.sh beta --profile small -v
```

`--profile small` usa 15 facturas, 15 boletas, 5 notas de crédito y 5 notas de
débito (40 documentos), límite global de 10 s y cierre `SMOKE_PASS` si todos
los invariantes críticos pasan. No es la certificación de 2 horas.

### 4. Prueba real completa contra SUNAT BETA (2+ horas)

```bash
export FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1
./scripts/fiscal-chaos-suite.sh beta -v
```

`-v` / `--verbose` imprime en stderr, en tiempo real:

- arranque de PostgreSQL aislado, API, adaptador y workers;
- cada admisión del proxy y su espera por el límite global;
- cada falla inyectada (`latency`, `cut`, `lost_response`, `kill_app`, códigos HTTP);
- cada CDR real conservado por el proxy (`SUNAT_EVIDENCE ... cdr_code=0`);
- progreso `BASE n/200`, `NOTE n/200`;
- kills, reinicios y tiempos de recuperación;
- una línea `METRICS` cada 5 s con cola, conexiones PostgreSQL, CPU/RSS y aceptados/rechazados/unknown.

El JSON final se sigue emitiendo por stdout; la verbosidad va por stderr para no
romper automatizaciones.

La configuración por defecto es la solicitada:

- 100 facturas (`01`), 100 boletas (`03`), 100 notas de crédito (`07`) y
  100 notas de débito (`08`).
- 3 tenants, 3 usuarios por tenant, 2 instancias de API y 3 workers Rust.
- Series únicas por corrida para evitar colisiones de XML/CDR entre corridas.
- Límite global del proxy: `--min-interval 10` segundos.
- Duración mínima: `--min-duration 7200` segundos (2 horas), y luego drenaje
  de jobs recuperables.
- Perfil de fallas `balanced`.

Para una corrida más agresiva:

```bash
FISCAL_CHAOS_ALLOW_REAL_SUNAT_BETA=1 \
./scripts/fiscal-chaos-suite.sh beta --fault-profile aggressive
```

Para ajustar volumen o duración (solo pruebas acotadas):

```bash
./scripts/fiscal-chaos-suite.sh self-test \
  --invoices 2 --receipts 2 --credit-notes 2 --debit-notes 2 \
  --min-duration 20 --min-interval 0.2 --skip-worker-build
```

## Dónde queda la evidencia

Cada corrida crea `artifacts/fiscal-chaos-<run-id>/`:

- `report.md` / `report.json`: resultado, invariantes y métricas.
- `events.ndjson`: fallas inyectadas, kills, reinicios, admisiones del proxy.
- `proxy_evidence.ndjson`: respuestas SOAP reales (o sintéticas) preservadas,
  incluso cuando la respuesta se perdió antes de llegar a la app.
- `cdr/`: CDRs reales recuperados del upstream.
- `metrics.csv`: throughput, cola, conexiones PostgreSQL, CPU y RSS.

La base aislada y el clúster PostgreSQL viven en
`/tmp/opencode/fiscal-chaos-<run-id>/` y se detienen al final.

## Fallas inyectadas

El proxy y el orquestador inyectan de forma determinista (semilla fija):

- latencias de 10 a 60 s antes de reenviar;
- HTTP 429, 500, 502, 503 y 504 antes del envío;
- cortes de conectividad antes de la aceptación;
- pérdida de respuesta después de que SUNAT aceptó (el CDR real se conserva);
- respuestas tardías/fuera de orden;
- solicitudes duplicadas;
- SIGKILL de workers, API, adaptador y reinicio de PostgreSQL;
- expiración de leases activos;
- caída de la app entre la aceptación de SUNAT y la persistencia local.

## Invariantes verificados

El informe evalúa, entre otros:

- identidades fiscales duplicadas;
- reemisión automática ante resultados ambiguos;
- correlativos reutilizados;
- pérdidas silenciosas de documentos/jobs;
- rechazos fiscales derivados de errores técnicos;
- degradación de documentos aceptados;
- integridad de XML, CDR y hashes;
- aislamiento entre tenants;
- jobs huérfanos y documentos atorados en `SENDING`;
- conciliación `UNKNOWN` / `MANUAL_REVIEW`;
- backpressure y consumo de recursos.

El resultado global solo puede ser `PASS` si no hay ninguna violación crítica
y no existen limitaciones de alcance pendientes. En la práctica, este
repositorio tiene limitaciones que impiden un `PASS` completo (ver abajo).

## Recuperación de SENDING atorados

El worker fiscal ya tiene un sweeper que recupera emisiones base preparadas que
quedaron en `SENDING` porque el proceso murió entre la aceptación de SUNAT y la
persistencia local. El sweeper las marca `UNKNOWN` y encola un job de
conciliación; nunca reenvía el documento.

El arnés anterior lo desactivaba con `LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS=3600`,
así que los `SENDING` quedaban como falso hallazgo. Ahora el arnés lo ejecuta
cada 30 s por defecto y configura `LIBREFACT_STALE_PREPARED_SECONDS=120` (el
timeout del cliente es 90 s). Se puede ajustar con `--sweeper-interval` y
`--stale-prepared-seconds`.

El sweeper tampoco reabre jobs ya resueltos: si una emisión `UNKNOWN` ya tiene
un job `MANUAL_REVIEW`, no se crea otro en cada barrido.

## Backpressure

El proxy rechaza con HTTP 429 cuando la espera por el turno global supera
`--proxy-max-wait` (120 s por defecto en beta) o cuando hay más de
`--proxy-max-in-flight` requests simultáneos (24 por defecto). Esto evita que
la cola crezca sin límite y que los clientes queden colgados minutos.

## Límites de alcance actuales (importante)

1. **Notas contra boletas:** soportadas para **boletas BETA aceptadas** usando
   serie `B###` y referencia SUNAT `03`. El smoke dedicado es
   `--boleta-note-smoke`; el generador de carga masivo sigue creando notas
   contra facturas aceptadas.
2. **Múltiples tenants con un solo RUC/certificado BETA:** la tabla
   `cfg_sunat_certificate` tiene `ruc` único global. Con un único certificado
   real, solo un tenant puede emitir notas; los demás emiten facturas/boletas.
3. **Consulta CDR en BETA:** SUNAT BETA no ofrece consulta posterior. Un
   documento cuyo CDR se perdió queda `UNKNOWN` y termina en
   `MANUAL_REVIEW`. El proxy conserva el CDR real como evidencia externa,
   pero no lo inyecta en la base.
4. **Self-test:** el upstream sintético no demuestra aceptación SUNAT.
5. **GDR / Guías de Remisión contra SUNAT BETA:** no está disponible en este
   repositorio. `GreEnvironment` mapea `BETA` a `NUBEFACT_SANDBOX`; los tests
   GRE live están marcados `SUNAT no ofrece beta REST para GRE`. La emisión GRE
   contra `SUNAT_PRODUCTION` está bloqueada. Por eso una corrida SUNAT BETA
   puede incluir facturas y boletas, pero no GDR. Las GDR solo podrían probarse
   contra Nubefact sandbox como evidencia separada.

## Hallazgos esperables en la primera corrida real

El arnés está diseñado para **fallar** ante violaciones reales. Dos hallazgos
ya observados en self-test con fallas agresivas:

- `fiscal_status.classify_result` puede convertir un error técnico con código
  no numérico `HTTP` en `REJECTED`; el invariante
  `sin_rechazos_fiscales_por_errores_tecnicos` lo detecta.
- La asignación concurrente de series/correlativos tiene carreras de
  inserción en `cfg_document_series` y `fiscal_sequences`. El arnés serializa
  la creación de pedidos/notas por tenant para poder completar la carga; la
  carrera se reporta como limitación conocida.

No se debe declarar `PASS` si el informe muestra cualquier invariante crítico
en `FAIL`.
