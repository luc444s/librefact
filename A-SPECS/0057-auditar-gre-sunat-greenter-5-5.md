# A.SPEC 0057 — Auditar compatibilidad GRE SUNAT con Greenter 5.5

> `risk: normal` — añade evidencia normativa y pruebas contractuales locales sin
> cambiar runtime, dependencias, base de datos, credenciales ni transmitir a SUNAT.

## WHY

GRE-001 exige implementar GRE Remitente `09` y GRE Transportista `31` conforme
a las reglas vigentes, incluidas las modificaciones posteriores a la RS
123-2022/SUNAT. El repositorio fija Greenter v5.5.0, pero todavía no existe una
matriz trazable entre requisitos SUNAT, modelos/builders/API de esa versión y
las brechas que deberán cerrar los siguientes cortes. Implementar persistencia o
API antes de fijar esa frontera puede consolidar un contrato fiscal incorrecto.

## WHAT

Establecer una auditoría versionada, reproducible y falsable que documente la
base normativa GRE vigente al 2 de diciembre de 2026 y demuestre mediante tests
locales qué primitivas de XML, firma conceptual y transporte REST ofrece
exactamente Greenter v5.5.0 para `09` y `31`. La auditoría debe clasificar cada
capacidad como `SUPPORTED`, `PARTIAL` o `UNSUPPORTED` y concluir explícitamente
si cada tipo documental está listo o no para implementación productiva.

## SCOPE

- Crear `docs/gre/gre-001-normative-matrix.md` con fuentes oficiales, fecha de
  vigencia, requisito, aplicabilidad `09`/`31`, XPath o superficie REST, soporte
  Greenter v5.5.0 y acción posterior.
- Cubrir como mínimo: identidad y series, partes, motivo/modalidad, fechas,
  partida/llegada y ubigeos, peso/bultos, vehículos, conductores, bienes,
  múltiples documentos relacionados, indicadores especiales, XML UBL 2.1,
  firma, ZIP/hash SHA-256, OAuth2, ticket, estado `98/99/0`, CDR, QR, baja,
  contingencia y GRE por evento.
- Citar únicamente URLs oficiales SUNAT para afirmaciones normativas y señalar
  fecha de consulta. Fuentes Greenter pueden apuntar al tag `v5.5.0`.
- Crear fixtures locales mínimos y sin secretos para GRE `09` serie `T001` y
  GRE `31` serie `V001`.
- Añadir un test PHPUnit focalizado que pruebe por API pública de Greenter:
  `Despatch`, `DespatchBuilder`, estructura UBL 2.1 disponible, nombre de
  documento, clases REST `ApiFactory`/`GreSender`, hash SHA-256 y semántica de
  ticket/consulta sin hacer red.
- Para `31`, distinguir entre “el modelo acepta `tipoDoc=31` y genera XML” y
  “el XML cumple íntegramente las reglas SUNAT de GRE Transportista”. La primera
  no puede presentarse como prueba de la segunda.
- Registrar brechas concretas de v5.5.0, incluyendo ausencia de una prueba/XSD
  oficial local o de campos específicos, sin inventar soporte.

## OUT OF SCOPE

- Implementar dominio, migraciones, API pública, UI o configuración GRE.
- Actualizar, parchear o reemplazar Greenter v5.5.0.
- Implementar mapper productivo, firma, PDF, QR, OAuth2 o caché de tokens.
- Descargar o versionar secretos, certificados, tokens o credenciales.
- Llamar a SUNAT beta o producción.
- Declarar conformidad contractual `09` o `31` sin XSD/reglas oficiales
  verificadas; esta A.SPEC solo audita capacidades y brechas.
- Modificar facturas `01`, boletas `03`, notas `07/08` o ventas.

## CONTRACT

Precondiciones:

- `composer.lock` fija `greenter/greenter v5.5.0`.
- Las dependencias instaladas permiten ejecutar PHPUnit localmente.

Postcondiciones:

- Existe una matriz normativa fechada, con enlaces oficiales y clasificación
  de soporte para cada superficie fiscal requerida por GRE-001.
- Una prueba automatizada demuestra sin red las primitivas reales disponibles
  en Greenter v5.5.0 y diferencia capacidad estructural de conformidad SUNAT.
- El informe concluye separadamente para `09` y `31`: `READY`,
  `READY_WITH_GAPS` o `BLOCKED`, con una razón verificable.
- Ningún archivo de runtime ni dependencia cambia.

## INVARIANTS

