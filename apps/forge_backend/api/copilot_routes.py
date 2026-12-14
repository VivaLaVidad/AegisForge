"""Phase 1 Copilot Control-Plane REST API (10 strict Pydantic endpoints under /api/v1/copilot)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.orchestrator import CopilotOrchestrator
from apps.forge_backend.copilot.state_machine import CopilotError, as_utc
from apps.forge_backend.copilot.trace import CopilotTraceService, redact_sensitive, redact_string
from apps.forge_backend.core.security import AuthenticatedUser, Role, get_current_user, require_roles
from apps.forge_backend.models.entities import CopilotApprovalRecord, CopilotTaskRun


# ---- Strict Request & Response Schemas (extra="forbid") ----


class CopilotTaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_type: str = Field(..., min_length=2, max_length=64)
    input_payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=2, max_length=128)
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    approval_ttl_seconds: int | None = Field(default=None, ge=1, le=86400)


class CopilotTaskResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str = Field(..., min_length=4, max_length=40)


class CopilotTaskCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="cancelled_by_user", min_length=1, max_length=240)


class CopilotApprovalApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_reason: str = Field(default="Approved by authorized reviewer", min_length=1, max_length=240)


class CopilotApprovalRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_reason: str = Field(..., min_length=2, max_length=240)


class CopilotTaskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    task_type: str
    execution_mode: str
    status: str
    request_id: str
    created_by: str
    idempotency_key: str
    checkpoint_reference: str
    pending_approval_id: str | None = None
    idempotent_replay: bool = False
    input_summary: dict[str, Any]
    output_summary: dict[str, Any] | None = None
    error_category: str | None = None
    error_summary: str | None = None
    token_usage: dict[str, Any] | None = None
    started_at: str | None = None
    completed_at: str | None = None
    status_history: list[dict[str, Any]]


class CopilotApprovalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    task_id: str
    requested_action: str
    action_payload: dict[str, Any]
    payload_hash: str
    required_permission: str
    requested_by: str
    status: str
    created_at: str | None = None
    expires_at: str | None = None
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    review_reason: str | None = None
    consumed_at: str | None = None


def _iso(dt: Any) -> str | None:
    norm = as_utc(dt)
    return norm.isoformat() if norm is not None else None


def _to_task_response(
    task: CopilotTaskRun,
    *,
    pending_approval_id: str | None = None,
    idempotent_replay: bool = False,
) -> CopilotTaskResponse:
    return CopilotTaskResponse(
        task_id=task.id,
        task_type=task.task_type,
        execution_mode=task.execution_mode,
        status=task.status,
        request_id=task.request_id,
        created_by=task.created_by,
        idempotency_key=task.idempotency_key,
        checkpoint_reference=task.checkpoint_reference,
        pending_approval_id=pending_approval_id,
        idempotent_replay=idempotent_replay,
        input_summary=redact_sensitive(task.input_summary_json or {}),
        output_summary=redact_sensitive(task.output_summary_json) if task.output_summary_json is not None else None,
        error_category=task.error_category,
        error_summary=redact_string(task.error_summary) if task.error_summary else None,
        token_usage=None,
        started_at=_iso(task.started_at),
        completed_at=_iso(task.completed_at),
        status_history=redact_sensitive(task.status_history_json or []),
    )


def _to_approval_response(rec: CopilotApprovalRecord) -> CopilotApprovalResponse:
    return CopilotApprovalResponse(
        approval_id=rec.id,
        task_id=rec.task_id,
        requested_action=rec.requested_action,
        action_payload=redact_sensitive(rec.action_payload_json or {}),
        payload_hash=rec.payload_hash,
        required_permission=rec.required_permission,
        requested_by=rec.requested_by,
        status=rec.status,
        created_at=_iso(rec.created_at),
        expires_at=_iso(rec.expires_at),
        reviewed_by=rec.reviewed_by,
        reviewed_at=_iso(rec.reviewed_at),
        review_reason=redact_string(rec.review_reason) if rec.review_reason else None,
        consumed_at=_iso(rec.consumed_at),
    )


def copilot_error_response(request: Request, exc: CopilotError) -> JSONResponse:
    req_id = getattr(request.state, "request_id", "")
    return JSONResponse(
        status_code=exc.http_status,
        content={
            "error_code": exc.error_code,
            "message": redact_string(exc.message),
            "request_id": req_id,
            "task_id": exc.task_id,
            "details": redact_sensitive(exc.details),
        },
        headers={"X-Request-ID": req_id} if req_id else None,
    )


def build_copilot_router(
    *,
    orchestrator: CopilotOrchestrator,
    approval_service: CopilotApprovalService,
    trace_service: CopilotTraceService,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])

    @router.post("/tasks", response_model=CopilotTaskResponse, status_code=status.HTTP_201_CREATED)
    async def create_task(
        req: CopilotTaskCreateRequest,
        request: Request,
        response: Response,
        user: AuthenticatedUser = Depends(
            require_roles(Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN)
        ),
    ) -> CopilotTaskResponse:
        req_id = getattr(request.state, "request_id", "")
        task, replayed = await orchestrator.create_and_start_task(
            user=user,
            task_type=req.task_type,
            input_payload=req.input_payload,
            idempotency_key=req.idempotency_key,
            request_id=req_id,
            timeout_seconds=req.timeout_seconds,
            approval_ttl_seconds=req.approval_ttl_seconds,
        )
        if replayed:
            response.status_code = status.HTTP_200_OK
        apr_id = await orchestrator.get_pending_approval_id(
            tenant_id=user.tenant_id, task_id=task.id, task_status=task.status
        )
        return _to_task_response(task, pending_approval_id=apr_id, idempotent_replay=replayed)

    @router.get("/tasks", response_model=list[CopilotTaskResponse])
    async def list_tasks(
        status_filter: str | None = Query(default=None, alias="status"),
        task_type: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> list[CopilotTaskResponse]:
        rows = await orchestrator.list_tasks(
            tenant_id=user.tenant_id,
            user=user,
            status=status_filter,
            task_type=task_type,
            limit=limit,
            offset=offset,
        )
        apr_map = await orchestrator.get_pending_approval_ids_map(tenant_id=user.tenant_id, tasks=rows)
        return [_to_task_response(t, pending_approval_id=apr_map.get(t.id)) for t in rows]

    @router.get("/tasks/{task_id}", response_model=CopilotTaskResponse)
    async def get_task(
        task_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> CopilotTaskResponse:
        task = await orchestrator.get_task(tenant_id=user.tenant_id, task_id=task_id, user=user)
        apr_id = await orchestrator.get_pending_approval_id(
            tenant_id=user.tenant_id, task_id=task.id, task_status=task.status
        )
        return _to_task_response(task, pending_approval_id=apr_id)

    @router.post("/tasks/{task_id}/resume", response_model=CopilotTaskResponse)
    async def resume_task(
        task_id: str,
        req: CopilotTaskResumeRequest,
        user: AuthenticatedUser = Depends(
            require_roles(Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN)
        ),
    ) -> CopilotTaskResponse:
        task, replayed = await orchestrator.resume_task(
            tenant_id=user.tenant_id,
            task_id=task_id,
            user=user,
            approval_id=req.approval_id,
        )
        apr_id = await orchestrator.get_pending_approval_id(
            tenant_id=user.tenant_id, task_id=task.id, task_status=task.status
        )
        return _to_task_response(task, pending_approval_id=apr_id, idempotent_replay=replayed)

    @router.post("/tasks/{task_id}/cancel", response_model=CopilotTaskResponse)
    async def cancel_task(
        task_id: str,
        req: CopilotTaskCancelRequest,
        user: AuthenticatedUser = Depends(
            require_roles(Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN)
        ),
    ) -> CopilotTaskResponse:
        task = await orchestrator.cancel_task(
            tenant_id=user.tenant_id,
            task_id=task_id,
            user=user,
            reason=req.reason,
        )
        apr_id = await orchestrator.get_pending_approval_id(
            tenant_id=user.tenant_id, task_id=task.id, task_status=task.status
        )
        return _to_task_response(task, pending_approval_id=apr_id)

    @router.get("/tasks/{task_id}/trace")
    async def export_task_trace(
        task_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await trace_service.export_task_trace(tenant_id=user.tenant_id, task_id=task_id, user=user)

    @router.get("/approvals", response_model=list[CopilotApprovalResponse])
    async def list_approvals(
        status_filter: str | None = Query(default=None, alias="status"),
        task_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> list[CopilotApprovalResponse]:
        rows = await approval_service.list_approvals(
            tenant_id=user.tenant_id,
            user=user,
            status=status_filter,
            task_id=task_id,
            limit=limit,
            offset=offset,
        )
        return [_to_approval_response(r) for r in rows]

    @router.get("/approvals/{approval_id}", response_model=CopilotApprovalResponse)
    async def get_approval(
        approval_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> CopilotApprovalResponse:
        rec = await approval_service.get_approval(tenant_id=user.tenant_id, approval_id=approval_id, user=user)
        return _to_approval_response(rec)

    @router.post("/approvals/{approval_id}/approve", response_model=CopilotApprovalResponse)
    async def approve_request(
        approval_id: str,
        req: CopilotApprovalApproveRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> CopilotApprovalResponse:
        rec = await approval_service.approve(
            tenant_id=user.tenant_id,
            approval_id=approval_id,
            reviewer=user,
            review_reason=req.review_reason,
        )
        return _to_approval_response(rec)

    @router.post("/approvals/{approval_id}/reject", response_model=CopilotApprovalResponse)
    async def reject_request(
        approval_id: str,
        req: CopilotApprovalRejectRequest,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> CopilotApprovalResponse:
        rec = await orchestrator.reject_approval(
            tenant_id=user.tenant_id,
            approval_id=approval_id,
            reviewer=user,
            review_reason=req.review_reason,
        )
        return _to_approval_response(rec)

    return router
