"""Whitelist governed ToolRegistry with Pydantic validation, L0-L4 PolicyEngine,
idempotency replay, denied-call audit logging, and UNKNOWN_OUTCOME protection.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.copilot.canonical import compute_canonical_hash
from apps.forge_backend.copilot.policy import PolicyEngine, read_current_git_branch
from apps.forge_backend.copilot.provider import DeterministicStubProvider, ProposalProvider
from apps.forge_backend.game_data.loaders.canonical_loader import CanonicalGameDataLoader
from apps.forge_backend.copilot.state_machine import (
    CopilotError,
    IdempotencyConflictError,
    PermissionLevel,
    PolicyDeniedError,
    TERMINAL_TASK_STATUSES,
    TaskStatus,
    ToolExecutionInProgressError,
    ToolExecutionStatus,
    ToolPreviouslyFailedError,
    UnknownSideEffectError,
    UnknownToolOutcomeError,
    is_unique_constraint_violation,
    utc_now,
)
from apps.forge_backend.copilot.trace import redact_sensitive, redact_string
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.models.entities import CopilotTaskRun, CopilotToolCall

ToolHandler = Callable[[dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class CopilotToolSpec:
    name: str
    permission_level: PermissionLevel
    args_model: type[BaseModel]
    timeout_sec: float
    has_side_effect: bool
    execution_mode: str  # "real_readonly" | "mock"
    description: str
    handler: ToolHandler
    schema_version: str = "v1"


# ---- Strict Pydantic Argument Schemas (extra="forbid") ----


class ReadProjectStatusArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_card_count: bool = True


class DraftMockProposalArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_card_id: str = Field(..., min_length=2, max_length=64)
    proposed_note: str = Field(default="phase1-mock-note", max_length=200)
    project_snapshot: dict[str, Any] = Field(default_factory=dict)


class RunIsolatedCheckArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_card_id: str = Field(..., min_length=2, max_length=64)
    check_profile: str = Field(default="schema_and_reachability", max_length=64)


class ApplyIsolatedMockPatchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_file: str = Field(..., min_length=2, max_length=128)
    patch_note: str = Field(..., min_length=2, max_length=200)


class ApplyGovernedChangeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_card_id: str = Field(..., min_length=2, max_length=64)
    change_summary: str = Field(..., min_length=2, max_length=240)
    dry_run_only: bool = True


class VerifyGovernedChangeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_card_id: str = Field(..., min_length=2, max_length=64)
    change_receipt_id: str = Field(..., min_length=2, max_length=64)


class CopilotToolRegistry:
    """Executes only whitelisted tools through PolicyEngine with full audit ledger."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        policy_engine: PolicyEngine,
        repo_root: Path,
        proposal_provider: ProposalProvider | None = None,
        max_calls_per_task: int = 20,
    ) -> None:
        self._session_factory = session_factory
        self._policy = policy_engine
        self._repo_root = repo_root
        self._provider = proposal_provider or DeterministicStubProvider()
        self._max_calls_per_task = max_calls_per_task
        self._specs: dict[str, CopilotToolSpec] = {}
        # Observable in-memory counters for verifying zero duplicate mock side effects in tests
        self.mock_side_effect_counts: dict[str, int] = {}
        self.mock_applied_receipts: dict[str, dict[str, Any]] = {}
        self._register_builtin_tools()

    def _register_builtin_tools(self) -> None:
        async def _read_project_status(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
            card_count = 0
            if args.get("include_card_count", True):
                loader = CanonicalGameDataLoader(repo_root=self._repo_root)
                if (loader.releases_root / "active_release.json").is_file() or loader.canonical_dir.is_dir():
                    card_count = len(loader.load_card_dicts())
            return {
                "execution_mode": "real_readonly",
                "git_branch": read_current_git_branch(self._repo_root),
                "card_catalog_count": card_count,
                "game_title": "聊斋志异 · 五行铸剑",
            }

        async def _draft_mock_proposal(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
            return await self._provider.draft_change_proposal(
                target_card_id=args["target_card_id"],
                proposed_note=args["proposed_note"],
                project_snapshot=args.get("project_snapshot", {}),
            )

        async def _run_isolated_mock_check(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
            loader = CanonicalGameDataLoader(repo_root=self._repo_root)
            exists = False
            if (loader.releases_root / "active_release.json").is_file() or loader.canonical_dir.is_dir():
                cards = loader.load_card_dicts()
                exists = any(c.get("card_id") == args["target_card_id"] for c in cards)
            return {
                "execution_mode": "mock",
                "check_profile": args["check_profile"],
                "target_card_id": args["target_card_id"],
                "target_exists_in_catalog": exists,
                "production_files_modified": False,
                "passed": True,
            }

        async def _apply_isolated_mock_patch(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
            # Explicitly sandboxed mock patch: reject POSIX/Windows/UNC traversal and out-of-root targets
            target = str(args["target_file"]).strip()
            if (
                not target
                or "\x00" in target
                or "\\" in target
                or ".." in target.split("/")
                or ".." in target
                or target.startswith("/")
                or ":" in target
            ):
                raise ValueError("Path traversal rejected by L3 sandbox guard.")
            sandbox_root = self._repo_root.resolve()
            resolved = (sandbox_root / target).resolve()
            if not resolved.is_relative_to(sandbox_root):
                raise ValueError("Target escapes repository sandbox root.")
            return {
                "execution_mode": "mock",
                "sandbox_only": True,
                "target_file": target,
                "diff_summary": f"MOCK_DIFF({target}): {args['patch_note']}",
                "rollback_token": f"rb_{uuid.uuid4().hex[:10]}",
            }

        async def _apply_governed_change(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
            task_id = str(ctx["task_id"])
            self.mock_side_effect_counts[task_id] = self.mock_side_effect_counts.get(task_id, 0) + 1
            receipt_id = f"rcpt_{uuid.uuid4().hex[:12]}"
            receipt = {
                "execution_mode": "mock",
                "receipt_id": receipt_id,
                "target_card_id": args["target_card_id"],
                "change_summary": args["change_summary"],
                "dry_run_only": bool(args.get("dry_run_only", True)),
                "side_effect_execution_count": self.mock_side_effect_counts[task_id],
            }
            self.mock_applied_receipts[receipt_id] = receipt
            return receipt

        async def _verify_governed_change(args: dict[str, Any], _ctx: dict[str, Any]) -> dict[str, Any]:
            rcpt = self.mock_applied_receipts.get(args["change_receipt_id"])
            return {
                "execution_mode": "mock",
                "verified": rcpt is not None and rcpt.get("target_card_id") == args["target_card_id"],
                "change_receipt_id": args["change_receipt_id"],
                "target_card_id": args["target_card_id"],
            }

        for spec in (
            CopilotToolSpec(
                name="project.read_status",
                permission_level=PermissionLevel.L0,
                args_model=ReadProjectStatusArgs,
                timeout_sec=5.0,
                has_side_effect=False,
                execution_mode="real_readonly",
                description="Read-only inspection of repository branch and card catalog count.",
                handler=_read_project_status,
            ),
            CopilotToolSpec(
                name="proposal.draft_mock_change",
                permission_level=PermissionLevel.L1,
                args_model=DraftMockProposalArgs,
                timeout_sec=5.0,
                has_side_effect=False,
                execution_mode="mock",
                description="Generate a deterministic mock change proposal via ProposalProvider stub.",
                handler=_draft_mock_proposal,
            ),
            CopilotToolSpec(
                name="qa.run_isolated_mock_check",
                permission_level=PermissionLevel.L2,
                args_model=RunIsolatedCheckArgs,
                timeout_sec=10.0,
                has_side_effect=False,
                execution_mode="mock",
                description="Run isolated non-mutating check against target card metadata.",
                handler=_run_isolated_mock_check,
            ),
            CopilotToolSpec(
                name="git.apply_isolated_mock_patch",
                permission_level=PermissionLevel.L3,
                args_model=ApplyIsolatedMockPatchArgs,
                timeout_sec=10.0,
                has_side_effect=True,
                execution_mode="mock",
                description="Mock L3 sandbox patch guarded by isolated git branch check.",
                handler=_apply_isolated_mock_patch,
            ),
            CopilotToolSpec(
                name="mock.apply_governed_change",
                permission_level=PermissionLevel.L4,
                args_model=ApplyGovernedChangeArgs,
                timeout_sec=1.5,
                has_side_effect=True,
                execution_mode="mock",
                description="Mock L4 high-risk change requiring verified payload-bound human approval.",
                handler=_apply_governed_change,
            ),
            CopilotToolSpec(
                name="mock.verify_governed_change",
                permission_level=PermissionLevel.L0,
                args_model=VerifyGovernedChangeArgs,
                timeout_sec=5.0,
                has_side_effect=False,
                execution_mode="mock",
                description="Read-only verification of applied mock governed change receipt.",
                handler=_verify_governed_change,
            ),
        ):
            self.register(spec)

    def register(self, spec: CopilotToolSpec) -> None:
        self._specs[spec.name] = spec

    def normalize_arguments(self, tool_name: str, arguments: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """Validate & normalize tool arguments using the tool's authoritative Pydantic schema."""
        spec = self._specs.get(tool_name)
        if spec is None:
            raise PolicyDeniedError(
                f"Tool '{tool_name}' is not in the Copilot whitelist.",
                error_code="TOOL_NOT_WHITELISTED",
            )
        validated = spec.args_model.model_validate(arguments)
        clean_args = validated.model_dump(mode="json", exclude_none=True)
        return clean_args, spec.schema_version

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "permission_level": s.permission_level.value,
                "timeout_sec": s.timeout_sec,
                "has_side_effect": s.has_side_effect,
                "execution_mode": s.execution_mode,
                "description": s.description,
            }
            for s in self._specs.values()
        ]

    async def _record_denied(
        self,
        *,
        user: AuthenticatedUser,
        task_id: str,
        step_id: str | None,
        tool_name: str,
        idempotency_key: str,
        arguments: dict[str, Any],
        permission_level: str,
        reason: str,
        approval_id: str | None,
    ) -> None:
        async with self._session_factory() as session:
            # Make denied audit key unique so repeated denied probes are always captured
            denied_key = f"{idempotency_key}:denied:{uuid.uuid4().hex[:8]}"
            row = CopilotToolCall(
                id=f"tcl_{uuid.uuid4().hex[:16]}",
                task_id=task_id,
                step_id=step_id,
                tenant_id=user.tenant_id,
                actor_user_id=user.username,
                tool_name=tool_name,
                idempotency_key=denied_key,
                arguments_summary_json=redact_sensitive(arguments),
                payload_sha256=compute_canonical_hash(
                    scope="tool",
                    name=tool_name,
                    payload=arguments if isinstance(arguments, dict) else {"raw": str(arguments)},
                ),
                permission_level=permission_level,
                authorization_result="DENIED",
                authorization_reason=redact_string(reason),
                approval_id=approval_id,
                execution_status=ToolExecutionStatus.DENIED.value,
                duration_ms=0,
                error_summary=redact_string(reason),
                created_at=utc_now(),
            )
            session.add(row)
            await session.commit()

    @staticmethod
    def _resolve_existing_tool_call(
        existing: CopilotToolCall,
        *,
        tool_name: str,
        payload_hash: str,
        idempotency_key: str,
        task_id: str,
    ) -> dict[str, Any]:
        """Enforce strict payload/tool match and status semantics for idempotency hits."""
        if existing.tool_name != tool_name or existing.payload_sha256 != payload_hash:
            raise IdempotencyConflictError(
                f"Tool idempotency_key '{idempotency_key}' was already bound to "
                f"tool='{existing.tool_name}' with a different canonical payload.",
                task_id=task_id,
                details={
                    "idempotency_key": idempotency_key,
                    "existing_tool_name": existing.tool_name,
                    "requested_tool_name": tool_name,
                },
            )
        if existing.execution_status == ToolExecutionStatus.SUCCEEDED.value:
            return {
                "idempotent_replay": True,
                "tool_call_id": existing.id,
                "result": dict(existing.result_summary_json or {}),
            }
        if existing.execution_status == ToolExecutionStatus.UNKNOWN_OUTCOME.value:
            raise UnknownToolOutcomeError(tool_name, idempotency_key, task_id=task_id)
        if existing.execution_status == ToolExecutionStatus.STARTED.value:
            raise ToolExecutionInProgressError(tool_name, idempotency_key, task_id=task_id)
        if existing.execution_status == ToolExecutionStatus.FAILED.value:
            raise ToolPreviouslyFailedError(tool_name, idempotency_key, task_id=task_id)
        raise IdempotencyConflictError(
            f"Tool idempotency_key '{idempotency_key}' is in non-replayable status '{existing.execution_status}'.",
            task_id=task_id,
        )

    async def invoke(
        self,
        *,
        user: AuthenticatedUser,
        task_id: str,
        step_id: str | None,
        tool_name: str,
        arguments: dict[str, Any],
        idempotency_key: str,
        approval_id: str | None = None,
        policy_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # 1. Whitelist check (unknown tool -> audited DENIED)
        spec = self._specs.get(tool_name)
        if spec is None:
            reason = f"Tool '{tool_name}' is not in the Copilot whitelist."
            await self._record_denied(
                user=user,
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                arguments=arguments,
                permission_level="UNKNOWN",
                reason=reason,
                approval_id=approval_id,
            )
            raise PolicyDeniedError(reason, error_code="TOOL_NOT_WHITELISTED", task_id=task_id)

        # 2. Strict Pydantic argument validation (extra="forbid") + unified canonical hash
        try:
            validated = spec.args_model.model_validate(arguments)
            clean_args = validated.model_dump(mode="json", exclude_none=True)
        except ValidationError as exc:
            reason = f"Invalid arguments for tool '{tool_name}': {exc.errors()[0]['msg']}"
            await self._record_denied(
                user=user,
                task_id=task_id,
                step_id=step_id,
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                arguments=arguments,
                permission_level=spec.permission_level.value,
                reason=reason,
                approval_id=approval_id,
            )
            raise CopilotError(
                error_code="TOOL_ARGUMENT_VALIDATION_FAILED",
                message=reason,
                http_status=422,
                task_id=task_id,
            ) from exc

        payload_hash = compute_canonical_hash(
            scope="tool",
            name=tool_name,
            payload=clean_args,
            schema_version=spec.schema_version,
        )

        # 3. Single Atomic TX-Reserve:
        #    Task tenant/state verify -> Idempotency check -> Budget check ->
        #    Policy + L4 SQL-CAS approval consumption -> ToolCall STARTED insert -> COMMIT.
        #    DB transaction atomically binds approval consumption to STARTED reservation;
        #    external side effects run strictly AFTER commit and are NOT covered by DB TX.
        tool_call_id = f"tcl_{uuid.uuid4().hex[:16]}"
        denied_reason: str | None = None
        denied_code: str = "POLICY_DENIED"
        need_reread_after_unique = False

        async with self._session_factory() as session:
            # 3a. Verify bound task belongs to tenant (and block L4 on terminal tasks once approval is supplied)
            task_row = await session.scalar(
                select(CopilotTaskRun).where(
                    CopilotTaskRun.id == task_id,
                    CopilotTaskRun.tenant_id == user.tenant_id,
                )
            )
            if task_row is None:
                denied_reason = f"Task '{task_id}' does not exist in tenant '{user.tenant_id}'."
                denied_code = "TASK_TENANT_MISMATCH"
                await session.rollback()
            else:
                # 3b. Idempotency & UNKNOWN_OUTCOME guard BEFORE touching approval
                existing = await session.scalar(
                    select(CopilotToolCall).where(
                        CopilotToolCall.tenant_id == user.tenant_id,
                        CopilotToolCall.task_id == task_id,
                        CopilotToolCall.idempotency_key == idempotency_key,
                    )
                )
                if existing is not None:
                    return self._resolve_existing_tool_call(
                        existing,
                        tool_name=tool_name,
                        payload_hash=payload_hash,
                        idempotency_key=idempotency_key,
                        task_id=task_id,
                    )

                # 3c. Enforce per-task call count budget
                call_count = int(
                    await session.scalar(
                        select(func.count(CopilotToolCall.id)).where(
                            CopilotToolCall.tenant_id == user.tenant_id,
                            CopilotToolCall.task_id == task_id,
                        )
                    )
                    or 0
                )
                if call_count >= self._max_calls_per_task:
                    denied_reason = f"Task '{task_id}' exceeded max tool calls limit ({self._max_calls_per_task})."
                    denied_code = "TOOL_CALL_LIMIT_EXCEEDED"
                    await session.rollback()
                elif (
                    spec.permission_level == PermissionLevel.L4
                    and approval_id is not None
                    and TaskStatus(task_row.status) in TERMINAL_TASK_STATUSES
                ):
                    denied_reason = (
                        f"Cannot execute L4 tool '{tool_name}' on terminal task '{task_id}' "
                        f"(status={task_row.status})."
                    )
                    denied_code = "TASK_ALREADY_TERMINAL"
                    await session.rollback()
                else:
                    # 3d. Deterministic PolicyEngine authorization + L4 SQL CAS inside SAME session
                    decision = await self._policy.authorize_in_session(
                        session,
                        user=user,
                        task_id=task_id,
                        tool_name=tool_name,
                        permission_level=spec.permission_level,
                        arguments=clean_args,
                        approval_id=approval_id,
                        policy_context=policy_context,
                        schema_version=spec.schema_version,
                    )
                    if not decision.allowed:
                        denied_reason = decision.reason
                        denied_code = decision.error_code or "POLICY_DENIED"
                        await session.rollback()
                    else:
                        # 3e. Insert STARTED reservation row in SAME transaction as L4 approval consumption
                        row = CopilotToolCall(
                            id=tool_call_id,
                            task_id=task_id,
                            step_id=step_id,
                            tenant_id=user.tenant_id,
                            actor_user_id=user.username,
                            tool_name=tool_name,
                            idempotency_key=idempotency_key,
                            arguments_summary_json=redact_sensitive(clean_args),
                            payload_sha256=payload_hash,
                            permission_level=spec.permission_level.value,
                            authorization_result="ALLOWED",
                            authorization_reason=redact_string(decision.reason),
                            approval_id=decision.consumed_approval_id or approval_id,
                            execution_status=ToolExecutionStatus.STARTED.value,
                            duration_ms=0,
                            created_at=utc_now(),
                        )
                        session.add(row)
                        try:
                            await session.commit()
                        except IntegrityError as exc:
                            await session.rollback()
                            if not is_unique_constraint_violation(exc, "uq_copilot_tool_task_idem"):
                                raise
                            need_reread_after_unique = True
                        except Exception:
                            await session.rollback()
                            raise

        if denied_reason is not None:
            if denied_code != "TASK_TENANT_MISMATCH":
                await self._record_denied(
                    user=user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name=tool_name,
                    idempotency_key=idempotency_key,
                    arguments=clean_args,
                    permission_level=spec.permission_level.value,
                    reason=denied_reason,
                    approval_id=approval_id,
                )
            raise PolicyDeniedError(denied_reason, error_code=denied_code, task_id=task_id)

        if need_reread_after_unique:
            async with self._session_factory() as session:
                winner = await session.scalar(
                    select(CopilotToolCall).where(
                        CopilotToolCall.tenant_id == user.tenant_id,
                        CopilotToolCall.task_id == task_id,
                        CopilotToolCall.idempotency_key == idempotency_key,
                    )
                )
                if winner is None:
                    raise ToolExecutionInProgressError(tool_name, idempotency_key, task_id=task_id)
                return self._resolve_existing_tool_call(
                    winner,
                    tool_name=tool_name,
                    payload_hash=payload_hash,
                    idempotency_key=idempotency_key,
                    task_id=task_id,
                )

        # 4. Execute handler OUTSIDE DB transaction with strict timeout
        t0 = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                spec.handler(clean_args, {"task_id": task_id, "step_id": step_id, "user": user}),
                timeout=spec.timeout_sec,
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            # 5. TX-Complete with SQL CAS on execution_status='STARTED'
            async with self._session_factory() as session:
                await session.execute(
                    update(CopilotToolCall)
                    .where(
                        CopilotToolCall.id == tool_call_id,
                        CopilotToolCall.tenant_id == user.tenant_id,
                        CopilotToolCall.execution_status == ToolExecutionStatus.STARTED.value,
                    )
                    .values(
                        execution_status=ToolExecutionStatus.SUCCEEDED.value,
                        duration_ms=elapsed_ms,
                        result_summary_json=redact_sensitive(result),
                    )
                )
                await session.commit()
            return {
                "idempotent_replay": False,
                "tool_call_id": tool_call_id,
                "result": result,
            }
        except (TimeoutError, asyncio.TimeoutError, UnknownSideEffectError) as exc:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            new_status = (
                ToolExecutionStatus.UNKNOWN_OUTCOME.value
                if spec.has_side_effect
                else ToolExecutionStatus.FAILED.value
            )
            err_msg = redact_string(f"{type(exc).__name__}: {exc}")
            async with self._session_factory() as session:
                await session.execute(
                    update(CopilotToolCall)
                    .where(
                        CopilotToolCall.id == tool_call_id,
                        CopilotToolCall.tenant_id == user.tenant_id,
                        CopilotToolCall.execution_status == ToolExecutionStatus.STARTED.value,
                    )
                    .values(
                        execution_status=new_status,
                        duration_ms=elapsed_ms,
                        error_summary=err_msg,
                    )
                )
                await session.commit()
            if spec.has_side_effect:
                raise UnknownToolOutcomeError(tool_name, idempotency_key, task_id=task_id) from exc
            raise CopilotError(
                error_code="TOOL_TIMEOUT",
                message=f"Tool '{tool_name}' timed out after {spec.timeout_sec}s.",
                http_status=504,
                task_id=task_id,
            ) from exc
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            err_msg = redact_string(f"{type(exc).__name__}: {exc}")
            async with self._session_factory() as session:
                await session.execute(
                    update(CopilotToolCall)
                    .where(
                        CopilotToolCall.id == tool_call_id,
                        CopilotToolCall.tenant_id == user.tenant_id,
                        CopilotToolCall.execution_status == ToolExecutionStatus.STARTED.value,
                    )
                    .values(
                        execution_status=ToolExecutionStatus.FAILED.value,
                        duration_ms=elapsed_ms,
                        error_summary=err_msg,
                    )
                )
                await session.commit()
            raise

    async def mark_stale_started_as_unknown(
        self,
        *,
        tenant_id: str,
        task_id: str,
        reason: str = "Process crashed after STARTED reservation; external side-effect outcome unknown.",
    ) -> int:
        """Promote orphaned STARTED records after a crash into UNKNOWN_OUTCOME (side-effect) or FAILED."""
        updated = 0
        async with self._session_factory() as session:
            rows = (
                await session.scalars(
                    select(CopilotToolCall).where(
                        CopilotToolCall.tenant_id == tenant_id,
                        CopilotToolCall.task_id == task_id,
                        CopilotToolCall.execution_status == ToolExecutionStatus.STARTED.value,
                    )
                )
            ).all()
            for r in rows:
                spec = self._specs.get(r.tool_name)
                target_status = (
                    ToolExecutionStatus.UNKNOWN_OUTCOME.value
                    if (spec is None or spec.has_side_effect)
                    else ToolExecutionStatus.FAILED.value
                )
                res = await session.execute(
                    update(CopilotToolCall)
                    .where(
                        CopilotToolCall.id == r.id,
                        CopilotToolCall.tenant_id == tenant_id,
                        CopilotToolCall.execution_status == ToolExecutionStatus.STARTED.value,
                    )
                    .values(
                        execution_status=target_status,
                        error_summary=redact_string(reason),
                    )
                )
                updated += int(res.rowcount or 0)
            await session.commit()
        return updated

    async def reconcile_unknown_outcome(
        self,
        *,
        user: AuthenticatedUser,
        tool_call_id: str,
        resolution: str,
        reason: str,
    ) -> CopilotToolCall:
        """Controlled ADMIN-only reconciliation for UNKNOWN_OUTCOME tool calls after manual audit."""
        if user.role != Role.ADMIN:
            raise PolicyDeniedError(
                f"Role '{user.role.value}' is not authorized to reconcile UNKNOWN_OUTCOME tool calls.",
                error_code="RECONCILIATION_FORBIDDEN",
            )
        if resolution not in {"CONFIRMED_SUCCEEDED", "CONFIRMED_NOT_EXECUTED"}:
            raise CopilotError(
                error_code="INVALID_RECONCILIATION_RESOLUTION",
                message="resolution must be 'CONFIRMED_SUCCEEDED' or 'CONFIRMED_NOT_EXECUTED'.",
                http_status=422,
            )
        target_status = (
            ToolExecutionStatus.SUCCEEDED.value
            if resolution == "CONFIRMED_SUCCEEDED"
            else ToolExecutionStatus.FAILED.value
        )
        now = utc_now()
        async with self._session_factory() as session:
            row = await session.scalar(
                select(CopilotToolCall).where(
                    CopilotToolCall.id == tool_call_id,
                    CopilotToolCall.tenant_id == user.tenant_id,
                )
            )
            if row is None:
                raise CopilotError(
                    error_code="TOOL_CALL_NOT_FOUND",
                    message=f"ToolCall '{tool_call_id}' not found in tenant.",
                    http_status=404,
                )
            row_task_id = row.task_id
            if row.execution_status != ToolExecutionStatus.UNKNOWN_OUTCOME.value:
                raise CopilotError(
                    error_code="INVALID_RECONCILIATION_STATE",
                    message=f"ToolCall '{tool_call_id}' is in status '{row.execution_status}', expected UNKNOWN_OUTCOME.",
                    http_status=409,
                    task_id=row_task_id,
                )
            audit_payload = {
                "reconciled": True,
                "resolution": resolution,
                "reconciled_by": user.username,
                "reconciled_at": now.isoformat(),
                "reason": redact_string(reason),
            }
            res = await session.execute(
                update(CopilotToolCall)
                .where(
                    CopilotToolCall.id == tool_call_id,
                    CopilotToolCall.tenant_id == user.tenant_id,
                    CopilotToolCall.execution_status == ToolExecutionStatus.UNKNOWN_OUTCOME.value,
                )
                .values(
                    execution_status=target_status,
                    result_summary_json=audit_payload if resolution == "CONFIRMED_SUCCEEDED" else row.result_summary_json,
                    error_summary=None if resolution == "CONFIRMED_SUCCEEDED" else redact_string(f"RECONCILED_NOT_EXECUTED: {reason}"),
                )
            )
            if res.rowcount != 1:
                await session.rollback()
                raise CopilotError(
                    error_code="RECONCILIATION_CAS_CONFLICT",
                    message=f"Concurrent reconciliation conflict for ToolCall '{tool_call_id}'.",
                    http_status=409,
                    task_id=row_task_id,
                )
            await session.commit()
            await session.refresh(row)
            return row
