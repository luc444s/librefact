# A.SPEC 0061 — Implementar GRE Transportista `31` con contrato validado

> `risk: high` — habilita emisión fiscal de GRE Transportista, completa nodos
> obligatorios que Greenter no emite y envía documentos a SUNAT. Requiere
> aprobación humana.

## WHY

La A.SPEC 0057 concluyó `31 = BLOCKED` por falta de evidencia normativa. La
investigación 0061 ya descargó las fuentes oficiales, extrajo 278 reglas y
demostró que un XML 31 maximal de Greenter 5.5.0 **valida contra el XSD
oficial**. También identificó gaps concretos:

- **obligatorio:** Greenter no emite el remitente
  (`Shipment/Delivery/Despatch/DespatchParty`, campos 16/17);
- **condicionales:** anotación con `DespatchLine/ID=0` (51), subcontratador
  (`Consignment/LogisticsOperatorParty`, 60/61) y pagador del flete
  (`OriginatorCustomerParty`, 62/63).

El bloqueo ya no es documental. Falta implementar las extensiones mínimas y
demostrar `CONTRACT_VALIDATED` y `SANDBOX_VALIDATED` sin romper la emisión
`09`. SUNAT no ofrece beta REST para GRE; `SUNAT_BETA_VALIDATED` es
`NOT_APPLICABLE`.

## WHAT

Extender el dominio GRE de 0059 para emitir **GRE Transportista `31`**:

- persistir y numerar documentos `31` con series `V###` en el mismo dominio
  independiente de 0059;
- completar, antes de firmar, los nodos que Greenter 5.5 no emite mediante un
  **builder especializado del adaptador** que implementa `BuilderInterface` y
  reutiliza los modelos y filtros de Greenter, sin modificar `vendor/` ni
  sustituir su firmador;
- validar el XML resultante contra el XSD oficial, contra la matriz local de
  reglas de 0061 y contra la firma criptográfica;
- transportar por la API REST GRE existente, persistir ticket y recuperar CDR;
- demostrar una guía `31` aceptada por el sandbox público de Nubefact con CDR
  `0`, usando solo credenciales y datos de prueba;
- mantener `SUNAT_BETA_VALIDATED` como `NOT_APPLICABLE` y no emitir documentos
  ficticios en producción.

## SCOPE

### Dominio

- Habilitar `tipo_doc=31` y series `V###` en `plugins/gre`.
- Snapshot fiscal del documento `31` con:
  - transportista (RUC, razón social, MTC, autorización);
  - remitente (documento, razón social);
  - destinatario (documento, razón social);
  - vehículo principal y hasta dos secundarios;
  - conductor principal y hasta dos secundarios;
  - partida y llegada con ubigeo, dirección y georreferencia;
  - bienes con cantidad, unidad, descripción, código, GTIN, partida
    arancelaria e indicador de bien normalizado;
  - documentos relacionados;
  - indicadores de traslado, subcontratación y pagador;
  - anotación opcional cuando corresponda.
- Mantener estados separados de 0059: documento, transporte y tributario.
- Mantener idempotencia, aislamiento por tenant y BETA/PRODUCTION.
- Resolver el RUC del emisor desde el certificado del tenant; nunca desde el
  request.

### Builder especializado

Crear `Gre31DespatchBuilder` en el adaptador que:

1. Implemente `Greenter\Builder\BuilderInterface`.
2. Reutilice el modelo `Greenter\Model\Despatch\Despatch` mediante una subclase
   de extensión (`Gre31Despatch`) con los datos adicionales que Greenter no
   modela: remitente, subcontratador, pagador y anotación.
3. Reutilice los filtros de Greenter (`FormatFilter`, `TimeZonePe`,
   `n_format`, `n_format_limit`) y los modelos existentes (`Company`, `Client`,
   `Shipment`, `Vehicle`, `Driver`, `Direction`, `AdditionalDoc`,
   `DetailAttribute`).
4. Renderice una plantilla Twig propia del adaptador, derivada de la plantilla
   GRE 2022 de Greenter 5.5, que añada únicamente los nodos faltantes.
5. No modifique `vendor/`, no copie un fork completo y no cambie el firmador.

La plantilla debe emitir, respetando el orden de secuencia del XSD:

1. `cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty` completo, después
   de `cac:DespatchAddress`, con `PartyIdentification/cbc:ID@schemeID` y
   `PartyLegalEntity/cbc:RegistrationName` del remitente.
2. `cac:Shipment/cac:Consignment/cac:LogisticsOperatorParty` bajo
   `cac:Shipment`, antes de `cac:ShipmentStage`, cuando exista subcontratación.
