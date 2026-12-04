from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission

from plugins.nubefact_compat.backend.models import NubefactAudit, NubefactIntegration, NubefactRateWindow, NubefactRequest, NubefactToken
from plugins.nubefact_compat.backend.services import auth, orchestrator
from plugins.nubefact_compat.backend.services.contract import ContractError, normalize

public_router = APIRouter(tags=["nubefact-compatibility"])
admin_router = APIRouter(prefix="/credentials", tags=["nubefact-compatibility-admin"])
documents_router = APIRouter(prefix="/documents", tags=["nubefact-compatibility-documents"])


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
        _rate_limit(db, integration)
        data = normalize(payload)
        result = orchestrator.execute(db, integration, data)
        db.add(NubefactAudit(integration_id=integration.id, token_id=token.id, action=data["operacion"], outcome="OK", detail_json=json.dumps({"request_id": request.headers.get("x-request-id")})))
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
    except HTTPException as exc:
        db.rollback()
        content = exc.detail if isinstance(exc.detail, dict) else {"errors": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=content)


class CredentialCreate(BaseModel):
    issuer_ruc: str = Field(pattern=r"^[0-9]{11}$")
    environment: str = Field(default="BETA", pattern=r"^(BETA|PRODUCTION)$")
    label: str | None = Field(default=None, max_length=100)
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10000)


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
    integration = db.scalar(select(NubefactIntegration).where(NubefactIntegration.tenant_id == tenant.current_tenant_id))
    if integration is None:
        integration = NubefactIntegration(tenant_id=tenant.current_tenant_id, issuer_ruc=payload.issuer_ruc, environment=payload.environment, rate_limit_per_minute=payload.rate_limit_per_minute)
        db.add(integration); db.flush()
    token, plaintext = auth.issue(db, integration, label=payload.label)
    db.add(NubefactAudit(integration_id=integration.id, token_id=token.id, action="TOKEN_CREATED", outcome="OK"))
    db.commit()
    return {"integration_uuid": integration.id, "token": plaintext, "token_id": token.id}


@admin_router.delete("/{token_id}", dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def revoke_credential(token_id: str, db: Session = Depends(get_db_session), tenant=Depends(get_current_tenant_context)):
    token = db.scalar(select(NubefactToken).join(NubefactIntegration).where(NubefactToken.id == token_id, NubefactIntegration.tenant_id == tenant.current_tenant_id))
    if token is None: raise HTTPException(404, "Token no encontrado")
    token.revoked_at = datetime.now(UTC); db.commit()
    return {"revoked": True}


@documents_router.get("", dependencies=[Depends(require_permission("nubefact_compat.credentials.manage"))])
def list_documents(
    db: Session = Depends(get_db_session),
    tenant=Depends(get_current_tenant_context),
):
    rows = db.scalars(
        select(NubefactRequest)
        .where(
            NubefactRequest.tenant_id == tenant.current_tenant_id,
            NubefactRequest.sunat_type.in_(("01", "03", "07", "08")),
        )
        .order_by(NubefactRequest.updated_at.desc())
        .limit(200)
    )
    documents = []
    for row in rows:
        payload = json.loads(row.payload_json or "{}")
        response = json.loads(row.response_json or "{}")
        documents.append(
            {
                "id": row.id,
                "operation": row.operation,
                "document_type": row.sunat_type,
                "series": row.series,
                "number": row.number,
                "environment": row.environment,
                "status": row.tax_status,
                "cdr_code": row.cdr_code,
                "cdr_description": row.cdr_description,
                "total": payload.get("total"),
                "currency": "PEN" if int(payload.get("moneda", 1)) == 1 else "USD",
                "client_name": payload.get("cliente_denominacion") or "",
                "client_document": payload.get("cliente_numero_de_documento") or "",
                "issue_date": payload.get("fecha_de_emision"),
                "anulado": bool(response.get("anulado")),
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )
    return documents
