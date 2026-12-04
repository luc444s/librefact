from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from deterministics_tools import __version__

SCHEMA_VERSION = 1


class SplitPyError(RuntimeError):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="split-py")
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan_parser = subparsers.add_parser("plan", help="Generate a deterministic split plan")
    plan_parser.add_argument("source")
    plan_parser.add_argument("--config", required=True)
    plan_parser.add_argument("--out", required=True)

    apply_parser = subparsers.add_parser("apply", help="Validate and apply a split plan")
    apply_parser.add_argument("plan")

    verify_parser = subparsers.add_parser("verify", help="Verify a split plan")
    verify_parser.add_argument("plan")

    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            write_plan(Path(args.source), Path(args.config), Path(args.out))
        elif args.command == "apply":
            apply_plan(Path(args.plan))
        elif args.command == "verify":
            verify_plan(Path(args.plan))
        else:
            parser.error(f"unknown command: {args.command}")
    except SplitPyError as exc:
        parser.exit(1, f"split-py: error: {exc}\n")
    return 0


def write_plan(source_path: Path, config_path: Path, out_path: Path) -> dict[str, Any]:
    plan = build_plan(source_path, config_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(_stable_json(plan) + "\n", encoding="utf-8")
    return plan


def build_plan(source_path: Path, config_path: Path) -> dict[str, Any]:
    source_path = source_path.resolve()
    config_path = config_path.resolve()
    source_text = _read_text(source_path)
    config_text = _read_text(config_path)
    try:
        tree = ast.parse(source_text, filename=str(source_path))
    except SyntaxError as exc:
        raise SplitPyError(f"cannot parse source: {exc}") from exc

    config = _parse_config(config_text)
    symbols = _top_level_symbols(tree)
    moves = _planned_moves(symbols, config, source_path)
    targets = _planned_targets(moves, config)
    plan = {
        "schema_version": SCHEMA_VERSION,
        "splitter_version": __version__,
        "source": str(source_path),
        "source_hash": _sha256_text(source_text),
        "config": str(config_path),
        "config_hash": _sha256_text(config_text),
        "symbols": symbols,
        "targets": targets,
        "moves": moves,
        "reexports": [],
        "pinned": _pinned_side_effects(tree),
        "snapshots": {},
    }
    plan["_config"] = config
    return plan


def apply_plan(plan_path: Path) -> None:
    plan = _load_plan(plan_path)
    _validate_current_hashes(plan)
    if plan.get("moves"):
        _apply_fastapi_moves(plan)


def verify_plan(plan_path: Path) -> None:
    plan = _load_plan(plan_path)
    _validate_plan_schema(plan)
    _validate_current_hashes(plan)
    rebuilt = build_plan(Path(plan["source"]), Path(plan["config"]))
    if rebuilt != plan:
        raise SplitPyError("plan is not idempotent for current source/config")


def _top_level_symbols(tree: ast.Module) -> list[dict[str, Any]]:
    symbols: list[dict[str, Any]] = []
    for node in tree.body:
        symbol = _symbol_for_node(node)
        if symbol is not None:
            symbols.append(symbol)
    return symbols


def _symbol_for_node(node: ast.stmt) -> dict[str, Any] | None:
    if isinstance(node, ast.Import):
        return {
            "kind": "import",
            "name": _import_name(node),
            "line": node.lineno,
        }
    if isinstance(node, ast.ImportFrom):
        return {
            "kind": "import_from",
            "name": _import_from_name(node),
            "line": node.lineno,
        }
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        route = _fastapi_route(node)
        start_line = min([node.lineno, *(item.lineno for item in node.decorator_list)])
        return {
            "kind": "function",
            "name": node.name,
            "line": node.lineno,
            "block": {"start_line": start_line, "end_line": node.end_lineno or node.lineno},
            "decorators": [_expr_name(item) for item in node.decorator_list],
            "route": route,
        }
    if isinstance(node, ast.ClassDef):
        return {
            "kind": "class",
            "name": node.name,
            "line": node.lineno,
            "decorators": [_expr_name(item) for item in node.decorator_list],
        }
    if isinstance(node, ast.Assign):
        names = [_target_name(target) for target in node.targets]
        names = [name for name in names if name]
        if names:
            return {
                "kind": "assignment",
                "name": ",".join(sorted(names)),
                "line": node.lineno,
            }
    if isinstance(node, ast.AnnAssign):
        name = _target_name(node.target)
        if name:
            return {
                "kind": "assignment",
                "name": name,
                "line": node.lineno,
            }
    return None


def _fastapi_route(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, str] | None:
    for decorator in node.decorator_list:
        if not isinstance(decorator, ast.Call):
            continue
        if not isinstance(decorator.func, ast.Attribute):
            continue
        if _expr_name(decorator.func.value) != "router":
            continue
        method = decorator.func.attr.upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            continue
        if not decorator.args:
            continue
        path_arg = decorator.args[0]
        if not isinstance(path_arg, ast.Constant) or not isinstance(path_arg.value, str):
            continue
        return {"method": method, "path": path_arg.value}
    return None


def _planned_moves(
    symbols: list[dict[str, Any]],
    config: dict[str, Any],
    source_path: Path,
) -> list[dict[str, Any]]:
    moves: list[dict[str, Any]] = []
    outputs = config.get("outputs", {})
    for symbol in symbols:
        route = symbol.get("route")
        if not route:
            continue
        group = _group_for_route(route["path"], config)
        if group is None:
            continue
        target = outputs.get(group)
        if target is None:
            continue
        moves.append(
            {
                "symbol": symbol["name"],
                "from": str(source_path),
                "to": target,
                "group": group,
                "start_line": symbol["block"]["start_line"],
                "end_line": symbol["block"]["end_line"],
                "reason": f"fastapi route prefix match: {route['method']} {route['path']}",
            }
        )
    return moves


def _planned_targets(
    moves: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    by_target: dict[str, list[str]] = {}
    for move in moves:
        by_target.setdefault(move["to"], []).append(move["symbol"])
    return [
        {"path": path, "symbols": sorted(symbols), "imports": []}
        for path, symbols in sorted(by_target.items())
    ]


def _group_for_route(path: str, config: dict[str, Any]) -> str | None:
    matches: list[tuple[int, str]] = []
    groups = config.get("groups", {})
    for group_name, group in groups.items():
        for prefix in group.get("route_prefixes", []):
            if path == prefix or path.startswith(prefix.rstrip("/") + "/"):
                matches.append((len(prefix), group_name))
    if not matches:
        return None
    return max(matches)[1]


def _parse_config(config_text: str) -> dict[str, Any]:
    config: dict[str, Any] = {"outputs": {}, "groups": {}, "dedup": False}
    section: str | None = None
    current_group: str | None = None
    in_route_prefixes = False
    for raw_line in config_text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        if indent == 0 and line.endswith(":"):
            section = line[:-1]
            current_group = None
            in_route_prefixes = False
            continue
        if indent == 0 and ":" in line and not line.startswith("-"):
            key, value = line.split(":", 1)
            key = key.strip()
            value = value.strip().strip('"\'')
            if key == "dedup":
                config["dedup"] = value.lower() in ("true", "1", "yes")
            continue
        if section == "outputs" and indent == 2 and ":" in line:
            key, value = line.split(":", 1)
            config["outputs"][key.strip()] = value.strip().strip('"\'')
            continue
        if section == "groups" and indent == 2 and line.endswith(":"):
            current_group = line[:-1]
            config["groups"].setdefault(current_group, {"route_prefixes": []})
            in_route_prefixes = False
            continue
        if section == "groups" and current_group and indent == 4 and line == "route_prefixes:":
            in_route_prefixes = True
            continue
        if section == "groups" and current_group and in_route_prefixes and indent == 6 and line.startswith("- "):
            config["groups"][current_group]["route_prefixes"].append(line[2:].strip().strip('"\''))
            continue
    return config


def _apply_fastapi_moves(plan: dict[str, Any]) -> None:
    source_path = Path(plan["source"])
    source_text = _read_text(source_path)
    moves = sorted(plan["moves"], key=lambda item: (item["start_line"], item["symbol"]))
    if not moves:
        return
    _FastApiSplit(source_path, source_text, plan, moves).run()


class _FastApiSplit:
    def __init__(
        self,
        source_path: Path,
        source_text: str,
        plan: dict[str, Any],
        moves: list[dict[str, Any]],
    ) -> None:
        self.source_path = source_path
        self.source_lines = source_text.splitlines()
        self.plan = plan
        self.moves = moves
        self.tree = ast.parse(source_text, filename=str(source_path))
        self.imports: dict[str, dict[str, Any]] = {}
        self.defs: dict[str, dict[str, Any]] = {}
        self.needed: dict[str, set[str]] = {}
        self.targets: dict[str, str] = {move["group"]: move["to"] for move in moves}
        first_target = self.targets[self._group_order()[0]]
        self.endpoints_pkg = _dotted_dir(first_target)
        self.shared_pkg = f"{self.endpoints_pkg}._shared"
        self._collect_symbols()
        self._compute_needed()

    def _collect_symbols(self) -> None:
        for node in self.tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    bound = alias.asname or alias.name.split(".")[0]
                    self.imports[bound] = {
                        "kind": "import",
                        "node": node,
                        "alias": alias,
                        "module": None,
                        "level": 0,
                    }
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    bound = alias.asname or alias.name
                    self.imports[bound] = {
                        "kind": "import_from",
                        "node": node,
                        "alias": alias,
                        "module": node.module,
                        "level": node.level,
                    }
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "route" if _fastapi_route(node) is not None else "func"
                self.defs[node.name] = {
                    "kind": kind,
                    "node": node,
                    "refs": _referenced_names(node),
                }
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for name in _defined_names(node):
                    self.defs[name] = {
                        "kind": "assign",
                        "node": node,
                        "refs": _referenced_names(node),
                    }

    def _compute_needed(self) -> None:
        for move in self.moves:
            record = self.defs.get(move["symbol"])
            if record is None:
                continue
            for ref in record["refs"]:
                if self._provided(ref):
                    self._add(ref, {move["group"]})
        for name, record in self.defs.items():
            if record["kind"] in ("func", "assign") and not name.startswith("_"):
                self._add(name, set(self._group_order()))
        queue = list(self.needed)
        while queue:
            name = queue.pop()
            record = self.defs.get(name)
            if record is None:
                continue
            for ref in record["refs"]:
                if self._provided(ref) and self._add(ref, self.needed[name]):
                    queue.append(ref)

    def _provided(self, name: str) -> bool:
        return name in self.imports or name in self.defs

    def _group_order(self) -> list[str]:
        first: dict[str, int] = {}
        for move in self.moves:
            first[move["group"]] = min(first.get(move["group"], move["start_line"]), move["start_line"])
        return sorted(first, key=lambda group: first[group])

    def _def_order(self) -> list[str]:
        return list(self.defs)

    def _add(self, name: str, groups: set[str]) -> bool:
        current = self.needed.get(name, set())
        merged = current | groups
        if merged != current:
            self.needed[name] = merged
            return True
        return False

    def _home(self, name: str) -> str | None:
        groups = self.needed.get(name)
        if not groups:
            return None
        if len(groups) > 1:
            return "_shared"
        return next(iter(groups))

    def run(self) -> None:
        self._write_shared()
        for group in self._group_order():
            self._write_group(group)
        self._write_orchestrator()

    def _block(self, node: ast.AST) -> str:
        start = min([node.lineno, *(item.lineno for item in getattr(node, "decorator_list", []))])
        end = node.end_lineno or node.lineno
        return "\n".join(self.source_lines[start - 1 : end]).rstrip()

    def _shared_provided_names(self) -> list[str]:
        return sorted(name for name in self.needed if self._home(name) == "_shared")

    def _public_shared_defs(self) -> list[str]:
        return [
            name
            for name in self._def_order()
            if name in self.defs and self._home(name) == "_shared" and not name.startswith("_")
        ]

    def _shared_import_source_names(self) -> list[str]:
        return sorted(
            name
            for name in self.imports
            if self._home(name) == "_shared"
        )

    def _shared_entry(self, name: str) -> dict[str, Any]:
        return {
            "kind": "import_from",
            "module": self.shared_pkg,
            "level": 0,
            "alias": ast.alias(name=name, asname=None),
        }

    def _write_shared(self) -> None:
        shared_defs = [
            name
            for name in self._def_order()
            if name in self.defs and self._home(name) == "_shared"
        ]
        entries = [self.imports[name] for name in self._shared_import_source_names()]
        lines: list[str] = ["from __future__ import annotations", ""]
        lines.extend(_render_import_entries(entries))
        lines.extend(["", "", f"__all__ = {_format_list(self._shared_provided_names())}", "", ""])
        blocks = [(self.defs[name]["kind"], self._block(self.defs[name]["node"])) for name in shared_defs]
        lines.extend(_join_blocks(blocks))
        target_path = _resolve_target_path(self.source_path, self.targets[self._group_order()[0]]).parent / "_shared.py"
        _write_module(target_path, lines)

    def _write_group(self, group: str) -> None:
        group_defs = [
            name
            for name in self._def_order()
            if name in self.defs and self._home(name) == group
        ]
        route_names = [move["symbol"] for move in self.moves if move["group"] == group]
        required: set[str] = set(group_defs)
        for name in group_defs + route_names:
            required |= self.defs[name]["refs"]
        shared_imports = sorted(name for name in required if self._home(name) == "_shared")
        direct_imports = sorted(
            name for name in required if name in self.imports and self._home(name) == group
        )
        entries = [self._shared_entry(name) for name in shared_imports]
        entries.extend(self.imports[name] for name in direct_imports)

        lines: list[str] = ["from __future__ import annotations", ""]
        lines.extend(_render_import_entries(entries))
        lines.extend(["", ""])
        blocks = [(self.defs[name]["kind"], self._block(self.defs[name]["node"])) for name in group_defs]
        blocks += [(self.defs[name]["kind"], self._block(self.defs[name]["node"])) for name in route_names]
        lines.extend(_join_blocks(blocks))
        target_path = _resolve_target_path(self.source_path, self.targets[group])
        _write_module(target_path, lines)

    def _write_orchestrator(self) -> None:
        groups = self._group_order()
        public = self._public_shared_defs()
        entries = [
            {
                "kind": "import_from",
                "module": self.endpoints_pkg,
                "level": 0,
                "alias": ast.alias(name=group, asname=None),
            }
            for group in groups
        ]
        entries.extend(self._shared_entry(name) for name in public)
        lines: list[str] = ["from __future__ import annotations", ""]
        lines.extend(_render_import_entries(entries))
        lines.extend(["", f"__all__ = {_format_list(sorted([*groups, *public]))}"])
        endpoint_dir = _resolve_target_path(self.source_path, self.targets[groups[0]]).parent
        endpoint_dir.mkdir(parents=True, exist_ok=True)
        init_file = endpoint_dir / "__init__.py"
        if not init_file.exists():
            init_file.write_text("", encoding="utf-8")
        _write_module(self.source_path, lines)


def _join_blocks(blocks: list[tuple[str, str]]) -> list[str]:
    lines: list[str] = []
    for index, (kind, text) in enumerate(blocks):
        if index:
            previous = blocks[index - 1][0]
            blank = 2 if "route" in (kind, previous) or "func" in (kind, previous) else 1
            lines.extend([""] * blank)
        lines.append(text)
    return lines


def _format_list(names: list[str]) -> str:
    if not names:
        return "[]"
    ordered = sorted(names, key=_name_sort_key)
    entries = "\n".join(f'    "{name}",' for name in ordered)
    return f"[\n{entries}\n]"


def _name_sort_key(name: str) -> tuple[int, str]:
    stripped = name.lstrip("_")
    if stripped.isupper():
        return (0, name)
    if stripped[:1].isupper():
        return (1, name)
    return (2, name)


_FIRST_PARTY_ROOTS = {"plugins", "apps", "services"}


def _section_for(module: str) -> int:
    root = module.split(".")[0]
    if root in sys.stdlib_module_names:
        return 1
    if root in _FIRST_PARTY_ROOTS:
        return 3
    return 2


def _render_import_entries(entries: list[dict[str, Any]]) -> list[str]:
    plain: dict[tuple[int, str], list[ast.alias]] = {}
    froms: dict[tuple[int, str, int], list[ast.alias]] = {}
    for entry in entries:
        alias = entry["alias"]
        if entry["kind"] == "import":
            module = alias.name
            if module.split(".")[0] == "__future__":
                continue
            plain.setdefault((_section_for(module), module), []).append(alias)
            continue
        module = entry["module"] or ""
        if module == "__future__":
            continue
        froms.setdefault((_section_for(module), module, entry["level"]), []).append(alias)

    items: list[tuple[int, str, str, list[ast.alias], int]] = []
    for (section, module), aliases in plain.items():
        items.append((section, module, "import", aliases, 0))
    for (section, module, level), aliases in froms.items():
        items.append((section, module, "from", aliases, level))
    items.sort(key=lambda item: (item[0], item[1]))

    lines: list[str] = []
    previous_section: int | None = None
    for section, module, kind, aliases, level in items:
        if previous_section is not None and section != previous_section:
            lines.append("")
        previous_section = section
        unique = _dedupe_aliases(aliases)
        if kind == "import":
            for alias in unique:
                spec = alias.name + (f" as {alias.asname}" if alias.asname else "")
                lines.append(f"import {spec}")
            continue
        prefix = "." * level
        mod = f"{prefix}{module}" if module else prefix
        specs = [alias.name + (f" as {alias.asname}" if alias.asname else "") for alias in unique]
        if len(specs) == 1:
            lines.append(f"from {mod} import {specs[0]}")
        else:
            lines.append(f"from {mod} import (")
            lines.extend(f"    {spec}," for spec in specs)
            lines.append(")")
    return lines


def _dedupe_aliases(aliases: list[ast.alias]) -> list[ast.alias]:
    seen: set[tuple[str, str | None]] = set()
    unique: list[ast.alias] = []
    for alias in aliases:
        key = (alias.name, alias.asname)
        if key in seen:
            continue
        seen.add(key)
        unique.append(alias)
    return sorted(unique, key=lambda item: _name_sort_key(item.asname or item.name))


def _referenced_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
    return names


def _defined_names(node: ast.Assign | ast.AnnAssign) -> list[str]:
    if isinstance(node, ast.Assign):
        names: list[str] = []
        for target in node.targets:
            names.extend(_target_names(target))
        return names
    return _target_names(node.target)


def _target_names(node: ast.expr) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        names: list[str] = []
        for item in node.elts:
            names.extend(_target_names(item))
        return names
    return []


def _dotted_dir(target: str) -> str:
    parts = Path(target).parent.parts
    return ".".join(parts)


def _write_module(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _resolve_target_path(source_path: Path, target: str) -> Path:
    target_path = Path(target)
    if target_path.is_absolute():
        return target_path
    for index, part in enumerate(target_path.parts):
        if part == "backend":
            return source_path.parents[1].joinpath(*target_path.parts[index:])
    return source_path.parent / target_path


def _module_name_for_target(target: str) -> str:
    return Path(target).stem


def _pinned_side_effects(tree: ast.Module) -> list[dict[str, Any]]:
    pinned: list[dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            pinned.append(
                {
                    "node": f"{_expr_name(node.value.func)}(...) at line {node.lineno}",
                    "reason": "SIDE_EFFECT",
                }
            )
    return pinned


def _validate_plan_schema(plan: dict[str, Any]) -> None:
    required = {
        "schema_version",
        "splitter_version",
        "source",
        "source_hash",
        "config",
        "config_hash",
        "symbols",
        "targets",
        "moves",
        "reexports",
        "pinned",
        "snapshots",
    }
    missing = sorted(required - plan.keys())
    if missing:
        raise SplitPyError(f"plan missing required keys: {', '.join(missing)}")
    if plan["schema_version"] != SCHEMA_VERSION:
        raise SplitPyError(f"unsupported schema_version: {plan['schema_version']}")


def _validate_current_hashes(plan: dict[str, Any]) -> None:
    source_text = _read_text(Path(plan["source"]))
    config_text = _read_text(Path(plan["config"]))
    if _sha256_text(source_text) != plan["source_hash"]:
        raise SplitPyError("source_hash mismatch")
    if _sha256_text(config_text) != plan["config_hash"]:
        raise SplitPyError("config_hash mismatch")


def _load_plan(plan_path: Path) -> dict[str, Any]:
    try:
        plan = json.loads(_read_text(plan_path))
    except json.JSONDecodeError as exc:
        raise SplitPyError(f"invalid plan JSON: {exc}") from exc
    if not isinstance(plan, dict):
        raise SplitPyError("plan must be a JSON object")
    return plan


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SplitPyError(f"cannot read {path}: {exc}") from exc


def _stable_json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True)


def _sha256_text(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _import_name(node: ast.Import) -> str:
    return ",".join(alias.asname or alias.name for alias in node.names)


def _import_from_name(node: ast.ImportFrom) -> str:
    module = "." * node.level + (node.module or "")
    names = ",".join(alias.asname or alias.name for alias in node.names)
    return f"{module}:{names}"


def _target_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, (ast.Tuple, ast.List)):
        names = [_target_name(item) for item in node.elts]
        names = [name for name in names if name]
        return ",".join(names) if names else None
    return None


def _expr_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_expr_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return _expr_name(node.func)
    try:
        return ast.unparse(node)
    except Exception:
        return node.__class__.__name__


if __name__ == "__main__":
    raise SystemExit(main())
