# Notas de crédito y débito — diseño tributario

## 1. Propósito

Este documento define la arquitectura y el plan de implementación de notas de
crédito (`07`) y notas de débito (`08`) en Librefact.

El alcance es exclusivamente tributario: construir, firmar, transmitir,
conciliar, consultar y conservar documentos fiscales que modifican los efectos
tributarios de una factura o boleta previamente emitida.

No se implementarán responsabilidades propias de un ERP, tales como inventario,
caja, almacén, cobranza, cuentas por cobrar, contabilidad, devolución física de
mercadería o gestión comercial.

## 2. Principios obligatorios

### 2.1 Independencia del dominio

- Una nota es un documento fiscal independiente; nunca una venta nueva ni una
  mutación del pedido original.
- Emitir una nota no genera movimientos de stock, caja, almacén, bancos,
  contabilidad ni cuentas por cobrar.
- La nota trabaja con snapshots fiscales. No requiere que los productos o el
  cliente continúen registrados en catálogos internos.
- El núcleo común de emisión debe reutilizar firma, certificados, almacenamiento
  de artefactos, transporte SUNAT, idempotencia, conciliación y auditoría.
- Los módulos de ventas y catálogos pueden originar una solicitud, pero no son
  dependencias del dominio de notas.

### 2.2 Integridad documental

- El comprobante original es inmutable.
- Cada nota conserva su propio snapshot de emisor, receptor, moneda, líneas,
  impuestos, totales, motivo, referencia, XML, PDF, respuesta y CDR.
- Se almacena una referencia interna al documento original y la referencia
  tributaria exigida por SUNAT: tipo, serie y número.
- Emisor, RUC, tenant, entorno y moneda deben coincidir con el documento
  afectado.
- Las validaciones se realizan contra el snapshot fiscal emitido, no contra
  catálogos mutables.
- Los efectos acumulados de notas tributariamente válidas y notas en estado
  incierto se consideran antes de aceptar un nuevo ajuste.
- La reserva del ajuste usa bloqueo transaccional del documento afectado y
  restricciones de base de datos para impedir sobreajustes concurrentes.

### 2.3 Relación 1:N entre comprobante y notas

- Una factura o boleta puede tener **múltiples** notas de crédito y
  **múltiples** notas de débito. La relación es `1:N`, no `1:1`.
- Un mismo comprobante puede tener notas de crédito y notas de débito a la vez,
  siempre que cada una corresponda a un motivo válido del catálogo SUNAT y
  respete las reglas fiscales aplicables.
- La unicidad de una nota es su propia identidad fiscal
  (`tenant`, `entorno`, `RUC`, `tipo`, `serie`, `número`) y su idempotencia;
  nunca la sola referencia al comprobante afectado.
- Las restricciones de base de datos no deben declarar `affected_emission_id`
  como único. El límite operativo es el saldo ajustable, el motivo y el estado
  fiscal de cada nota, no una relación 1:1.
- El artículo 10 del Reglamento de Comprobantes de Pago regula las
  modificaciones mediante notas y no establece un límite general de notas por
  comprobante.

## 3. Modelo conceptual

### 3.1 Documento fiscal común

El núcleo de emisión debe representar de forma uniforme:

- factura `01`;
- boleta `03`;
- nota de crédito `07`;
- nota de débito `08`.

Cada documento tiene identidad propia, tenant, empresa emisora, entorno,
moneda, serie, correlativo, snapshot fiscal, artefactos y estados.

### 3.2 Nota fiscal

Una nota agrega al documento común:

- `note_type`: `CREDIT` o `DEBIT`;
- `sunat_document_type`: `07` u `08`;
- `affected_document_id` interno;
- tipo, serie y número tributarios del documento afectado;
- catálogo de motivo y versión aplicada;
- descripción del sustento;
- alcance: total, parcial o exclusivamente descriptivo;
- líneas y totales propios;
- efecto monetario normalizado para acumulación.

La relación no permite editar ni reemplazar el documento original.

### 3.3 Artefactos

Cada nota almacena de manera independiente:

- XML sin firmar cuando sea necesario para diagnóstico;
- XML firmado;
- hash del XML;
- PDF representativo;
- ZIP y XML del CDR;
- hashes, tamaños, nombres y ubicación de cada artefacto;
- request y respuesta de transporte sanitizados;
- timestamps y trazabilidad de cada intento.

Los artefactos no se sobrescriben entre documentos ni entre entornos.

## 4. Estados separados

### 4.1 Estado del documento

- `DRAFT`: construido pero aún no reservado para envío.
- `ISSUED`: numerado, firmado y listo para transporte.
- `VOID`: reservado para una futura política tributaria explícita; no representa
  anulación comercial.

