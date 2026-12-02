# Matriz contractual GRE Transportista `31`

Generada desde `gre-031-fields.csv` (XLSX oficial SUNAT 2026-11-06).
La columna **Greenter** indica la salida real de `DespatchBuilder` 5.5.0 para un XML 31 firmado que valida contra el XSD oficial.

## Resumen

- Campos oficiales: **63 grupos** (64 campos numerados; 27/28 comparten grupo).
- Reglas de validación: **278 filas**; códigos únicos: **182**.
- Reglas XSL: **226**; REST: **40**.

### Estados

| Estado | Significado |
|---|---|
| `STRUCTURAL_READY` | Greenter 5.5 construye un 31 y el XML firmado valida contra el XSD oficial. |
| `CONTRACT_VALIDATED` | Se cubren todos los campos obligatorios y condicionales aplicables del XLSX/XSL. |
| `SFS_VALIDATED` | Validación con el validador offline SFS de SUNAT. |
| `SANDBOX_VALIDATED` | Guías 09/31 aceptadas por el sandbox Nubefact con ticket y CDR. |
| `SUNAT_BETA_VALIDATED` | `NOT_APPLICABLE`: SUNAT no ofrece beta REST para GRE. |
| `PRODUCTION_VALIDATED` | Evidencia productiva y operativa sostenida. |
| `READY_FOR_PRODUCTION_VALIDATION` | Local + sandbox cerrados; falta una operación real autorizada. |

## Matriz por campo

### Documento

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 1 | Version del UBL | M | `/DespatchAdvice/cbc:UBLVersionID` | an..3 / 2.1 | - | 2111 2110 | **OK** |  |
| 2 | Version de la estructura del documento | M | `/DespatchAdvice/cbc:CustomizationID` | an..3 / 2.0 | - | 2113 2112 | **OK** |  |
| 3 | Numeracion, conformada por serie y Número correlativo | M | `/DespatchAdvice/cbc:ID` | an..13 / V###-NNNNNNNN | - | 1001 1035 1036 1033 1032 | **OK** |  |
| 4 | Fecha de emisión | M | `/DespatchAdvice/cbc:IssueDate` | an10 / YYYY-MM-DD | - | 3436 2108 2329 | **OK** |  |
| 5 | Hora de emisión | M | `/DespatchAdvice/cbc:IssueTime` | an8 / hh:mm:ss | - | 3437 3438 | **OK** |  |
| 6 | Tipo de documento (Guia) | M | `/DespatchAdvice/cbc:DespatchAdviceTypeCode` | an..2 / "31" | - | 1050 1051 4251 4252 4253 | **OK** |  |
| 7 | Observaciones (Texto) | C | `/DespatchAdvice/cbc:Note` | an..250 /  | - | 4186 | **OK** |  |

### Transportista

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 8 | Tipo y número de documento de identidad del transportista | M | `/DespatchAdvice/cac:DespatchSupplierParty/cac:Party/cac:PartyIdentification/cbc:ID@schemeID` | an1 / "6" | - | 2678 2511 4255 4256 4257 1034 3349 3350 3439 | **OK+ATTR** | `schemeID=6`, `schemeName`, `schemeAgencyName`, `schemeURI` |
| 9 | Apellidos y Nombres o denominacion o razón social del transportista | M | `/DespatchAdvice/cac:DespatchSupplierParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName` | an..250 /  | - | 1037 4338 | **OK** |  |
| 10 | Número de Registro MTC | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:CarrierParty/cac:PartyLegalEntity/cbc:CompanyID` | an..20 /  | - | 4391 4392 4393 3353 | **OK** |  |
| 11 | Entidad emisora de la autorización especial - Transportista  Número de autorización especial  emitido por la entidad - Transportista | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:CarrierParty/cac:AgentParty/cac:PartyLegalEntity/cbc:CompanyID (Número de autorización)` | an..50 /  | - | 4396 3353 4394 4395 4397 4255 4256 | **OK+ATTR** | `AgentParty/cbc:CompanyID` con `schemeID` D-37 |

