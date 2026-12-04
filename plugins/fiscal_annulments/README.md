# Anulaciones fiscales SUNAT

Plugin de dominio para comunicaciones de baja (`RA`) y anulaciones de boletas
mediante resumen diario (`RC`, estado `3`).

## Responsabilidades

- Mantener una entidad fiscal independiente vinculada al comprobante original.
- Validar elegibilidad, plazo, motivo, tenant, RUC y entorno.
- Orquestar generación, firma, transmisión y consulta mediante el adaptador
  Greenter existente.
- Persistir XML firmado, hashes, ticket, CDR y estados de transporte/SUNAT.
- Crear trabajos `ANNULMENT_TICKET_STATUS` en la cola fiscal existente.

El plugin no crea notas de crédito, no cancela operaciones comerciales y no
modifica el estado de aceptación del comprobante original.

## API

El runtime monta las rutas bajo:

`/api/v1/plugins/fiscal_annulments/fiscal/annulments`

- `POST /`: solicitar una anulación; requiere `Idempotency-Key`.
- `GET /{id}`: consultar su estado fiscal independiente.
- `GET /{id}/artifacts/{xml|cdr}`: recuperar artefactos con hash.

## Permisos

- `fiscal_annulments.documents.read`
- `fiscal_annulments.documents.manage`

## Infraestructura reutilizada

- PostgreSQL como fuente de verdad.
- `fiscal_queue` y worker Rust para consultas asíncronas.
- PHP/Greenter para XML, firma, SOAP, tickets y CDR.

No incorpora Redis, Dramatiq, otro worker ni clientes SUNAT propios.
