"""Strict state machines, permission levels, and typed domain errors for Phase 1 Copilot."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


class TaskStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class ToolExecutionStatus(StrEnum):
    DENIED = "DENIED"
    STARTED = "STARTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"


class PermissionLevel(StrEnum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


TERMINAL_TASK_STATUSES: frozenset[TaskStatus] = frozenset({
    TaskStatus.SUCCEEDED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
    TaskStatus.TIMED_OUT,
})

ALLOWED_TASK_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.PENDING: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.RUNNING: frozenset({
        TaskStatus.WAITING_APPROVAL,
        TaskStatus.SUCCEEDED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.TIMED_OUT,
    }),
    TaskStatus.WAITING_APPROVAL: frozenset({
        TaskStatus.RUNNING,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.TIMED_OUT,
    }),
    TaskStatus.SUCCEEDED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
    TaskStatus.TIMED_OUT: frozenset(),
}

ALLOWED_APPROVAL_TRANSITIONS: dict[ApprovalStatus, frozenset[ApprovalStatus]] = {
    ApprovalStatus.PENDING: frozenset({
        ApprovalStatus.APPROVED,
        ApprovalStatus.REJECTED,
        ApprovalStatus.EXPIRED,
        ApprovalStatus.CANCELLED,
    }),
    ApprovalStatus.APPROVED: frozenset(),
    ApprovalStatus.REJECTED: frozenset(),
    ApprovalStatus.EXPIRED: frozenset(),
    ApprovalStatus.CANCELLED: frozenset(),
}


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalize SQLite naive datetimes back to timezone-aware UTC for safe comparison."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CopilotError(Exception):
    """Structured domain error mapped cleanly into unified HTTP error responses."""

    def __init__(
        self,
        *,
        error_code: str,
        message: str,
        http_status: int = 400,
        task_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.http_status = http_status
        self.task_id = task_id
        self.details = details or {}


class InvalidStateTransitionError(CopilotError):
    def __init__(
        self,
        *,
        entity: str,
        current: str,
        target: str,
        task_id: str | None = None,
    ) -> None:
        super().__init__(
            error_code="INVALID_STATE_TRANSITION",
            message=f"Illegal {entity} transition: '{current}' -> '{target}'.",
            http_status=409,
            task_id=task_id,
            details={"entity": entity, "current": current, "target": target},
        )


class PolicyDeniedError(CopilotError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "POLICY_DENIED",
        task_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            error_code=error_code,
            message=message,
            http_status=403,
            task_id=task_id,
            details=details,
        )


class TaskOwnershipError(PolicyDeniedError):
    def __init__(self, message: str, *, task_id: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            error_code="TASK_OWNERSHIP_REQUIRED",
            task_id=task_id,
            details=details,
        )


class TaskAccessDeniedError(PolicyDeniedError):
    def __init__(self, message: str, *, task_id: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            error_code="TASK_ACCESS_DENIED",
            task_id=task_id,
            details=details,
        )


class ApprovalValidationError(CopilotError):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "APPROVAL_INVALID",
        http_status: int = 409,
        task_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            error_code=error_code,
            message=message,
            http_status=http_status,
            task_id=task_id,
            details=details,
        )


class TaskNotFoundError(CopilotError):
    def __init__(self, task_id: str) -> None:
        super().__init__(
            error_code="TASK_NOT_FOUND",
            message=f"Copilot task '{task_id}' not found.",
            http_status=404,
            task_id=task_id,
        )


class ApprovalNotFoundError(CopilotError):
    def __init__(self, approval_id: str) -> None:
        super().__init__(
            error_code="APPROVAL_NOT_FOUND",
            message=f"Approval '{approval_id}' not found.",
            http_status=404,
            details={"approval_id": approval_id},
        )


class UnknownSideEffectError(Exception):
    """Raised by a side-effecting tool when its remote/external outcome cannot be confirmed."""


class UnknownToolOutcomeError(CopilotError):
    def __init__(self, tool_name: str, idempotency_key: str, *, task_id: str | None = None) -> None:
        super().__init__(
            error_code="UNKNOWN_SIDE_EFFECT_OUTCOME",
            message=(
                f"Side-effect tool '{tool_name}' (idempotency_key='{idempotency_key}') ended in "
                "UNKNOWN_OUTCOME. Automatic retry is forbidden; manual verification is required."
            ),
            http_status=409,
            task_id=task_id,
            details={"tool_name": tool_name, "idempotency_key": idempotency_key},
        )


class IdempotencyConflictError(CopilotError):
    def __init__(
        self,
        message: str,
        *,
        task_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            error_code="IDEMPOTENCY_KEY_CONFLICT",
            message=message,
            http_status=409,
            task_id=task_id,
            details=details,
        )


class ToolExecutionInProgressError(CopilotError):
    def __init__(self, tool_name: str, idempotency_key: str, *, task_id: str | None = None) -> None:
        super().__init__(
            error_code="TOOL_EXECUTION_IN_PROGRESS",
            message=(
                f"Tool '{tool_name}' (idempotency_key='{idempotency_key}') is currently in STARTED state "
                "and cannot be replayed or re-executed concurrently."
            ),
            http_status=409,
            task_id=task_id,
            details={"tool_name": tool_name, "idempotency_key": idempotency_key},
        )


class ToolPreviouslyFailedError(CopilotError):
    def __init__(self, tool_name: str, idempotency_key: str, *, task_id: str | None = None) -> None:
        super().__init__(
            error_code="TOOL_PREVIOUSLY_FAILED",
            message=(
                f"Tool '{tool_name}' (idempotency_key='{idempotency_key}') previously ended in FAILED state. "
                "Use a new idempotency_key after inspecting the failure."
            ),
            http_status=409,
            task_id=task_id,
            details={"tool_name": tool_name, "idempotency_key": idempotency_key},
        )


class TaskCASConflictError(CopilotError):
    def __init__(
        self,
        *,
        task_id: str,
        expected_status: str,
        expected_version: int,
    ) -> None:
        super().__init__(
            error_code="TASK_CAS_CONFLICT",
            message=(
                f"Concurrent state modification conflict on task '{task_id}' "
                f"(expected status='{expected_status}', version={expected_version})."
            ),
            http_status=409,
            task_id=task_id,
            details={"expected_status": expected_status, "expected_version": expected_version},
        )


def is_unique_constraint_violation(exc: BaseException, constraint_hint: str) -> bool:
    """Precisely detect expected unique-key violations without swallowing unrelated DB errors."""
    orig = getattr(exc, "orig", exc)
    pgcode = getattr(orig, "pgcode", None)
    if pgcode == "23505":
        return True
    msg = str(orig).lower()
    hint = constraint_hint.lower()
    if "unique constraint failed" in msg:
        return True
    if hint and hint in msg and ("unique" in msg or "duplicate" in msg):
        return True
    return False


def validate_task_transition(
    current: TaskStatus | str,
    target: TaskStatus | str,
    *,
    task_id: str | None = None,
) -> TaskStatus:
    cur_enum = TaskStatus(str(current))
    tgt_enum = TaskStatus(str(target))
    if tgt_enum not in ALLOWED_TASK_TRANSITIONS[cur_enum]:
        raise InvalidStateTransitionError(
            entity="task",
            current=cur_enum.value,
            target=tgt_enum.value,
            task_id=task_id,
        )
    return tgt_enum


def validate_approval_transition(
    current: ApprovalStatus | str,
    target: ApprovalStatus | str,
    *,
    task_id: str | None = None,
) -> ApprovalStatus:
    cur_enum = ApprovalStatus(str(current))
    tgt_enum = ApprovalStatus(str(target))
    if tgt_enum not in ALLOWED_APPROVAL_TRANSITIONS[cur_enum]:
        raise InvalidStateTransitionError(
            entity="approval",
            current=cur_enum.value,
            target=tgt_enum.value,
            task_id=task_id,
        )
    return tgt_enum