### Documentos relacionados

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 12 | Tipo de documento (Descripción) | C | `/DespatchAdvice/cac:AdditionalDocumentReference/cbc:DocumentType` | an..120 /  | - | 4371 4410 4372 | **OK** |  |
| 13 | Código del tipo de documento relacionado | C | `/DespatchAdvice/cac:AdditionalDocumentReference/cbc:DocumentTypeCode` | an2 / (Catálogo N° 61) | Catálogo (061) | 2692 3403 3345 3346 4251 4252 4253 | **OK** |  |
| 14 | Número de documento relacionado | C | `/DespatchAdvice/cac:AdditionalDocumentReference/cbc:ID` | an..100 /  | - | 3340 3376 3441 3341 3465 2536 3342 4404 3433 3620 3622 4382 3207 | **OK** |  |
| 15 | Número de RUC del emisor del documento relacionado | C | `/DespatchAdvice/cac:AdditionalDocumentReference/cac:IssuerParty/cac:PartyIdentification/cbc:ID (Número de RUC del emisor del documento)` | an11 / n11 | - | 3380 3381 3408 3382 4255 4256 4257 | **OK+ATTR** | `IssuerParty` presente |

### Remitente

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 16 | Tipo y número de documento de identidad del remitente | M | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty/cac:PartyIdentification/cbc:ID@schemeID (Tipo de documento de identidad)` | an1 / (Catálogo N° 06) | - | 2541 2542 4255 4256 4257 3383 2560 3384 3385 4420 4421 3386 | **OK** | Emitido por `Gre31DespatchBuilder` como `Delivery/Despatch/DespatchParty`. |
| 17 | Apellidos y nombres, denominacion o razón social del remitente | M | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty/cac:PartyLegalEntity/cbc:RegistrationName` | an..250 /  | - | 3387 4422 | **OK** | Emitido por `Gre31DespatchBuilder` con `PartyLegalEntity/RegistrationName`. |

### Destinatario

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 18 | Tipo y número de documento de identidad del destinatario | M | `/DespatchAdvice/cac:DeliveryCustomerParty/cac:Party/cac:PartyIdentification/cbc:ID@schemeID (Tipo de documento de identidad)` | an1 / (Catálogo N° 06) | - | 2759 2760 4255 4256 4257 2757 2758 3443 4373 4374 3444 3434 | **OK+ATTR** | `schemeID` y atributos de catálogo 06 |
| 19 | Apellidos y nombres, denominacion o razón social del destinatario | M | `/DespatchAdvice/cac:DeliveryCustomerParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName` | an..250 /  | - | 2761 4152 | **OK** |  |

### Bienes

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 20 | Número de orden del item | C | `/DespatchAdvice/cac:DespatchLine/cbc:ID` | n..4 /  | - | 3435 4434 2023 3458 2752 - | **OK** |  |
| 21 | Cantidad | C | `/DespatchAdvice/cac:DespatchLine/cbc:DeliveredQuantity` | an..23 / n(12,10) | - | 2580 2780 | **OK** |  |
| 22 | Unidad de medida | C | `/DespatchAdvice/cac:DespatchLine/cbc:DeliveredQuantity@unitCode` | an..3 / (Catálogo N.° 03) (Catálogo N.° 65) | - | 2883 4320 4258 4259 | **OK+ATTR** | `@unitCode` emitido |
| 23 | Descripción detallada | C | `/DespatchAdvice/cac:DespatchLine/cac:Item/cbc:Description` | an..500 /  | - | 2781 4084 | **OK** |  |
| 24 | Código del bien | C | `/DespatchAdvice/cac:DespatchLine/cac:Item/cac:SellersItemIdentification/cbc:ID` | an..30 /  | - | 4085 | **OK** |  |
| 25 | Código producto SUNAT | C | `/DespatchAdvice/cac:DespatchLine/cac:Item/cac:CommodityClassification/ cbc:ItemClassificationCode` | n..8 / (Catálogo N.° 25) | - | 3372 3002 3373 3425 | **OK** | `CommodityClassification/cbc:ItemClassificationCode` |
| 26 | Código GTIN | C | `/DespatchAdvice/cac:DespatchLine/cac:Item/cac:StandardItemIdentification/cbc:ID (Código de producto GTIN)` | an..14 /  | - | 3375 4335 | **OK** |  |
| 27 / 28 | Partida arancelaria  Indicador de bien normalizado | C | `/DespatchAdvice/cac:DespatchLine/cac:Item/cac:AdditionalItemProperty/cbc:Name (Nombre del concepto)` | an..100 /  | - | 4235 3426 3352 4252 4251 4253 3064 3377 3378 3429 3396 3379 | **OK** | `AdditionalItemProperty` con `atributos` (`7020`, `7022`) |

