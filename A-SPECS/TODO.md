# TODO de A.SPECS Librefact

> Índice vivo del módulo fiscal (notas 07/08 y GRE-001): ver
> [`INDEX.md`](./INDEX.md). Este TODO conserva el historial de la base inicial.

Estado actual del plan test-first para integrar Greenter en Librefact.

## Hecha

- [x] A.SPEC 0001 — Make Greenter adapter live inside the repo
  - Greenter vive dentro del repo en `services/greenter-adapter`.
  - Composer tiene `greenter/greenter` bloqueado.
  - Existe test que prueba que `Greenter\See` es autoloadable.
  - Commit de implementacion: `54d8de93e764965aace6c35048ed3a877670af3c`.

- [x] A.SPEC 0002 — Define Greenter emit endpoint contract
  - Existe el endpoint minimo local `POST /documents/emit`.
  - Recibe payload minimo de factura.
  - Devuelve respuesta deterministicamente como `202 received`.
  - No llama SUNAT, no genera XML, no firma y no procesa CDR.
  - Commit de implementacion: `5ecca3d8a1040fced5ec2194e43c0314e60055af`.

- [x] A.SPEC 0003 — Validate Greenter emit payload
  - Valida estructura minima del payload.
  - Rechaza payloads invalidos con `400 invalid_request`.
  - Devuelve errores por campo.
  - Mantiene aceptacion del payload valido de 0002.
  - No llama SUNAT, no genera XML, no firma y no procesa CDR.
  - Commit de implementacion: `147544d4c3896da6dc19077734c4329466169d90`.

- [x] A.SPEC 0004 — Map valid emit payload to internal DTO
  - Crear objetos internos del adapter para dejar de trabajar con arrays crudos.
  - DTOs creados: `EmitDocumentRequest`, `TaxAuthority`, `DocumentIdentity`, `Issuer`, `Customer`, `DocumentItem`, `DocumentTotals`.
  - Mapper creado: `EmitDocumentRequestMapper`.
  - Test-first: payload valido produce un DTO completo y estable.
  - No usar Greenter todavia.
  - No generar XML.
  - No llamar SUNAT.
  - Commit de implementacion: `b62e8f658ab923800735a502c7a69c3e7d37b4ee`.

- [x] A.SPEC 0005 — Map internal DTO to Greenter objects
  - Mapper creado: `EmitDocumentGreenterMapper`.
  - Test-first contra `Greenter\Model\Sale\Invoice`, `Company`, `Client` y `SaleDetail`.
  - DTO interno convertido a objeto Greenter en memoria.
  - Defaults minimos definidos: `tipoDoc=01`, `tipoOperacion=0101`, `ublVersion=2.1`, `unidad=ZZ`, `codProducto=SERVICE`, `tipAfeIgv=10`, `porcentajeIgv=18`.
  - No llama SUNAT, no genera XML, no firma y no procesa CDR.
  - Commit de implementacion: `022842ed73ace70a87c2a40aa001c9e39bca10d3`.
  - TRACE: `GAP` informativo solo por deployment no exponible; sin checks fallidos.

- [x] A.SPEC 0006 — Generate local XML with Greenter
  - Generar XML UBL local desde una factura valida.
  - Generator creado: `EmitDocumentXmlGenerator`.
  - Retorna XML como string en memoria, sin escribir archivo temporal.
  - Usa `Greenter\Xml\Builder\InvoiceBuilder::build()` sobre el `Invoice` de A.SPEC 0005.
  - XML parseable con `DOMDocument`, con datos canonicos de factura `F001-1`.
  - Sin `Greenter\See`, sin certificado, sin firma criptografica, sin CDR y sin SUNAT.
  - Commit de implementacion: `906f709203b9b226692781eab3ba3b6d26ebb109`.
  - TRACE: `GAP` informativo solo por deployment no exponible; sin checks fallidos.

- [x] A.SPEC 0007 — Sign XML
  - Firmar XML con certificado de prueba.
  - Validar que la firma queda presente.
  - Signer creado: `EmitDocumentXmlSigner`.
  - Usa `Greenter\XMLSecLibs\Sunat\SignedXml` directo, sin `Greenter\See`.
  - Certificado de prueba generado en memoria dentro del test, sin fixtures de certificados.
  - XML firmado parseable y verificable con `SignedXml::verifyXml()`.
  - Sin envio SUNAT, sin credenciales SOL y sin CDR.
  - Commit de implementacion: `b5dee373c8d8f871d644b41aba4685581b401281`.
  - TRACE: `GAP` informativo solo por deployment no exponible; sin checks fallidos.

