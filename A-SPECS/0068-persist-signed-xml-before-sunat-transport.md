# A.SPEC 0068 — Persistir XML firmado antes del transporte SUNAT

> `risk: high` — cambia el orden del pipeline de emisión y el contrato entre
> Ventas y Greenter. Debe garantizar que los bytes persistidos sean exactamente
> los enviados, sin abrir una ruta de reenvío para documentos inciertos.

## WHY

`/documents/emit` firma y envía dentro de una sola llamada y solo devuelve el
XML al terminar el transporte. Si SUNAT recibe el documento pero la respuesta se
pierde o vence el timeout, Ventas queda `UNKNOWN` sin el XML firmado que produjo
la operación. La conciliación posterior puede recuperar un CDR, pero no puede
demostrar ni entregar el artefacto exacto que se intentó enviar.

## WHAT

Separar preparación y transporte: Ventas solicita la firma sin red, valida y
persiste durablemente el XML, y luego pide al adaptador enviar exactamente esos
bytes ya firmados. Un timeout de transporte deja la emisión `UNKNOWN`, conserva
el XML descargable y encola conciliación sin reemitir.

Verdad falsable: **si el transporte vence a los 20 segundos después de comenzar,
la emisión queda `UNKNOWN`, existe un XML firmado descargable cuyo SHA-256
coincide con el registrado, y retry/worker nunca vuelven a enviarlo.**

## SCOPE

- Agregar a `FiscalEmission` metadata de artefacto XML: ruta, tamaño y fecha de
  persistencia, conservando `xml_filename` y `xml_signed_hash`.
- Migración forward/downgrade para las columnas nuevas, sin borrar archivos.
- Antes de transporte, llamar `/documents/sign`, decodificar `xml_base64`,
  verificar SHA-256, nombre e identidad, escribir atómicamente bajo
  `storage/sunat/xml/{ruc}/{tipo}/{serie-numero}/` y hacer `flush`.
- Añadir operación explícita `/documents/send-signed` que recibe payload,
  `xml_base64` y `xml_signed_hash`, verifica hash, firma XML e identidad fiscal,
  y envía esos mismos bytes mediante `SunatInvoiceSender` sin regenerarlos.
- `adapter_client.send_signed_document()` usa solo HTTP, sin fallback CLI, y
  conserva la clasificación pre-transporte/ambigua de 0066.5.
- `emit_order()` y retry seguro desde `ERROR` usan prepare → persist → send.
  Si el XML ya existe, validar hash y reutilizarlo; nunca sobrescribirlo con
  bytes diferentes.
- Un fallo de firma/persistencia ocurre antes del transporte y queda `ERROR`.
  Timeout/desconexión/5xx durante send queda `UNKNOWN` con XML intacto y job de
  conciliación.
- El sweeper recupera emisiones `SENDING` abandonadas solo cuando tienen XML,
  hash y timestamp persistidos y superan una ventana configurable: las cambia
  atómicamente a `UNKNOWN` y encola conciliación; nunca las reenvía.
- Endpoint existente para descargar el XML persistido, tenant-scoped y con
  protección de path traversal, o extensión compatible del endpoint de
  artefactos actual.
- Actualizar el caos Python para ejecutar el binario Rust, usar endpoint beta
  real mediante una frontera local, introducir 20/30/60 segundos, retirar
  acceso y verificar XML/hash/estado/logs sin emitir en producción.

## OUT OF SCOPE

- Reenviar `UNKNOWN`.
- Aceptar XML arbitrario sin firma, hash e identidad verificadas.
- Dar credenciales SUNAT al worker Rust.
- Cambiar reglas UBL o tributarias.
- Usar SUNAT producción.
- Considerar “no encontrado” autorización de reenvío.

## CONTRACT

1. No se abre transporte hasta que XML, hash y metadata estén persistidos.
2. Los bytes enviados son exactamente los bytes persistidos.
3. Timeout conserva XML y produce `UNKNOWN` más un único job activo.
4. XML descargado pertenece al tenant y su SHA-256 coincide con DB.
5. Repetir preparación con bytes distintos falla cerrado.
6. Worker, sweeper, conciliación y acciones manuales no alcanzan send.
7. `/documents/emit` existente permanece compatible para consumidores ajenos,
   pero Ventas usa exclusivamente `/documents/sign` + `/documents/send-signed`.
8. Una caída después del commit preparado deja `SENDING` recuperable; el
   sweeper lo convierte a `UNKNOWN` y crea un job sin abrir transporte.

## INVARIANTS

