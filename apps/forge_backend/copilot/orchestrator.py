"""Generic LangGraph-backed CopilotOrchestrator with persistent SQLite checkpoints,
strict 7-state lifecycle, timeout/cancel/restart recovery, and idempotent resume.
"""

from __future__ import annotations

import asyncio
import uuid
import weakref
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.copilot.approvals import CopilotApprovalService
from apps.forge_backend.copilot.canonical import compute_canonical_hash
from apps.forge_backend.copilot.policy import (
    assert_can_cancel_task,
    assert_can_read_task,
    assert_can_resume_task,
)
from apps.forge_backend.copilot.state_machine import (
    ApprovalStatus,
    ApprovalValidationError,
    CopilotError,
    IdempotencyConflictError,
    InvalidStateTransitionError,
    PermissionLevel,
    PolicyDeniedError,
    TaskCASConflictError,
    TaskNotFoundError,
    TaskStatus,
    UnknownToolOutcomeError,
    as_utc,
    is_unique_constraint_violation,
    utc_now,
    validate_task_transition,
)
from apps.forge_backend.copilot.tools import CopilotToolRegistry
from apps.forge_backend.copilot.trace import (
    CopilotTraceService,
    redact_sensitive,
    redact_string,
    validate_or_generate_request_id,
)
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.models.entities import CopilotApprovalRecord, CopilotTaskRun


class CopilotWorkflowState(TypedDict, total=False):
    task_id: str
    tenant_id: str
    task_type: str
    execution_mode: str
    actor_user: dict[str, Any]
    input_payload: dict[str, Any]
    approval_ttl_seconds: int
    project_snapshot: dict[str, Any]
    check_result: dict[str, Any]
    proposal: dict[str, Any]
    approval_id: str
    resume_command: dict[str, Any]
    applied_result: dict[str, Any]
    verification_result: dict[str, Any]
    final_output: dict[str, Any]


WorkflowBuilder = Callable[["CopilotOrchestrator"], StateGraph]

_FORBIDDEN_CONTROL_KEYS: frozenset[str] = frozenset({
    "git_branch_override",
    "execution_payload_override",
    "simulate_sleep_sec",
    "simulate_error",
    "simulate_l4_failure",
    "simulate_failure",
})


def _reject_forbidden_keys(value: Any) -> Any:
    if isinstance(value, dict):
        for k, v in value.items():
            kl = str(k).lower()
            if kl in _FORBIDDEN_CONTROL_KEYS or kl.startswith("simulate_"):
                raise ValueError(f"Forbidden test/control parameter '{k}' is not permitted in production API.")
            _reject_forbidden_keys(v)
    elif isinstance(value, list):
        for item in value:
            _reject_forbidden_keys(item)
    return value


class _BaseTaskInputPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _reject_forbidden_keys(v)


class ReadonlyStatusCheckInput(_BaseTaskInputPayload):
    include_card_count: bool = True


class L3IsolatedPatchInput(_BaseTaskInputPayload):
    target_file: str = Field(default="docs/mock_note.md", min_length=2, max_length=128)
    patch_note: str = Field(default="phase1-sandbox-patch", min_length=2, max_length=200)


class MockGovernedChangeInput(_BaseTaskInputPayload):
    target_card_id: str = Field(default="CARD_EmberSlash", min_length=2, max_length=64)
    proposed_note: str = Field(default="phase1-governed-mock-note", max_length=200)


TASK_INPUT_SCHEMAS: dict[str, type[BaseModel]] = {
    "readonly_status_check": ReadonlyStatusCheckInput,
    "l3_isolated_patch_demo": L3IsolatedPatchInput,
    "mock_governed_change_demo": MockGovernedChangeInput,
}


def _serialize_user(user: AuthenticatedUser) -> dict[str, Any]:
    return {
        "user_id": user.user_id,
        "tenant_id": user.tenant_id,
        "username": user.username,
        "role": user.role.value,
    }


def _deserialize_user(raw: dict[str, Any]) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=str(raw["user_id"]),
        tenant_id=str(raw["tenant_id"]),
        username=str(raw["username"]),
        role=Role(str(raw["role"])),
    )


