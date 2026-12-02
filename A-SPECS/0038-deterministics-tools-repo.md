# A.SPEC 0038 — Create deterministics tools repo

> `risk: low` — Cambio estructural acotado a un workspace nuevo bajo `ADD/`.

## WHY

Se necesita un espacio aislado para desarrollar herramientas deterministicas, empezando por el splitter verificable de archivos Python.

## WHAT

Crear `ADD/deterministics-tools` como repositorio Git interno inicializado, sin implementar aun la herramienta.

## SCOPE

- Crear la carpeta `ADD/deterministics-tools`.
- Inicializar Git dentro de esa carpeta.
- Agregar un README minimo que declare el proposito del workspace.

## OUT OF SCOPE

- Implementar el splitter Python.
- Integrar el repo interno como submodulo remoto.
- Publicar el repo interno.

## CONTRACT

Precondicion: `ADD/` existe.
Postcondicion: `ADD/deterministics-tools/.git` existe y el repo interno tiene un README inicial.

## INVARIANTS

```yaml
invariants:
  - No modificar codigo runtime de librefact.
  - No tocar submodulos existentes.
  - No crear remoto para el repo interno.
```

## VERIFICATION

- `git -C ADD/deterministics-tools status --short --branch` debe funcionar.
- `git status --short --branch` del repo padre debe mostrar solo la A.SPEC nueva y el repo embebido nuevo.

Resultados:

- `git init` inicializo `ADD/deterministics-tools/.git`.
- `git -C ADD/deterministics-tools commit -m "Initial deterministics tools workspace"` creo commit interno `941253c`.
- `git -C ADD/deterministics-tools status --short --branch` reporta `## master`.

## ROLLBACK

Eliminar `A-SPECS/0038-deterministics-tools-repo.md` y `ADD/deterministics-tools/` si se decide no mantener el workspace.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0038-deterministics-tools-repo.md
    - ADD/deterministics-tools
  prohibited:
    - apps
    - plugins
    - services
    - vendor
```

## Blast Radius

```yaml
blast_radius:
  direct:
    - ADD/deterministics-tools
  indirect: []
  must_not_affect:
    - runtime de librefact
    - submodulos existentes
```

## Composition

```yaml
composition:
  requires_aspecs: []
  must_compose_with: []
  systemic_invariants: []
  composition_checks: []
```

## Structural Constraints

```yaml
structural_constraints:
  primary_rule: crear workspace aislado para herramientas deterministicas
  entrypoints_must_stay_thin: true
  review_threshold_lines: 400
  extraction_threshold_lines: 600
  preferred_new_logic_locations:
    - ADD/deterministics-tools
```

## Traceability

- Requirement: Crear una nueva carpeta en ADD llamada deterministics tools, con git init, para hacer ahi el cambio.
- owner: lucas
- approver: lucas
- Commit: ADD 512613e; ADD/deterministics-tools 941253c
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
