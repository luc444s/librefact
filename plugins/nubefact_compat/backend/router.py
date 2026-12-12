from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import (
    get_current_tenant_context,
    require_permission,
)

from plugins.configuracion.backend.fiscal_environment import resolve_fiscal_environment
from plugins.gre.backend.errors import GreError
from plugins.nubefact_compat.backend.models import (
    NubefactAudit,
    NubefactExternalIdentity,
    NubefactIntegration,
    NubefactRateWindow,
    NubefactSeriesAlias,
    NubefactToken,
)
from plugins.nubefact_compat.backend.services import auth, orchestrator
from plugins.nubefact_compat.backend.services.contract import ContractError, normalize

public_router = APIRouter(tags=["nubefact-compatibility"])
admin_router = APIRouter(prefix="/credentials", tags=["nubefact-compatibility-admin"])
_SECRET_KEYS = {"authorization", "token", "password", "secret", "pepper"}


def _audit_value(value):
    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if any(secret in key.lower() for secret in _SECRET_KEYS)
                else _audit_value(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_audit_value(item) for item in value]
    return value


def _rate_limit(db: Session, integration: NubefactIntegration) -> None:
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    row = db.scalar(select(NubefactRateWindow).where(NubefactRateWindow.integration_id == integration.id, NubefactRateWindow.window_start == now).with_for_update())
    if row is None:
        row = NubefactRateWindow(integration_id=integration.id, window_start=now, request_count=0)
        db.add(row); db.flush()
    if row.request_count >= integration.rate_limit_per_minute:
        raise HTTPException(429, {"errors": "Límite de solicitudes excedido"})
    row.request_count += 1


@public_router.post("/api/v1/{integration_uuid}")
def nubefact(integration_uuid: str, request: Request, payload: dict, authorization: str | None = Header(default=None), db: Session = Depends(get_db_session)):
    try:
        integration, token = auth.authenticate(db, integration_uuid=integration_uuid, authorization=authorization)
        canonical_environment = resolve_fiscal_environment(db, str(integration.tenant_id))
        integration.environment = canonical_environment
        supplied_environment = str(payload.get("environment") or payload.get("entorno") or canonical_environment).upper()
        if supplied_environment != canonical_environment:
            raise ContractError("El entorno solicitado contradice Configuración")
        _rate_limit(db, integration)
        data = normalize(payload, profile=integration.compat_mode)
        result = orchestrator.execute(db, integration, data)
        db.add(NubefactAudit(
            integration_id=integration.id,
            token_id=token.id,
            action=data["operacion"],
            outcome="OK",
            detail_json=json.dumps({
                "request_id": request.headers.get("x-request-id"),
                "raw_payload": _audit_value(payload),
                "mapping": {
                    "compat_mode": integration.compat_mode,
                    "external_series": data.get("_external_series"),
                    "canonical_series": data.get("serie"),
                    "external_number": data.get("_external_number"),
                    "canonical_number": data.get("numero"),
                    "dry_run": bool(data.get("dry_run")),
                },
            }, ensure_ascii=False),
        ))
        db.commit()
        return result
    except auth.AuthenticationError as exc:
        db.rollback(); return JSONResponse(status_code=401, content={"errors": str(exc)})
    except orchestrator.CompatibilityConflict as exc:
        db.rollback(); return JSONResponse(status_code=409, content={"errors": str(exc)})
    except LookupError as exc:
        db.rollback(); return JSONResponse(status_code=404, content={"errors": str(exc)})
    except ContractError as exc:
        db.rollback(); return JSONResponse(status_code=422, content={"errors": str(exc)})
    except ValueError as exc:
        # Errores de preparación/configuración deben conservar el contrato
        # Nubefact (`errors`) y nunca escapar como una página HTTP 500 opaca.
        db.rollback(); return JSONResponse(status_code=422, content={"errors": str(exc)})
    except GreError as exc:
        # Ningún fallo de dominio GRE debe escapar como 500: el cliente legacy
        # solo entiende el contrato `errors` de Nubefact.
        db.rollback(); return JSONResponse(status_code=422, content={"errors": str(exc)})
    except HTTPException as exc:
        db.rollback()
        content = exc.detail if isinstance(exc.detail, dict) else {"errors": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=content)


