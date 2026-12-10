from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from plugins.nubefact_compat.backend.models import NubefactIntegration, NubefactToken


class AuthenticationError(ValueError):
    pass


def _pepper() -> str:
    value = os.environ.get("NUBEFACT_TOKEN_PEPPER", "")
    if not value:
        raise RuntimeError("NUBEFACT_TOKEN_PEPPER no está configurado")
    return value


def _hash(token: str) -> str:
    return hashlib.sha256(f"{_pepper()}:{token}".encode()).hexdigest()


def parse_authorization(value: str | None) -> str:
    raw = (value or "").strip()
    if not raw:
        raise AuthenticationError(
            "No se recibió el encabezado Authorization. Configure la aplicación "
            "para enviarlo como: Authorization: Token token=\"SU_TOKEN\""
        )
    if raw.lower().startswith("bearer "):
        raise AuthenticationError(
            "Formato Bearer no compatible con Nubefact. Envíe: "
            "Authorization: Token token=\"SU_TOKEN\""
        )
    # Nubefact documenta `Token token="..."`, pero integraciones antiguas
    # suelen enviar `Token ...` o `Token token=...`. Aceptamos esas variantes
    # en el borde y seguimos verificando exactamente el mismo hash del token.
    token_match = re.fullmatch(
        r"(?i)Token\s+(?:token\s*=\s*)?(?:\"([^\"]+)\"|([^\s\"]+))",
        raw,
    )
    if token_match:
        raw = token_match.group(1) or token_match.group(2)
    elif raw.lower().startswith("token"):
        raise AuthenticationError(
            "El encabezado Authorization comienza con Token, pero no contiene "
            "una credencial válida. Formatos admitidos: Token token=\"SU_TOKEN\", "
            "Token token=SU_TOKEN o Token SU_TOKEN"
        )
    if not raw:
        raise AuthenticationError(
            "El token de Authorization está vacío. El formato esperado es: "
            "Authorization: Token token=\"SU_TOKEN\""
        )
    if any(char.isspace() for char in raw):
        raise AuthenticationError(
            "El token de Authorization contiene espacios o saltos de línea. "
            "Envíe únicamente el token o use: Token token=\"SU_TOKEN\""
        )
    return raw


def issue(db: Session, integration: NubefactIntegration, *, label: str | None = None) -> tuple[NubefactToken, str]:
    selector = secrets.token_hex(6)
    secret = secrets.token_urlsafe(32)
    plaintext = f"{selector}.{secret}"
    record = NubefactToken(integration_id=integration.id, selector=selector, token_hash=_hash(plaintext), label=label)
    db.add(record)
    db.flush()
    return record, plaintext


def authenticate(db: Session, *, integration_uuid: str, authorization: str | None) -> tuple[NubefactIntegration, NubefactToken]:
    plaintext = parse_authorization(authorization)
    selector = plaintext.split(".", 1)[0]
    integration = db.scalar(select(NubefactIntegration).where(NubefactIntegration.id == integration_uuid, NubefactIntegration.enabled.is_(True)))
    if integration is None:
        raise AuthenticationError("Ruta o token inválido")
    token = db.scalar(select(NubefactToken).where(NubefactToken.integration_id == integration.id, NubefactToken.selector == selector, NubefactToken.revoked_at.is_(None)))
    if token is None or not hmac.compare_digest(token.token_hash, _hash(plaintext)):
        raise AuthenticationError("Ruta o token inválido")
    token.last_used_at = datetime.now(UTC)
    return integration, token
