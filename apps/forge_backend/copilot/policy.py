"""Unified L0-L4 Policy Engine for Phase 1 Copilot (local dev RBAC + L3 Git guard + L4 approval)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.state_machine import PermissionLevel, PolicyDeniedError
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
    ) -> PolicyDecision:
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

        # 3. L4 high-risk mandatory approval verification & atomic consumption
        if permission_level == PermissionLevel.L4:
            try:
                consumed = await self._approval_service.verify_and_consume_for_l4(
                    tenant_id=user.tenant_id,
                    task_id=task_id,
                    approval_id=approval_id,
                    tool_name=tool_name,
                    arguments=arguments,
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
