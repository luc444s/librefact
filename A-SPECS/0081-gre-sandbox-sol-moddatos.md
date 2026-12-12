# A.SPEC 0081 — Usar las credenciales SOL del sandbox GRE de Nubefact

> `risk: normal` — Cambia la identidad SOL usada para obtener tokens OAuth2 en
> el entorno sandbox. No toca producción, cifrado, endpoints ni credenciales
> almacenadas.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

El servicio de pruebas oficial de GRE (`https://gre-test.nubefact.com/v1`)
autentica con credenciales OAuth2 públicas y **exige** que el `username` sea
`{numRucEmisor}MODDATOS` y el `password` sea `MODDATOS`, para cualquier RUC
emisor (ver `docs/gre/servidor-pruebas-gre-api-rest.md`).

Hoy `GreTokenProvider` usa siempre el `sol_user`/`sol_password` reales del
`CertificateStore`. Al emitir una guía desde el sandbox con el RUC del tenant,
la petición de token se rechaza y el documento queda en
`TRANSPORT_ERROR` con `INVALID_GRE_CREDENTIALS`. La evidencia del intento
`T001-6` confirma ese código.

## WHAT

En el entorno `NUBEFACT_SANDBOX` (incluido su alias `BETA`), la obtención y
verificación de tokens GRE usan la identidad SOL de pruebas:

- `sol_user = MODDATOS`
- `sol_password = MODDATOS`

El `username` OAuth2 sigue siendo `RUC + sol_user`, por lo que se envía
`{numRucEmisor}MODDATOS`. En `SUNAT_PRODUCTION` (y su alias `PRODUCTION`) se
mantienen las credenciales SOL reales del tenant. `LOCAL_MOCK` no autentica.

## SCOPE

- `GreTokenProvider`: resolver el material SOL considerando el entorno.
- Tests del proveedor de tokens: verifican la identidad usada en sandbox y en
  producción.

## OUT OF SCOPE

- Cambiar `client_id`/`client_secret` o su almacenamiento.
- Cambiar endpoints, scopes OAuth2, caché, locks o single-flight.
- Cambiar el preflight, el transporte o la firma XML.
- Cambiar credenciales SOL reales almacenadas en el certificado.
- Cambiar `SUNAT_PRODUCTION`, `PRODUCTION` o `LOCAL_MOCK`.
- Cambiar `docs/gre/servidor-pruebas-gre-api-rest.md` (documento fuente).

## CONTRACT

- `token(tenant, ruc, 'NUBEFACT_SANDBOX')` y `token(..., 'BETA')` invocan al
  fetcher con `solUser = 'MODDATOS'` y `solPassword = 'MODDATOS'`.
- `token(tenant, ruc, 'SUNAT_PRODUCTION')` y `token(..., 'PRODUCTION')` invocan
  al fetcher con el `sol_user`/`sol_password` resueltos del certificado.
- `verify(...)` usa la misma regla que `token(...)`.
- El `username` final lo compone el fetcher como `ruc . solUser`; no cambia.
- La identidad de caché de token no cambia.
- `LOCAL_MOCK` conserva su fallo cerrado actual.

## INVARIANTS

```yaml
invariants:
  - Producción y sandbox no comparten identidad SOL.
  - Las credenciales SOL reales del tenant no se sobrescriben ni se leen en sandbox.
  - No se serializan tokens, client_secret, sol_user ni sol_password en logs o respuestas.
  - La clave e identidad de caché de tokens permanecen estables.
  - LOCAL_MOCK sigue rechazando autenticación real.
  - No cambian endpoints OAuth2 ni el scope.
```

## VERIFICATION

```bash
cd services/greenter-adapter
vendor/bin/phpunit tests/GreTokenProviderTest.php
vendor/bin/phpunit tests
php -l src/GreAuth/GreTokenProvider.php
```

Resultado esperado: la suite completa del adaptador queda verde y los tests
demuestran `MODDATOS/MODDATOS` en sandbox y credenciales reales en producción.

## ROLLBACK

- Revertir el commit restaura el uso de credenciales SOL reales en todos los
  entornos.
- No hay migración de datos ni cambios en credenciales almacenadas.
- Los tokens de sandbox en caché siguen siendo utilizables hasta expirar.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0081-gre-sandbox-sol-moddatos.md
    - A-SPECS/INDEX.md
    - services/greenter-adapter/src/GreAuth/GreTokenProvider.php
    - services/greenter-adapter/tests/GreTokenProviderTest.php
  prohibited:
    - plugins/**
    - vendor/**
    - apps/**
    - secrets/**
    - services/greenter-adapter/src/Http/**
    - services/greenter-adapter/src/GreAuth/SunatTokenFetcher.php
    - docs/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [tokens OAuth2 GRE, verificación de credenciales GRE, emisión sandbox]
  indirect: [emisión de guías en BETA, caché de tokens]
  must_not_affect: [emisión SUNAT producción, credenciales SOL almacenadas, cifrado, preflight, endpoints]
```

## Composition

```yaml
composition:
  requires_aspecs: [0058, 0065, 0080]
  must_compose_with: [gre, nubefact_compat]
  systemic_invariants: [sandbox y producción aislados, credenciales no expuestas, token cache estable]
  composition_checks:
    - cd services/greenter-adapter && vendor/bin/phpunit tests
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de autenticación
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - services/greenter-adapter/src/GreAuth/GreTokenProvider.php
```

## Traceability

- Requirement: emitir GRE al sandbox de Nubefact con el RUC del tenant usando las credenciales SOL públicas del documento oficial.
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit: `918df13`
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
- [x] Traceability established