### 4.2 Estado de transporte

- `PENDING`
- `SENDING`
- `SENT`
- `TIMEOUT`
- `RECONCILING`
- `DELIVERED`
- `TRANSPORT_ERROR`

### 4.3 Estado tributario

- `PENDING`
- `ACCEPTED`
- `ACCEPTED_WITH_OBSERVATIONS`
- `REJECTED`
- `UNKNOWN`

Un timeout no significa rechazo y nunca autoriza crear automáticamente otro
documento. El mismo documento e idempotency key deben pasar a conciliación.

## 5. Series y correlativos

### 5.1 Dimensiones

El correlativo es independiente por:

- empresa/RUC emisor;
- tenant;
- entorno `BETA` o `PRODUCTION`;
- tipo SUNAT `07` u `08`;
- serie alfanumérica.

La base de datos debe impedir duplicados en esa clave compuesta.

### 5.2 Formato

- Se admiten series alfanuméricas conformes a SUNAT.
- Las notas asociadas a facturas usan normalmente series iniciadas en `F`.
- Las notas asociadas a boletas usan normalmente series iniciadas en `B`.
- La validación no debe codificar más restricciones que las publicadas por
  SUNAT; las reglas deben poder evolucionar sin reescribir documentos previos.
- Los correlativos de `07` y `08` son independientes aun cuando compartan texto
  de serie con el comprobante afectado.

## 6. Catálogos SUNAT

### 6.1 Catálogo 09 — nota de crédito

Se almacenará como datos versionados, no como condicionales dispersos. Cada
entrada define código, descripción, vigencia, alcance permitido, si modifica
importes y sus reglas particulares.

Debe cubrir, como mínimo:

- anulación total;
- anulación por error en RUC;
- corrección descriptiva;
- descuento global;
- descuento por ítem;
- devolución total;
- devolución parcial;
- disminución de valor;
- corrección de condiciones de pago cuando la norma vigente lo permita.

### 6.2 Catálogo 10 — nota de débito

Debe cubrir, como mínimo:

- intereses por mora;
- aumento de valor;
- penalidades u otros conceptos admitidos.

### 6.3 Evolución

Cada motivo contiene:

- catálogo (`09` o `10`);
- código;
- descripción oficial;
- vigencia desde/hasta;
- versión normativa;
- reglas declarativas.

La nota guarda el código y una copia de la versión utilizada, de modo que una
modificación futura del catálogo no altere documentos históricos.

## 7. Validación por motivo

- **Anulación total:** el efecto restante debe ser exactamente el saldo
  tributario anulable del documento.
- **Devolución parcial:** exige líneas, cantidades/importes positivos y no puede
  superar el efecto restante por línea ni el total acumulado.
- **Corrección descriptiva:** no modifica base, impuesto ni total; solo cambia
  campos descriptivos admitidos.
- **Condiciones de pago:** no modifica importes salvo que el catálogo vigente lo
  autorice expresamente.
- **Disminución de valor:** el nuevo efecto acumulado no puede volver negativo
  el documento ni una línea.
- **Aumento de valor:** debe expresar base, impuesto y total incrementales
  consistentes.
- Los redondeos siguen las reglas SUNAT y se validan tanto por línea como por
  documento.

## 8. Control acumulado y concurrencia

Al crear una nota monetaria:

1. iniciar transacción;
2. bloquear la fila fiscal del documento afectado (`SELECT ... FOR UPDATE`);
3. cargar notas `ACCEPTED`, `ACCEPTED_WITH_OBSERVATIONS` y `UNKNOWN`, además de
   reservas activas en transmisión;
4. calcular efectos acumulados por documento y por línea;
5. validar que el nuevo ajuste no exceda el saldo;
6. reservar serie, correlativo e idempotency key;
7. persistir snapshot y reserva en la misma transacción;
8. confirmar antes de iniciar transporte externo.

Los estados inciertos consumen temporalmente capacidad de ajuste hasta que la
conciliación confirme rechazo o inexistencia.

## 9. API-first

La API es el contrato principal. La interfaz gráfica es un cliente de esa API.

### 9.1 Operaciones mínimas

- `POST /fiscal/credit-notes`
- `POST /fiscal/debit-notes`
- `GET /fiscal/notes/{id}`
- `GET /fiscal/notes/{id}/artifacts/{kind}`
- `POST /fiscal/notes/{id}/reconcile`
- listado filtrable por documento afectado, estado, tipo y fecha.

### 9.2 Emisión automatizada

Una solicitud válida contiene toda la información necesaria para emitirse sin
interacción humana. Ningún endpoint depende de un modal, sesión visual o estado
del navegador.

### 9.3 Idempotencia