## Sigue

- [x] A.SPEC 0008 — Define SUNAT beta send boundary
  - Spec: `A-SPECS/0008-send-invoice-to-sunat-beta.md`.
  - Sender creado: `SunatInvoiceSender`.
  - Configuracion explicita creada: `SunatSubmissionCredentials`.
  - Resultado tecnico creado: `SunatInvoiceSubmissionResult`.
  - Usa `Greenter\Ws\Services\BillSender` y `SoapClient` para el sender real.
  - Test unitario inyecta `SenderInterface` fake para verificar contrato sin red ni credenciales.
  - No hardcodea credenciales SOL ni certificados.
  - La ejecucion real contra SUNAT beta sigue requiriendo credenciales/certificado/serie-correlativo externos.

## Pendiente

- [x] A.SPEC 0009 — Validate SUNAT beta real pipeline
  - Spec: `A-SPECS/0009-validate-sunat-beta-real-pipeline.md`.
  - Test de integracion real gated creado con `LIBREFACT_ALLOW_REAL_SUNAT_BETA_SEND=1`.
  - Script manual de smoke test beta creado.
  - Rechaza cualquier endpoint que no sea beta.
  - Envio real SUNAT beta ejecutado y aceptado: `SUCCESS: yes`, `CDR_CODE: 0`.
  - Milestone backend validada con XML generado, XML firmado, envio beta y CDR aceptado.
  - Requiere `cod_local`, `FormaPagoContado`, `valorVenta`, `subTotal` y direccion fiscal completa para CDR limpio.
  - Ultima prueba limpia uso `ubigueo=130100`, `departamento=LA LIBERTAD`, `provincia=TRUJILLO`, `distrito=TRUJILLO`, `direccion=TRUJILLO`, `cod_local=0000`.

- [ ] Definir operacion posterior a SUNAT beta
  - Decidir si se necesita persistencia, endpoint de consulta, manejo de errores SUNAT o trazabilidad de CDR en specs separadas.

- [x] A.SPEC 0011 — Import Systutor OSS Gas business plugins
  - Crear carpeta raiz `plugins/`.
  - Copiar desde `systutor-OSS-Gas` solo: `crm`, `productos`, `commerce`, `ventas`, `stock`.
  - No copiar `logistics`, `tms`, `notes` ni facturacion legacy.
  - No tocar `vendor/systutor-core/src/systutor/**`.
  - Migrar tablas de los 5 plugins.
  - Validar que core arranca y acepta los plugins.
  - Validar que el registry lista los modulos importados.
  - Validar que no se tocaron `services/greenter-adapter/**` ni secretos.
  - Desacoplado de `commerce`, `stock`, `ventas` de `logistics` (contrato 001).
  - Contratos 001/002 creados en `docs/contracts/`.
  - `npm run plugins:migrate` PASS: crm=0005, productos=0009, compras=0019, ventas=0002, stock=0009.
  - Commit de implementacion: `7edfdad02abd540bfece31e9cede6ff086d07606`.
  - Commit soporte `apps/web`: `78ed698`.
  - TRACE: `GAP` aceptado por migraciones legacy de `productos` sin downgrade/down y deployment no exponible.

- [x] A.SPEC 0012 — Remove industrial-gas coupling from imported plugins
  - Eliminado ADR completo y todo el dominio de cilindros/gases de `productos`, `compras`, `ventas`, `crm` y `stock`.
  - Eliminados los imports rotos a `plugins.logistics` (bloqueaban la carga de `compras` y `ventas`).
  - Migraciones forward-only: `productos` 0010 (drop `prod_adr` + `gas_product_id`), `compras` 0020 (drop tablas de cilindros + `dispatch_id`); 006–009/003/014/017 conservadas y guardadas.
  - `npm run db`, `npm run plugins:migrate` (productos=0010, compras=0020), `npm run typecheck`, `npx vite build`: PASS.
  - Gaps preexistentes detectados (fuera de scope): `crm/migrations/005` y `stock/migrations/006` dependen de tablas `lg_*`; rompen BD fresca sin migraciones de logistics.
  - Spec: `A-SPECS/0012-remove-industrial-gas-coupling.md`.

