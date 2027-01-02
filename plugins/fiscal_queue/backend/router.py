from __future__ import annotations

import hmac
import os
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from systutor.api.deps import get_db_session
from systutor.kernel.auth.dependencies import get_current_tenant_context, require_permission

from plugins.fiscal_queue.backend.services import executor, operations, queue, sweeper
from plugins.ventas.facturacion.backend.services import emissions

router = APIRouter(prefix="/internal", tags=["fiscal-queue-internal"])
admin_router = APIRouter(prefix="/jobs", tags=["fiscal-queue-admin"])
WORKER_TOKEN_ENV = "LIBREFACT_FISCAL_WORKER_TOKEN"


class ExecuteResponse(BaseModel):
    job_id: str
    outcome: Literal["completed", "retry", "manual_review", "cancelled"]
    reason_code: str | None = None
    retry_after_seconds: int | None = Field(default=None, ge=1)


class SweepResponse(BaseModel):
    enqueued: int = Field(ge=0)


class RetryPreTransportResponse(BaseModel):
    retried: int = Field(ge=0)
    failed: int = Field(ge=0)


class HumanAction(BaseModel):
    action: Literal["requeue", "cancel", "acknowledge"]
    reason: str = Field(min_length=1, max_length=2000)
    correlation_id: str | None = None


def _require_worker_token(token: str | None) -> None:
    expected = os.environ.get(WORKER_TOKEN_ENV, "")
    if not expected:
        raise HTTPException(
            status_code=503,
            detail={"code": "FISCAL_WORKER_TOKEN_NOT_CONFIGURED"},
        )
    if token is None or not hmac.compare_digest(
        token.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(
            status_code=401,
            detail={"code": "FISCAL_WORKER_TOKEN_INVALID"},
        )


@router.post(
    "/fiscal-jobs/{job_id}/execute",
    response_model=ExecuteResponse,
)
def execute_job(
    job_id: str,
    instance_id: str | None = Header(
        default=None, alias="X-Fiscal-Worker-Instance", min_length=1
    ),
    worker_token: str | None = Header(default=None, alias="X-Fiscal-Worker-Token"),
    db: Session = Depends(get_db_session),
) -> ExecuteResponse:
    _require_worker_token(worker_token)
    if not instance_id:
        raise HTTPException(
            status_code=422,
            detail={"code": "FISCAL_WORKER_INSTANCE_REQUIRED"},
        )
    job = queue.get_job(db, job_id)
    if job is None:
        raise HTTPException(
            status_code=404, detail={"code": "FISCAL_JOB_NOT_FOUND"}
        )
    try:
        outcome = executor.execute(db, job=job, instance_id=instance_id)
        db.commit()
    except executor.LeaseError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"code": "FISCAL_JOB_LEASE_INVALID", "message": str(exc)},
        ) from exc
    return ExecuteResponse(**outcome.as_dict())


@router.post("/fiscal-jobs/sweep", response_model=SweepResponse)
def sweep_gre_jobs(
    worker_token: str | None = Header(default=None, alias="X-Fiscal-Worker-Token"),
    db: Session = Depends(get_db_session),
) -> SweepResponse:
    _require_worker_token(worker_token)
    enqueued = sweeper.enqueue_missing_jobs(db)
    db.commit()
    return SweepResponse(enqueued=enqueued)


@router.post(
    "/fiscal-jobs/retry-pre-transport",
    response_model=RetryPreTransportResponse,
)
def retry_pre_transport_emissions(
    worker_token: str | None = Header(default=None, alias="X-Fiscal-Worker-Token"),
    db: Session = Depends(get_db_session),
) -> RetryPreTransportResponse:
    _require_worker_token(worker_token)
    result = emissions.retry_pre_transport_batch(db)
    return RetryPreTransportResponse(**result)


@admin_router.get("", dependencies=[Depends(require_permission("fiscal_queue.jobs.manage"))])
def list_manual_jobs(db: Session = Depends(get_db_session), tenant_context=Depends(get_current_tenant_context)):
    return operations.list_jobs(db, tenant_id=tenant_context.current_tenant_id)


@admin_router.get("/{job_id}", dependencies=[Depends(require_permission("fiscal_queue.jobs.manage"))])
def get_manual_job(job_id: str, db: Session = Depends(get_db_session), tenant_context=Depends(get_current_tenant_context)):
    job = operations.get_job(db, tenant_id=tenant_context.current_tenant_id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "FISCAL_JOB_NOT_FOUND"})
    return job


@admin_router.post("/{job_id}/actions", dependencies=[Depends(require_permission("fiscal_queue.jobs.manage"))])
def operate_job(job_id: str, payload: HumanAction, db: Session = Depends(get_db_session), tenant_context=Depends(get_current_tenant_context)):
    actor = str(getattr(tenant_context, "user_id", None) or getattr(tenant_context, "actor_id", None) or "authenticated-user")
    try:
        job = operations.act(db, tenant_id=tenant_context.current_tenant_id, job_id=job_id, actor_id=actor, action=payload.action, reason=payload.reason, correlation_id=payload.correlation_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "FISCAL_JOB_ACTION_INVALID", "message": str(exc)}) from exc
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "FISCAL_JOB_NOT_FOUND"})
    db.commit()
    return job