- `Idempotency-Key` es obligatoria para crear y emitir.
- La clave se vincula a tenant, entorno, operación y hash canónico del payload.
- Repetir la clave y el mismo payload devuelve el documento existente.
- Repetir la clave con otro payload devuelve conflicto.
- Un timeout conserva identidad, serie y correlativo; nunca crea otro documento.

### 9.4 Conciliación

- Los resultados desconocidos pasan a `TIMEOUT/UNKNOWN`.
- La conciliación consulta o reenvía únicamente según el mecanismo SUNAT
  permitido y usando la identidad original.
- Se registra cada intento y transición.
- La conciliación es invocable por API y ejecutable por worker, sin acción
  humana obligatoria.

## 10. Transporte tributario

- El transporte se selecciona según tipo del documento afectado, entorno y
  normativa vigente.
- Las notas asociadas a facturas deben soportar envío directo.
- Las notas asociadas a boletas deben conservar compatibilidad con envío directo
  o resumen diario cuando corresponda.
- La estrategia de transporte no cambia el documento ni su identidad.
- Estado de transporte y estado tributario permanecen separados.
- BETA y PRODUCTION usan credenciales, certificados, endpoints, almacenamiento,
  idempotencia y correlativos aislados.
- Está prohibido hacer fallback automático entre entornos.

## 11. Interfaz gráfica

Desde el detalle de un comprobante tributariamente aceptado:

1. acción `Emitir nota`;
2. pestaña o selector Crédito/Débito según permisos;
3. motivo vigente del catálogo correspondiente;
4. referencia original inmutable;
5. captura del ajuste permitido por el motivo;
6. resumen de notas anteriores y saldo ajustable;
7. confirmación que llama a la misma API pública;
8. detalle con estados separados y descarga de XML, PDF y CDR.

La UI no contiene reglas tributarias exclusivas: presenta las reglas y errores
devueltos por el backend.

## 12. Seguridad y aislamiento

- Toda referencia se resuelve dentro del tenant autenticado.
- El RUC emisor y entorno se obtienen del documento original y no pueden ser
  sustituidos por el cliente.
- No se aceptan referencias por serie/número sin validar propiedad interna.
- Los artefactos se sirven con autorización y aislamiento por tenant/entorno.
- Logs y auditoría no exponen claves SOL, llaves privadas ni certificados.

## 13. Estrategia de implementación

### Etapa 1 — Nota de crédito vertical

- catálogos y series `07`;
- modelo fiscal independiente y snapshot;
- API idempotente;
- control acumulado y concurrencia;
- XML/firma/transporte compartidos;
- envío y conciliación SUNAT beta;
- UI sobre la API;
- XML, PDF y CDR propios;
- E2E completo.

### Etapa 2 — Ampliar motivos de crédito

- devolución parcial por línea;
- corrección descriptiva;
- condiciones de pago;
- múltiples notas y validaciones acumuladas avanzadas.

### Etapa 3 — Nota de débito

- catálogo 10;
- aumento de valor e intereses;
- API, UI, transporte y pruebas equivalentes.

### Etapa 4 — Transporte de boletas y resumen diario

- estrategia seleccionable por normativa;
- resumen diario cuando corresponda;
- conciliación y estados separados.

## 14. Matriz obligatoria de pruebas

| Caso | Nivel mínimo |
|---|---|
| Anulación total | unitario + API + E2E + SUNAT beta |
| Devolución parcial | unitario + API + XML |
| Múltiples notas sobre un comprobante | integración DB |
| Ajustes concurrentes | integración PostgreSQL real |
| Corrección exclusivamente descriptiva | unitario + XML |
| Corrección de condiciones de pago | unitario + XML |
| Aumento de valor | unitario + API + XML `08` |
| Rechazo tributario | contrato transporte + persistencia |
| Timeout y conciliación | integración + E2E |
| Idempotencia | API + concurrencia |
| Referencias entre tenants prohibidas | API + integración |
| Aislamiento beta/producción | integración de configuración y storage |
| Sin catálogos de productos/clientes | API + E2E |

Los dobles de prueba verifican errores y determinismo, pero no sustituyen la
prueba real contra SUNAT beta exigida para cerrar cada corte vertical de
transporte.

## 15. Criterios de no alcance

Queda explícitamente fuera:

- reingreso o salida de existencias;
- devoluciones físicas;
- asientos contables;
- saldos o cuentas por cobrar;
- reembolsos y medios de pago;
- notas comerciales no tributarias;
- aprobación comercial;
- gestión de productos, clientes o precios;
- cálculo ERP de rentabilidad, comisiones o costos.

La plataforma registra el efecto tributario; otros dominios podrán reaccionar
por integraciones independientes, pero nunca como efecto implícito de emitir la
nota.
