"""Sensitive-field redaction, canonical payload hashing, and JSON Trace export for Phase 1."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.copilot.canonical import canonical_payload_hash, compute_canonical_hash
from apps.forge_backend.copilot.state_machine import TaskNotFoundError, as_utc, utc_now
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.models.entities import (
    CopilotApprovalRecord,
    CopilotTaskRun,
    CopilotTaskStep,
    CopilotToolCall,
)

_SENSITIVE_COMPACT_SUBSTRINGS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "apikey",
    "privatekey",
    "accesskey",
    "refreshkey",
    "authorization",
    "cookie",
    "credential",
    "connectionstring",
    "clientsecret",
    "authtoken",
    "accesstoken",
    "refreshtoken",
    "sessionid",
    "sessiontoken",
    "idtoken",
)

_SENSITIVE_WORD_TOKENS: frozenset[str] = frozenset({
    "pwd",
    "jwt",
    "auth",
    "token",
    "session",
    "dsn",
    "pass",
})

_NON_SECRET_TELEMETRY_KEYS: frozenset[str] = frozenset({
    "token_usage",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "max_tokens",
})

_SECRET_VALUE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE), "[REDACTED_SECRET]"),
    (re.compile(r"Basic\s+[A-Za-z0-9+/=]{6,}", re.IGNORECASE), "[REDACTED_SECRET]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), "[REDACTED_SECRET]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"), "[REDACTED_SECRET]"),
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^/\s:@]+:)([^/\s@]+)(@)"), r"\1[REDACTED_SECRET]\3"),
    (
        re.compile(
            r"([?&](?:api[_-]?key|apikey|token|access[_-]?token|refresh[_-]?token|pwd|password|secret|jwt|auth)=)([^&#\s]+)",
            re.IGNORECASE,
        ),
        r"\1[REDACTED_SECRET]",
    ),
)


def is_sensitive_key(key: str) -> bool:
    """Detect sensitive keys across hyphen, underscore, camelCase and alias variants without harming normal fields."""
    raw = str(key).strip()
    lower = raw.lower()
    if lower in _NON_SECRET_TELEMETRY_KEYS:
        return False
    compact = re.sub(r"[^a-z0-9]", "", lower)
    if any(tok in compact for tok in _SENSITIVE_COMPACT_SUBSTRINGS):
        return True
    camel_split = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw).lower()
    words = [w for w in re.split(r"[^a-z0-9]+", camel_split) if w]
    return any(w in _SENSITIVE_WORD_TOKENS for w in words)


_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def validate_or_generate_request_id(raw: str | None) -> str:
    """Accept only 1..64 safe ASCII identifier chars; replace missing/malformed/overlong values."""
    if isinstance(raw, str) and _REQUEST_ID_RE.fullmatch(raw):
        return raw
    return f"req_{uuid.uuid4().hex[:16]}"


def redact_string(text: str) -> str:
    out = text
    for pat, repl in _SECRET_VALUE_PATTERNS:
        out = pat.sub(repl, out)
    return out


def redact_sensitive(value: Any) -> Any:
    """Recursively scrub sensitive keys and secret token patterns before persisting or exporting."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if is_sensitive_key(str(k)):
                cleaned[str(k)] = "[REDACTED]"
            else:
                cleaned[str(k)] = redact_sensitive(v)
        return cleaned
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, tuple):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, str):
        return redact_string(value)
    return value


def _iso(dt: Any) -> str | None:
    norm = as_utc(dt)
    return norm.isoformat() if norm is not None else None


