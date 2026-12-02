# GRE 31 — Auditoría de Greenter 5.5 contra reglas oficiales

**Fecha:** 2026-12-02.
**Fuente normativa:** XLSX `ValidacionesGREv20261106_publicacion_v1.0.xlsx`,
XSL `ValidaExprRegGreTransportista-2.0.1.xsl`, XSD
`UBL-DespatchAdvice-2.1.xsd` y Anexo 123-2022.
**Evidencia cruda:** [`evidence/`](./evidence/README.md).
**Matriz completa:** [`evidence/gre-031-contract-matrix.md`](./evidence/gre-031-contract-matrix.md).

## Método

1. Se descargaron y hashearon los recursos oficiales (ver manifiesto).
2. Se extrajeron las 278 reglas del XLSX de transportista a
   `evidence/gre-031-rules.csv` y los 63 grupos de campo a
   `evidence/gre-031-fields.csv`.
3. Se construyó un `Despatch` 31 maximal con Greenter 5.5.0 usando todos los
   campos disponibles en el modelo.
4. Se firmó el XML con un certificado sintético y se validó contra el XSD
   oficial de SUNAT con los XSD comunes de OASIS UBL 2.1.
5. Se compararon las rutas XPath emitidas contra las rutas oficiales y se
   ejecutaron comprobaciones contractuales falsables sobre fixtures válidos e
   inválidos (`evidence/validate_contract.py`).

## Resultado estructural

El XML 31 generado por Greenter 5.5.0 **valida contra el XSD oficial** una vez
firmado:

```bash
xmllint --noout --schema schema/maindoc/UBL-DespatchAdvice-2.1.xsd \
  fixtures/gre31-max-signed.xml
# validates
```

El fixture sin firmar no valida porque `ext:ExtensionContent` queda vacío; eso
es esperado y confirma que la firma es parte del contrato estructural.

## Cobertura de campos

La matriz completa tiene el detalle por campo. Resumen:

| Estado | Campos |
|---|---|
| Emitidos correctamente | 1–15, 18–50, 52–58, 64 |
| Emitidos con atributos | 8, 11, 15, 18, 22, 37, 40, 42, 46, 52 |
| **Gap requerido** | **16 y 17 — remitente** |
| Gap condicional | 51 — anotación de bienes; 60–61 — subcontratador; 62–63 — pagador del flete |
| No aplica a 31 normal | 59 — tipo de evento (solo GRE por evento) |

## Gaps concretos

### 1. Remitente obligatorio (campos 16 y 17) — bloqueante

La regla oficial exige:

```text
/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty/
  cac:PartyIdentification/cbc:ID
/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty/
  cac:Party/cac:PartyLegalEntity/cbc:RegistrationName
```

Greenter no emite `DespatchParty`. El modelo `Despatch::tercero` se serializa
como `cac:SellerSupplierParty`, que no es el path oficial para el remitente de
una GRE transportista. El fixture maximal, aun con todos los campos del modelo,
falla esta comprobación (`GAP-16`).

**Impacto:** no se puede declarar `CONTRACT_VALIDATED` para 31 con la plantilla
actual. Es un campo obligatorio, no una mejora opcional.

### 2. Anotación opcional (campo 51) — condicional

La regla exige una `cac:DespatchLine` con `cbc:ID=0` y
`cac:Item/cbc:Description` cuando se cumplen ciertas combinaciones de documento
relacionado e indicador de traslado total. El template de Greenter enumera
`cbc:ID` con `loop.index` (1..n), por lo que no puede emitir la línea `0`.

**Impacto:** bloquea escenarios válidos que usan traslado total con documento
relacionado `03/12/48`, o documento `09/82`.

### 3. Subcontratador (campos 60 y 61) — condicional

Greenter no emite `cac:Shipment/cac:Consignment` ni
`cac:LogisticsOperatorParty`. Si se envía el indicador
`SUNAT_Envio_IndicadorTrasporteSubcontratado`, el XML no cumple la regla
`4425/4424/4426`.

### 4. Pagador del flete (campos 62 y 63) — condicional

Greenter no emite `cac:OriginatorCustomerParty`. Si se envía un indicador
`SUNAT_Envio_IndicadorPagadorFlete_*`, el XML no contiene el pagador exigido.

### 5. Campo 59 — no es gap de 31

