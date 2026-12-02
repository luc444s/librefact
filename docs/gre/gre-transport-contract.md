# Contrato de transporte GRE (remitente 09)

El plugin `gre` nunca habla directamente con SUNAT. Llama al adaptador interno
`services/greenter-adapter`, que resuelve credenciales por su cuenta.

## `POST /gre/despatches/emit`

Entrada (sin credenciales):

```json
{
  "environment": "BETA",
  "issuer_ruc": "20123456789",
  "issuer_name": "EMISOR PRUEBA SAC",
  "document_type": "09",
  "series": "T001",
  "number": 1,
  "issue_date": "2026-12-02",
  "recipient": {"doc_type": "6", "doc_number": "20987654321", "name": "DESTINATARIO"},
  "shipment": {
    "transfer_code": "01",
    "transfer_mode": "02",
    "transfer_date": "2026-12-02",
    "weight_total": 1.0,
    "weight_unit": "KGM",
    "departure": {"ubigeo": "150101", "address": "PARTIDA"},
    "arrival": {"ubigeo": "150122", "address": "LLEGADA"}
  },
  "items": [{"code": "P001", "description": "BIEN", "quantity": 1, "unit": "NIU"}]
}
```

Salida: `ticket`, `xml_base64`, `xml_hash`, `zip_base64`, `zip_hash`,
`transport_status: "SENT"` y `tax_status: "PENDING"`. No incluye CDR.

El adaptador construye UBL 2.1 con `DespatchBuilder`, firma con el certificado
del tenant, comprime y envía por OAuth2 REST con `ApiFactory`/`GreSender`. El
`client_id` y `client_secret` salen de `GreCredentialStore::resolve`; las
credenciales SOL salen de `CertificateStore`. Nunca se aceptan por request ni
se serializan en la respuesta.

## `POST /gre/despatches/status`

Entrada: `environment`, `issuer_ruc`, `ticket`.

Salida: `code` (`98`, `0`, `99` u otro), `description`, `observations`,
`cdr_zip_base64` y `cdr_hash` cuando SUNAT ya generó CDR. La consulta nunca
reenvía. Mapeo:

- `98` -> transporte `SENT`, tributario `PENDING`.
- `0` -> transporte `DELIVERED`, tributario `ACCEPTED` o
  `ACCEPTED_WITH_OBSERVATIONS`.
- `99` -> transporte `DELIVERED`, tributario `REJECTED`.
- cualquier otro -> transporte `RECONCILING`, tributario `UNKNOWN`.

## Errores estables

- `GRE_31_NOT_READY`: GRE Transportista 31 fuera de alcance; no consume
  correlativo ni contacta SUNAT.
- `INVALID_REQUEST`: payload incompleto o inválido.
- `CREDENTIALS_ERROR`: no se pudieron resolver certificado o credenciales.