class CopilotOrchestrator:
    """Authoritative task orchestrator combining business DB truth with LangGraph checkpoints."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        checkpoint_db_path: str | Path,
        trace_service: CopilotTraceService,
        approval_service: CopilotApprovalService,
        tool_registry: CopilotToolRegistry,
        default_approval_ttl_seconds: int = 600,
    ) -> None:
        self._session_factory = session_factory
        self.checkpoint_db_path = str(checkpoint_db_path)
        Path(self.checkpoint_db_path).parent.mkdir(parents=True, exist_ok=True)
        self._trace = trace_service
        self._approvals = approval_service
        self._tools = tool_registry
        self._default_approval_ttl = default_approval_ttl_seconds
        self._workflows: dict[str, WorkflowBuilder] = {}
        self._workflow_modes: dict[str, str] = {}
        self._loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            weakref.WeakKeyDictionary()
        )
        self._register_builtin_workflows()

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._loop_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._loop_locks[loop] = lock
        return lock

    def register_workflow(
        self,
        task_type: str,
        builder: WorkflowBuilder,
        *,
        execution_mode: str = "mock",
    ) -> None:
        self._workflows[task_type] = builder
        self._workflow_modes[task_type] = execution_mode

    def list_workflow_types(self) -> list[str]:
        return sorted(self._workflows.keys())

    def _register_builtin_workflows(self) -> None:
        self.register_workflow(
            "mock_governed_change_demo",
            self._build_mock_governed_change_graph,
            execution_mode="mock",
        )
        self.register_workflow(
            "readonly_status_check",
            self._build_readonly_status_graph,
            execution_mode="real_readonly",
        )
        self.register_workflow(
            "l3_isolated_patch_demo",
            self._build_l3_patch_graph,
            execution_mode="mock",
        )

    # ---- Built-in LangGraph Workflow Builders ----

    def _build_readonly_status_graph(self, _orch: "CopilotOrchestrator") -> StateGraph:
        graph = StateGraph(CopilotWorkflowState)

        async def step_read_status(state: CopilotWorkflowState) -> dict[str, Any]:
            user = _deserialize_user(state["actor_user"])
            task_id = state["task_id"]
            inp = state["input_payload"]
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=1,
                step_name="read_project_status",
                input_summary=inp,
            )
            try:
                out = await self._tools.invoke(
                    user=user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="project.read_status",
                    arguments={"include_card_count": bool(inp.get("include_card_count", True))},
                    idempotency_key=f"{task_id}:step1:read_status",
                )
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=out)
                return {"project_snapshot": out["result"], "final_output": out["result"]}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        graph.add_node("read_project_status", step_read_status)
        graph.add_edge(START, "read_project_status")
        graph.add_edge("read_project_status", END)
        return graph

    def _build_l3_patch_graph(self, _orch: "CopilotOrchestrator") -> StateGraph:
        graph = StateGraph(CopilotWorkflowState)

        async def step_apply_l3(state: CopilotWorkflowState) -> dict[str, Any]:
            user = _deserialize_user(state["actor_user"])
            task_id = state["task_id"]
            inp = state["input_payload"]
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=1,
                step_name="apply_isolated_mock_patch",
                input_summary=inp,
            )
            try:
                out = await self._tools.invoke(
                    user=user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="git.apply_isolated_mock_patch",
                    arguments={
                        "target_file": str(inp.get("target_file", "docs/mock_note.md")),
                        "patch_note": str(inp.get("patch_note", "phase1-sandbox-patch")),
                    },
                    idempotency_key=f"{task_id}:step1:l3_patch",
                )
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=out)
                return {"final_output": out["result"]}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        graph.add_node("apply_isolated_mock_patch", step_apply_l3)
        graph.add_edge(START, "apply_isolated_mock_patch")
        graph.add_edge("apply_isolated_mock_patch", END)
        return graph

    def _build_mock_governed_change_graph(self, _orch: "CopilotOrchestrator") -> StateGraph:
        """Full Phase 1 demonstration workflow executed natively through LangGraph + AsyncSqliteSaver:
        read_status(L0) -> isolated_check(L2) -> draft_proposal(L1) -> prepare_approval ->
        wait_approval(interrupt) -> execute_governed_change(L4) -> verify_outcome(L0).
        """
        graph = StateGraph(CopilotWorkflowState)

        async def step_read_project_status(state: CopilotWorkflowState) -> dict[str, Any]:
            user = _deserialize_user(state["actor_user"])
            task_id = state["task_id"]
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=1,
                step_name="read_project_status",
                input_summary={"include_card_count": True},
            )
            try:
                out = await self._tools.invoke(
                    user=user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="project.read_status",
                    arguments={"include_card_count": True},
                    idempotency_key=f"{task_id}:step1:read_status",
                )
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=out)
                return {"project_snapshot": out["result"]}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        async def step_run_isolated_check(state: CopilotWorkflowState) -> dict[str, Any]:
            user = _deserialize_user(state["actor_user"])
            task_id = state["task_id"]
            target_card_id = str(state["input_payload"].get("target_card_id", "CARD_EmberSlash"))
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=2,
                step_name="run_isolated_check",
                input_summary={"target_card_id": target_card_id},
            )
            try:
                out = await self._tools.invoke(
                    user=user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="qa.run_isolated_mock_check",
                    arguments={"target_card_id": target_card_id},
                    idempotency_key=f"{task_id}:step2:isolated_check",
                )
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=out)
                return {"check_result": out["result"]}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        async def step_draft_proposal(state: CopilotWorkflowState) -> dict[str, Any]:
            user = _deserialize_user(state["actor_user"])
            task_id = state["task_id"]
            inp = state["input_payload"]
            target_card_id = str(inp.get("target_card_id", "CARD_EmberSlash"))
            proposed_note = str(inp.get("proposed_note", "phase1-governed-mock-note"))
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=3,
                step_name="draft_change_proposal",
                input_summary={"target_card_id": target_card_id, "proposed_note": proposed_note},
            )
            try:
                out = await self._tools.invoke(
                    user=user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="proposal.draft_mock_change",
                    arguments={
                        "target_card_id": target_card_id,
                        "proposed_note": proposed_note,
                        "project_snapshot": state.get("project_snapshot", {}),
                    },
                    idempotency_key=f"{task_id}:step3:draft_proposal",
                )
                proposal = dict(out["result"])
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=proposal)
                return {"proposal": proposal}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        async def step_prepare_approval(state: CopilotWorkflowState) -> dict[str, Any]:
            user = _deserialize_user(state["actor_user"])
            task_id = state["task_id"]
            proposal = state["proposal"]
            clean_payload, schema_ver = self._tools.normalize_arguments(
                proposal["proposed_action"],
                proposal["proposed_payload"],
            )
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=4,
                step_name="request_human_approval",
                input_summary={
                    "requested_action": proposal["proposed_action"],
                    "proposed_payload": clean_payload,
                },
            )
            approval = await self._approvals.create_or_get_approval(
                tenant_id=state["tenant_id"],
                task_id=task_id,
                idempotency_key=f"apr-{task_id}-step4",
                requested_action=proposal["proposed_action"],
                action_payload=clean_payload,
                required_permission=PermissionLevel.L4.value,
                requested_by=user.username,
                ttl_seconds=state.get("approval_ttl_seconds", self._default_approval_ttl),
                schema_version=schema_ver,
            )
            await self._trace.finish_step(
                step_id=step_id,
                status="WAITING_APPROVAL",
                output_summary={
                    "approval_id": approval.id,
                    "payload_hash": approval.payload_hash,
                    "required_permission": approval.required_permission,
                },
            )
            return {"approval_id": approval.id}

        async def step_wait_approval(state: CopilotWorkflowState) -> dict[str, Any]:
            # Pure interrupt node: zero side effects before interrupt() so LangGraph resume replay is 100% clean
            resume_val = interrupt({
                "task_id": state["task_id"],
                "approval_id": state["approval_id"],
                "requested_action": state["proposal"]["proposed_action"],
                "required_permission": PermissionLevel.L4.value,
            })
            return {"resume_command": dict(resume_val)}

        async def step_execute_governed_change(state: CopilotWorkflowState) -> dict[str, Any]:
            task_id = state["task_id"]
            resume_cmd = state.get("resume_command") or {}
            exec_user = _deserialize_user(resume_cmd["executor_user"])
            approval_id = str(resume_cmd.get("approval_id") or state["approval_id"])
            action_payload = dict(state["proposal"]["proposed_payload"])

            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=5,
                step_name="execute_governed_change",
                input_summary={"approval_id": approval_id, "payload": action_payload},
            )
            try:
                out = await self._tools.invoke(
                    user=exec_user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="mock.apply_governed_change",
                    arguments=action_payload,
                    idempotency_key=f"{task_id}:step5:apply_governed_change",
                    approval_id=approval_id,
                )
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=out)
                return {"applied_result": out["result"]}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        async def step_verify_outcome(state: CopilotWorkflowState) -> dict[str, Any]:
            task_id = state["task_id"]
            resume_cmd = state.get("resume_command") or {}
            exec_user = _deserialize_user(resume_cmd["executor_user"])
            applied = state["applied_result"]
            step_id = await self._trace.start_step(
                task_id=task_id,
                step_index=6,
                step_name="verify_outcome",
                input_summary={"receipt_id": applied["receipt_id"]},
            )
            try:
                out = await self._tools.invoke(
                    user=exec_user,
                    task_id=task_id,
                    step_id=step_id,
                    tool_name="mock.verify_governed_change",
                    arguments={
                        "target_card_id": applied["target_card_id"],
                        "change_receipt_id": applied["receipt_id"],
                    },
                    idempotency_key=f"{task_id}:step6:verify_outcome",
                )
                final_out = {
                    "execution_mode": "mock",
                    "applied_result": applied,
                    "verification": out["result"],
                }
                await self._trace.finish_step(step_id=step_id, status="SUCCEEDED", output_summary=final_out)
                return {"verification_result": out["result"], "final_output": final_out}
            except Exception as exc:
                await self._trace.finish_step(step_id=step_id, status="FAILED", error_summary=str(exc))
                raise

        graph.add_node("read_project_status", step_read_project_status)
        graph.add_node("run_isolated_check", step_run_isolated_check)
        graph.add_node("draft_change_proposal", step_draft_proposal)
        graph.add_node("prepare_approval", step_prepare_approval)
        graph.add_node("wait_approval", step_wait_approval)
        graph.add_node("execute_governed_change", step_execute_governed_change)
        graph.add_node("verify_outcome", step_verify_outcome)

        graph.add_edge(START, "read_project_status")
        graph.add_edge("read_project_status", "run_isolated_check")
        graph.add_edge("run_isolated_check", "draft_change_proposal")
        graph.add_edge("draft_change_proposal", "prepare_approval")
        graph.add_edge("prepare_approval", "wait_approval")
        graph.add_edge("wait_approval", "execute_governed_change")
        graph.add_edge("execute_governed_change", "verify_outcome")
        graph.add_edge("verify_outcome", END)
        return graph

    # ---- Authoritative Task State Transition Helper (Real SQL CAS) ----

    async def transition_task_in_session(
        self,
        session: AsyncSession,
        *,
        tenant_id: str,
        task_id: str,
        target: TaskStatus,
        actor: str,
        reason: str,
        expected_status: TaskStatus | str | None = None,
        expected_version: int | None = None,
        output_summary: dict[str, Any] | None = None,
        error_category: str | None = None,
        error_summary: str | None = None,
    ) -> CopilotTaskRun:
        """Single authoritative SQL-CAS transition for CopilotTaskRun inside caller's transaction."""
        task = await session.scalar(
            select(CopilotTaskRun).where(
                CopilotTaskRun.id == task_id,
                CopilotTaskRun.tenant_id == tenant_id,
            )
        )
        if task is None:
            raise TaskNotFoundError(task_id)

        cur_status = task.status
        cur_version = int(task.version)
        if expected_status is not None and cur_status != str(expected_status.value if isinstance(expected_status, TaskStatus) else expected_status):
            raise TaskCASConflictError(
                task_id=task_id,
                expected_status=str(expected_status.value if isinstance(expected_status, TaskStatus) else expected_status),
                expected_version=cur_version if expected_version is None else expected_version,
            )
        if expected_version is not None and cur_version != expected_version:
            raise TaskCASConflictError(
                task_id=task_id,
                expected_status=cur_status,
                expected_version=expected_version,
            )

        validate_task_transition(cur_status, target, task_id=task_id)
        now = utc_now()
        history = list(task.status_history_json or [])
        history.append({
            "from_status": cur_status,
            "to_status": target.value,
            "actor": actor,
            "reason": redact_string(reason),
            "at": now.isoformat(),
        })
        values: dict[str, Any] = {
            "status": target.value,
            "status_history_json": history,
            "version": cur_version + 1,
        }
        if output_summary is not None:
            values["output_summary_json"] = redact_sensitive(output_summary)
        if error_category is not None:
            values["error_category"] = error_category
        if error_summary is not None:
            values["error_summary"] = redact_string(error_summary)
        if target in {
            TaskStatus.SUCCEEDED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
            TaskStatus.TIMED_OUT,
        }:
            values["completed_at"] = now

        res = await session.execute(
            update(CopilotTaskRun)
            .where(
                CopilotTaskRun.id == task_id,
                CopilotTaskRun.tenant_id == tenant_id,
                CopilotTaskRun.status == cur_status,
                CopilotTaskRun.version == cur_version,
            )
            .values(**values)
        )
        if res.rowcount != 1:
            raise TaskCASConflictError(
                task_id=task_id,
                expected_status=cur_status,
                expected_version=cur_version,
            )

        # Keep in-session identity synced for caller before commit
        task.status = target.value
        task.status_history_json = history
        if output_summary is not None:
            task.output_summary_json = values["output_summary_json"]
        if error_category is not None:
            task.error_category = error_category
        if error_summary is not None:
            task.error_summary = values["error_summary"]
        if "completed_at" in values:
            task.completed_at = now
        task.version = cur_version + 1
        return task

    async def _transition_task(
        self,
        *,
        tenant_id: str,
        task_id: str,
        target: TaskStatus,
        actor: str,
        reason: str,
        expected_status: TaskStatus | str | None = None,
        expected_version: int | None = None,
        output_summary: dict[str, Any] | None = None,
        error_category: str | None = None,
        error_summary: str | None = None,
    ) -> CopilotTaskRun:
        async with self._get_lock():
            async with self._session_factory() as session:
                try:
                    task = await self.transition_task_in_session(
                        session,
                        tenant_id=tenant_id,
                        task_id=task_id,
                        target=target,
                        actor=actor,
                        reason=reason,
                        expected_status=expected_status,
                        expected_version=expected_version,
                        output_summary=output_summary,
                        error_category=error_category,
                        error_summary=error_summary,
                    )
                    await session.commit()
                    await session.refresh(task)
                    return task
                except Exception:
                    await session.rollback()
                    raise

    # ---- Public Task Operations ----

    async def create_and_start_task(
        self,
        *,
        user: AuthenticatedUser,
        task_type: str,
        input_payload: dict[str, Any],
        idempotency_key: str | None,
        request_id: str,
        timeout_seconds: int = 30,
        approval_ttl_seconds: int | None = None,
    ) -> tuple[CopilotTaskRun, bool]:
        if task_type not in self._workflows:
            raise CopilotError(
                error_code="UNKNOWN_TASK_TYPE",
                message=f"Unsupported task_type '{task_type}'. Registered: {self.list_workflow_types()}",
                http_status=400,
            )

        schema_cls = TASK_INPUT_SCHEMAS.get(task_type)
        if schema_cls is not None:
            try:
                validated_inp = schema_cls.model_validate(input_payload)
                input_payload = validated_inp.model_dump(mode="json")
            except ValidationError as exc:
                err_msg = exc.errors()[0].get("msg", "invalid input_payload")
                raise CopilotError(
                    error_code="TASK_INPUT_VALIDATION_FAILED",
                    message=f"Invalid input_payload for task_type '{task_type}': {err_msg}",
                    http_status=422,
                ) from exc
        else:
            try:
                _reject_forbidden_keys(input_payload)
            except ValueError as exc:
                raise CopilotError(
                    error_code="TASK_INPUT_VALIDATION_FAILED",
                    message=str(exc),
                    http_status=422,
                ) from exc

        wf_mode = self._workflow_modes.get(task_type, "mock")
        idem = idempotency_key or f"auto-{uuid.uuid4().hex}"
        safe_request_id = validate_or_generate_request_id(request_id)
        req_hash = compute_canonical_hash(
            scope="task",
            name=task_type,
            payload={
                "input_payload": input_payload,
                "timeout_seconds": int(timeout_seconds),
                "approval_ttl_seconds": (
                    self._default_approval_ttl if approval_ttl_seconds is None else int(approval_ttl_seconds)
                ),
            },
            schema_version="v1",
        )

        def _validate_existing_task(existing: CopilotTaskRun) -> CopilotTaskRun:
            if existing.task_type != task_type or (
                existing.request_hash is not None and existing.request_hash != req_hash
            ):
                raise IdempotencyConflictError(
                    f"Idempotency key '{idem}' was already used with a different task_type or input payload.",
                    task_id=existing.id,
                    details={"idempotency_key": idem, "existing_task_type": existing.task_type},
                )
            return existing

        async with self._get_lock():
            async with self._session_factory() as session:
                existing = await session.scalar(
                    select(CopilotTaskRun).where(
                        CopilotTaskRun.tenant_id == user.tenant_id,
                        CopilotTaskRun.idempotency_key == idem,
                    )
                )
                if existing is not None:
                    return _validate_existing_task(existing), True

                task_id = f"tsk_{uuid.uuid4().hex[:16]}"
                thread_id = f"copilot-{task_id}"
                now = utc_now()
                task = CopilotTaskRun(
                    id=task_id,
                    tenant_id=user.tenant_id,
                    task_type=task_type,
                    execution_mode=wf_mode,
                    status=TaskStatus.PENDING.value,
                    idempotency_key=idem,
                    request_hash=req_hash,
                    request_id=safe_request_id,
                    created_by=user.username,
                    input_summary_json=redact_sensitive(input_payload),
                    status_history_json=[{
                        "from_status": None,
                        "to_status": TaskStatus.PENDING.value,
                        "actor": user.username,
                        "reason": "task_created",
                        "at": now.isoformat(),
                    }],
                    checkpoint_reference=thread_id,
                    timeout_seconds=timeout_seconds,
                    version=1,
                    started_at=now,
                )
                session.add(task)
                try:
                    await session.commit()
                    await session.refresh(task)
                except IntegrityError as exc:
                    await session.rollback()
                    if not is_unique_constraint_violation(exc, "uq_copilot_task_tenant_idem"):
                        raise
                    winner = await session.scalar(
                        select(CopilotTaskRun).where(
                            CopilotTaskRun.tenant_id == user.tenant_id,
                            CopilotTaskRun.idempotency_key == idem,
                        )
                    )
                    if winner is None:
                        raise
                    return _validate_existing_task(winner), True

        # Transition PENDING -> RUNNING and execute LangGraph workflow
        task = await self._transition_task(
            tenant_id=user.tenant_id,
            task_id=task.id,
            target=TaskStatus.RUNNING,
            actor="orchestrator",
            reason="workflow_started",
        )
        builder = self._workflows[task_type]
        init_state: CopilotWorkflowState = {
            "task_id": task.id,
            "tenant_id": user.tenant_id,
            "task_type": task_type,
            "execution_mode": wf_mode,
            "actor_user": _serialize_user(user),
            "input_payload": dict(input_payload),
            "approval_ttl_seconds": (
                self._default_approval_ttl if approval_ttl_seconds is None else int(approval_ttl_seconds)
            ),
        }

        try:
            async with AsyncSqliteSaver.from_conn_string(self.checkpoint_db_path) as saver:
                compiled = builder(self).compile(checkpointer=saver)
                result = await asyncio.wait_for(
                    compiled.ainvoke(
                        init_state,
                        config={"configurable": {"thread_id": task.checkpoint_reference}, "recursion_limit": 20},
                    ),
                    timeout=float(timeout_seconds),
                )
            if "__interrupt__" in result:
                task = await self._transition_task(
                    tenant_id=user.tenant_id,
                    task_id=task.id,
                    target=TaskStatus.WAITING_APPROVAL,
                    actor="orchestrator",
                    reason="approval_required",
                )
            else:
                task = await self._transition_task(
                    tenant_id=user.tenant_id,
                    task_id=task.id,
                    target=TaskStatus.SUCCEEDED,
                    actor="orchestrator",
                    reason="workflow_completed",
                    output_summary=result.get("final_output") or {},
                )
        except (TimeoutError, asyncio.TimeoutError):
            task = await self._transition_task(
                tenant_id=user.tenant_id,
                task_id=task.id,
                target=TaskStatus.TIMED_OUT,
                actor="orchestrator",
                reason=f"timeout_after_{timeout_seconds}s",
                error_category="TIMEOUT",
                error_summary=f"Task timed out after {timeout_seconds}s.",
            )
        except CopilotError as exc:
            task = await self._transition_task(
                tenant_id=user.tenant_id,
                task_id=task.id,
                target=TaskStatus.FAILED,
                actor="orchestrator",
                reason=exc.error_code.lower(),
                error_category=exc.error_code,
                error_summary=exc.message,
            )
        except Exception as exc:
            task = await self._transition_task(
                tenant_id=user.tenant_id,
                task_id=task.id,
                target=TaskStatus.FAILED,
                actor="orchestrator",
                reason="unhandled_runtime_error",
                error_category="RUNTIME_ERROR",
                error_summary=f"{type(exc).__name__}: {exc}",
            )

        return task, False

    async def get_task(
        self,
        *,
        tenant_id: str,
        task_id: str,
        user: AuthenticatedUser | None = None,
    ) -> CopilotTaskRun:
        async with self._session_factory() as session:
            task = await session.scalar(
                select(CopilotTaskRun).where(
                    CopilotTaskRun.id == task_id,
                    CopilotTaskRun.tenant_id == tenant_id,
                )
            )
            if task is None:
                raise TaskNotFoundError(task_id)
            if user is not None:
                has_apr = False
                if user.role == Role.LEAD_DESIGNER and task.created_by != user.username:
                    apr_exists = await session.scalar(
                        select(CopilotApprovalRecord.id).where(
                            CopilotApprovalRecord.tenant_id == tenant_id,
                            CopilotApprovalRecord.task_id == task_id,
                        )
                    )
                    has_apr = apr_exists is not None
                assert_can_read_task(
                    user,
                    task_created_by=task.created_by,
                    task_id=task.id,
                    has_approval_context=has_apr,
                )
            return task

    async def list_tasks(
        self,
        *,
        tenant_id: str,
        user: AuthenticatedUser | None = None,
        status: str | None = None,
        task_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotTaskRun]:
        async with self._session_factory() as session:
            stmt = select(CopilotTaskRun).where(CopilotTaskRun.tenant_id == tenant_id)
            if user is not None:
                if user.role == Role.ADMIN:
                    pass
                elif user.role == Role.LEAD_DESIGNER:
                    apr_task_ids = select(CopilotApprovalRecord.task_id).where(
                        CopilotApprovalRecord.tenant_id == tenant_id
                    )
                    stmt = stmt.where(
                        or_(
                            CopilotTaskRun.created_by == user.username,
                            CopilotTaskRun.id.in_(apr_task_ids),
                        )
                    )
                else:
                    stmt = stmt.where(CopilotTaskRun.created_by == user.username)
            if status:
                stmt = stmt.where(CopilotTaskRun.status == status)
            if task_type:
                stmt = stmt.where(CopilotTaskRun.task_type == task_type)
            rows = (
                await session.scalars(
                    stmt.order_by(CopilotTaskRun.started_at.desc()).limit(limit).offset(offset)
                )
            ).all()
            return list(rows)

    async def get_pending_approval_id(
        self,
        *,
        tenant_id: str,
        task_id: str,
        task_status: str | None = None,
    ) -> str | None:
        if task_status is not None and task_status != TaskStatus.WAITING_APPROVAL.value:
            return None
        async with self._session_factory() as session:
            if task_status is None:
                st = await session.scalar(
                    select(CopilotTaskRun.status).where(
                        CopilotTaskRun.id == task_id,
                        CopilotTaskRun.tenant_id == tenant_id,
                    )
                )
                if st != TaskStatus.WAITING_APPROVAL.value:
                    return None
            rec = await session.scalar(
                select(CopilotApprovalRecord)
                .where(
                    CopilotApprovalRecord.tenant_id == tenant_id,
                    CopilotApprovalRecord.task_id == task_id,
                    CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                    CopilotApprovalRecord.consumed_at.is_(None),
                )
                .order_by(CopilotApprovalRecord.created_at.desc())
            )
            if rec is None:
                return None
            exp = as_utc(rec.expires_at)
            if exp is not None and utc_now() >= exp:
                await session.execute(
                    update(CopilotApprovalRecord)
                    .where(
                        CopilotApprovalRecord.id == rec.id,
                        CopilotApprovalRecord.tenant_id == tenant_id,
                        CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                        CopilotApprovalRecord.version == rec.version,
                    )
                    .values(status=ApprovalStatus.EXPIRED.value, version=rec.version + 1)
                )
                await session.commit()
                return None
            return rec.id

    async def get_pending_approval_ids_map(
        self,
        *,
        tenant_id: str,
        tasks: list[CopilotTaskRun],
    ) -> dict[str, str | None]:
        """Batch-resolve active PENDING approvals for WAITING_APPROVAL tasks in a single query."""
        waiting_ids = [t.id for t in tasks if t.status == TaskStatus.WAITING_APPROVAL.value]
        if not waiting_ids:
            return {}
        now = utc_now()
        result: dict[str, str | None] = {}
        async with self._session_factory() as session:
            rows = (
                await session.scalars(
                    select(CopilotApprovalRecord)
                    .where(
                        CopilotApprovalRecord.tenant_id == tenant_id,
                        CopilotApprovalRecord.task_id.in_(waiting_ids),
                        CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                        CopilotApprovalRecord.consumed_at.is_(None),
                    )
                    .order_by(CopilotApprovalRecord.created_at.desc())
                )
            ).all()
            expired_ids: list[str] = []
            for rec in rows:
                exp = as_utc(rec.expires_at)
                if exp is not None and now >= exp:
                    expired_ids.append(rec.id)
                    continue
                if rec.task_id not in result:
                    result[rec.task_id] = rec.id
            if expired_ids:
                await session.execute(
                    update(CopilotApprovalRecord)
                    .where(
                        CopilotApprovalRecord.tenant_id == tenant_id,
                        CopilotApprovalRecord.id.in_(expired_ids),
                        CopilotApprovalRecord.status == ApprovalStatus.PENDING.value,
                    )
                    .values(
                        status=ApprovalStatus.EXPIRED.value,
                        version=CopilotApprovalRecord.version + 1,
                    )
                )
                await session.commit()
        return result

    async def cancel_task(
        self,
        *,
        tenant_id: str,
        task_id: str,
        user: AuthenticatedUser,
        reason: str = "cancelled_by_user",
    ) -> CopilotTaskRun:
        """Atomically cancel task + pending approvals in a SINGLE SQL-CAS transaction."""
        async with self._get_lock():
            async with self._session_factory() as session:
                try:
                    existing = await session.scalar(
                        select(CopilotTaskRun).where(
                            CopilotTaskRun.id == task_id,
                            CopilotTaskRun.tenant_id == tenant_id,
                        )
                    )
                    if existing is None:
                        raise TaskNotFoundError(task_id)
                    assert_can_cancel_task(user, task_created_by=existing.created_by, task_id=task_id)
                    task = await self.transition_task_in_session(
                        session,
                        tenant_id=tenant_id,
                        task_id=task_id,
                        target=TaskStatus.CANCELLED,
                        actor=user.username,
                        reason=reason,
                        expected_status=existing.status,
                        expected_version=int(existing.version),
                    )
                    await self._approvals.cancel_pending_in_session(
                        session,
                        tenant_id=tenant_id,
                        task_id=task_id,
                        actor=user.username,
                        reason=f"task_cancelled:{reason}",
                    )
                    await session.commit()
                    await session.refresh(task)
                    return task
                except Exception:
                    await session.rollback()
                    raise

    async def reject_approval(
        self,
        *,
        tenant_id: str,
        approval_id: str,
        reviewer: AuthenticatedUser,
        review_reason: str,
    ) -> CopilotApprovalRecord:
        """Atomically reject approval AND transition bound WAITING_APPROVAL task via SQL CAS in ONE transaction."""
        async with self._get_lock():
            async with self._session_factory() as session:
                try:
                    rec = await self._approvals.reject_in_session(
                        session,
                        tenant_id=tenant_id,
                        approval_id=approval_id,
                        reviewer=reviewer,
                        review_reason=review_reason,
                    )
                    task = await session.scalar(
                        select(CopilotTaskRun).where(
                            CopilotTaskRun.id == rec.task_id,
                            CopilotTaskRun.tenant_id == tenant_id,
                        )
                    )
                    if task is not None and task.status == TaskStatus.WAITING_APPROVAL.value:
                        await self.transition_task_in_session(
                            session,
                            tenant_id=tenant_id,
                            task_id=task.id,
                            target=TaskStatus.FAILED,
                            actor=reviewer.username,
                            reason=f"approval_rejected:{redact_string(review_reason)}",
                            expected_status=TaskStatus.WAITING_APPROVAL,
                            expected_version=int(task.version),
                            error_category="APPROVAL_REJECTED",
                            error_summary=f"Approval {approval_id} rejected: {redact_string(review_reason)}",
                        )
                    await session.commit()
                    await session.refresh(rec)
                    return rec
                except Exception:
                    await session.rollback()
                    raise

    async def resume_task(
        self,
        *,
        tenant_id: str,
        task_id: str,
        user: AuthenticatedUser,
        approval_id: str,
    ) -> tuple[CopilotTaskRun, bool]:
        """Resume a WAITING_APPROVAL task from persistent SQLite checkpoint after re-verifying DB truth."""
        task = await self.get_task(tenant_id=tenant_id, task_id=task_id)

        # Idempotent replay if task already SUCCEEDED via this exact consumed approval
        if task.status == TaskStatus.SUCCEEDED.value:
            ap = await self._approvals.get_approval(tenant_id=tenant_id, approval_id=approval_id)
            assert_can_resume_task(
                user,
                task_created_by=task.created_by,
                task_id=task_id,
                required_permission=PermissionLevel(ap.required_permission),
            )
            if ap.task_id == task_id and ap.consumed_at is not None:
                return task, True
            raise InvalidStateTransitionError(
                entity="task",
                current=task.status,
                target=TaskStatus.RUNNING.value,
                task_id=task_id,
            )

        if task.status != TaskStatus.WAITING_APPROVAL.value:
            raise InvalidStateTransitionError(
                entity="task",
                current=task.status,
                target=TaskStatus.RUNNING.value,
                task_id=task_id,
            )

        # Re-verify authoritative approval status & executor permission BEFORE touching DB state or checkpoint
        ap = await self._approvals.get_approval(tenant_id=tenant_id, approval_id=approval_id)
        assert_can_resume_task(
            user,
            task_created_by=task.created_by,
            task_id=task_id,
            required_permission=PermissionLevel(ap.required_permission),
        )
        if ap.task_id != task_id:
            raise ApprovalValidationError(
                f"Approval '{approval_id}' belongs to task '{ap.task_id}', not '{task_id}'.",
                error_code="APPROVAL_SCOPE_MISMATCH",
                task_id=task_id,
            )
        if ap.status == ApprovalStatus.EXPIRED.value:
            await self._transition_task(
                tenant_id=tenant_id,
                task_id=task_id,
                target=TaskStatus.FAILED,
                actor=user.username,
                reason="approval_expired",
                error_category="APPROVAL_EXPIRED",
                error_summary=f"Approval '{approval_id}' expired before resume.",
            )
            raise ApprovalValidationError(
                f"Approval '{approval_id}' is EXPIRED and cannot resume task '{task_id}'.",
                error_code="APPROVAL_EXPIRED",
                task_id=task_id,
            )
        if ap.status == ApprovalStatus.REJECTED.value:
            raise ApprovalValidationError(
                f"Approval '{approval_id}' was REJECTED and cannot resume task '{task_id}'.",
                error_code="APPROVAL_REJECTED",
                task_id=task_id,
            )
        if ap.status != ApprovalStatus.APPROVED.value:
            raise ApprovalValidationError(
                f"Approval '{approval_id}' is in status '{ap.status}', expected 'APPROVED'.",
                error_code="APPROVAL_NOT_APPROVED",
                task_id=task_id,
            )
        if ap.status == ApprovalStatus.APPROVED.value:
            ap_exp = as_utc(ap.expires_at)
            if ap_exp is not None and utc_now() >= ap_exp:
                await self._transition_task(
                    tenant_id=tenant_id,
                    task_id=task_id,
                    target=TaskStatus.FAILED,
                    actor=user.username,
                    reason="approval_expired",
                    expected_status=TaskStatus.WAITING_APPROVAL,
                    expected_version=int(task.version),
                    error_category="APPROVAL_EXPIRED",
                    error_summary=f"Approved request '{approval_id}' expired before resume.",
                )
                raise ApprovalValidationError(
                    f"Approval '{approval_id}' expired at {ap_exp.isoformat()} and cannot resume task '{task_id}'.",
                    error_code="APPROVAL_EXPIRED",
                    task_id=task_id,
                )
        if ap.consumed_at is not None:
            raise ApprovalValidationError(
                f"Approval '{approval_id}' was already consumed at {as_utc(ap.consumed_at).isoformat()}.",
                error_code="APPROVAL_ALREADY_CONSUMED",
                task_id=task_id,
            )

        # Transition WAITING_APPROVAL -> RUNNING via strict SQL CAS before touching LangGraph checkpoint
        task = await self._transition_task(
            tenant_id=tenant_id,
            task_id=task_id,
            target=TaskStatus.RUNNING,
            actor=user.username,
            reason=f"resumed_with_approval:{approval_id}",
            expected_status=TaskStatus.WAITING_APPROVAL,
            expected_version=int(task.version),
        )

        builder = self._workflows[task.task_type]
        resume_payload: dict[str, Any] = {
            "approval_id": approval_id,
            "executor_user": _serialize_user(user),
        }

        try:
            async with AsyncSqliteSaver.from_conn_string(self.checkpoint_db_path) as saver:
                compiled = builder(self).compile(checkpointer=saver)
                result = await asyncio.wait_for(
                    compiled.ainvoke(
                        Command(resume=resume_payload),
                        config={"configurable": {"thread_id": task.checkpoint_reference}, "recursion_limit": 20},
                    ),
                    timeout=float(task.timeout_seconds),
                )
            if "__interrupt__" in result:
                task = await self._transition_task(
                    tenant_id=tenant_id,
                    task_id=task_id,
                    target=TaskStatus.WAITING_APPROVAL,
                    actor="orchestrator",
                    reason="next_approval_required",
                )
            else:
                task = await self._transition_task(
                    tenant_id=tenant_id,
                    task_id=task_id,
                    target=TaskStatus.SUCCEEDED,
                    actor="orchestrator",
                    reason="resumed_workflow_completed",
                    output_summary=result.get("final_output") or {},
                )
        except (TimeoutError, asyncio.TimeoutError):
            task = await self._transition_task(
                tenant_id=tenant_id,
                task_id=task_id,
                target=TaskStatus.TIMED_OUT,
                actor="orchestrator",
                reason=f"resume_timeout_after_{task.timeout_seconds}s",
                error_category="TIMEOUT",
                error_summary=f"Task resume timed out after {task.timeout_seconds}s.",
            )
        except (PolicyDeniedError, UnknownToolOutcomeError, CopilotError) as exc:
            task = await self._transition_task(
                tenant_id=tenant_id,
                task_id=task_id,
                target=TaskStatus.FAILED,
                actor="orchestrator",
                reason=exc.error_code.lower(),
                error_category=exc.error_code,
                error_summary=exc.message,
            )
        except Exception as exc:
            task = await self._transition_task(
                tenant_id=tenant_id,
                task_id=task_id,
                target=TaskStatus.FAILED,
                actor="orchestrator",
                reason="resume_runtime_error",
                error_category="RUNTIME_ERROR",
                error_summary=f"{type(exc).__name__}: {exc}",
            )

        return task, False