`TransportEvent/cbc:TransportEventTypeCode` es de uso exclusivo de GRE por
evento. El XLSX indica expresamente que **no debe enviarse** en una GRE 31
normal. Su ausencia en Greenter es correcta para este corte.

## Riesgos adicionales detectados

- **Valores de indicadores desactualizados en el docblock del modelo.**
  `Shipment` documenta `SUNAT_Envio_IndicadorTrasladoTotalDAMoDS`, mientras el
  XLSX vigente usa `SUNAT_Envio_IndicadorTrasladoTotal`. El builder no valida el
  valor; el mapper debe usar el valor oficial.
- **Zona horaria en fechas.** Un `DateTime` a medianoche puede serializar como
  día anterior si el timezone del proceso no es el esperado. En la primera
  generación, `StartDate` salió `2026-12-01` frente a `IssueDate 2026-12-02`,
  disparando la regla `3343`. El mapper debe fijar timezone o usar una hora
  segura.
- **Validaciones REST no offline.** 40 reglas dependen de padrones/listados de
  SUNAT (RUC, DNI, placas, licencias, partida arancelaria, bienes normalizados).
  No pueden demostrarse con el XSD ni con este validador local.

## Dictamen

| Nivel | Estado | Razón |
|---|---|---|
| `STRUCTURAL_READY` | ✅ | Builder 0061: XML 31 firmado valida contra el XSD oficial. |
| `CONTRACT_VALIDATED` | ✅ | Remitente, anotación, subcontratador, pagador y reglas locales verificadas. |
| `SFS_VALIDATED` | ✅ | SFS 2.6 headless: positivo `20123456789-31-V001-217072` en `02`; negativo `20123456789-31-V001-217073` en `06` con código esperado `1051`. |
| `SANDBOX_VALIDATED` | ✅ | Guías 31 y 09 aceptadas por Nubefact con ticket y CDR `0`. |
| `SUNAT_BETA_VALIDATED` | `NOT_APPLICABLE` | SUNAT no ofrece beta REST para la nueva GRE. |
| `PRODUCTION_VALIDATED` | ❌ | Requiere una operación comercial/traslado real autorizado. |
| `READY_FOR_PRODUCTION_VALIDATION` | ✅ | Código, contrato y sandbox validados; no se emiten ficticios en producción. |

**Conclusión:** la implementación local y el sandbox están cerrados. La
validación productiva queda como una operación real posterior y autorizada. No
se declara `PRODUCTION_VALIDATED` ni se usan datos ficticios en producción.

## Extensiones mínimas propuestas

Sin sustituir Greenter ni escribir un firmador propio:

1. Añadir un builder de adaptador que produzca el mismo XML de Greenter y
   complete únicamente los nodos faltantes (`DespatchParty`, `Consignment`,
   `OriginatorCustomerParty` y la línea de anotación) antes de firmar.
2. Validar el XML resultante contra el XSD oficial y contra las reglas locales
   del XLSX antes de enviarlo.
3. Mantener el mapper y el transporte actuales; no tocar `vendor/`.
4. Añadir pruebas positivas y negativas por cada nodo extendido.

La decisión de implementar esas extensiones corresponde al corte de
implementación de 0061, no a esta auditoría.

## Actualización 0061 — extensiones implementadas

El corte `A-SPECS/0061-gre-transportista-31.md` implementó el builder
especializado `Gre31DespatchBuilder` y cerró los gaps de esta auditoría:

- remitente obligatorio (`DespatchParty`, campos 16/17);
- anotación condicional (`DespatchLine/ID=0`, campo 51);
- subcontratador (`Consignment/LogisticsOperatorParty`, campos 60/61);
- pagador del flete (`OriginatorCustomerParty`, campos 62/63);
- `StartDate` normalizado y campo 59 no emitido en guía 31 normal.

La evidencia conserva ambos extremos: `gre31-raw-greenter*.xml` demuestra que la
salida directa de Greenter 5.5 sigue teniendo `GAP-16`, `GAP-60/61` y
`GAP-62/63`; `gre31-max*.xml` demuestra que el builder 0061 los cierra y valida
contra el XSD oficial. La matriz
`docs/gre/evidence/gre-031-rule-traceability.csv` registra las 278 reglas con su
estado local. `BETA_VALIDATED` sigue pendiente hasta ejecutar la prueba live
gated con credenciales reales; producción permanece deshabilitada.