3. `cac:OriginatorCustomerParty` en la raíz, antes de `cac:Shipment`, cuando el
   pagador del flete sea un tercero.
4. `cac:DespatchLine` con `cbc:ID=0` y `cac:Item/cbc:Description` cuando la regla
   51 lo exija.

Condiciones:

- No usar valores de relleno para superar validaciones.
- Distinguir emisor transportista, remitente, destinatario, subcontratador y
  pagador; no asumir que son la misma entidad.
- No emitir el campo 59 en GRE 31 normal.
- Normalizar `StartDate` a fecha de traslado, sin corrimiento por timezone.
- Validar los indicadores especiales contra el catálogo oficial vigente.
- El XML se firma **después** de generarse completo y no se modifica ningún
  nodo después de firmarlo.

## Pipeline documental obligatorio

1. Validación del modelo fiscal.
2. Mapeo al documento UBL 31.
3. Generación del XML completo con `Gre31DespatchBuilder`.
4. Firma mediante Greenter.
5. Validación XSD.
6. Validación de reglas contractuales aplicables.
7. Verificación criptográfica de la firma.
8. Generación y persistencia del ZIP.
9. Transporte REST.
10. Persistencia del ticket.
11. Recuperación del CDR.

Si falla cualquier paso anterior al transporte, no se genera ZIP ni se llama a
SUNAT.

### Ambientes y separación

- `LOCAL_MOCK`: solo API inyectada, sin red.
- `NUBEFACT_SANDBOX`: endpoints `https://gre-test.nubefact.com/v1` y
  credenciales de prueba. Nunca apunta a SUNAT.
- `SUNAT_PRODUCTION`: endpoints oficiales de producción; deshabilitado para
  emisión ficticia en este corte.
- `BETA` y `PRODUCTION` se aceptan como alias heredados; `BETA` se normaliza a
  `NUBEFACT_SANDBOX` y `PRODUCTION` a `SUNAT_PRODUCTION`.
- No existe fallback automático de sandbox a producción.
- Credenciales, series, correlativos, tickets y artefactos no se comparten entre
  ambientes.

### Validación

- Validar cada XML contra el XSD oficial local
  (`docs/gre/evidence/schema/maindoc/UBL-DespatchAdvice-2.1.xsd`).
- Ejecutar las comprobaciones contractuales locales de
  `docs/gre/evidence/validate_contract.py` sobre los fixtures.
- Rechazar la emisión si el XML no valida o si falta un nodo obligatorio.
- No declarar conformidad completa: las validaciones REST de SUNAT siguen fuera
  del alcance offline.

### Control de versiones normativas

- Mantener documentado que el XSL 2.1 actualizado al 17/11/2026 respondió `403`
  y no fue posible descargarlo en este entorno.
- No simular su contenido ni declarar conformidad contra esa versión.
- La evidencia principal usa el XSL 2.0.1 enlazado desde la página oficial de
  GRE.
- Antes de habilitar producción, determinar si la versión 2.1 es necesaria para
  el contrato vigente y, si lo es, incorporarla con hash y re-ejecutar la matriz.

### Transporte

- Reutilizar el transporte REST, ticket, polling `98/99/0`, CDR y reconciliación
  de 0059.
- No reenviar en timeout; conciliar con la misma identidad e idempotency key.
- Persistir XML, ZIP, ticket, CDR y hashes.

### Pruebas y trazabilidad

- Mapper y dominio para `31`.
- Builder: remitente, anotación, subcontratista y pagador.
- XSD: fixtures positivos y negativos.
- Contrato: reglas representativas del XLSX (16/17, 51, 60–63, 41–48, 52–58).
- Firma: verificación criptográfica después de firmar y antes de comprimir.
- Transporte: ticket, `98`, `0`, `99`, CDR y conciliación sin reenvío.
- Sandbox: guía `31` aceptada por Nubefact con ticket, CDR `0` y artefactos.
- Matriz de trazabilidad de las **278 reglas** en
  `docs/gre/evidence/gre-031-rule-traceability.csv`, con estado
  `VERIFIED`, `PENDING`, `NOT_APPLICABLE` o `REST_ONLY` y test asociado.
- Regresión completa de facturas, boletas, notas de crédito, notas de débito y
  GRE Remitente `09`.

## OUT OF SCOPE

- GRE Remitente `09`; no se modifica su contrato ni sus artefactos.
- UI o frontend.
- Producción; este corte solo valida local + sandbox. No se emiten documentos
  ficticios en producción.