### Punto de partida

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 29 | Ubigeo del punto de partida | M | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchAddress/cbc:ID` | n6 / (Catálogo N° 13) | - | 2775 2776 3363 4256 4255 | **OK** |  |
| 30 | Dirección del punto de partida | C | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchAddress/cac:AddressLine/cbc:Line` | an..500 /  | - | 2577 4076 | **OK** |  |
| 31 | Punto de georreferencia del punto de partida | C | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchAddress/cac:LocationCoordinate/cbc:LatitudeDegreesMeasure (Longitud)` | an..13 / n(3,8) | - | 3413 - | **OK** |  |

### Punto de llegada

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 32 | Ubigeo del punto de llegada | C | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:DeliveryAddress/cbc:ID` | n6 / (Catálogo N° 13) | - | 2775 4431 2776 3368 4256 4255 | **OK** |  |
| 33 | Dirección del punto de llegada | C | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:DeliveryAddress/cac:AddressLine/cbc:Line` | an..500 /  | - | 2574 4178 4068 | **OK** |  |
| 34 | Punto de georreferencia del punto de llegada | C | `/DespatchAdvice/cac:Shipment/cac:Delivery/cac:DeliveryAddress/cac:LocationCoordinate/cbc:LatitudeDegreesMeasure (Longitud)` | an..13 / n(3,8) | - | 3413 - | **OK** |  |

### Vehículo principal

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 35 | Número de placa del vehiculo | M | `/DespatchAdvice/cac:Shipment/cac:TransportHandlingUnit/cac:TransportEquipment/cbc:ID` | an..8 /  | - | 2566 2567 4398 | **OK** |  |
| 36 | Número de la Tarjeta Única de Circulación Electrónica o Certificado de Habilitación vehicular | C | `/DespatchAdvice/cac:Shipment/cac:TransportHandlingUnit/cac:TransportEquipment/cac:ApplicableTransportMeans/cbc:RegistrationNationalityID (Número de documento)` | an..15 /  | - | 4399 3355 4400 | **OK** |  |
| 37 | Entidad emisora de la autorización - vehículo principal  Número de autorización del vehículo emitido por la entidad - vehículo principal | C | `/DespatchAdvice/cac:Shipment/cac:TransportHandlingUnit/cac:TransportEquipment/cac:ShipmentDocumentReference/cbc:ID (Número de autorización)` | an..50 /  | - | 4406 3356 4403 4407 4405 4255 4256 | **OK+ATTR** | `ShipmentDocumentReference` con `schemeID` D-37 |

### Vehículos secundarios

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 38 | Número de placa del vehículo | C | `/DespatchAdvice/cac:Shipment/cac:TransportHandlingUnit/cac:TransportEquipment/cac:AttachedTransportEquipment/cbc:ID` | an..8 /  | - | 4389 2567 4398 | **OK** |  |
| 39 | Número de la Tarjeta Única de Circulación Electrónica o Certificado de Habilitación vehicular | C | `/DespatchAdvice/cac:Shipment/cac:TransportHandlingUnit/cac:TransportEquipment/cac:AttachedTransportEquipment/cac:ApplicableTransportMeans/cbc:RegistrationNationalityID (Número de documento)` | an..15 /  | - | 4399 3355 4400 | **OK** |  |
| 40 | Entidad emisora de la autorización - vehículo secundario  Número de autorización del vehículo emitido por la entidad - vehículo secundario | C | `/DespatchAdvice/cac:Shipment/cac:TransportHandlingUnit/cac:TransportEquipment/cac:AttachedTransportEquipment/cac:ShipmentDocumentReference/cbc:ID (Número de autorización)` | an..50 /  | - | 4406 3356 4403 4407 4405 4255 4256 | **OK+ATTR** | `ShipmentDocumentReference` con `schemeID` D-37 |

### Conductor principal

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 41 | Tipo de Conductor | M | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cbc:JobTitle` | an9 / 'Principal' | - | 3357 3358 | **OK** |  |
| 42 | Tipo y número de documento de identidad del conductor | M | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cbc:ID@schemeID (Tipo de documento de identidad)` | an1 / (Catálogo N° 06) | - | 2570 2571 4255 4256 4257 2568 2569 3359 | **OK+ATTR** | `DriverPerson/cbc:ID` con atributos de catálogo 06 |
| 43 | Apellidos y nombres del conductor | M | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cbc:FirstName (Nombres)` | an..250 /  | - | 3360 4409 3361 | **OK** |  |
| 44 | Número de licencia de conducir | M | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cac:IdentityDocumentReference/cbc:ID` | an..10 /  | - | 2572 2573 4412 | **OK** |  |

### Conductores secundarios

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 45 | Tipo de Conductor | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cbc:JobTitle` | an10 / 'Secundario' | - | 4376 3362 | **OK** |  |
| 46 | Tipo y número de documento de identidad del conductor | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cbc:ID@schemeID` | an1 / (Catálogo N° 06) | - | 2570 2571 4255 4256 4257 2568 2569 3359 | **OK+ATTR** | Igual que 42 para conductor secundario |
| 47 | Apellidos y nombres del conductor | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cbc:FirstName (Nombres)` | an..250 /  | - | 3360 4409 3361 | **OK** |  |
| 48 | Número de licencia de conducir | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:DriverPerson/cac:IdentityDocumentReference/cbc:ID` | an..10 /  | - | 2572 2573 4412 | **OK** |  |

### Traslado

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 49 | Identificador del traslado | M | `/DespatchAdvice/cac:Shipment/cbc:ID` | an11 / "SUNAT_Envio" | - | - | **OK** |  |
| 50 | Fecha de Inicio del traslado | M | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:TransitPeriod/cbc:StartDate` | an..10 / YYYY-MM-DD | - | 3406 3343 3407 | **OK** |  |
| 51 | Anotación opcional sobre los bienes a transportar | C | `/DespatchAdvice/cac:DespatchLine/cbc:ID` | n1 / "0" | - | - 4429 4430 | **OK CONDICIONAL** | Emitido como `DespatchLine/ID=0` solo cuando la regla lo exige. |
| 52 | Peso bruto total de la carga  Unidad de medida del peso bruto | M | `/DespatchAdvice/cac:Shipment/cbc:GrossWeightMeasure` | an..16 / n(12,3) | - | 2880 2523 2881 | **OK+ATTR** | `@unitCode` KGM/TNE |
| 53 | Indicador de traslado total de bienes | C | `/DespatchAdvice/cac:Shipment/cbc:SpecialInstructions` | an…50 / "SUNAT_Envio_IndicadorTrasladoTotal" | - | 3344 | **OK** |  |
| 54 | Indicador de retorno de vehículo con envases o embalajes vacíos | C | `/DespatchAdvice/cac:Shipment/cbc:SpecialInstructions` | an..50 / "SUNAT_Envio_IndicadorRetornoVehiculoEnvaseVacio" | - | 3388 3344 | **OK** |  |
| 55 | Indicador de retorno de vehículo vacío | C | `/DespatchAdvice/cac:Shipment/cbc:SpecialInstructions` | an…50 / "SUNAT_Envio_IndicadorRetornoVehiculoVacio" | - | 3344 | **OK** |  |
| 56 | Indicador de Transbordo Programado | C | `/DespatchAdvice/cac:Shipment/cbc:SpecialInstructions` | an..50 / "SUNAT_Envio_IndicadorTransbordoProgramado" | - | 3344 | **OK** |  |
| 57 | Indicador de transporte subcontratado | C | `/DespatchAdvice/cac:Shipment/cbc:SpecialInstructions` | an..50 / "SUNAT_Envio_IndicadorTrasporteSubcontratado" | - | 3344 | **OK** |  |
| 58 | Indicador de pagador de flete | C | `/DespatchAdvice/cac:Shipment/cbc:SpecialInstructions` | an..50 / "SUNAT_Envio_IndicadorPagadorFlete_Remitente" "SUNAT_Envio_IndicadorPagadorFlete_Subcontratador" "SUNAT_Envio_IndicadorPagadorFlete_Tercero" | - | 4388 3344 | **OK** |  |