class CredentialCreate(BaseModel):
    issuer_ruc: str = Field(pattern=r"^[0-9]{11}$")
    environment: str | None = Field(default=None, pattern=r"^(BETA|PRODUCTION)$")
    label: str | None = Field(default=None, max_length=100)
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10000)
    compat_mode: str = Field(default="legacy_permissive", pattern=r"^(strict|legacy_permissive)$")


@admin_router.get("", dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def read_credentials(
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    page_size = 3
    integration = db.scalar(
        select(NubefactIntegration).where(
            NubefactIntegration.tenant_id == tenant.current_tenant_id
        )
    )
    if integration is None:
        return {
            "configured": False,
            "integration": None,
            "tokens": [],
            "pagination": {"page": 1, "page_size": page_size, "total": 0, "total_pages": 1},
        }
    integration.environment = resolve_fiscal_environment(db, tenant.current_tenant_id)
    total = db.scalar(
        select(func.count())
        .select_from(NubefactToken)
        .where(NubefactToken.integration_id == integration.id)
    ) or 0
    total_pages = max(1, (total + page_size - 1) // page_size)
    effective_page = min(page, total_pages)
    tokens = list(
        db.scalars(
            select(NubefactToken)
            .where(NubefactToken.integration_id == integration.id)
            .order_by(NubefactToken.created_at.desc())
            .limit(page_size)
            .offset((effective_page - 1) * page_size)
        )
    )
    return {
        "configured": True,
        "integration": {
            "integration_uuid": integration.id,
            "issuer_ruc": integration.issuer_ruc,
            "environment": integration.environment,
            "enabled": integration.enabled,
            "rate_limit_per_minute": integration.rate_limit_per_minute,
            "compat_mode": integration.compat_mode,
            "created_at": integration.created_at,
        },
        "tokens": [
            {
                "token_id": token.id,
                "label": token.label,
                "selector": token.selector,
                "created_at": token.created_at,
                "last_used_at": token.last_used_at,
                "revoked_at": token.revoked_at,
            }
            for token in tokens
        ],
        "pagination": {
            "page": effective_page,
            "page_size": page_size,
            "total": total,
            "total_pages": total_pages,
        },
    }


@admin_router.post("", dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def create_credential(payload: CredentialCreate, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    environment = resolve_fiscal_environment(db, tenant.current_tenant_id)
    if payload.environment is not None and payload.environment != environment:
        raise HTTPException(409, "El entorno solicitado contradice Configuración")
    integration = db.scalar(select(NubefactIntegration).where(NubefactIntegration.tenant_id == tenant.current_tenant_id))
    if integration is None:
        integration = NubefactIntegration(tenant_id=tenant.current_tenant_id, issuer_ruc=payload.issuer_ruc, environment=environment, rate_limit_per_minute=payload.rate_limit_per_minute, compat_mode=payload.compat_mode)
        db.add(integration); db.flush()
    else:
        integration.environment = environment
        integration.compat_mode = payload.compat_mode
    token, plaintext = auth.issue(db, integration, label=payload.label)
    db.add(NubefactAudit(integration_id=integration.id, token_id=token.id, action="TOKEN_CREATED", outcome="OK"))
    db.commit()
    return {"integration_uuid": integration.id, "token": plaintext, "token_id": token.id}


@admin_router.delete("", status_code=204, dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def delete_integration(db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    integration = db.scalar(
        select(NubefactIntegration).where(
            NubefactIntegration.tenant_id == tenant.current_tenant_id
        )
    )
    if integration is None:
        return None

    token_ids = select(NubefactToken.id).where(
        NubefactToken.integration_id == integration.id
    )
    db.execute(delete(NubefactAudit).where(NubefactAudit.integration_id == integration.id))
    db.execute(delete(NubefactExternalIdentity).where(NubefactExternalIdentity.integration_id == integration.id))
    db.execute(delete(NubefactSeriesAlias).where(NubefactSeriesAlias.integration_id == integration.id))
    db.execute(delete(NubefactRateWindow).where(NubefactRateWindow.integration_id == integration.id))
    db.execute(delete(NubefactToken).where(NubefactToken.id.in_(token_ids)))
    db.delete(integration)
    db.commit()
    return None


class SeriesAliasCreate(BaseModel):
    document_type: str = Field(pattern=r"^(FACTURA|BOLETA|NOTA_CREDITO|NOTA_DEBITO|09|31)$")
    legacy_series: str = Field(min_length=1, max_length=255)
    canonical_series: str = Field(min_length=4, max_length=4)
    is_default: bool = False


def _tenant_integration(db: Session, tenant_id: str) -> NubefactIntegration:
    integration = db.scalar(select(NubefactIntegration).where(NubefactIntegration.tenant_id == tenant_id))
    if integration is None:
        raise HTTPException(404, "Integración Nubefact no configurada")
    return integration


@admin_router.get("/series-aliases", dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def list_series_aliases(db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    integration = _tenant_integration(db, tenant.current_tenant_id)
    rows = db.scalars(select(NubefactSeriesAlias).where(
        NubefactSeriesAlias.integration_id == integration.id
    ).order_by(NubefactSeriesAlias.document_type, NubefactSeriesAlias.legacy_series))
    return [{
        "id": row.id,
        "document_type": row.document_type,
        "legacy_series": row.legacy_series,
        "canonical_series": row.canonical_series,
        "is_default": row.is_default,
    } for row in rows]


@admin_router.post("/series-aliases", status_code=201, dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def create_series_alias(payload: SeriesAliasCreate, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    from plugins.nubefact_compat.backend.services import series

    integration = _tenant_integration(db, tenant.current_tenant_id)
    canonical = payload.canonical_series.upper()
    if series._configured(db, integration, document_type=payload.document_type, series=canonical) is None:
        raise HTTPException(409, "La serie canónica debe existir y estar activa")
    existing = db.scalar(select(NubefactSeriesAlias).where(
        NubefactSeriesAlias.integration_id == integration.id,
        NubefactSeriesAlias.document_type == payload.document_type,
        NubefactSeriesAlias.legacy_series == payload.legacy_series,
    ))
    if existing is not None:
        raise HTTPException(409, "El alias ya existe")
    row = NubefactSeriesAlias(
        integration_id=integration.id,
        document_type=payload.document_type,
        legacy_series=payload.legacy_series,
        canonical_series=canonical,
        is_default=payload.is_default,
    )
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "document_type": row.document_type, "legacy_series": row.legacy_series,
            "canonical_series": row.canonical_series, "is_default": row.is_default}


@admin_router.delete("/series-aliases/{alias_id}", status_code=204, dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def delete_series_alias(alias_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    integration = _tenant_integration(db, tenant.current_tenant_id)
    row = db.scalar(select(NubefactSeriesAlias).where(
        NubefactSeriesAlias.id == alias_id,
        NubefactSeriesAlias.integration_id == integration.id,
    ))
    if row is None:
        raise HTTPException(404, "Alias no encontrado")
    db.delete(row); db.commit()
    return None


@admin_router.delete("/{token_id}", dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def revoke_credential(token_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    token = db.scalar(select(NubefactToken).join(NubefactIntegration).where(NubefactToken.id == token_id, NubefactIntegration.tenant_id == tenant.current_tenant_id))
    if token is None: raise HTTPException(404, "Token no encontrado")
    token.revoked_at = datetime.now(UTC); db.commit()
    return {"revoked": True}