- Baja, contingencia y GRE por evento.
- Sustituir Greenter, escribir un firmador propio o modificar `vendor/`.
- Modificar el XSD oficial o el XLSX oficial.
- Agregar dependencias Composer o Python.
- Modificar `plugins/ventas`, `stock`, `crm`, `commerce` o `configuracion`.
- Validaciones REST de SUNAT como si fueran offline.

## CONTRACT

Precondiciones:

- 0059 está implementada y sus pruebas locales pasan.
- Existe certificado, credenciales GRE y preflight `READY`.
- Existe una serie `V###` habilitada para `31`.
- Las fuentes de 0061 están en `docs/gre/evidence/`.

Postcondiciones:

- Un documento `31` reserva correlativo exactamente una vez tras preflight
  `READY`.
- El XML firmado contiene el remitente obligatorio y valida contra el XSD
  oficial.
- Los escenarios condicionales soportados incluyen anotación, subcontratista y
  pagador.
- Una guía `31` es aceptada por el sandbox de Nubefact con CDR `0` y artefactos
  persistidos; el sandbox y producción nunca comparten credenciales ni
  correlativos.
- Un tenant no puede leer ni emitir documentos de otro.
- `09` conserva todo su comportamiento.
- No se serializan secretos ni se modifica `vendor/`.

## INVARIANTS

```yaml
invariants:
  - GRE 09 conserva emisión series correlativos artefactos y pruebas sin cambios
  - facturas 01 boletas 03 y notas 07 08 no cambian
  - vendor greenter no se modifica y no se agregan dependencias
  - el remitente obligatorio 31 existe antes de firmar y enviar
  - todo XML 31 enviado valida contra el XSD oficial
  - no se reserva correlativo sin preflight READY
  - timeout o UNKNOWN no autoriza reenvío ni nueva guía
  - BETA y PRODUCTION permanecen aislados para el mismo RUC
  - no hay efectos en ventas stock caja CRM commerce ni catálogos ERP
  - secretos tokens y credenciales nunca se serializan ni se versionan
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact
python3 docs/gre/evidence/validate_contract.py
python3 docs/gre/evidence/check_rule_traceability.py

cd services/greenter-adapter
vendor/bin/phpunit tests/Gre31DespatchBuilderTest.php
vendor/bin/phpunit tests/Gre31XmlValidationTest.php
vendor/bin/phpunit tests/Gre31SignatureTest.php
vendor/bin/phpunit tests/Gre31TransportTest.php
vendor/bin/phpunit tests/GreDespatch*.php
vendor/bin/phpunit tests/GreCredentialStoreTest.php
vendor/bin/phpunit

cd /home/lucas/Proyectos/librefact
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/gre/tests -q
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests -q

# Sandbox público Nubefact: GRE 31 y GRE 09 con ticket y CDR 0.
LIBREFACT_GRE_SANDBOX=1 vendor/bin/phpunit tests/GreNubefactSandboxTest.php

# Aislamiento de entornos y ausencia de fallback sandbox -> producción.
vendor/bin/phpunit tests/GreEnvironmentTest.php

git diff --check -- A-SPECS/0061-gre-transportista-31.md plugins/gre \
  services/greenter-adapter/src/Gre services/greenter-adapter/templates \
  services/greenter-adapter/src/Http/GreDespatchEndpoint.php \
  services/greenter-adapter/tests docs/gre/evidence
test -z "$(git diff --name-only -- services/greenter-adapter/composer.json \
  services/greenter-adapter/composer.lock services/greenter-adapter/vendor \
  plugins/ventas plugins/stock plugins/crm plugins/commerce apps/web)"
```

Revisión manual obligatoria:

- Confirmar que los fixtures usan RUC, placas, licencias y CDR sintéticos.
- Confirmar que el XML enviado contiene el remitente y valida contra el XSD.
- Confirmar que `09` no cambió.
- Confirmar que la prueba live registra identidad, ticket, estados, CDR y hashes
  sin secretos.

## ROLLBACK

- Deshabilitar primero las rutas de emisión `31`; conservar documentos, series,
  XML, tickets y CDR.
- Revertir el compositor y el soporte `31`; no tocar `09` ni documentos
  aceptados.