```yaml
invariants:
  - id: INV-01-exact-bytes
    statement: "El XML enviado es byte a byte el XML persistido antes del transporte."
    test: "services/greenter-adapter/vendor/bin/phpunit services/greenter-adapter/tests/SendSignedDocumentTest.php"
  - id: INV-02-timeout-keeps-xml
    statement: "Un timeout deja UNKNOWN y XML descargable con hash válido."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_xml_before_transport.py -q"
  - id: INV-03-unknown-never-resends
    statement: "UNKNOWN y conciliación nunca llaman send-signed, emit o retry."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_emission_retry_safety.py plugins/ventas/facturacion/tests/test_emission_reconciliation_postgres.py -q"
  - id: INV-04-tenant-artifact-isolation
    statement: "Otro tenant no puede leer el XML ni escapar del storage root."
    test: ".venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_xml_before_transport.py -q"
  - id: INV-05-existing-fiscal-flows
    statement: "GRE, notas y consulta de estado mantienen sus contratos."
    test: ".venv/bin/python -m pytest plugins/gre/tests plugins/ventas/facturacion/tests -q"
  - id: INV-06-rust-no-sunat
    statement: "Rust solo coordina jobs y no recibe XML ni credenciales."
    test: "cargo test --manifest-path services/sunat-worker/Cargo.toml"
  - id: INV-07-stale-prepared-recovery
    statement: "SENDING preparado y abandonado pasa a UNKNOWN + conciliación sin envío."
    test: ".venv/bin/python -m pytest plugins/fiscal_queue/tests/test_stale_prepared_emission_sweeper.py -q"
```

## VERIFICATION

```bash
services/greenter-adapter/vendor/bin/phpunit services/greenter-adapter/tests/SendSignedDocumentTest.php
services/greenter-adapter/vendor/bin/phpunit services/greenter-adapter/tests
.venv/bin/python -m pytest plugins/ventas/facturacion/tests/test_xml_before_transport.py -q
.venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
.venv/bin/python -m pytest plugins/fiscal_queue/tests plugins/gre/tests -q
cargo test --manifest-path services/sunat-worker/Cargo.toml
.venv/bin/python -m py_compile scripts/test-sunat-worker-chaos.py
git diff --check
git diff --exit-code -- vendor/systutor-core
```

La ejecución real de caos se realiza después de estos checks, contra beta y con
aprobación humana ya otorgada. Debe guardar reporte y logs sanitizados bajo
`/tmp/opencode`, no commitearlos.

## ROLLBACK

Detener emisiones, conservar XML y estados fiscales, desplegar la versión
anterior y no bajar columnas mientras tengan metadata. Los XML ya persistidos no
se borran. Un hecho fiscal conciliado no se revierte.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0068-persist-signed-xml-before-sunat-transport.md
    - plugins/ventas/facturacion/backend/models.py
    - plugins/ventas/facturacion/backend/services/adapter_client.py
    - plugins/ventas/facturacion/backend/services/emissions.py
    - plugins/ventas/facturacion/backend/routers/emissions.py
    - plugins/ventas/facturacion/backend/schemas/orders.py
    - plugins/ventas/facturacion/tests/**
    - plugins/ventas/migrations/0019_persist_emission_xml.py
    - services/greenter-adapter/src/Http/EmitDocumentEndpoint.php
    - services/greenter-adapter/src/Sunat/**
    - services/greenter-adapter/tests/SendSignedDocumentTest.php
    - services/greenter-adapter/router.php
    - plugins/fiscal_queue/backend/services/sweeper.py
    - plugins/fiscal_queue/tests/test_stale_prepared_emission_sweeper.py
    - scripts/test-sunat-worker-chaos.py
    - docs/retry-emission-risk.md
    - docs/sunat-worker-operations.md
  prohibited:
    - services/sunat-worker/**
    - plugins/fiscal_queue/backend/services/queue.py
    - plugins/gre/**
    - vendor/systutor-core/**
    - apps/web/**
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - Invoice and receipt signing, artifact storage and SUNAT transport
    - Fiscal emission schema and artifact download
  indirect:
    - Storage capacity and backup
    - Reconciliation evidence and operator workflow
  must_not_affect:
    - UNKNOWN no-resend guarantee
    - GRE and note flows
    - Rust worker and fiscal queue
    - Existing public emit compatibility
```

## Composition

```yaml
composition:
  requires_aspecs: [0066, "0066.5", 0067]
  must_compose_with:
    - Safe invoice and receipt reconciliation
  systemic_invariants:
    - Persist before transport
    - Fiscal uncertainty never authorizes resend
    - Greenter remains the sole SUNAT implementation
  composition_checks:
    - .venv/bin/python -m pytest plugins/ventas/facturacion/tests plugins/fiscal_queue/tests plugins/gre/tests -q
    - cargo test --manifest-path services/sunat-worker/Cargo.toml
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/ventas/facturacion/backend/services/emissions.py
    - services/greenter-adapter/src/Sunat/SunatInvoiceSender.php
```

## Traceability

- Requirement: entregar el XML firmado aunque el transporte beta falle a los 20 segundos; solicitado por Lucas el 2026-12-03.
- owner: Lucas (solicitante)
- approver: Lucas (solicitante)
- Commit: pendiente
- Deployment: migración ventas + API + adaptador; caos beta posterior, sin producción.

## Definition of Done

- [ ] Objective satisfied
- [ ] Scope respected
- [ ] Contract satisfied
- [ ] Independent falsable truth exists now
- [ ] Invariants preserved
- [ ] Verification passed
- [ ] Rollback / compensation is honest
- [ ] Composition checks passed when applicable
- [ ] No unrelated changes
- [ ] Structural constraints respected
- [ ] Traceability established