### Evento (solo GRE por evento)

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 59 | Tipo de evento | C | `/DespatchAdvice/cac:Shipment/cac:ShipmentStage/cac:TransportEvent/cbc:TransportEventTypeCode` | an1 / 1-Transbordo no programado 2-Imposibilidad arribo 3-Imposibilidad entrega | - | 3374 | **N/A** | No debe enviarse en GRE 31 normal; solo aplica a GRE por evento. |

### Subcontratista

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 60 | Tipo y número de documento de identidad  del subcontratador | C | `/DespatchAdvice/cac:Shipment/cac:Consignment/cbc:ID (Identificador obligatorio)` | an11 / "SUNAT_Envio" | - | - 4425 3391 4424 3390 3389 | **OK CONDICIONAL** | Emitido como `Shipment/Consignment` con `LogisticsOperatorParty`. |
| 61 | Apellidos y nombres, denominacion o razón social del subcontratador | C | `/DespatchAdvice/cac:Shipment/cac:Consignment/cac:LogisticsOperatorParty/cac:PartyLegalEntity/cbc:RegistrationName` | an..250 /  | - | 4426 4427 | **OK CONDICIONAL** | Emitido dentro de `Consignment/LogisticsOperatorParty`. |

### Pagador del flete

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 62 | Tipo y número de documento de identidad de quien paga el servicio | C | `/DespatchAdvice/cac:OriginatorCustomerParty/cac:Party/cac:PartyIdentification/cbc:ID@schemeID (Tipo de documento de identidad)` | an1 / (Catálogo N° 06) | - | 4401 3399 4402 3400 3401 3402 | **OK CONDICIONAL** | Emitido como `OriginatorCustomerParty` cuando el pagador es tercero. |
| 63 | Apellidos y nombres, denominacion o razón social de quien paga el servicio | C | `/DespatchAdvice/cac:OriginatorCustomerParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName` | an..250 /  | - | 4370 4423 | **OK CONDICIONAL** | Emitido dentro de `OriginatorCustomerParty`. |

