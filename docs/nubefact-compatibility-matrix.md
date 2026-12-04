# Matriz de compatibilidad Nubefact JSON

Fuentes: manual JSON v3.1 (04-11-2026), manual GRE v1.8 (01-12-2026) y PHP adjunto.
`validado` distingue fixtures automatizados de SUNAT BETA real; no implica producción.

| Operación / superficie | Documentado | Implementado | Validado |
|---|---:|---:|---|
| `generar_comprobante` factura/boleta/notas | Sí | Sí, agregado fiscal independiente + Greenter | Factura: SUNAT BETA real (CDR 0); demás: fixtures |
| `consultar_comprobante` identidad/artefactos | Sí | Sí, consulta; UNKNOWN usa `fiscal_jobs`, nunca reemite | Unitario/fixture |
| `generar_anulacion` RA (01/07/08) y RC (03) | Sí | Sí, delega `fiscal_annulments`, persiste ID/ticket | Fixture/integración; no SUNAT live en esta A.SPEC |
| `consultar_anulacion` | Sí | Sí, consulta ticket, PENDING/UNKNOWN no son rechazo | Fixture/integración |
| `generar_guia` tipo 7 / SUNAT 09 | Sí | Sí, delega dominio GRE/Greenter, respuesta inicial PENDING | Fixtures v1.8 |
| `generar_guia` tipo 8 / SUNAT 31 | Sí | Sí, delega dominio GRE/Greenter, respuesta inicial PENDING | Fixtures v1.8 |
| `consultar_guia` | Sí | Sí, estado/artefactos reales; concilia solo con ticket y nunca reenvía | Fixtures v1.8 |
| Anulación GRE | El manual exige Clave SOL | **Prohibida explícitamente** | Unitario |

## Campos y estados

| Grupo | Documentado | Implementado | Validado |
|---|---:|---:|---|
| identidad (`tipo`, `serie`, `numero`, emisor, ambiente, tenant) | Sí | Sí, reserva atómica y hash de contenido | Replay/conflicto unitario; concurrencia PostgreSQL cubierta por la restricción única y E2E público |
| escalares numéricos/booleanos y fechas DD-MM-YYYY | Sí | Sí | Unitario |
| GRE destinatario/remitente, traslado, partida/llegada, bienes | Sí | Sí | Fixtures 09/31 |
| GRE transporte público/privado y entrega al transportista | Sí | Sí, condicional | Fixtures 09 |
| GRE documentos relacionados y referencias adicionales | Sí | Sí | Fixture v1.8 |
| GRE vehículos/conductores principal y secundarios (máx. 2) | Sí | Sí | Fixture v1.8 |
| GRE indicadores, subcontratador y pagador tercero | Sí | Sí | Fixture v1.8 |
| GRE v1.8 autorizaciones y entidades emisoras (dic-2026) | Sí | Sí, preservadas en snapshot fiscal | Fixture v1.8; no SUNAT live |
| PENDING | Sí | `aceptada_por_sunat=false`, sin lenguaje de rechazo | Unitario |
| UNKNOWN | Extensión de seguridad LibreFact | consulta por identidad/cola, jamás reenvío | Unitario/integración worker |
| ACCEPTED / observaciones / CDR 0 | Sí | Sí | Factura SUNAT BETA real |
| REJECTED | Sí | Solo código fiscal concluyente distinto de 0/98 | Unitario |
| enlaces/PDF/XML/CDR/base64/hash/QR | Sí | Se devuelve solo artefacto real; faltantes son vacío/null | Contract fixtures |
| token create/rotate/revoke/hash/último uso | Sí | SHA-256 + pepper, selector no secreto | Unitario/integración |
| rate limit compartido y aislamiento tenant | Sí | Ventana persistida en PostgreSQL | Unitario/integración |
| rollback de extensión `fiscal_jobs` | N/A | Restaura exactamente constraints de 0003; aborta antes de DDL si existen filas incompatibles | Unitario de migración (rechazo transaccional y conservación de filas) |

## Inconsistencias y resolución

- El header aparece como token desnudo y como `Token token="TOKEN"`: se aceptan ambos; la segunda es canónica.
- `operación` aparece con tilde en tablas, pero JSON/PHP usan `operacion`: se conserva `operacion`.
- El manual invierte las descripciones de `pdf_zip_base64`/`xml_zip_base64`: los nombres JSON mandan; no se fabrica PDF.
- GRE usa tipos Nubefact 7/8 y SUNAT 09/31: la API conserva 7/8 y el dominio recibe 09/31.
- En remitente, indicador `06` significa M1/L, mientras en transportista significa subcontratación: se resuelve por tipo GRE.
- Los ejemplos usan series `TTT1`/`VVV1`, no solo T/V seguido de dígitos: se acepta cualquier alfanumérico de cuatro caracteres con prefijo correcto.
- El manual exige dos pasos para GRE: `generar_guia` persiste ticket/PENDING y `consultar_guia` devuelve el estado/XML/CDR reales, conciliando solo si hay ticket y el estado no es final; nunca reenvía ni inventa PDF, enlaces o QR.
- La validación BETA real registrada corresponde exclusivamente a factura pública; GRE/anulación se declaran validadas por fixture/integración, nunca live ni producción.
- Evidencia de cierre 2026-12-04: suite compatibilidad 38/38; GRE/cola 65/65 (2 saltos condicionados por infraestructura); adaptador 169/169 (4 saltos condicionados); core 67/67; E2E API pública BETA aceptado con CDR válido.
