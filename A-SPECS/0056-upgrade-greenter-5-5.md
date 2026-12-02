# A.SPEC 0056 — Actualizar Greenter a 5.5 y validar documentos SUNAT

> `risk: high` — actualiza la librería de XML, firma y transporte fiscal y sus
> dependencias transitivas. Requiere aprobación humana y aceptación SUNAT beta.

## WHY

El adaptador usa `greenter/greenter v5.3.0`. La versión estable `v5.5.0`
incorpora las validaciones SUNAT 2026, revisiones de seguridad, correcciones XML,
mejor tratamiento de HTTP 401 y nuevas generaciones de `gre-api` y `xmldsig`.
Mantener 5.3 aumenta el riesgo de divergir de las reglas vigentes de SUNAT.

## WHAT

Actualizar Greenter de `v5.3.0` a `v5.5.0`, fijar el contrato de plataforma PHP
compatible, revisar el lockfile completo y demostrar que facturas `01`, notas de
crédito `07` y notas de débito `08` siguen generando XML, firmando, enviando,
persistiendo artefactos y obteniendo CDR válido. Cerrar con E2E local y aceptación
real SUNAT beta.

## SCOPE

- Cambiar la restricción directa a `greenter/greenter ^5.5`.
- Actualizar `composer.lock` únicamente mediante Composer y revisar todas las
  dependencias transitivas modificadas.
- Ajustar el adaptador solo por incompatibilidades reales de 5.5, sin rediseño.
- Pruebas unitarias y contractuales completas del adaptador.
- Regresión backend fiscal y frontend.
- E2E local de `01`, `07` y `08`.
- E2E SUNAT beta real que cree comprobantes nuevos y exija CDR `0` y hashes.

## OUT OF SCOPE

- Greenter 6.x, ramas no publicadas o forks.
- Producción SUNAT.
- Nuevos tipos de comprobante o motivos tributarios.
- Cambios de reglas comerciales, inventario, caja, CRM o contabilidad.
- Renovar certificados o cambiar credenciales SOL.

## CONTRACT

- `composer show greenter/greenter` informa exactamente `v5.5.0`.
- PHP efectivo es `>=8.1`; desarrollo y runtime productivo declaran una versión
  compatible con todas las dependencias bloqueadas.
- Composer instala sin ignorar requisitos de plataforma ni plugins de seguridad.
- No se editan archivos dentro de `vendor/`.
- XML `01`, `07` y `08` conserva referencia, moneda, impuestos, totales y firma.
- `total = taxable + igv` y sumas de líneas permanecen exactas.
- Aceptación real exige CDR código `0`, XML firmado, CDR y hashes verificables.
- Los tests live crean documentos nuevos; no reutilizan evidencia histórica.
- Ningún token, certificado, clave SOL o credencial se persiste en el repositorio.

## INVARIANTS

```yaml
invariants:
  - correlativos e idempotencia de 01 07 y 08 no cambian
  - factura y notas mantienen estados tributarios y de transporte separados
  - timeout y conciliacion no reenvian documentos
  - artefactos XML PDF CDR no se sobrescriben
  - tenant RUC entorno y referencias permanecen aislados
  - no se escriben dominios ERP fuera de facturacion
  - ninguna prueba simulada sustituye el E2E SUNAT beta
  - vendor no se versiona ni modifica manualmente
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact/services/greenter-adapter
composer validate --strict
composer show greenter/greenter | grep -E 'versions.*v5\.5\.0'
composer audit
vendor/bin/phpunit

cd /home/lucas/Proyectos/librefact
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest plugins/ventas/facturacion/tests -q
npm --prefix apps/web test -- --run credit-note debit-note
npm --prefix apps/web run build
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  tests/e2e/test_credit_note_full_flow.py \
  tests/e2e/test_debit_note_full_flow.py -q

# E2E real: debe crear factura nueva y notas nuevas; REQUIRE_LIVE=1 convierte
# cualquier credencial, serie o prerrequisito ausente en FAIL.
source /tmp/opencode/greenter-5-5-live.env
PYTHONPATH="$PWD:$PWD/vendor/systutor-core/src" \
  .venv/bin/python -m pytest \
  plugins/ventas/facturacion/tests/test_greenter_5_5_sunat_beta_e2e.py -q -s

git diff --check
test -z "$(git status --short -- services/greenter-adapter/vendor)"
```