class CopilotTraceService:
    """Persists step traces and exports full redacted JSON task traces."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def start_step(
        self,
        *,
        task_id: str,
        step_index: int,
        step_name: str,
        input_summary: dict[str, Any],
        retry_count: int = 0,
    ) -> str:
        step_id = f"stp_{uuid.uuid4().hex[:16]}"
        async with self._session_factory() as session:
            row = CopilotTaskStep(
                id=step_id,
                task_id=task_id,
                step_index=step_index,
                step_name=step_name,
                status="RUNNING",
                input_summary_json=redact_sensitive(input_summary),
                retry_count=retry_count,
                started_at=utc_now(),
            )
            session.add(row)
            await session.commit()
        return step_id

    async def finish_step(
        self,
        *,
        step_id: str,
        status: str,
        output_summary: dict[str, Any] | None = None,
        error_summary: str | None = None,
    ) -> None:
        async with self._session_factory() as session:
            row = await session.get(CopilotTaskStep, step_id)
            if row is None:
                return
            row.status = status
            if output_summary is not None:
                row.output_summary_json = redact_sensitive(output_summary)
            if error_summary is not None:
                row.error_summary = redact_string(error_summary)
            row.completed_at = utc_now()
            await session.commit()

    async def export_task_trace(
        self,
        *,
        tenant_id: str,
        task_id: str,
        user: AuthenticatedUser | None = None,
    ) -> dict[str, Any]:
        """Export complete, redacted, self-contained JSON trace for audit & evaluation."""
        from apps.forge_backend.copilot.policy import assert_can_read_task

        async with self._session_factory() as session:
            task = await session.scalar(
                select(CopilotTaskRun).where(
                    CopilotTaskRun.id == task_id,
                    CopilotTaskRun.tenant_id == tenant_id,
                )
            )
            if task is None:
                raise TaskNotFoundError(task_id)

            approvals = (
                await session.scalars(
                    select(CopilotApprovalRecord)
                    .where(
                        CopilotApprovalRecord.tenant_id == tenant_id,
                        CopilotApprovalRecord.task_id == task_id,
                    )
                    .order_by(CopilotApprovalRecord.created_at.asc())
                )
            ).all()

            if user is not None:
                assert_can_read_task(
                    user,
                    task_created_by=task.created_by,
                    task_id=task.id,
                    has_approval_context=bool(approvals),
                )

            steps = (
                await session.scalars(
                    select(CopilotTaskStep)
                    .where(CopilotTaskStep.task_id == task_id)
                    .order_by(CopilotTaskStep.step_index.asc(), CopilotTaskStep.started_at.asc())
                )
            ).all()

            tool_calls = (
                await session.scalars(
                    select(CopilotToolCall)
                    .where(
                        CopilotToolCall.tenant_id == tenant_id,
                        CopilotToolCall.task_id == task_id,
                    )
                    .order_by(CopilotToolCall.created_at.asc())
                )
            ).all()

        trace_doc: dict[str, Any] = {
            "schema_version": "copilot-trace-v1",
            "exported_at": utc_now().isoformat(),
            "task": {
                "task_id": task.id,
                "task_type": task.task_type,
                "execution_mode": task.execution_mode,
                "status": task.status,
                "request_id": task.request_id,
                "created_by": task.created_by,
                "idempotency_key": task.idempotency_key,
                "checkpoint_reference": task.checkpoint_reference,
                "input_summary": redact_sensitive(task.input_summary_json),
                "output_summary": redact_sensitive(task.output_summary_json),
                "error_category": task.error_category,
                "error_summary": redact_string(task.error_summary) if task.error_summary else None,
                "token_usage": None,  # Phase 1 never fabricates LLM token counts
                "started_at": _iso(task.started_at),
                "completed_at": _iso(task.completed_at),
                "status_history": redact_sensitive(task.status_history_json),
            },
            "steps": [
                {
                    "step_id": s.id,
                    "step_index": s.step_index,
                    "step_name": s.step_name,
                    "status": s.status,
                    "input_summary": redact_sensitive(s.input_summary_json),
                    "output_summary": redact_sensitive(s.output_summary_json),
                    "retry_count": s.retry_count,
                    "error_summary": redact_string(s.error_summary) if s.error_summary else None,
                    "started_at": _iso(s.started_at),
                    "completed_at": _iso(s.completed_at),
                }
                for s in steps
            ],
            "tool_calls": [
                {
                    "tool_call_id": tc.id,
                    "step_id": tc.step_id,
                    "actor_user_id": tc.actor_user_id,
                    "tool_name": tc.tool_name,
                    "idempotency_key": tc.idempotency_key,
                    "arguments_summary": redact_sensitive(tc.arguments_summary_json),
                    "payload_sha256": tc.payload_sha256,
                    "permission_level": tc.permission_level,
                    "authorization_result": tc.authorization_result,
                    "authorization_reason": redact_string(tc.authorization_reason) if tc.authorization_reason else "",
                    "approval_id": tc.approval_id,
                    "execution_status": tc.execution_status,
                    "result_summary": redact_sensitive(tc.result_summary_json),
                    "duration_ms": tc.duration_ms,
                    "error_summary": redact_string(tc.error_summary) if tc.error_summary else None,
                    "created_at": _iso(tc.created_at),
                }
                for tc in tool_calls
            ],
            "approvals": [
                {
                    "approval_id": ap.id,
                    "task_id": ap.task_id,
                    "requested_action": ap.requested_action,
                    "action_payload": redact_sensitive(ap.action_payload_json),
                    "payload_hash": ap.payload_hash,
                    "required_permission": ap.required_permission,
                    "requested_by": ap.requested_by,
                    "status": ap.status,
                    "created_at": _iso(ap.created_at),
                    "expires_at": _iso(ap.expires_at),
                    "reviewed_by": ap.reviewed_by,
                    "reviewed_at": _iso(ap.reviewed_at),
                    "review_reason": redact_string(ap.review_reason) if ap.review_reason else None,
                    "consumed_at": _iso(ap.consumed_at),
                }
                for ap in approvals
            ],
            "summary": {
                "total_steps": len(steps),
                "total_tool_calls": len(tool_calls),
                "denied_tool_calls": sum(1 for tc in tool_calls if tc.authorization_result == "DENIED"),
                "approvals_count": len(approvals),
                "has_unknown_outcome": any(tc.execution_status == "UNKNOWN_OUTCOME" for tc in tool_calls),
            },
        }
        return trace_doc
