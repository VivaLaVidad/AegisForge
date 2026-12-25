"""Action- and payload-hash-bound CAS Approval Service for Phase 1 Copilot."""

from __future__ import annotations

import asyncio
import uuid
import weakref
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.copilot.canonical import compute_canonical_hash
from apps.forge_backend.copilot.state_machine import (
    ApprovalNotFoundError,
    ApprovalStatus,
    ApprovalValidationError,
    IdempotencyConflictError,
    PolicyDeniedError,
    TaskStatus,
    as_utc,
    is_unique_constraint_violation,
    utc_now,
    validate_approval_transition,
)
from apps.forge_backend.copilot.trace import redact_sensitive, redact_string
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.models.entities import CopilotApprovalRecord, CopilotTaskRun

APPROVER_ROLES: frozenset[Role] = frozenset({Role.LEAD_DESIGNER, Role.ADMIN})


class CopilotApprovalService:
    """Manages approval lifecycle with CAS locking, expiry enforcement, and anti-tamper binding.

    Crucial invariant: Approval status (`APPROVED`) is strictly decoupled from tool execution
    and task status (`SUCCEEDED` / `FAILED`).
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        default_ttl_seconds: int = 600,
    ) -> None:
        self._session_factory = session_factory
        self._default_ttl_seconds = default_ttl_seconds
        self._loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._loop_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._loop_locks[loop] = lock
        return lock

    async def create_or_get_approval(
        self,
        *,
        tenant_id: str,
        task_id: str,
        idempotency_key: str,
        requested_action: str,
        action_payload: dict[str, Any],
        required_permission: str,
        requested_by: str,
        ttl_seconds: int | None = None,
        schema_version: str = "v1",
    ) -> CopilotApprovalRecord:
        payload_hash = compute_canonical_hash(
            scope="tool",
            name=requested_action,
            payload=action_payload,
            schema_version=schema_version,
        )
        now = utc_now()
        ttl = self._default_ttl_seconds if ttl_seconds is None else int(ttl_seconds)
        expires_at = now + timedelta(seconds=ttl)

        def _verify_existing(existing: CopilotApprovalRecord) -> CopilotApprovalRecord:
            if (
                existing.task_id != task_id
                or existing.requested_action != requested_action
                or existing.payload_hash != payload_hash
            ):
                raise IdempotencyConflictError(
                    f"Approval idempotency_key '{idempotency_key}' was already used with a different action or payload.",
                    task_id=task_id,
                    details={"idempotency_key": idempotency_key, "existing_approval_id": existing.id},
                )
            return existing

        async with self._get_lock():
            async with self._session_factory() as session:
                existing = await session.scalar(
                    select(CopilotApprovalRecord).where(
                        CopilotApprovalRecord.tenant_id == tenant_id,
                        CopilotApprovalRecord.idempotency_key == idempotency_key,
                    )
                )
                if existing is not None:
                    return _verify_existing(existing)

                rec = CopilotApprovalRecord(
                    id=f"apr_{uuid.uuid4().hex[:16]}",
                    tenant_id=tenant_id,
                    task_id=task_id,
                    idempotency_key=idempotency_key,
                    requested_action=requested_action,
                    action_payload_json=redact_sensitive(action_payload),
                    payload_hash=payload_hash,
                    required_permission=required_permission,
                    requested_by=requested_by,
                    status=ApprovalStatus.PENDING.value,
                    created_at=now,
                    expires_at=expires_at,
                    version=1,
                )
                session.add(rec)
                try:
                    await session.commit()
                    await session.refresh(rec)
                    return rec
                except IntegrityError as exc:
                    await session.rollback()
                    if not is_unique_constraint_violation(exc, "uq_copilot_approval_tenant_idem"):
                        raise
                    winner = await session.scalar(
                        select(CopilotApprovalRecord).where(
                            CopilotApprovalRecord.tenant_id == tenant_id,
                            CopilotApprovalRecord.idempotency_key == idempotency_key,
                        )
                    )
                    if winner is None:
                        raise
                    return _verify_existing(winner)

    async def _expire_if_needed(self, session: AsyncSession, rec: CopilotApprovalRecord) -> bool:
        now = utc_now()
        exp = as_utc(rec.expires_at)
        if rec.status == ApprovalStatus.PENDING.value and exp is not None and now >= exp:
            rec.status = ApprovalStatus.EXPIRED.value
            rec.version += 1
            await session.commit()
            await session.refresh(rec)
            return True
        return False

    async def get_approval(
        self,
        *,
        tenant_id: str,
        approval_id: str,
        user: AuthenticatedUser | None = None,
    ) -> CopilotApprovalRecord:
        from apps.forge_backend.copilot.policy import assert_can_read_approval

        async with self._session_factory() as session:
            rec = await session.scalar(
                select(CopilotApprovalRecord).where(
                    CopilotApprovalRecord.id == approval_id,
                    CopilotApprovalRecord.tenant_id == tenant_id,
                )
            )
            if rec is None:
                raise ApprovalNotFoundError(approval_id)
            if user is not None:
                assert_can_read_approval(
                    user,
                    requested_by=rec.requested_by,
                    approval_id=rec.id,
                    task_id=rec.task_id,
                )
            await self._expire_if_needed(session, rec)
            return rec

    async def list_approvals(
        self,
        *,
        tenant_id: str,
        user: AuthenticatedUser | None = None,
        status: str | None = None,
        task_id: str | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotApprovalRecord]:
        now = utc_now()
        async with self._session_factory() as session:
            # 1. Atomically sync expired PENDING approvals in SQL BEFORE filtering & pagination
            await session.execute(
                update(CopilotApprovalRecord)
                .where(
                    CopilotApprovalRecord.tenant_id == tenant_id,
                    CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                    CopilotApprovalRecord.expires_at <= now,
                )
                .values(
                    status=ApprovalStatus.EXPIRED.value,
                    version=CopilotApprovalRecord.version + 1,
                )
            )
            await session.commit()

            # 2. Push ALL authorization, status, task, and time-range filters into SQL BEFORE LIMIT/OFFSET
            stmt = select(CopilotApprovalRecord).where(CopilotApprovalRecord.tenant_id == tenant_id)
            if user is not None and user.role not in APPROVER_ROLES:
                stmt = stmt.where(CopilotApprovalRecord.requested_by == user.username)
            if task_id:
                stmt = stmt.where(CopilotApprovalRecord.task_id == task_id)
            if status:
                stmt = stmt.where(CopilotApprovalRecord.status == status)
            if created_after is not None:
                stmt = stmt.where(CopilotApprovalRecord.created_at >= as_utc(created_after))
            if created_before is not None:
                stmt = stmt.where(CopilotApprovalRecord.created_at <= as_utc(created_before))

            rows = (
                await session.scalars(
                    stmt.order_by(
                        CopilotApprovalRecord.created_at.desc(),
                        CopilotApprovalRecord.id.desc(),
                    )
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
            return list(rows)

    def _assert_can_review(self, reviewer: AuthenticatedUser, rec: CopilotApprovalRecord) -> None:
        if reviewer.role not in APPROVER_ROLES:
            raise PolicyDeniedError(
                f"Role '{reviewer.role.value}' is not permitted to review approvals.",
                error_code="APPROVAL_FORBIDDEN",
                task_id=rec.task_id,
                details={"approval_id": rec.id, "role": reviewer.role.value},
            )
        if reviewer.username == rec.requested_by:
            raise PolicyDeniedError(
                f"Requester '{reviewer.username}' cannot self-approve their own request.",
                error_code="SELF_APPROVAL_FORBIDDEN",
                task_id=rec.task_id,
                details={"approval_id": rec.id, "requested_by": rec.requested_by},
            )

    async def approve(
        self,
        *,
        tenant_id: str,
        approval_id: str,
        reviewer: AuthenticatedUser,
        review_reason: str = "Approved by authorized reviewer",
    ) -> CopilotApprovalRecord:
        async with self._get_lock():
            async with self._session_factory() as session:
                rec = await session.scalar(
                    select(CopilotApprovalRecord).where(
                        CopilotApprovalRecord.id == approval_id,
                        CopilotApprovalRecord.tenant_id == tenant_id,
                    )
                )
                if rec is None:
                    raise ApprovalNotFoundError(approval_id)
                rec_task_id = rec.task_id
                self._assert_can_review(reviewer, rec)
                if await self._expire_if_needed(session, rec):
                    raise ApprovalValidationError(
                        f"Approval '{approval_id}' has expired and cannot be approved.",
                        error_code="APPROVAL_EXPIRED",
                        task_id=rec_task_id,
                    )
                validate_approval_transition(rec.status, ApprovalStatus.APPROVED, task_id=rec_task_id)

                # Verify bound task is still waiting for approval
                task = await session.get(CopilotTaskRun, rec_task_id)
                if task is None or task.status != TaskStatus.WAITING_APPROVAL.value:
                    raise ApprovalValidationError(
                        f"Bound task '{rec_task_id}' is in status '{task.status if task else 'MISSING'}', not WAITING_APPROVAL.",
                        error_code="APPROVAL_TASK_STATE_MISMATCH",
                        task_id=rec_task_id,
                    )

                now = utc_now()
                res = await session.execute(
                    update(CopilotApprovalRecord)
                    .where(
                        CopilotApprovalRecord.id == approval_id,
                        CopilotApprovalRecord.tenant_id == tenant_id,
                        CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                        CopilotApprovalRecord.version == rec.version,
                    )
                    .values(
                        status=ApprovalStatus.APPROVED.value,
                        reviewed_by=reviewer.username,
                        reviewed_at=now,
                        review_reason=redact_string(review_reason),
                        version=rec.version + 1,
                    )
                )
                if res.rowcount != 1:
                    await session.rollback()
                    raise ApprovalValidationError(
                        "Concurrent CAS conflict while approving request.",
                        error_code="APPROVAL_CAS_CONFLICT",
                        task_id=rec_task_id,
                    )
                await session.commit()
                await session.refresh(rec)
                return rec

    async def reject_in_session(
        self,
        session: AsyncSession,
        *,
        tenant_id: str,
        approval_id: str,
        reviewer: AuthenticatedUser,
        review_reason: str,
    ) -> CopilotApprovalRecord:
        """SQL-CAS reject an approval INSIDE caller's transaction (never mutates CopilotTaskRun)."""
        rec = await session.scalar(
            select(CopilotApprovalRecord).where(
                CopilotApprovalRecord.id == approval_id,
                CopilotApprovalRecord.tenant_id == tenant_id,
            )
        )
        if rec is None:
            raise ApprovalNotFoundError(approval_id)
        rec_task_id = rec.task_id
        self._assert_can_review(reviewer, rec)
        now = utc_now()
        exp = as_utc(rec.expires_at)
        if rec.status == ApprovalStatus.PENDING.value and exp is not None and now >= exp:
            await session.execute(
                update(CopilotApprovalRecord)
                .where(
                    CopilotApprovalRecord.id == approval_id,
                    CopilotApprovalRecord.tenant_id == tenant_id,
                    CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                    CopilotApprovalRecord.version == rec.version,
                )
                .values(status=ApprovalStatus.EXPIRED.value, version=rec.version + 1)
            )
            await session.commit()
            raise ApprovalValidationError(
                f"Approval '{approval_id}' has already expired.",
                error_code="APPROVAL_EXPIRED",
                task_id=rec_task_id,
            )
        validate_approval_transition(rec.status, ApprovalStatus.REJECTED, task_id=rec_task_id)

        res = await session.execute(
            update(CopilotApprovalRecord)
            .where(
                CopilotApprovalRecord.id == approval_id,
                CopilotApprovalRecord.tenant_id == tenant_id,
                CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                CopilotApprovalRecord.version == rec.version,
            )
            .values(
                status=ApprovalStatus.REJECTED.value,
                reviewed_by=reviewer.username,
                reviewed_at=now,
                review_reason=redact_string(review_reason),
                version=rec.version + 1,
            )
        )
        if res.rowcount != 1:
            raise ApprovalValidationError(
                "Concurrent CAS conflict while rejecting request.",
                error_code="APPROVAL_CAS_CONFLICT",
                task_id=rec.task_id,
            )
        rec.status = ApprovalStatus.REJECTED.value
        rec.reviewed_by = reviewer.username
        rec.reviewed_at = now
        rec.review_reason = redact_string(review_reason)
        rec.version += 1
        return rec

    async def reject(
        self,
        *,
        tenant_id: str,
        approval_id: str,
        reviewer: AuthenticatedUser,
        review_reason: str,
    ) -> CopilotApprovalRecord:
        """Standalone approval-only rejection; task transition is owned by CopilotOrchestrator."""
        async with self._get_lock():
            async with self._session_factory() as session:
                try:
                    rec = await self.reject_in_session(
                        session,
                        tenant_id=tenant_id,
                        approval_id=approval_id,
                        reviewer=reviewer,
                        review_reason=review_reason,
                    )
                    await session.commit()
                    await session.refresh(rec)
                    return rec
                except Exception:
                    await session.rollback()
                    raise

    async def cancel_pending_in_session(
        self,
        session: AsyncSession,
        *,
        tenant_id: str,
        task_id: str,
        actor: str,
        reason: str,
    ) -> int:
        """Batch SQL-CAS cancel all PENDING approvals for task INSIDE caller's transaction."""
        now = utc_now()
        res = await session.execute(
            update(CopilotApprovalRecord)
            .where(
                CopilotApprovalRecord.tenant_id == tenant_id,
                CopilotApprovalRecord.task_id == task_id,
                CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
            )
            .values(
                status=ApprovalStatus.CANCELLED.value,
                reviewed_by=actor,
                reviewed_at=now,
                review_reason=redact_string(reason),
                version=CopilotApprovalRecord.version + 1,
            )
        )
        return int(res.rowcount or 0)

    async def cancel_pending_for_task(
        self,
        *,
        tenant_id: str,
        task_id: str,
        actor: str,
        reason: str,
    ) -> int:
        async with self._get_lock():
            async with self._session_factory() as session:
                count = await self.cancel_pending_in_session(
                    session,
                    tenant_id=tenant_id,
                    task_id=task_id,
                    actor=actor,
                    reason=reason,
                )
                await session.commit()
                return count

    async def verify_and_consume_in_session(
        self,
        session: AsyncSession,
        *,
        tenant_id: str,
        task_id: str,
        approval_id: str | None,
        tool_name: str,
        arguments: dict[str, Any],
        schema_version: str = "v1",
    ) -> CopilotApprovalRecord:
        """Verify all L4 invariants and SQL-CAS consume approval INSIDE caller's transaction.

        Does NOT commit: caller owns the single TX-Reserve boundary together with ToolCall STARTED.
        """
        if not approval_id:
            raise PolicyDeniedError(
                f"L4 tool '{tool_name}' requires an explicit APPROVED approval_id.",
                error_code="APPROVAL_REQUIRED",
                task_id=task_id,
            )

        actual_hash = compute_canonical_hash(
            scope="tool",
            name=tool_name,
            payload=arguments,
            schema_version=schema_version,
        )
        rec = await session.scalar(
            select(CopilotApprovalRecord).where(
                CopilotApprovalRecord.id == approval_id,
                CopilotApprovalRecord.tenant_id == tenant_id,
            )
        )
        if rec is None:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' does not exist in tenant.",
                error_code="APPROVAL_NOT_FOUND",
                task_id=task_id,
            )
        if rec.task_id != task_id or rec.requested_action != tool_name:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' is bound to ({rec.task_id}, {rec.requested_action}), "
                f"cannot authorize ({task_id}, {tool_name}).",
                error_code="APPROVAL_SCOPE_MISMATCH",
                task_id=task_id,
            )

        now = utc_now()
        exp = as_utc(rec.expires_at)
        if rec.status == ApprovalStatus.PENDING.value and exp is not None and now >= exp:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' expired at {exp.isoformat()}.",
                error_code="APPROVAL_EXPIRED",
                task_id=task_id,
            )
        if rec.status != ApprovalStatus.APPROVED.value:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' is in status '{rec.status}', expected 'APPROVED'.",
                error_code="APPROVAL_NOT_APPROVED",
                task_id=task_id,
            )
        if exp is not None and now >= exp:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' expired at {exp.isoformat()} prior to execution.",
                error_code="APPROVAL_EXPIRED",
                task_id=task_id,
            )
        if rec.payload_hash != actual_hash:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' payload_hash mismatch: arguments were altered after approval.",
                error_code="APPROVAL_PAYLOAD_MISMATCH",
                task_id=task_id,
                details={"expected_hash": rec.payload_hash, "actual_hash": actual_hash},
            )
        if rec.consumed_at is not None:
            raise PolicyDeniedError(
                f"Approval '{approval_id}' was already consumed at {as_utc(rec.consumed_at).isoformat()}.",
                error_code="APPROVAL_ALREADY_CONSUMED",
                task_id=task_id,
            )

        res = await session.execute(
            update(CopilotApprovalRecord)
            .where(
                CopilotApprovalRecord.id == approval_id,
                CopilotApprovalRecord.tenant_id == tenant_id,
                CopilotApprovalRecord.status == ApprovalStatus.APPROVED.value,
                CopilotApprovalRecord.consumed_at.is_(None),
                CopilotApprovalRecord.version == rec.version,
            )
            .values(consumed_at=now, version=rec.version + 1)
        )
        if res.rowcount != 1:
            raise PolicyDeniedError(
                f"Concurrent consumption conflict for approval '{approval_id}'.",
                error_code="APPROVAL_ALREADY_CONSUMED",
                task_id=task_id,
            )
        rec.consumed_at = now
        rec.version += 1
        return rec

    async def verify_and_consume_for_l4(
        self,
        *,
        tenant_id: str,
        task_id: str,
        approval_id: str | None,
        tool_name: str,
        arguments: dict[str, Any],
        schema_version: str = "v1",
    ) -> CopilotApprovalRecord:
        """Standalone wrapper for direct unit testing; production tool calls use verify_and_consume_in_session."""
        async with self._get_lock():
            async with self._session_factory() as session:
                try:
                    rec = await self.verify_and_consume_in_session(
                        session,
                        tenant_id=tenant_id,
                        task_id=task_id,
                        approval_id=approval_id,
                        tool_name=tool_name,
                        arguments=arguments,
                        schema_version=schema_version,
                    )
                    await session.commit()
                    await session.refresh(rec)
                    return rec
                except Exception:
                    await session.rollback()
                    raise