La evidencia live registra sin secretos IDs, `01`, `07`, `08`, referencias,
CDR, estados y hashes. Si SUNAT acepta la factura pero una nota queda incierta,
se concilia sin reenviar.

## ROLLBACK

- Revertir `composer.json`, `composer.lock` y ajustes del adaptador al lockfile
  5.3 conocido.
- Reinstalar con `composer install`, sin borrar documentos ni artefactos.
- Los comprobantes emitidos durante validación se conservan por auditoría.
- No reutilizar correlativos consumidos durante la prueba.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0056-upgrade-greenter-5-5.md
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/phpunit.xml
    - services/greenter-adapter/src/**
    - services/greenter-adapter/tests/**
    - plugins/ventas/facturacion/tests/test_greenter_5_5_sunat_beta_e2e.py
    - tests/e2e/**
  prohibited:
    - services/greenter-adapter/vendor/**
    - plugins/stock/**
    - plugins/crm/**
    - plugins/commerce/**
    - plugins/pos/**
    - credenciales tokens certificados o secretos versionados
    - cambios destructivos de base de datos o artefactos fiscales
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - generacion XML firma transporte y errores Greenter
    - dependencias PHP del adaptador
    - factura 01 nota 07 y nota 08
  indirect:
    - almacenamiento y conciliacion de artefactos SUNAT
    - despliegue del servicio greenter-adapter
  must_not_affect:
    - correlativos idempotencia y documentos historicos
    - frontend y API publica
    - stock caja CRM contabilidad y entorno produccion
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0052-emit-credit-note-api-beta.md
    - A-SPECS/0055-emit-debit-note-sunat-beta.md
  must_compose_with:
    - emision de factura SUNAT beta
    - certificado firma transporte CDR y conciliacion
  systemic_invariants:
    - la actualizacion de dependencia no cambia contratos fiscales publicos
  composition_checks:
    - crear y aceptar 01 07 y 08 nuevos en SUNAT beta
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/
```

## Traceability

- Requirement: actualizar Greenter a 5.5 sin regresión y demostrar 01 07 08 en SUNAT beta
- owner: Lucas
- approver: Lucas
- Commit: pendiente
- Deployment: beta antes de producción
- Live evidence (SUNAT beta, 2026-12-02):
  - Factura `01 F001-13`: `ACCEPTED`, CDR `0`; XML SHA-256 `14e53594d61670fb8ea6069adfc4263900bb845175ae7f71313426f5c7eeca27`; CDR SHA-256 `991f554dee13c57706d43e975c855fe128ddd8c9639f04feeb478719497967a7`.
  - Nota de crédito `07 F001-5`, referencia `F001-13`: `ACCEPTED`, CDR `0`; XML SHA-256 `87076e59c508a624e811be740eb83e6f4a5baa2317258f980bff5c536f8ea8bf`; CDR SHA-256 `31ce40513ce0d37271c67127a536acc665726ec4d40b61884e49cfb22de94745`.
  - Factura `01 F001-14`: `ACCEPTED`, CDR `0`; XML SHA-256 `b11a7e8269f42f78e5fa841766f7002027f90a7f94a076b3e07a7df46cf106a4`; CDR SHA-256 `02a8addafbee1fc5938312952f8d0c4aff9bf2f21ef18dba40beb19ed0b95df1`.
  - Nota de débito `08 F001-5`, referencia `F001-14`: `ACCEPTED`, CDR `0`; XML SHA-256 `eb7e91a3b3a64484b2949630a015a63e4e51dd6b7af5d90eb6f25ac5c5af9d64`; CDR SHA-256 `9fb7c41f229cbebc59b2046bf2524954a8b55eb6c5ac5ad4154e1d3b521d9bfe`.
  - Evidencia verificada sin persistir secretos.

## Definition of Done

- [x] Greenter v5.5.0 instalado y lockfile revisado
- [x] Composer validate y audit pasan
- [x] PHPUnit completo pasa
- [x] Regresión backend frontend y E2E local pasa
- [x] Factura 01 nueva aceptada en SUNAT beta
- [x] Nota 07 nueva aceptada en SUNAT beta
- [x] Nota 08 nueva aceptada en SUNAT beta
- [x] CDR y hashes de los tres documentos verificados
- [x] Sin secretos ni vendor versionado
- [x] Invariantes y rollback preservados
