#!/usr/bin/env python3
"""Generate the deployment secrets that must exist before the first boot.

The running app never writes secrets. This script is an explicit one-time
bootstrap step: it creates .env from .env.example when needed and fills only
the missing/placeholder secret values. Existing secrets are never overwritten.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV = ROOT / ".env"
DEFAULT_EXAMPLE = ROOT / ".env.example"

SECRET_GENERATORS = {
    "SYSTUTOR_JWT_SECRET_KEY": lambda: _b64(48),
    "LIBREFACT_FISCAL_WORKER_TOKEN": lambda: _b64(32),
    "NUBEFACT_TOKEN_PEPPER": lambda: _b64(32),
    "LIBREFACT_GRE_SECRET_KEY": lambda: _b64(32),
}
ENV_LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
PLACEHOLDER_PREFIXES = (
    "change-me",
    "librefact-local-fiscal-worker",
    "your-",
    "replace-me",
    "<",
)


def _b64(size: int) -> str:
    return base64.b64encode(secrets.token_bytes(size)).decode("ascii")


def _is_placeholder(value: str | None) -> bool:
    if value is None:
        return True
    normalized = value.strip().strip('"').strip("'")
    if not normalized:
        return True
    return normalized.lower().startswith(PLACEHOLDER_PREFIXES)


def _parse_values(lines: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in lines:
        match = ENV_LINE.match(line)
        if match:
            values[match.group(1)] = match.group(2).strip()
    return values


def _set_value(lines: list[str], key: str, value: str) -> list[str]:
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    result: list[str] = []
    replaced = False
    for line in lines:
        if pattern.match(line):
            if not replaced:
                result.append(f"{key}={value}")
                replaced = True
            continue
        result.append(line)
    if not replaced:
        result.append(f"{key}={value}")
    return result


def _write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _read_or_seed(env_path: Path, example_path: Path) -> list[str]:
    if env_path.exists():
        return env_path.read_text(encoding="utf-8").splitlines()
    if example_path.exists():
        return example_path.read_text(encoding="utf-8").splitlines()
    return []


def _missing_secrets(values: dict[str, str]) -> list[str]:
    return [key for key in SECRET_GENERATORS if _is_placeholder(values.get(key))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=str(DEFAULT_ENV))
    parser.add_argument("--example", default=str(DEFAULT_EXAMPLE))
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate that every deployment secret is present without writing files.",
    )
    args = parser.parse_args()

    env_path = Path(args.env_file)
    example_path = Path(args.example)
    os.umask(0o077)

    if args.check:
        if not env_path.exists():
            print(
                f"[bootstrap] {env_path} no existe. Ejecuta: python3 scripts/bootstrap-env.py",
                file=sys.stderr,
            )
            return 1
        lines = env_path.read_text(encoding="utf-8").splitlines()
        missing = _missing_secrets(_parse_values(lines))
        if missing:
            print(
                "[bootstrap] faltan secretos o siguen en placeholder: "
                + ", ".join(missing),
                file=sys.stderr,
            )
            return 1
        print(f"[bootstrap] OK: {env_path} contiene los secretos requeridos.")
        return 0

    lock_path = env_path.parent / f".{env_path.name}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        lines = _read_or_seed(env_path, example_path)
        values = _parse_values(lines)
        generated: list[str] = []

        for key, generator in SECRET_GENERATORS.items():
            environment_value = os.getenv(key)
            if not _is_placeholder(environment_value):
                value = environment_value.strip()
            elif not _is_placeholder(values.get(key)):
                continue
            else:
                value = generator()
            lines = _set_value(lines, key, value)
            generated.append(key)

        if lines and lines[-1] != "":
            lines.append("")
        _write_private(env_path, "\n".join(lines))

        if generated:
            print(f"[bootstrap] secretos asegurados en {env_path}: {', '.join(generated)}")
        else:
            print(f"[bootstrap] sin cambios: {env_path} ya tiene los secretos requeridos.")

        final_values = _parse_values(lines)
        remaining = _missing_secrets(final_values)
        if remaining:
            print(
                "[bootstrap] ERROR: no se pudieron generar: " + ", ".join(remaining),
                file=sys.stderr,
            )
            return 1

        placeholders = [
            key
            for key in ("POSTGRES_PASSWORD", "SYSTUTOR_SEED_ADMIN_PASSWORD")
            if key in final_values and _is_placeholder(final_values.get(key))
        ]
        if placeholders:
            print(
                "[bootstrap] Revisa antes de producción: " + ", ".join(placeholders),
                file=sys.stderr,
            )
        return 0
    finally:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        finally:
            lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
