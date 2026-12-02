from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path

from plugins.gre.backend.models import GreDocument

ROOT = Path(__file__).resolve().parents[4] / "storage" / "sunat" / "gre"
DIRECTORY_MODE = 0o700
FILE_MODE = 0o600
SUFFIXES = {"xml": "xml", "zip": "zip", "cdr": "zip"}


def _folder(document: GreDocument) -> Path:
    return (
        ROOT
        / document.issuer_ruc
        / document.environment
        / document.document_type
        / f"{document.series}-{document.number}"
    )


def _filename(document: GreDocument, kind: str) -> str:
    suffix = SUFFIXES[kind]
    base = f"{document.issuer_ruc}-{document.document_type}-{document.series}-{document.number}"
    if kind == "cdr":
        return f"R-{base}.{suffix}"
    return f"{base}.{suffix}"


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=DIRECTORY_MODE)
    root = ROOT.resolve()
    for directory in [path.parent, *path.parent.parents]:
        if directory.resolve() == root or root in directory.resolve().parents:
            os.chmod(directory, DIRECTORY_MODE)
    temporary = path.parent / f".tmp-{os.urandom(8).hex()}"
    try:
        with open(temporary, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, FILE_MODE)
        os.replace(temporary, path)
        os.chmod(path, FILE_MODE)
    finally:
        if temporary.exists():
            temporary.unlink()


def store(document: GreDocument, kind: str, encoded: str) -> tuple[str, str]:
    if kind not in SUFFIXES:
        raise ValueError("Tipo de artefacto GRE no soportado")
    raw = base64.b64decode(encoded, validate=True)
    path = _folder(document) / _filename(document, kind)
    _atomic_write(path, raw)
    return str(path), hashlib.sha256(raw).hexdigest()


def store_bytes(document: GreDocument, kind: str, raw: bytes) -> tuple[str, str]:
    if kind not in SUFFIXES:
        raise ValueError("Tipo de artefacto GRE no soportado")
    path = _folder(document) / _filename(document, kind)
    _atomic_write(path, raw)
    return str(path), hashlib.sha256(raw).hexdigest()


def read(document: GreDocument, kind: str) -> tuple[str, str, bytes] | None:
    if kind not in SUFFIXES:
        return None
    attribute = {"xml": "xml_path", "zip": "zip_path", "cdr": "cdr_path"}[kind]
    relative = getattr(document, attribute)
    if not relative:
        return None
    root = ROOT.resolve()
    path = Path(relative).resolve()
    if root != path and root not in path.parents:
        return None
    if not path.is_file():
        return None
    mime = "application/xml" if kind == "xml" else "application/zip"
    return path.name, mime, path.read_bytes()