- [x] A.SPEC 0013 — Use branches as stock warehouses
  - Spec: `A-SPECS/0013-use-branches-as-stock-warehouses.md`.
  - Decision: `warehouse_id` remains the public/API field name, but values refer
    to `branches.id`.
  - Runtime goal: stock must use core branches instead of removed logistics
    warehouse models.
  - Schema goal: stock `warehouse_id` FKs point to `branches(id)`.
  - Implemented in `systutor-stock` commit `fb0ec23`.
  - `npm run plugins:migrate` PASS: stock=0010.

- [x] A.SPEC 0017 — Use document series in sales
  - Spec: `A-SPECS/0017-use-document-series-in-sales.md`.
  - Migration 0007 adds document_series_id, document_series, document_number, document_full_number to ventas_orders.
  - confirm_order looks up default active series from cfg_document_series and atomically increments next_number.
  - Frontend shows document_full_number in order table, report orders table, and order actions dialog.
  - `npm run plugins:migrate` PASS: ventas=0007.
  - `npm run typecheck` PASS.

- [x] Ejecutar envio real SUNAT beta
  - Ejecutado con `LIBREFACT_ALLOW_REAL_SUNAT_BETA_SEND=1` y endpoint beta.
  - SUNAT beta acepto la factura con CDR 0.
  - La version con direccion completa no devolvio notas CDR.

- [x] A.SPEC 0018 — Use purchase order correlative
  - Spec: `A-SPECS/0018-use-purchase-order-correlative.md`.
  - Migration 0022 adds correlative_series_id, correlative_series, correlative_number, correlative_full_number to com_purchase_orders.
  - Migration seeds default ORDEN_COMPRA series (OC, initial_number=1) for demo tenant.
  - confirm_order looks up default active series from cfg_document_series and atomically increments next_number.
  - Frontend shows correlative_full_number in order table and report orders table.
  - `npm run plugins:migrate` PASS: compras=0022.
  - `npm run typecheck` PASS.

- [x] A.SPEC 0019 — Hide purchase order UUID in report
  - Spec: `A-SPECS/0019-hide-purchase-order-uuid-in-report.md`.
  - Purchase report no longer shows raw order UUID column.
  - Rows show persisted `correlative_full_number` or an 8-digit visual fallback.
  - Local demo orders were backfilled to `OC-00000001` through `OC-00000003`.
  - `cfg_document_series.next_number` for `ORDEN_COMPRA`/`OC` was advanced to `4`.
  - `npm run typecheck` PASS.

- [x] A.SPEC 0020 — Sales dispatch decrements stock
  - Spec: `A-SPECS/0020-sales-dispatch-decrements-stock.md`.
  - Ventas dispatch now calls stock `sale_out_stock` per pending order item.
  - Dispatch uses current branch/warehouse context and idempotency per order item.
  - Existing FIDEOS sale was backfilled: stock moved from `52.000` to `49.000` and `dispatched_qty` became `3.00`.
  - `py_compile` for changed ventas backend files PASS.

- [x] A.SPEC 0021 — Localize stock ledger operations
  - Spec: `A-SPECS/0021-localize-stock-ledger-operations.md`.
  - Stock ledger operation column now shows Spanish labels instead of raw codes.
  - `npm run typecheck` PASS.

- [x] A.SPEC 0022 — Greenter boleta beta send
  - Spec: `A-SPECS/0022-greenter-boleta-beta-send.md`.
  - ERP core frozen; change is limited to `services/greenter-adapter`.
  - Adapter accepts `document.type = boleta`, validates `B###` series and DNI customer.
  - Mapper emits Greenter `Invoice` with `tipoDoc = 03` for boletas.
  - XML test verifies `InvoiceTypeCode 03`.
  - SUNAT beta accepted boleta `B001-75854` with `CDR_CODE: 0`.
  - `composer test` PASS.

