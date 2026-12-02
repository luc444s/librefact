# GRE-001 — matriz normativa y de capacidad Greenter v5.5.0

**Corte de auditoría:** 2 de diciembre de 2026. **Consulta de fuentes:** 2 de
diciembre de 2026. Esta matriz es evidencia de diseño, no certificación de
conformidad. `SUPPORTED` significa que existe una primitiva pública comprobada;
`PARTIAL`, que existe estructura pero falta validación normativa/XSD; y
`UNSUPPORTED`, que no se encontró una primitiva completa en v5.5.0.

## Fuentes oficiales

- SUNAT, [Resolución de Superintendencia RS 000123-2022/SUNAT y anexos GRE](https://cpe.sunat.gob.pe/informacion_general/normas_legales): regula la emisión electrónica de las guías y su incorporación progresiva (consulta 2026-12-02).
- SUNAT, [Guías de remisión electrónicas: documentación, manuales y estructura](https://cpe.sunat.gob.pe/tipos_de_comprobantes/guias_de_remision): reglas operativas y archivos técnicos de GRE Remitente y Transportista (consulta 2026-12-02).
- SUNAT, [Servicios Web disponibles](https://cpe.sunat.gob.pe/informacion_general/servicios_web): autenticación y API para recepción/consulta de GRE (consulta 2026-12-02).
- SUNAT, [Normas legales CPE](https://cpe.sunat.gob.pe/informacion_general/legislacion): modificaciones, incluidas **RS 240-2024/SUNAT** y **RS 000108-2026/SUNAT** (consulta 2026-12-02). La vigencia y texto aplicable deben contrastarse con el PDF oficial antes de implementar; esta auditoría no infiere contenido que no esté versionado localmente.

Evidencia de biblioteca: código del tag
[`greenter/greenter v5.5.0`](https://github.com/thegreenter/greenter/tree/v5.5.0),
en particular `Despatch`, `Shipment`, `DespatchBuilder`, `ApiFactory` y
`GreSender`. El test local fija la observación a la dependencia instalada.

## Matriz

| Requisito / vigencia | 09 | 31 | XPath o superficie REST | v5.5.0 | Acción posterior |
|---|---:|---:|---|---|---|
| Identidad, serie `T001`/`V001`, correlativo y tipo | Sí | Sí | `cbc:ID`, `cbc:DespatchAdviceTypeCode` | SUPPORTED | Validar catálogos y reglas de serie con anexos vigentes. |
| Emisor, destinatario, tercero y comprador | Sí | Sí | `cac:DespatchSupplierParty`, `cac:DeliveryCustomerParty`, partes adicionales | PARTIAL | Construir matriz condicional por tipo y motivo. |
| Motivo y modalidad de traslado | Sí | Sí | `cac:Shipment/cbc:HandlingCode`, `cbc:TransportModeCode` | PARTIAL | Validar catálogos y combinaciones SUNAT vigentes. |
| Emisión, inicio de traslado y entrega al transportista | Sí | Sí | `cbc:IssueDate`, `cac:Shipment/cac:ShipmentStage/cbc:TransitPeriod` | PARTIAL | Añadir reglas temporales por emisor y modalidad. |
| Partida, llegada y ubigeos | Sí | Sí | `cac:Delivery/cac:Despatch/cac:DespatchAddress` | SUPPORTED | Validar ubigeo, dirección y local anexo. |
| Peso, unidad y número de bultos | Sí | Sí | `cbc:GrossWeightMeasure`, `cbc:TotalTransportHandlingUnitQuantity` | SUPPORTED | Aplicar obligatoriedad y precisión normativa. |
| Vehículos y conductores principales/secundarios | Cond. | Sí | `cac:TransportHandlingUnit`, `cac:DriverPerson` | PARTIAL | Verificar campos MTC, autorización, licencia y reglas de 31. |
| Bienes, cantidades y códigos | Sí | Sí | `cac:DespatchLine` | SUPPORTED | Validar unidades y descripciones contra catálogos. |
| Múltiples documentos relacionados | Sí | Sí | `cac:AdditionalDocumentReference[]` | SUPPORTED | Fijar cardinalidad/tipos permitidos. |
| Indicadores especiales (retorno, transbordo, M1/L) | Cond. | Cond. | `cac:Shipment/cac:SpecialInstructions` | PARTIAL | Probar cada indicador contra XML/XSD oficial. |
| XML UBL 2.1, plantilla GRE 2022 | Sí | Acepta 31 | `DespatchBuilder`, `cbc:UBLVersionID` | PARTIAL | Versionar XSD y reglas oficiales; generar XML no demuestra conformidad. |
| Firma XML conceptual | Sí | Sí | `ext:UBLExtensions`, firma XAdES/XMLDSig del flujo Greenter | PARTIAL | Implementar y verificar firma productiva fuera de este corte. |
| ZIP y hash SHA-256 | Sí | Sí | `GreSender::send`, `arcGreZip`, `hashZip` | SUPPORTED | Añadir límites, persistencia e idempotencia. |
| OAuth2 | Sí | Sí | `ApiFactory`; audiencia `https://api-cpe.sunat.gob.pe` | SUPPORTED | Gestión segura de credenciales/token queda fuera de alcance. |
| Envío, ticket y consulta | Sí | Sí | `enviarCpe`, `numTicket`, `consultarEnvio` | SUPPORTED | Diseñar reintentos e idempotencia sin asumir aceptación. |
| Estados `98`, `99`, `0` | Sí | Sí | `GreSender::status` | SUPPORTED | Persistir estado y política de polling en corte posterior. |
| CDR | Sí | Sí | `arcCdr`, `indCdrGenerado` | SUPPORTED | Verificar firma/contenido y almacenar artefacto. |
| QR | Sí | Sí | `QrRender::getImageDespatch(Despatch)`; SVG local | PARTIAL | La primitiva estructural existe (incorporada para guías en v5.1.2); contrastar contenido y representación impresa con la regla oficial vigente. |
| Baja/anulación de GRE | Sí | Sí | Documento relacionado / operación SUNAT | UNSUPPORTED | Determinar operación y contrato oficial vigente. |
| Contingencia | Sí | Sí | Flujo excepcional SUNAT | UNSUPPORTED | Documentar emisión, numeración y regularización. |
| GRE por evento (RS 000108-2026/SUNAT) | Por verificar | Por verificar | Superficie oficial por confirmar | UNSUPPORTED | Obtener anexos/XSD oficiales 2026 y diseñar corte específico. |

## Evidencia falsable y límites

`GreDespatchCapabilityAuditTest.php` usa exclusivamente fixtures locales. Prueba
que `Despatch` acepta `tipoDoc=09` y `tipoDoc=31`, que `DespatchBuilder` produce
un documento UBL 2.1 y que el nombre fiscal sigue
`RUC-tipo-serie-correlativo`. Con un doble en memoria de `CpeApiInterface`
demuestra ZIP/hash SHA-256, ticket y estado pendiente `98`; no abre sockets ni
llama a SUNAT. El código de `GreSender` también reconoce cierre `0`/`99` y CDR,
pero el test no simula un CDR firmado.

No hay XSD oficial ni set de reglas SUNAT versionado localmente. El test sí
demuestra que la superficie pública `QrRender` acepta un `Despatch` y genera SVG
sin red; no demuestra conformidad normativa del contenido o de la representación
impresa. Tampoco se demuestran aquí baja, contingencia o GRE por evento. En
particular, que el modelo acepte `31` y genere XML **no prueba** que ese XML
cumpla íntegramente las reglas de GRE Transportista.

## Dictamen

- **09 — READY_WITH_GAPS:** hay modelo, builder UBL 2.1 y transporte REST, pero
  faltan XSD/reglas oficiales locales, validaciones condicionales, firma y flujos
  operativos antes de producción.
- **31 — BLOCKED (no READY):** la capacidad estructural existe y ya fue
  validada contra el XSD oficial, pero la matriz contractual vigente muestra
  gaps concretos en campos obligatorios/condicionales. Ya no está bloqueada por
  falta de documentación, sino por implementación pendiente (ver actualización
  0061).

## Actualización 0061 — 2026-12-02

Se localizaron, descargaron y conservaron las fuentes oficiales que faltaban en
la auditoría 0057:

- XLSX de reglas GRE vigente al 2026-11-06;
- XSL de GRE Transportista 2.0.1;
- XSD UBL-DespatchAdvice 2.1 y XSD comunes OASIS UBL 2.1;
- Anexo 123-2022/SUNAT.

Evidencia y hashes: [`docs/gre/evidence/`](./evidence/README.md).
Matriz de 31: [`docs/gre/evidence/gre-031-contract-matrix.md`](./evidence/gre-031-contract-matrix.md).
Auditoría Greenter: [`docs/gre/gre-031-greenter-audit.md`](./gre-031-greenter-audit.md).

Resultados reproducibles:

- 278 reglas extraídas del XLSX de transportista (63 grupos de campo).
- Un XML 31 maximal generado por Greenter 5.5.0 y firmado **valida contra el
  XSD oficial**.
- Greenter emite correctamente la mayor parte del contrato, incluidos vehículos,
  conductores, direcciones, georreferencia, GTIN, partida arancelaria e
  indicadores.
- Gap obligatorio: no emite `cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty`
  (remitente, campos 16/17).
- Gaps condicionales: anotación con `DespatchLine/ID=0` (51), subcontratador
  (`Consignment`, 60/61) y pagador del flete (`OriginatorCustomerParty`, 62/63).
- El campo 59 (`TransportEvent`) no aplica a GRE 31 normal; solo a GRE por evento.

Estados explícitos:

| Nivel | Estado |
|---|---|
| `STRUCTURAL_READY` | ✅ sí |
| `CONTRACT_VALIDATED` | ✅ sí |
| `SFS_VALIDATED` | ✅ SFS 2.6 headless: positivo `02`; negativo `06` con código esperado `1051` |
| `SANDBOX_VALIDATED` | ✅ sí: 09 y 31 aceptadas por Nubefact con CDR `0` |
| `SUNAT_BETA_VALIDATED` | `NOT_APPLICABLE`: SUNAT no ofrece beta REST para GRE |
| `PRODUCTION_VALIDATED` | ❌ no |
| `READY_FOR_PRODUCTION_VALIDATION` | ✅ sí |

**Dictamen actualizado:** el bloqueo documental y los gaps técnicos locales
están cerrados. La validación se realizó contra el sandbox público de Nubefact,
no contra SUNAT beta porque ese ambiente no existe para GRE REST. La validación
productiva requiere una operación real autorizada y no se simula con datos
ficticios.
