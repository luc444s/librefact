# A.SPEC 0076 — Aceptar payloads legacy en la API Nubefact (laxitud de series y campos)

> `risk: high` — Superficie pública fiscal, mapeo de series y semántica de
> idempotencia.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

Un sistema cliente con ~30 años de uso envía payloads que la API
Nubefact-compatible rechaza hoy:

- series de cualquier formato (`"985948954"`, `"n"`, `"-"`), no solo 4
  caracteres alfanuméricos;
- fechas ISO (`"2026-12-09T00:00:00"`) en lugar de `DD-MM-YYYY`;
- `cliente_tipo_de_documento` `"-"` o `""`, que provocan `ValueError` no
  controlado (`500`);
- booleanos vacíos (`""`), `null` en `items`, números como string con coma;
- claves extra que el contrato actual no contempla.

El resultado es que el cliente no puede migrar: cada request termina en `422`
o `500` aunque el comprobante sea fiscalmente válido. Se necesita una capa de
retrocompatibilidad que tolere la forma legacy sin debilitar el modo estricto
ni emitir series inválidas a SUNAT.

## WHAT

La API Nubefact-compatible incorpora un perfil de normalización
`legacy_permissive`, activable por integración, que:

1. acepta **cualquier serie externa no vacía** y la resuelve a una serie fiscal
   canónica de 4 caracteres;
2. conserva la serie externa original para identidad, auditoría y respuesta;
3. coacciona fechas, booleanos, números, tipos de documento e ítems según una
   tabla de reglas explícita;
4. mantiene la idempotencia por identidad externa (replay devuelve el resultado
   antes que `409`);
5. deja intacto el comportamiento `strict` actual (clientes nuevos).

## SCOPE

- Nuevo campo `compat_mode` (`strict` | `legacy_permissive`) en
  `NubefactIntegration`, con default `strict`.
- Nuevo módulo `plugins/nubefact_compat/backend/services/legacy.py` con las
  coerciones, sin duplicar reglas UBL/SUNAT.
- `contract.normalize(payload, profile=...)` acepta el perfil y aplica las
  reglas; `strict` conserva el comportamiento actual.
- Nuevo modelo y migración `nubefact_series_aliases`
  (`integration_id`, `document_type`, `legacy_series`, `canonical_series`,
  `is_default`).
- Resolución de serie en `order_bridge._series`:
  1. alias explícito;
  2. serie de 4 caracteres existente y activa;
  3. serie default activa del tenant para el tipo;
  4. error de configuración claro si no hay ninguna.
- Las columnas fiscales existentes (`varchar(4)`) no se ensanchan: la serie
  canónica es la que se emite y la externa queda en integración/auditoría.
- `mapper.to_adapter` usa siempre la serie canónica.
- Respuesta: se mantiene el contrato Nubefact; la serie externa puede incluirse
  en un campo de compatibilidad sin alterar `serie`/`numero` canónicos.
- Endpoint admin mínimo para listar/crear/eliminar alias de serie.
- Modo `dry_run` en la operación de emisión: normaliza, resuelve y responde sin
  abrir transporte fiscal.
- Auditoría del payload crudo y del mapeo aplicado.

## OUT OF SCOPE

- Cambiar `services/greenter-adapter/**` o relajar la validación UBL/SUNAT.
- Emitir una serie distinta a la canónica de 4 caracteres.
- Ensanchar columnas fiscales existentes.
- Retenciones/percepciones como documentos independientes.
- Reenvío automático de `UNKNOWN`.
- Activación por defecto: la integración legacy se activa explícitamente.

## CONTRACT

- Con `compat_mode=strict`, todo payload aceptado/rechazado hoy se comporta
  exactamente igual (códigos y mensajes).