- [x] A.SPEC 0023 — POS bodega mobile sales module
  - Spec: `A-SPECS/0023-pos-bodega-module.md`.
  - Plugin nuevo `plugins/pos` con sesiones de caja, pagos, checkout y producto rápido.
  - Reutiliza `ventas`, `stock`, `productos` y `configuracion`; sin IGV y sin emisión SUNAT.
  - No test-first por decisión del usuario: verificación con `py_compile`, `plugins:migrate`, `typecheck` y smoke HTTP/DB.
  - Verificación: `py_compile` PASS; `npm run typecheck` PASS; migración `0001` aplicada y downgrade ejecutado/demostrado; smoke HTTP autenticado open → productos/quick → checkout → current/summary → close PASS; smoke DB (orden `BOLETA` `DISPATCHED`, `stk_ledger.sale_out`, `pos_payments`) PASS; checkout con caja cerrada devuelve error de negocio sin crear orden.
  - Activación: por decisión del approver, `scripts/systutor-plugins-migrate.sh` no se modifica; `pos` se migra/habilita vía la API de plugins del core (`upgrade_plugin` + `enable_plugin`) con permisos `pos.*` al rol admin.
  - Incremento "productos sin precio": `GET /products/search` devuelve `price` nullable (LEFT JOIN a `prod_prices`, UNITARIO vigente, sin N+1); `POST /products/{id}/price` fija un precio `UNITARIO` persistido. El POS muestra badge "Sin precio" y permite fijarlo inline antes de agregar al carrito; el checkout sigue exigiendo precio vigente. No requiere migración (`prod_prices` ya existe).
  - Verificación del incremento: `py_compile` incluye `services/catalog.py`; `npm run typecheck` PASS; `npm --prefix apps/web run build` PASS; smoke HTTP de `/products/search?q=...` (price o `null`) y `/products/{id}/price`.
  - UI POS: búsqueda acota a 4 resultados (Frecuentes y demás), peso `weight_kg` con fallback `default_weight_kg`, acciones mínimas `+`/`$`, y modo inmersivo en `/app/pos` (header global oculto + sidebar drawer con hamburguesa flotante) vía `apps/web/src/shared/layout/AppLayout.tsx`.
  - Estado: implementación completa; metadata de commit/TRACE pendiente.

- [ ] A.SPEC 0024 — POS ZXing barcode scanner
  - Spec: `A-SPECS/0024-pos-zxing-barcode-scanner.md`.
  - Objetivo: agregar escaneo de codigos de barras desde camara en POS mobile usando `@zxing/browser`.
  - Reutiliza busqueda POS existente; sin backend/migraciones nuevas.
  - Requiere HTTPS o `localhost` para pruebas reales de camara en celular.

- [ ] A.SPEC 0025 — POS default route and mobile shell drawer
  - Spec: `A-SPECS/0025-pos-default-mobile-shell.md`.
  - Objetivo: hacer POS la ruta principal post-login y convertir el sidebar global en drawer mobile.
  - Header global se oculta en mobile; desktop conserva sidebar/header.

- [x] A.SPEC 0026 — Sales nota de venta document type
  - Spec: `A-SPECS/0026-sales-nota-venta-document-type.md`.
  - Objetivo: agregar `NOTA_VENTA` como opcion comercial junto a `FACTURA` y `BOLETA`.
  - `NOTA_VENTA` debe ser el documento por defecto en Ventas y POS.
  - Debe incluir el modulo de configuracion para crear/gestionar series `N###`/`N001`.
  - Debe sembrar `N001` default para tenants existentes si falta.
  - Debe actualizar la migracion de compras que toca `cfg_document_series` para no romper BD fresca.
  - No debe agregar comportamiento SUNAT/Greenter.
  - Debe preservar los correlativos `ORDEN_COMPRA` ya soportados en `cfg_document_series`.
  - Commit raíz (configuracion + POS): `488a6e9`; reglas de captura en ventas: `ff716d4`.

- [x] A.SPEC 0027 — SUNAT fiscal emission from ERP
  - Spec: `A-SPECS/0027-sunat-fiscal-emission-from-erp.md`.
  - Objetivo: conectar órdenes confirmadas (`FACTURA`/`BOLETA`) con el pipeline real de SUNAT vía `greenter-adapter`.
  - Nuevo módulo `plugins/ventas/facturacion/` con tabla `fiscal_emissions`, mapper, client HTTP y endpoints.
  - Extender adapter `/documents/emit` con `auto_execute: true` para ejecutar pipeline completo (generate, sign, send).
  - UI: badge de estado + botón Enviar/Reintentar en detalle de orden, página de emisiones.
  - Excluir `NOTA_VENTA` de emisión SUNAT.
  - Beta only para esta A.SPEC.
  - Commit raíz (adapter `auto_execute`): `f2c35f4`; módulo `facturacion/`: `ff716d4`.
  - Pendiente: smoke de BOLETA emitida desde el ERP contra beta.

- [x] A.SPEC 0028 — Editable Peru invoice fields in sales
  - Spec: `A-SPECS/0028-editable-peru-invoice-fields.md`.
  - Objetivo: exponer y editar datos fiscales peruanos (RUC, razon social, direccion fiscal, valor venta, IGV, totales) en la creacion de ventas.
  - Persiste `ventas_orders.customer_address` y `ventas_order_items.tax_rate`.
  - Mapper SUNAT envia IGV y `tax_rate` por linea; adapter default `18.0`.
  - Commit raíz (adapter por linea): `f2b33ff`; persistencia y edicion en ventas: `ff716d4`.

