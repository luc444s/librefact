# Deterministic Python Splitter Specification

## Purpose

Build a deterministic refactoring tool that splits large Python files into smaller modules while preserving behavior, public API compatibility, framework metadata, and auditability.

Determinism rule:

```text
same source + same config + same splitter version = same plan + same output
```

## Non-Goals

- No business-logic refactors.
- No automatic semantic rewrites beyond moving symbols and generating imports/re-exports.
- No direct apply from source analysis without an explicit split plan.
- No best-effort partial application.

## Pipeline

```text
SOURCE
  -> AST + CST
  -> Symbol Table
  -> Dependency Graph
  -> External API Scan
  -> Side Effect Classification
  -> Framework Snapshot
  -> Split Plan
  -> Plan Validator
  -> Apply
  -> Post-validation
```

The tool has three strict phases:

```text
analyze/plan -> apply -> verify
```

`apply` must not recalculate placement decisions. It only executes a previously generated plan after checking that the source hash still matches.

## CLI Contract

```bash
split-py plan SOURCE.py --config split.yaml --out split-plan.json
split-py apply split-plan.json
split-py verify split-plan.json
```

Optional read-only commands:

```bash
split-py inspect SOURCE.py --config split.yaml
split-py snapshot SOURCE.py --config split.yaml --out snapshot.json
```

Disallowed:

```bash
split-py SOURCE.py --config split.yaml --apply
```

## Plan Artifact

`split-plan.json` is the only input accepted by `apply`.

Minimum shape:

```json
{
  "schema_version": 1,
  "splitter_version": "0.1.0",
  "source": "plugins/productos/backend/router.py",
  "source_hash": "sha256:...",
  "config_hash": "sha256:...",
  "targets": [
    {
      "path": "plugins/productos/backend/endpoints/products.py",
      "symbols": ["create_product", "update_product"],
      "imports": []
    }
  ],
  "moves": [
    {
      "symbol": "_run_mutation",
      "from": "plugins/productos/backend/router.py",
      "to": "plugins/productos/backend/common.py",
      "reason": "consumer_groups > 1"
    }
  ],
  "reexports": [
    {
      "symbol": "create_product",
      "from": "plugins.productos.backend.endpoints.products",
      "in": "plugins/productos/backend/router.py",
      "reason": "externally referenced public API"
    }
  ],
  "pinned": [
    {
      "node": "register_plugin(...) at line 42",
      "reason": "SIDE_EFFECT"
    }
  ],
  "snapshots": {
    "public_api_before": "public-api-before.json",
    "framework_before": "framework-before.json"
  }
}
```

`apply` must fail if `source_hash` or `config_hash` differs from the current files.

## Analysis Model

Use Python `ast` for semantic analysis:

- top-level imports
- constants
- functions
- classes
- decorators
- annotations
- defaults
- references via `Name` and resolvable `Attribute`
- side-effect candidates

Use `libcst` for transformations:

- preserve comments
- preserve formatting where possible
- move exact CST nodes
- generate stable import blocks

## Symbol Placement Rules

Each top-level symbol is assigned to one of:

- configured group
- shared module
- pinned origin
- compatibility re-export

Dependency hoisting is based on consumer groups, not raw reference count:

```text
consumer_groups(symbol) == 1 -> place with that consumer group
consumer_groups(symbol) > 1  -> place in common.py
```

Example:

```text
products.create_product -> _validate_product
products.update_product -> _validate_product
```

`_validate_product` remains in `products.py` because it has one consumer group.

```text
products.create_product -> _run_mutation
pricing.update_price    -> _run_mutation
```

`_run_mutation` moves to `common.py` because it has more than one consumer group.

## Public API Compatibility

Before planning moves, scan the repository for external references to the source module.

Examples:

```python
from plugins.productos.backend.router import create_product
import plugins.productos.backend.router as router
router.REQUIRE_PRODUCT_READ
```

If a moved public symbol is externally referenced, the source module must keep a compatibility re-export:

```python
from plugins.productos.backend.endpoints.products import create_product
```

Removing re-exports is a separate explicit change, never part of a split.

## Side Effects

Top-level side effects are classified as `SIDE_EFFECT` and pinned by default.

Examples:

```python
register_plugin(...)
event_bus.subscribe(...)
router.include_router(...)
foo = initialize_something()
```

The splitter may move a side effect only if config explicitly authorizes the exact node or pattern.

Default rule:

```text
SIDE_EFFECT -> PINNED
```

## Import Generation

Generated imports must be stable and minimal.

Order:

1. `from __future__ ...`
2. standard library
3. third-party
4. project imports
5. local relative imports

Within each group, sort lexicographically unless preserving an import's order is required for side-effect safety. Side-effect imports are pinned unless explicitly authorized.

## Framework Snapshots

For FastAPI modules, collect a normalized route snapshot before and after.

Minimum route fields:

```json
{
  "method": "GET",
  "path": "/products",
  "name": "list_products",
  "response_model": "ProductPageRead",
  "dependencies": ["require_permission:productos.read"]
}
```

The comparator must normalize unstable details and compare semantic route identity, not raw `repr()` values.

## Validation Gates

Required gates:

```text
Gate 0  external API scan
Gate 1  parse AST/CST
Gate 2  generate deterministic plan
Gate 3  validate plan
Gate 4  apply with source_hash and config_hash guard
Gate 5  py_compile all changed Python files
Gate 6  import smoke test
Gate 7  public API compatibility
Gate 8  FastAPI route equivalence when applicable
Gate 9  existing tests selected by config
Gate 10 idempotence
```

Any failed gate rejects the split.

## Idempotence

After applying a plan, running the planner again against the resulting files and same config must produce no effective changes.

Formal rule:

```text
split(split(source)) == split(source)
```

Operational check:

```text
0 moves
0 rewrites
0 diffs
```

If a second run changes output, the splitter is not deterministic enough.

## Failure Behavior

- Fail closed.
- Never partially apply a plan.
- If apply starts changing files, write through a temp workspace or maintain a rollback manifest.
- On validation failure after apply, report exact gate, artifacts, and rollback instructions.

## Configuration Principles

Config declares intent; the splitter computes closure.

Config should define:

- source file
- output modules
- grouping rules
- framework mode, such as `fastapi_router`
- authorized side-effect moves
- tests to run
- public API compatibility policy

Example:

```yaml
source: plugins/productos/backend/router.py
strategy: fastapi_router
outputs:
  products: plugins/productos/backend/endpoints/products.py
  categories: plugins/productos/backend/endpoints/categories.py
  pricing: plugins/productos/backend/endpoints/pricing.py
  common: plugins/productos/backend/common.py
groups:
  products:
    route_prefixes:
      - /products
  categories:
    route_prefixes:
      - /catalog
  pricing:
    route_prefixes:
      - /products/{product_id}/prices
      - /products/{product_id}/costs
side_effects:
  default: pinned
public_api:
  compatibility_reexports: true
validation:
  py_compile: true
  import_smoke: true
  fastapi_routes: true
  idempotence: true
```