- Con `compat_mode=legacy_permissive`:
  - una serie externa no vacía nunca produce `422` por formato/largo;
  - si hay alias, se emite con `canonical_series`; si no, con la default del
    tenant; si no hay default, error controlado de configuración;
  - el comprobante emitido tiene serie de 4 caracteres y pasa la validación del
    adapter;
  - fechas ISO/slashes/guiones se normalizan a `DD-MM-YYYY`;
  - `""`/`null`/`"0"`/`"1"`/`"S"`/`"N"` se coaccionan a booleano;
  - `""`/`null`/coma decimal se coaccionan a número;
  - `items` descarta elementos `null` o vacíos;
  - `cliente_tipo_de_documento` inválido se resuelve a `0`/`1` según el número.
- Identidad externa: `(tenant, ambiente, tipo, serie_externa, numero)`.
  - mismo contenido → devuelve el resultado persistido (`200`);
  - contenido distinto → `409` sin emitir.
- Un mismo `numero` en series externas distintas no colisiona.
- `next_number` de `cfg_document_series` avanza de forma monótona.
- `dry_run` no crea emisión fiscal ni llama a SUNAT.

## INVARIANTS

```yaml
invariants:
  - El modo strict produce exactamente las mismas respuestas que antes del cambio.
  - La serie enviada a SUNAT/UBL siempre tiene 4 caracteres y existe/configura.
  - Las columnas fiscales document_series/series permanecen varchar(4).
  - La identidad fiscal y el aislamiento por tenant no cambian.
  - Ningún token, pepper o credencial se serializa en claro.
  - UNKNOWN no dispara reemisión automática.
  - El payload crudo se audita sin exponer secretos.
```

## VERIFICATION

```bash
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q
.venv/bin/python -m pytest scripts/nubefact_tests -q
.venv/bin/python scripts/nubefact-legacy-replay.py --mode dry-run --expect-no-format-errors
# Regresión estricta: la suite anterior debe seguir verde sin tocar fixtures strict.
.venv/bin/python -m pytest plugins/nubefact_compat/tests -q -k strict
```

## ROLLBACK

- Desactivar `legacy_permissive` (volver a `strict`) restaura el comportamiento
  anterior sin migración de datos.
- El downgrade de la migración elimina únicamente `nubefact_series_aliases`;
  las emisiones fiscales subyacentes permanecen.
- Los alias son datos de configuración: se exportan antes del downgrade.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0076-nubefact-laxitud-legacy.md
    - A-SPECS/INDEX.md
    - plugins/nubefact_compat/**
    - scripts/nubefact-legacy-replay.py
    - scripts/nubefact_tests/**
  prohibited:
    - services/greenter-adapter/**
    - plugins/ventas/**
    - plugins/stock/**
    - plugins/commerce/**
    - vendor/systutor-core/src/systutor/kernel/**
```

## Blast Radius

```yaml
blast_radius:
  direct: [API pública Nubefact, normalización de payloads, resolución de serie, integración legacy]
  indirect: [dominio fiscal, Greenter, idempotencia, auditoría]
  must_not_affect: [comportamiento strict, validación UBL/SUNAT, columnas fiscales, aislamiento tenant, emisiones existentes]
```

## Composition

```yaml
composition:
  requires_aspecs: [0071, 0073]
  must_compose_with: [nubefact_compat, ventas.facturacion]
  systemic_invariants: [una sola cola fiscal, identidad fiscal única, serie SUNAT válida]
  composition_checks:
    - .venv/bin/python -m pytest plugins/nubefact_compat/tests -q
    - .venv/bin/python scripts/nubefact-legacy-replay.py --mode dry-run --expect-no-format-errors
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: una responsabilidad coherente por módulo de normalización
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - plugins/nubefact_compat/backend/services/legacy.py
    - plugins/nubefact_compat/backend/services/series.py
```

## Traceability

- Requirement: retrocompatibilidad con sistema legacy de ~30 años
- owner: agente implementador
- approver: Lucas (humano solicitante)
- Commit:
- Deployment:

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