```yaml
invariants:
  - composer.json y composer.lock conservan Greenter v5.5.0 sin cambios
  - ninguna prueba realiza conexiones HTTP ni invoca SUNAT
  - facturas 01 boletas 03 y notas 07 08 conservan todo su comportamiento
  - no se crean ni modifican datos persistentes correlativos o artefactos fiscales
  - no se versionan credenciales certificados tokens secretos ni vendor
  - toda afirmacion normativa tiene fuente oficial y toda limitacion Greenter tiene evidencia local o del tag v5.5.0
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact/services/greenter-adapter
composer show greenter/greenter | grep -E 'versions.*v5\.5\.0'
vendor/bin/phpunit tests/GreDespatchCapabilityAuditTest.php

cd /home/lucas/Proyectos/librefact
.venv/bin/python - <<'PY'
from pathlib import Path
p = Path('docs/gre/gre-001-normative-matrix.md')
text = p.read_text()
required = ['RS 000123-2022/SUNAT', 'RS 240-2024/SUNAT',
            'RS 000108-2026/SUNAT', '09', '31', 'T001', 'V001',
            'SUPPORTED', 'PARTIAL', 'UNSUPPORTED', 'READY',
            'api-cpe.sunat.gob.pe', 'OAuth2', 'SHA-256', '98', '99',
            'GRE por evento']
missing = [item for item in required if item not in text]
assert not missing, missing
assert text.count('https://cpe.sunat.gob.pe/') >= 3
PY
git diff --check -- A-SPECS/0057-auditar-gre-sunat-greenter-5-5.md docs/gre services/greenter-adapter/tests/GreDespatchCapabilityAuditTest.php services/greenter-adapter/tests/fixtures/gre_*.json
test -z "$(git status --short -- services/greenter-adapter/composer.json services/greenter-adapter/composer.lock services/greenter-adapter/src plugins apps sql)"
```

## ROLLBACK

Eliminar únicamente la matriz, fixtures y test añadidos por esta A.SPEC. No hay
migración, llamada externa, correlativo consumido ni artefacto fiscal que
compensar. La A.SPEC permanece como historial aun si se revierte su implementación.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0057-auditar-gre-sunat-greenter-5-5.md
    - docs/gre/gre-001-normative-matrix.md
    - services/greenter-adapter/tests/GreDespatchCapabilityAuditTest.php
    - services/greenter-adapter/tests/fixtures/gre_remitente_minimal.json
    - services/greenter-adapter/tests/fixtures/gre_transportista_minimal.json
  prohibited:
    - services/greenter-adapter/src/**
    - services/greenter-adapter/composer.json
    - services/greenter-adapter/composer.lock
    - services/greenter-adapter/vendor/**
    - plugins/**
    - apps/**
    - sql/**
    - storage/**
    - secrets/**
    - llamadas HTTP o SUNAT live
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - documentacion de contrato GRE
    - pruebas contractuales locales del adaptador
  indirect:
    - decisiones de diseño de siguientes A.SPEC GRE-001
  must_not_affect:
    - runtime fiscal existente y dependencias PHP
    - base de datos correlativos y artefactos fiscales
    - ventas stock CRM commerce frontend y SUNAT
```

## Composition

```yaml
composition:
  requires_aspecs:
    - A-SPECS/0056-upgrade-greenter-5-5.md
  must_compose_with:
    - futuros cortes de seguridad dominio XML transporte API UI y E2E de GRE-001
  systemic_invariants:
    - ninguna A.SPEC posterior puede atribuir a Greenter soporte superior al demostrado aqui sin nueva evidencia
  composition_checks:
    - la matriz identifica una accion posterior para cada capacidad PARTIAL o UNSUPPORTED
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: one coherent responsibility and one main reason to change
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/tests/GreDespatchCapabilityAuditTest.php
    - docs/gre/gre-001-normative-matrix.md
```

## Traceability

- Requirement: GRE-001 §5 y §14 — revisar SUNAT vigente e identificar soporte real de Greenter antes de implementar
- owner: OpenCode main thread
- approver: Lucas
- Commit: pendiente
- Deployment: no aplica; evidencia local previa a implementación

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

## Actualización 0061 — 2026-12-02

Se reabrió la investigación de `31` con las fuentes oficiales que faltaban en
esta auditoría:

- XLSX de reglas de validación GRE vigente al 2026-11-06;
- XSL `ValidaExprRegGreTransportista-2.0.1.xsl`;
- XSD `UBL-DespatchAdvice-2.1.xsd` y XSD comunes OASIS UBL 2.1;
- Anexo 123-2022/SUNAT.

Evidencia, hashes y scripts: `docs/gre/evidence/`.
Matriz contractual: `docs/gre/evidence/gre-031-contract-matrix.md`.
Auditoría de salida real de Greenter: `docs/gre/gre-031-greenter-audit.md`.

Resultados:

- 278 reglas de transportista extraídas; 63 grupos de campo.
- El XML 31 maximal generado por Greenter 5.5.0 y firmado valida contra el XSD
  oficial.
- `STRUCTURAL_READY`: sí.
- `CONTRACT_VALIDATED`: no. Falta el remitente obligatorio
  (`DespatchParty`, campos 16/17) y quedan gaps condicionales en anotación (51),
  subcontratador (60/61) y pagador del flete (62/63).
- `BETA_VALIDATED` y `PRODUCTION_VALIDATED`: no.

La conclusión de 0057 sigue siendo válida en lo esencial: `31` no está listo
para producción. La diferencia es que el bloqueo ya no es por falta de
documentación, sino por gaps técnicos concretos y verificables.
