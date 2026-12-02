# Plugin GRE

Dominio fiscal independiente para Guías de Remisión Electrónicas (GRE)
Remitente `09`. Persiste series, correlativos, snapshots, tickets, estados y
artefactos. Depende del preflight de credenciales GRE de `configuracion` (0058)
como compuerta, pero no de los plugins de ventas, stock, CRM o commerce.

El tipo GRE Transportista `31` se modela (series `V###`) pero no se emite en
este corte; la API responde `GRE_31_NOT_READY` sin consumir correlativo.

## API

- `POST /gre/series`, `GET /gre/series`
- `POST /gre/despatches` (header `Idempotency-Key`, `emit: true` opcional)
- `POST /gre/despatches/{id}/emit`
- `POST /gre/despatches/{id}/reconcile`
- `GET /gre/despatches`, `GET /gre/despatches/{id}`
- `GET /gre/despatches/{id}/artifacts/{kind}` (`xml`, `zip`, `cdr`)

## Invariantes

- Ningún correlativo se reserva si el preflight de 0058 no está `READY`.
- Un timeout o estado `UNKNOWN` no autoriza reenvío ni una nueva guía.
- La conciliación consulta el ticket y nunca reenvía.
- BETA y PRODUCTION se aíslan por RUC, entorno, serie y credenciales.
- Ningún secreto se serializa en respuestas, logs o artefactos.