### Firma

| Campo | Dato | Oblig. | XPath UBL | Tipo / formato | Catálogo / listado | Códigos | Greenter | Nota |
|---|---|---|---|---|---|---|---|---|
| 64 | Firma digital | M | `` | an..3000 /  | Firmas digitales vigentes | 1059 2336 | **EXTERNO** | Firma manejada por `EmitDocumentXmlSigner`; no es campo del modelo. |

## Estado de los antiguos gaps

El builder especializado `Gre31DespatchBuilder` cierra los gaps de Greenter 5.5:

- **Campos 16 y 17:** emite `cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty` con identificación y razón social del remitente antes de firmar.
- **Campo 51:** emite la anotación como `DespatchLine` con `cbc:ID=0` solo cuando la regla aplica.
- **Campos 60–61:** emite `cac:Shipment/cac:Consignment` con `LogisticsOperatorParty` cuando hay subcontratación.
- **Campos 62–63:** emite `cac:OriginatorCustomerParty` cuando el pagador del flete es tercero.
- **Campo 59:** no se emite en GRE 31 normal; es exclusivo de guía por eventos.

## Validaciones condicionales y de catálogo

El XLSX contiene condiciones que no se reducen a “campo presente”:

- combinaciones de `Indicador de traslado total`, documentos relacionados `01/03/04/12/48/50/52/80` y partida arancelaria;
- obligatoriedad de `Partida arancelaria` y `Indicador de bien normalizado`;
- reglas de conductores principal/secundario y límite de vehículos secundarios (máx. 2);
- reglas de peso, fecha de inicio, indicadores de retorno/transbordo/pagador;
- unicidad de indicadores y de documentos relacionados;
- validaciones REST contra padrones (RUC, DNI, placas, licencias, partida arancelaria, bienes normalizados).

Las validaciones REST no pueden demostrarse offline; requieren SUNAT o listados oficiales versionados.
