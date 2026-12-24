from __future__ import annotations

from typing import Never

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import (
    get_current_tenant_context,
    get_current_user,
    require_permission,
)
from systutor.kernel.auth.models import User
from systutor.kernel.tenants.context import TenantContext

from plugins.configuracion.backend.onboarding_schemas import (
    OnboardingRead,
    OnboardingStartRequest,
)
from plugins.configuracion.backend.onboarding_services import (
    OnboardingError,
    get_onboarding,
    start_onboarding,
    start_onboarding_async,
)

onboarding_router = APIRouter(tags=["configuracion"])
DB_SESSION = Depends(get_db_session)
TENANT_CONTEXT = Depends(get_current_tenant_context)
CURRENT_USER = Depends(get_current_user)
REQUIRE_ONBOARDING_MANAGE = Depends(
    require_permission("configuracion.certificate.manage")
)


def _raise_onboarding_error(exc: Exception) -> Never:
    if isinstance(exc, OnboardingError):
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    raise exc


@onboarding_router.get(
    "/billing/onboarding",
    response_model=OnboardingRead,
)
def get_billing_onboarding(
    tenant_context: TenantContext = TENANT_CONTEXT,
    db: Session = DB_SESSION,
) -> OnboardingRead:
    try:
        return get_onboarding(db, tenant_id=tenant_context.current_tenant_id)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise_onboarding_error(exc)


@onboarding_router.post(
    "/billing/onboarding",
    response_model=OnboardingRead,
    dependencies=[REQUIRE_ONBOARDING_MANAGE],
)
def post_billing_onboarding(
    payload: OnboardingStartRequest,
    request: Request = None,  # type: ignore[assignment]
    tenant_context: TenantContext = TENANT_CONTEXT,
    current_user: User = CURRENT_USER,
    db: Session = DB_SESSION,
) -> OnboardingRead:
    state = getattr(getattr(request, "app", None), "state", None)
    session_factory = getattr(state, "session_factory", None)
    try:
        if session_factory is None:
            return start_onboarding(
                db,
                tenant_id=tenant_context.current_tenant_id,
                authenticated_email=getattr(current_user, "email", None),
                ruc=payload.ruc,
                sol_user=payload.sol_user,
                sol_password=payload.sol_password.get_secret_value(),
            )
        return start_onboarding_async(
            db,
            tenant_id=tenant_context.current_tenant_id,
            authenticated_email=getattr(current_user, "email", None),
            ruc=payload.ruc,
            sol_user=payload.sol_user,
            sol_password=payload.sol_password.get_secret_value(),
            session_factory=session_factory,
        )
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise_onboarding_error(exc)