- [x] A.SPEC 0029 — SUNAT issuer address, CDR parsing, and local ZIP storage
  - Spec: `A-SPECS/0029-sunat-issuer-address-cdr-storage.md`.
  - Mapper ERP usa variables separadas de domicilio fiscal del emisor y conserva `cod_local=0000`.
  - CDR ZIP se decodifica y guarda bajo `storage/sunat/cdr/{ruc}/{tipo}/{serie-numero}/...`.
  - Metadata CDR agregada a `fiscal_emissions` vía migración ventas `0010`.
  - Parser CDR trata `ResponseCode=0` como aceptado aunque existan `cbc:Note` de observación.
  - Tests unitarios de mapper/CDR y suite PHP del adapter pasan; prueba real beta queda gated.
  - Commit del módulo ventas: `ff716d4`.
  - Commit raíz (spec + tests adapter): `149b041`.

- [ ] A.SPEC 0030 — Generic tax product and unit codes
  - Spec: `A-SPECS/0030-tax-product-and-unit-codes.md`.
  - Modelos y migración `productos=0011` agregan `tax_products`, `tax_product_hints`, `tax_units`, `prod_products.tax_product_*` y `prod_units.tax_unit_*`.
  - Servicios de productos/unidades persisten y listan los campos fiscales nuevos.
  - `sales_mapper` propaga `sku`, `product_code/product_scheme` y `unit_code/unit_scheme` por item.
  - Adapter usa `unit_code` para `unidad`, `sku` para `codProducto`, `product_code` para `codProdSunat`, con fallback `ZZ`/`SERVICE`.
  - Commit/TRACE pendiente.

- [ ] A.SPEC 0031 — Separate SKU and barcode in products
  - Spec: `A-SPECS/0031-separate-sku-and-barcode.md`.
  - Objetivo: separar SKU interno y barcode escaneable en productos.
  - Frontend productos debe mostrar ambos: `SKU` y `Barcode`.
  - Backfill debe mover SKUs con forma de barcode a `prod_barcodes` y generar SKU interno unico.
  - Facturación mantiene `sku` como `codProducto`; barcode queda como dato operativo/escaneable.
  - Commit/TRACE pendiente.

- [x] A.SPEC 0032 — Boleta DNI validation in frontend
  - Spec: `A-SPECS/0032-boleta-dni-validation-frontend.md`.
  - BOLETA auto-sets customer_document_type to "1" (DNI) and disables the input.
  - customer_document_number validated with `/^\d{8}$/` before submit.
  - Submit button disabled when boleta has invalid document number.
  - No backend changes; validation already existed in EmitDocumentPayloadValidator.
  - Commit: `0499371`.

## Reglas Del Camino

- Cada A.SPEC debe ser test-first.
- Primero se escribe y ejecuta el test esperado fallido.
- Si el fallo no prueba lo correcto, se corrige el test antes de implementar.
- Cada A.SPEC debe tocar solo su `change_surface.allowed`.
- Greenter/SUNAT no deben entrar al core de Librefact.
- Regla arquitectonica: `Tax authority adapters, no tax authority in core`.

## Estado Del Workspace

- `A-SPECS/0003-validate-greenter-emit-payload.md` fue marcada como hecha localmente con SHA y DoD, pero esa metadata puede requerir commit separado.
- `A-SPECS/0004-map-emit-payload-to-internal-dto.md` fue implementada y commiteada, pero puede requerir metadata de DoD/SHA en un cambio separado.
- `A-SPECS/0005-map-internal-dto-to-greenter-objects.md` fue implementada, commiteada y traceada; queda metadata local posterior al commit con SHA/TRACE/DoD.
- `A-SPECS/0006-generate-local-xml-with-greenter.md` fue implementada, commiteada y traceada; queda metadata local posterior al commit con SHA/TRACE/DoD.
- `A-SPECS/0007-sign-xml-with-test-certificate.md` fue implementada, commiteada y traceada; queda metadata local posterior al commit con SHA/TRACE/DoD.
- `A-SPECS/0001-greenter-adapter-in-repo.md` tiene cambios locales pendientes en DoD.
- Hay carpetas de instalacion/base todavia sin versionar que deben decidirse aparte: `ADD/`, `apps/`, `docs/`, `package.json`, `scripts/`, `systutor-installer/`, `vendor/`.
