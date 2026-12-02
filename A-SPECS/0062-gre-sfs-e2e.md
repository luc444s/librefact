# A.SPEC 0062 — Demostrar GRE 31 aceptada por SFS 2.6 headless

> `risk: high` — cambia el criterio de cierre fiscal y ejecuta un validador
> oficial externo. `approver: usuario humano solicitante`.

## WHY

La GRE Transportista `31` tiene evidencia XSD, contractual y sandbox, pero
`SFS_VALIDATED` sigue pendiente. SFS 2.6 ya arranca headless con Java 8 y expone
SOAP, pero una carga HTTP 200 no demuestra validación: el documento debe
atravesar importación, preprocesado, XSD y XSL y terminar aceptado por SFS.

## WHAT

Ejecutar y dejar reproducible el E2E de una GRE `31` generada por el adaptador,
desde XML previo a la firma SFS hasta un estado aceptado por SFS 2.6, conservando
logs, resultado de bandeja, hashes y artefactos sin secretos. Actualizar la
matriz para cerrar `SFS_VALIDATED` únicamente si esa evidencia existe.

## SCOPE

- Corregir el flujo headless de prueba (nombre `RUC-31-V###-N`, carga y
  procesamiento sin carrera con el scanner).
- Usar el SFS instalado en `/tmp/opencode/sfs` con Java 8 y sus validadores
  oficiales sin modificar el JAR, XSD ni XSL.
- Crear un runner reproducible en `docs/gre/evidence/` que genere una identidad
  única, prepare el XML/ZIP admitido, invoque SFS y consulte el estado final.
- Probar al menos una GRE `31` positiva y una negativa deliberada.
- Guardar evidencia sanitizada con identidad, timestamps, estado, mensaje,
  SHA-256 y versión SFS; nunca certificado, claves ni credenciales.
- Actualizar A.SPEC 0061, auditoría, README, matriz e índice según el resultado.

## OUT OF SCOPE

- Producción SUNAT, credenciales reales o emisión ficticia oficial.
- Baja, contingencia, GRE por evento y UI.
- Modificar `facturadorApp-2.6.jar`, su base original o reglas oficiales.
- Declarar aceptación por HTTP 200, estado `07`, XSD local o sandbox Nubefact.

## CONTRACT

Precondiciones: SFS 2.6 saludable en puertos 9000/18081, Java 8 y fixtures 31.

Postcondiciones: el positivo alcanza el estado SFS de XML generado/validado sin
observación de error y existe artefacto verificable; el negativo alcanza estado
de error con regla/código esperado. Solo entonces `SFS_VALIDATED=✅`.

## INVARIANTS

```yaml
invariants:
  - no se modifica ni redistribuye el binario SFS ni sus reglas oficiales
  - SUNAT producción permanece deshabilitado y no recibe tráfico
  - fixtures y evidencia no contienen secretos ni identidades productivas
  - evidencia XSD contractual y sandbox existente permanece intacta
  - HTTP 200 o estado 07 no se consideran aceptación SFS
```

## VERIFICATION

```bash
cd /home/lucas/Proyectos/librefact
python3 docs/gre/evidence/run_sfs_e2e.py --sfs-dir /tmp/opencode/sfs
python3 docs/gre/evidence/verify_sfs_evidence.py
python3 docs/gre/evidence/validate_contract.py
python3 docs/gre/evidence/check_rule_traceability.py
git diff --check -- A-SPECS/0062-gre-sfs-e2e.md A-SPECS/0061-gre-transportista-31.md A-SPECS/INDEX.md docs/gre
```

## ROLLBACK

Eliminar runner/evidencia 0062 y restaurar `SFS_VALIDATED` a pendiente. No
borrar ni alterar la evidencia previa de 0061.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0062-gre-sfs-e2e.md
    - A-SPECS/0061-gre-transportista-31.md
    - A-SPECS/INDEX.md
    - docs/gre/**
  prohibited:
    - services/greenter-adapter/vendor/**
    - plugins/**
    - apps/**
    - facturadorApp-2.6.jar
```

## Blast Radius

```yaml
blast_radius:
  direct: [evidencia GRE, cierre SFS]
  indirect: [criterio de preparación productiva GRE 31]
  must_not_affect: [emisión 09, sandbox Nubefact, producción SUNAT, ERP]
```

## Composition

```yaml
composition:
  requires_aspecs: [0059, 0061]
  must_compose_with: [0061]
  systemic_invariants: [producción deshabilitada, secretos no versionados]
  composition_checks: [validate_contract.py, check_rule_traceability.py]
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: runner reproducible separado de verificación de evidencia
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations: [docs/gre/evidence]
```

## Traceability

- Requirement: E2E 0062 completo con SFS 2.6 aceptando GRE 31.
- owner: agente implementador
- approver: usuario humano solicitante
- Commit: pendiente
- Deployment: evidencia local headless; sin producción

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

## Resultado de ejecución

SFS 2.6 importó y procesó ambos casos con su XSD/XSL oficial. El positivo
`20123456789-31-V001-217072` terminó en `02`, sin observación; sus SHA-256 son
`d62c276f88a742465d1355fdcbd62262f829cebbd93cdf4386c3a9184d8cd488`
(XML) y `e0c1886cdd9a7c536e409190383085857b7fc7cedc39bc17b4d36e382d5bfb6d`
(ZIP). El negativo `20123456789-31-V001-217073` terminó en `06` con código
esperado `1051` por `DespatchAdviceTypeCode=99`; sus SHA-256 son
`473c7f66717804bc0e8dcd78946ada87dbd567e072301b2eaf8c41017c332a17`
(XML) y `5bf37fbb3f9a6c7f12197606724383bd0af076de4b1a8cd6416d12d6ca0eb254`
(ZIP). El JAR SFS usado tiene SHA-256
`a05a1e68f26e3ac02afff9f7de70302581bf51ca805cc71b7608b79257341e5b`.
La evidencia sanitizada está en `docs/gre/evidence/sfs-e2e-evidence.json`, no
contiene secretos ni tráfico de producción, y cierra `SFS_VALIDATED`. El commit
permanece pendiente.