- No borrar artefactos fiscales aceptados.
- El downgrade de tablas de 0059 sigue cerrado si existen documentos emitidos.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0061-gre-transportista-31.md
    - A-SPECS/0059-gre-dominio-y-transporte.md
    - A-SPECS/INDEX.md
    - plugins/gre/**
    - plugins/configuracion/backend/gre_credential_services.py
    - services/greenter-adapter/src/Gre/**
    - services/greenter-adapter/templates/**
    - services/greenter-adapter/src/GreCredential/GreCredentialStore.php
    - services/greenter-adapter/src/Http/GreCredentialEndpoint.php
    - services/greenter-adapter/src/Http/GreDespatchEndpoint.php
    - services/greenter-adapter/router.php
    - services/greenter-adapter/tests/Gre31*.php
    - services/greenter-adapter/tests/GreDespatch*.php
    - services/greenter-adapter/tests/GreEnvironmentTest.php
    - services/greenter-adapter/tests/GreNubefactSandboxTest.php
    - services/greenter-adapter/tests/GreCredentialStoreTest.php
    - services/greenter-adapter/tests/fixtures/gre31_*.json
    - docs/gre/evidence/**
    - docs/gre/gre-031-*.md
    - docs/gre/gre-001-normative-matrix.md
  prohibited:
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/vendor/**
    - services/greenter-adapter/src/Certificate/**
    - plugins/configuracion/backend/certificate_*.py
    - plugins/configuracion/backend/gre_credential_client.py
    - plugins/configuracion/backend/gre_credential_router.py
    - plugins/configuracion/backend/gre_credential_schemas.py
    - plugins/configuracion/migrations/**
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - apps/web/**
    - storage/sunat/**
    - secrets/**
    - .env archivos claves tokens certificados o credenciales reales
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - emisión GRE Transportista 31
    - composición XML post-builder
    - validación XSD y contractual de 31
  indirect:
    - transporte REST y CDR compartidos con 09
    - storage de artefactos GRE
  must_not_affect:
    - GRE Remitente 09
    - facturas 01 boletas 03 y notas 07 08
    - certificados credenciales SOL y credenciales GRE
    - plugins ventas stock crm commerce configuracion
    - frontend y apps web
    - vendor y dependencias
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0059-gre-dominio-y-transporte.md
    - A-SPECS/0057-auditar-gre-sunat-greenter-5-5.md
    - docs/gre/gre-031-greenter-audit.md
  must_compose_with:
    - evidencia oficial y matriz contractual de 0061
    - futuro corte de UI/E2E 0060
  systemic_invariants:
    - el XML 31 se compone antes de firmar y se valida antes de enviar
    - 09 y 31 comparten transporte sin compartir identidad ni correlativos
    - los nodos condicionales solo se emiten cuando la regla aplica
  composition_checks:
    - validate_contract.py pasa en fixtures 31
    - el fixture maximal 31 ya no produce GAP-16
    - la suite de 09 sigue pasando
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/gre/backend/services/
    - services/greenter-adapter/src/Gre/
```

## Traceability

- Requirement: GRE-001 — habilitar GRE Transportista `31` con contrato validado y evidencia de sandbox; SUNAT beta no aplica
- owner: OpenCode main thread
- approver: Lucas
- Commit: `426a489` (implementación), `958d385` (sandbox y aislamiento)
- Deployment: sandbox Nubefact para validación; producción deshabilitada hasta
  una operación comercial real autorizada
- Sandbox evidence: `docs/gre/evidence/nubefact-sandbox-evidence.json`
  - `31 V001-30551561`, ticket `test-317af21e-3457-4385-b252-6e51975848ec`, CDR `0`
  - `09 T001-50703469`, ticket `test-ab8fafed-659f-4817-80ea-e2b55801177a`, CDR `0`
  - `transport_status=DELIVERED`, `tax_status=ACCEPTED_WITH_OBSERVATIONS`

## Definition of Done

- [x] Objective satisfied
- [x] Scope respected
- [x] Contract satisfied
- [x] Independent falsable truth exists now
- [x] Invariants preserved
- [x] Verification passed
- [x] Rollback / compensation is honest
- [x] Composition checks passed when applicable
- [x] No unrelated changes
- [x] Structural constraints respected
- [x] Traceability established
- [x] `STRUCTURAL_READY`: XML 31 firmado valida contra XSD oficial
- [x] `CONTRACT_VALIDATED`: `validate_contract.py` pasa sin GAP-16/51/60-63
- [x] `SANDBOX_VALIDATED`: guías 31 y 09 aceptadas por Nubefact con CDR `0`
- [x] `SUNAT_BETA_VALIDATED`: `NOT_APPLICABLE`
- [x] `SFS_VALIDATED`: SFS 2.6 aceptó el positivo en `02` y rechazó el negativo en `06` con código `1051`; evidencia 0062
- [x] `READY_FOR_PRODUCTION_VALIDATION`: listo sin emitir ficticios en producción
- [x] Matriz de trazabilidad de las 278 reglas generada y revisada
- [x] XSL 2.1 documentado como no disponible y decisión de producción explícita
- [x] Emisión productiva de GRE 31 permanece deshabilitada
