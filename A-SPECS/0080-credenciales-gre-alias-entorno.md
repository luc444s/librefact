# A.SPEC 0080 — Compartir credenciales GRE entre los alias legados de entorno

> `risk: normal` — Cambia la resolución de credenciales del adaptador GRE y toca
> material secreto. No altera el cifrado, los endpoints ni el entorno fiscal de
> facturas/SUNAT.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

En GRE, `BETA` es un alias legado de `NUBEFACT_SANDBOX` y `PRODUCTION` de
`SUNAT_PRODUCTION` (`GreEnvironment::normalize`). Sin embargo, las credenciales
se almacenan y resuelven por el nombre literal del entorno, sin alias:

- guardar en `BETA` produce `secrets/gre/<RUC>/BETA.json`;
- guardar en `NUBEFACT_SANDBOX` produce `.../NUBEFACT_SANDBOX.json`;
- `preflight` y `metadata` de `BETA` solo miran `BETA.json`.

Resultado observable: con credenciales cargadas únicamente bajo
`NUBEFACT_SANDBOX`, el preflight de `BETA` responde
`GRE_CREDENTIALS_NOT_FOUND`, aunque ambos nombres apuntan al mismo endpoint
`https://gre-test.nubefact.com/v1`. El emisor de token ya tolera el alias, pero
el preflight corta antes y la guía no se puede emitir.

## WHAT

La resolución de credenciales GRE trata los alias de entorno como una sola
entrada lógica:

1. `resolve`, `metadata`, `version` y `delete` consideran, en orden de
   precedencia, el nombre solicitado y su alias legado:
   - `BETA` ↔ `NUBEFACT_SANDBOX`
   - `PRODUCTION` ↔ `SUNAT_PRODUCTION`
2. Si existe el archivo del nombre solicitado, gana ese archivo; si no, se usa
   el archivo del alias.
3. `store` mantiene su ruta literal actual (no mueve archivos ni migra datos).
4. `delete` elimina ambas rutas del mismo grupo de alias.
5. `LOCAL_MOCK` no comparte entrada con ningún otro entorno.

## SCOPE

- `GreEnvironment`: exponer las claves de credenciales de un entorno (nombre
  solicitado + alias legado).
- `GreCredentialStore`: resolver/leer/versionar/borrar con fallback de alias.
- Tests PHPUnit de entorno y de almacén de credenciales GRE.

## OUT OF SCOPE

- Mover, renombrar o migrar archivos de credenciales existentes.
- Cambiar el cifrado, la clave maestra, los permisos o el formato del sobre.
- Cambiar el entorno fiscal de facturas/boletas ni `plugins/configuracion/**`.
- Compartir credenciales entre sandbox y producción, o entre RUC distintos.
- Cambiar endpoints, OAuth, preflight o la UI.

## CONTRACT

- `resolve(RUC, BETA)` devuelve las credenciales de `NUBEFACT_SANDBOX.json`
  cuando `BETA.json` no existe, y viceversa.
- `resolve(RUC, PRODUCTION)` devuelve las de `SUNAT_PRODUCTION.json` cuando
  `PRODUCTION.json` no existe, y viceversa.
- `metadata` reporta `configured=true` si cualquiera de las dos rutas del grupo
  existe, conservando `environment` igual al valor solicitado.
- `version` usa la ruta efectivamente resuelta (solicitada o alias) para que la
  caché de token rote con el archivo correcto.
- `delete(RUC, BETA)` elimina `BETA.json` y `NUBEFACT_SANDBOX.json`; devuelve
  `true` si eliminó al menos uno.
- `store` sigue escribiendo en el archivo del nombre solicitado.
- Un entorno sin alias (`LOCAL_MOCK`) se comporta exactamente como antes.

## INVARIANTS

```yaml
invariants:
  - El cifrado, la clave maestra y los permisos 0700/0600 no cambian.
  - Sandbox y producción nunca comparten credenciales ni endpoints.
  - La resolución sigue aislada por RUC; no hay fallback entre RUC distintos.
  - Un archivo explícito del entorno solicitado siempre gana sobre el alias.
  - La ausencia real de credenciales sigue fallando cerrado con GRE_CREDENTIALS_NOT_FOUND.
  - El entorno fiscal de facturas/boletas no se modifica.
  - No se serializan secretos en metadata, logs ni respuestas.
```

## VERIFICATION

```bash
cd services/greenter-adapter
vendor/bin/phpunit tests/GreEnvironmentTest.php tests/GreCredentialStoreTest.php
vendor/bin/phpunit tests
php -l src/Gre/GreEnvironment.php
php -l src/GreCredential/GreCredentialStore.php
```

Resultado esperado: las suites del adaptador GRE quedan verdes y los tests de
alias demuestran lectura cruzada BETA↔NUBEFACT_SANDBOX y
PRODUCTION↔SUNAT_PRODUCTION, con `delete` eliminando ambas rutas.

## ROLLBACK

- Revertir el commit restaura la resolución por nombre literal.
- No hay migración de datos: los archivos existentes no se mueven ni se
  reescriben. Las credenciales guardadas bajo un alias siguen disponibles para
  el código que consulta ese mismo nombre.
- Si se guardaron credenciales nuevas bajo `BETA` o `PRODUCTION` durante la
  vigencia del cambio, siguen siendo archivos válidos para la versión anterior.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0080-credenciales-gre-alias-entorno.md
    - A-SPECS/INDEX.md
    - services/greenter-adapter/src/Gre/GreEnvironment.php
    - services/greenter-adapter/src/GreCredential/GreCredentialStore.php
    - services/greenter-adapter/tests/GreEnvironmentTest.php
    - services/greenter-adapter/tests/GreCredentialStoreTest.php
  prohibited:
    - plugins/**
    - vendor/**
    - apps/**
    - secrets/**
    - services/greenter-adapter/src/Http/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [credenciales GRE, preflight GRE, caché de token GRE, configuración de credenciales]
  indirect: [emisión de guías de remisión, verificación de credenciales]
  must_not_affect: [facturas y boletas SUNAT, entorno fiscal tenant, aislamiento sandbox/producción, cifrado y permisos de secretos]
```

## Composition

```yaml
composition:
  requires_aspecs: [0058, 0059, 0065]
  must_compose_with: [gre, nubefact_compat]
  systemic_invariants: [credenciales por RUC/entorno, sandbox y producción aislados, secretos cifrados]
  composition_checks:
    - cd services/greenter-adapter && vendor/bin/phpunit tests
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de almacenamiento
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/Gre/GreEnvironment.php
    - services/greenter-adapter/src/GreCredential/GreCredentialStore.php
```

## Traceability

- Requirement: preflight de GRE en BETA debe usar las credenciales del sandbox de Nubefact aunque se hayan cargado bajo NUBEFACT_SANDBOX.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit:
- Deployment:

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
- [ ] Traceability established
