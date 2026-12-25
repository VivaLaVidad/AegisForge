"""Unified L0-L4 Policy Engine for Phase 1 Copilot (local dev RBAC + L3 Git guard + L4 approval)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.state_machine import (
    PermissionLevel,
    PolicyDeniedError,
    TaskAccessDeniedError,
    TaskOwnershipError,
)
from apps.forge_backend.core.security import AuthenticatedUser, Role

# Local development application-layer permission ceiling per role.
# NOTE: L4 ALWAYS additionally requires an explicit, unconsumed, payload-bound ApprovalRecord.
ROLE_ALLOWED_LEVELS: dict[Role, frozenset[PermissionLevel]] = {
    Role.VIEWER: frozenset({PermissionLevel.L0}),
    Role.QA_ENGINEER: frozenset({PermissionLevel.L0, PermissionLevel.L1, PermissionLevel.L2}),
    Role.LEAD_DESIGNER: frozenset({
        PermissionLevel.L0,
        PermissionLevel.L1,
        PermissionLevel.L2,
        PermissionLevel.L3,
        PermissionLevel.L4,
    }),
    Role.ADMIN: frozenset({
        PermissionLevel.L0,
        PermissionLevel.L1,
        PermissionLevel.L2,
        PermissionLevel.L3,
        PermissionLevel.L4,
    }),
}

PROTECTED_GIT_BRANCHES: frozenset[str] = frozenset({"main", "master"})


def assert_can_read_task(
    user: AuthenticatedUser,
    *,
    task_created_by: str,
    task_id: str,
    has_approval_context: bool = False,
) -> None:
    """Enforce tenant-internal ownership & reviewer read boundaries for tasks and traces."""
    if user.role == Role.ADMIN or task_created_by == user.username:
        return
    if user.role == Role.LEAD_DESIGNER and has_approval_context:
        return
    raise TaskAccessDeniedError(
        f"User '{user.username}' (role={user.role.value}) is not permitted to access task '{task_id}'.",
        task_id=task_id,
        details={"role": user.role.value},
    )


def assert_can_cancel_task(
    user: AuthenticatedUser,
    *,
    task_created_by: str,
    task_id: str,
) -> None:
    """Only task owner or tenant ADMIN may cancel a task."""
    if user.role == Role.ADMIN or task_created_by == user.username:
        return
    raise TaskOwnershipError(
        f"User '{user.username}' cannot cancel task '{task_id}' owned by '{task_created_by}'.",
        task_id=task_id,
        details={"role": user.role.value},
    )


def assert_can_resume_task(
    user: AuthenticatedUser,
    *,
    task_created_by: str,
    task_id: str,
    required_permission: PermissionLevel,
) -> None:
    """Verify both role ceiling and owner/approver scope BEFORE moving task to RUNNING."""
    allowed_levels = ROLE_ALLOWED_LEVELS.get(user.role, frozenset())
    if required_permission not in allowed_levels:
        raise PolicyDeniedError(
            f"Role '{user.role.value}' is not authorized to resume task '{task_id}' requiring {required_permission.value}.",
            error_code="INSUFFICIENT_ROLE_PERMISSION",
            task_id=task_id,
            details={"role": user.role.value, "required_permission": required_permission.value},
        )
    if user.role in {Role.ADMIN, Role.LEAD_DESIGNER} or task_created_by == user.username:
        return
    raise TaskOwnershipError(
        f"User '{user.username}' is not permitted to resume task '{task_id}' owned by '{task_created_by}'.",
        task_id=task_id,
        details={"role": user.role.value},
    )


def assert_can_read_approval(
    user: AuthenticatedUser,
    *,
    requested_by: str,
    approval_id: str,
    task_id: str,
) -> None:
    """ADMIN and LEAD_DESIGNER can inspect tenant approvals; others only their own requests."""
    if user.role in {Role.ADMIN, Role.LEAD_DESIGNER} or requested_by == user.username:
        return
    raise PolicyDeniedError(
        f"User '{user.username}' is not permitted to view approval '{approval_id}'.",
        error_code="APPROVAL_ACCESS_DENIED",
        task_id=task_id,
        details={"approval_id": approval_id, "role": user.role.value},
    )


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str
    error_code: str | None = None
    consumed_approval_id: str | None = None


def read_current_git_branch(repo_root: Path) -> str:
    """Read-only git branch inspection for L3 isolated-branch guard."""
    try:
        proc = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


class PolicyEngine:
    """Deterministic L0-L4 authorization gateway; never relies on LLM prompts for security."""

    def __init__(
        self,
        *,
        approval_service: CopilotApprovalService,
        repo_root: Path,
        git_branch_provider: Callable[[Path], str] = read_current_git_branch,
    ) -> None:
        self._approval_service = approval_service
        self._repo_root = repo_root
        self._git_branch_provider = git_branch_provider

    async def authorize_in_session(
        self,
        session: AsyncSession,
        *,
        user: AuthenticatedUser,
        task_id: str,
        tool_name: str,
        permission_level: PermissionLevel,
        arguments: dict[str, Any],
        approval_id: str | None = None,
        policy_context: dict[str, Any] | None = None,
        schema_version: str = "v1",
    ) -> PolicyDecision:
        """Deterministic L0-L4 policy check inside caller's atomic DB transaction."""
        ctx = policy_context or {}

        # 1. Role ceiling check (never trust caller payload for privilege escalation)
        allowed_levels = ROLE_ALLOWED_LEVELS.get(user.role, frozenset())
        if permission_level not in allowed_levels:
            return PolicyDecision(
                allowed=False,
                error_code="INSUFFICIENT_ROLE_PERMISSION",
                reason=(
                    f"Role '{user.role.value}' is not authorized for {permission_level.value} "
                    f"tool '{tool_name}'."
                ),
            )

        # 2. L3 isolated-branch guard (must NEVER trust caller payload; always reads real repo branch)
        if permission_level == PermissionLevel.L3:
            branch = str(self._git_branch_provider(self._repo_root))
            if not branch or branch in PROTECTED_GIT_BRANCHES:
                return PolicyDecision(
                    allowed=False,
                    error_code="L3_PROTECTED_BRANCH_DENIED",
                    reason=(
                        f"L3 tool '{tool_name}' denied: current branch '{branch or 'UNKNOWN'}' "
                        "is protected or not an isolated feature/agent branch."
                    ),
                )
            if ctx.get("require_clean_worktree", False) and not ctx.get("worktree_clean", True):
                return PolicyDecision(
                    allowed=False,
                    error_code="L3_DIRTY_WORKTREE_DENIED",
                    reason=f"L3 tool '{tool_name}' denied: git worktree is dirty.",
                )

        # 3. L4 high-risk mandatory approval verification & atomic consumption in caller's TX
        if permission_level == PermissionLevel.L4:
            try:
                consumed = await self._approval_service.verify_and_consume_in_session(
                    session,
                    tenant_id=user.tenant_id,
                    task_id=task_id,
                    approval_id=approval_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    schema_version=schema_version,
                )
            except PolicyDeniedError as exc:
                return PolicyDecision(
                    allowed=False,
                    error_code=exc.error_code,
                    reason=exc.message,
                )
            return PolicyDecision(
                allowed=True,
                reason=(
                    f"Role '{user.role.value}' authorized for L4 tool '{tool_name}' "
                    f"via verified approval '{consumed.id}'."
                ),
                consumed_approval_id=consumed.id,
            )

        return PolicyDecision(
            allowed=True,
            reason=f"Role '{user.role.value}' allowed for {permission_level.value} tool '{tool_name}'.",
        )

    async def authorize(
        self,
        *,
        user: AuthenticatedUser,
        task_id: str,
        tool_name: str,
        permission_level: PermissionLevel,
        arguments: dict[str, Any],
        approval_id: str | None = None,
        policy_context: dict[str, Any] | None = None,
        schema_version: str = "v1",
    ) -> PolicyDecision:
        """Standalone wrapper opening a short transaction when invoked directly in unit tests."""
        async with self._approval_service._session_factory() as session:
            decision = await self.authorize_in_session(
                session,
                user=user,
                task_id=task_id,
                tool_name=tool_name,
                permission_level=permission_level,
                arguments=arguments,
                approval_id=approval_id,
                policy_context=policy_context,
                schema_version=schema_version,
            )
            if decision.allowed:
                await session.commit()
            else:
                await session.rollback()
            return decision
