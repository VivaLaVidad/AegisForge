"""Phase 1.5 Transactions, Idempotency & 7 Concurrency Regression Tests (asserting final DB state):
- C-1 (ADV-1): 10 concurrent L4 approval consumptions (service & tools.invoke)
- C-2 (ADV-2): 10 concurrent identical new idempotency_key tool invocations (zero IntegrityError!)
- C-3 (ADV-3 / ADV-3b): Same idempotency_key with different payload/tool -> 409 & zero L4 approval consumption
- C-4: 2 concurrent cancels on same task -> 1 succeeds, 1 conflicts, DB version +1
- C-5: Concurrent approve vs reject race -> mutually exclusive, consistent DB Task+Approval
- C-6: Concurrent cancel vs resume race -> mutually exclusive, zero duplicate side effect
- C-7: 5 concurrent task state transitions with same expected_version -> 1 SQL CAS wins, 4 conflict
- ADV-8: Two tasks sharing identical tool parameters remain isolated
- P0-3 TX-Reserve rollback atomicity: DB failure before commit leaves approval unconsumed & 0 tool rows
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from apps.forge_backend.copilot.state_machine import (
    ApprovalValidationError,
    IdempotencyConflictError,
    InvalidStateTransitionError,
    PolicyDeniedError,
    TaskCASConflictError,
    TaskStatus,
    ToolExecutionInProgressError,
)
from apps.forge_backend.core.config import Settings
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.main import create_app
from apps.forge_backend.models.entities import (
    CopilotApprovalRecord,
    CopilotTaskRun,
    CopilotToolCall,
)
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder


def _make_app(tmp_path: Path, name: str):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / f'{name}.db').as_posix()}",
        copilot_checkpoint_db_path=str(tmp_path / f"{name}_ckpt.db"),
        ue5_adapter_mode="mock",
        tabletop_art_dir=str(tmp_path / "art"),
        forged_history_path=str(tmp_path / "forged.json"),
    )
    return create_app(settings=settings, embedder_override=DeterministicHashEmbedder())


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    r = client.post(
        "/api/v1/auth/token",
        json={"tenant_slug": "copper_studio", "username": username, "password": password},
    )
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _get_real_tenant_id(app, task_id: str) -> str:
    async def _fetch() -> str:
        async with app.state.db.session_factory() as session:
            row = await session.get(CopilotTaskRun, task_id)
            assert row is not None
            return row.tenant_id

    return asyncio.run(_fetch())


def test_c1_c2_adv1_adv2_concurrent_l4_approval_and_tool_idempotency(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "c1_c2")
    with TestClient(app) as client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        r = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        tid = r.json()["task_id"]
        apr_id = r.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_h,
            json={"review_reason": "approved for concurrency test"},
        ).status_code == 200

        tenant_id = _get_real_tenant_id(app, tid)
        designer = AuthenticatedUser(user_id="u_d", tenant_id=tenant_id, username="designer_demo", role=Role.LEAD_DESIGNER)

        async def _run_concurrency() -> None:
            # C-2 (ADV-2): 10 coroutines concurrently invoking L0 tool with same new idempotency_key
            async def _l0_call() -> str:
                try:
                    out = await app.state.copilot_tools.invoke(
                        user=designer,
                        task_id=tid,
                        step_id=None,
                        tool_name="project.read_status",
                        arguments={"include_card_count": True},
                        idempotency_key="c2-race-l0-key",
                    )
                    return "REPLAY" if out["idempotent_replay"] else "EXECUTED"
                except ToolExecutionInProgressError:
                    return "IN_PROGRESS_409"

            l0_results = await asyncio.gather(*[_l0_call() for _ in range(10)])
            assert l0_results.count("EXECUTED") == 1
            assert all(x in {"EXECUTED", "REPLAY", "IN_PROGRESS_409"} for x in l0_results)

            # Verify final DB has EXACTLY 1 tool_call row for c2-race-l0-key
            async with app.state.db.session_factory() as session:
                cnt_l0 = await session.scalar(
                    select(func.count(CopilotToolCall.id)).where(
                        CopilotToolCall.tenant_id == tenant_id,
                        CopilotToolCall.task_id == tid,
                        CopilotToolCall.idempotency_key == "c2-race-l0-key",
                    )
                )
                assert cnt_l0 == 1

            # C-1 (ADV-1): 10 coroutines concurrently invoking L4 tool with same approval_id & same idempotency_key
            ap_row = await app.state.copilot_approvals.get_approval(tenant_id=tenant_id, approval_id=apr_id)
            l4_args = dict(ap_row.action_payload_json)

            async def _l4_call() -> str:
                try:
                    out = await app.state.copilot_tools.invoke(
                        user=designer,
                        task_id=tid,
                        step_id=None,
                        tool_name="mock.apply_governed_change",
                        arguments=l4_args,
                        idempotency_key="c1-race-l4-key",
                        approval_id=apr_id,
                    )
                    return "REPLAY" if out["idempotent_replay"] else "EXECUTED"
                except ToolExecutionInProgressError:
                    return "IN_PROGRESS_409"
                except PolicyDeniedError as exc:
                    return f"DENIED:{exc.error_code}"

            l4_results = await asyncio.gather(*[_l4_call() for _ in range(10)])
            assert l4_results.count("EXECUTED") == 1
            assert app.state.copilot_tools.mock_side_effect_counts.get(tid) == 1

            # Verify final DB state: 1 SUCCEEDED tool_call row, approval consumed once
            async with app.state.db.session_factory() as session:
                l4_rows = (
                    await session.scalars(
                        select(CopilotToolCall).where(
                            CopilotToolCall.tenant_id == tenant_id,
                            CopilotToolCall.task_id == tid,
                            CopilotToolCall.idempotency_key == "c1-race-l4-key",
                        )
                    )
                ).all()
                assert len(l4_rows) == 1
                assert l4_rows[0].execution_status == "SUCCEEDED"
                ap_final = await session.get(CopilotApprovalRecord, apr_id)
                assert ap_final is not None and ap_final.consumed_at is not None

        asyncio.run(_run_concurrency())


def test_c3_adv3_adv3b_adv8_idempotency_conflict_and_task_isolation(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "c3")
    with TestClient(app) as client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        # ADV-3b: Task layer same idempotency_key with different input_payload -> 409 IDEMPOTENCY_KEY_CONFLICT!
        r1 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash", "proposed_note": "v1"},
                "idempotency_key": "shared-task-idem",
            },
        )
        assert r1.status_code == 201
        tid1, apr1 = r1.json()["task_id"], r1.json()["pending_approval_id"]

        r1_conflict = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_DIFFERENT", "proposed_note": "v2"},
                "idempotency_key": "shared-task-idem",
            },
        )
        assert r1_conflict.status_code == 409
        assert r1_conflict.json()["error_code"] == "IDEMPOTENCY_KEY_CONFLICT"

        # Create second task for ADV-8 isolation
        r2 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={
                "task_type": "readonly_status_check",
                "input_payload": {"include_card_count": True},
                "idempotency_key": "task-2-idem",
            },
        )
        assert r2.status_code == 201
        tid2 = r2.json()["task_id"]

        assert client.post(
            f"/api/v1/copilot/approvals/{apr1}/approve",
            headers=designer_h,
            json={"review_reason": "approved"},
        ).status_code == 200

        tenant_id = _get_real_tenant_id(app, tid1)
        designer = AuthenticatedUser(user_id="u_d", tenant_id=tenant_id, username="designer_demo", role=Role.LEAD_DESIGNER)

        async def _tool_conflicts() -> None:
            # First L2 call succeeds
            ok1 = await app.state.copilot_tools.invoke(
                user=designer,
                task_id=tid1,
                step_id=None,
                tool_name="qa.run_isolated_mock_check",
                arguments={"target_card_id": "CARD_EmberSlash"},
                idempotency_key="tool-conflict-key",
            )
            assert ok1["idempotent_replay"] is False

            # ADV-3: Same key, different payload -> 409 IDEMPOTENCY_KEY_CONFLICT
            with pytest.raises(IdempotencyConflictError):
                await app.state.copilot_tools.invoke(
                    user=designer,
                    task_id=tid1,
                    step_id=None,
                    tool_name="qa.run_isolated_mock_check",
                    arguments={"target_card_id": "CARD_OTHER"},
                    idempotency_key="tool-conflict-key",
                )

            # Same key, different tool (even L4 with valid approval!) -> 409 BEFORE consuming approval!
            ap_row = await app.state.copilot_approvals.get_approval(tenant_id=tenant_id, approval_id=apr1)
            with pytest.raises(IdempotencyConflictError):
                await app.state.copilot_tools.invoke(
                    user=designer,
                    task_id=tid1,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments=dict(ap_row.action_payload_json),
                    idempotency_key="tool-conflict-key",
                    approval_id=apr1,
                )
            # Confirm L4 approval was NOT consumed on idempotency conflict!
            ap_after = await app.state.copilot_approvals.get_approval(tenant_id=tenant_id, approval_id=apr1)
            assert ap_after.consumed_at is None

            # ADV-8: Different task (tid2) using identical tool/args/idempotency_key executes independently
            ok2 = await app.state.copilot_tools.invoke(
                user=designer,
                task_id=tid2,
                step_id=None,
                tool_name="qa.run_isolated_mock_check",
                arguments={"target_card_id": "CARD_EmberSlash"},
                idempotency_key="tool-conflict-key",
            )
            assert ok2["idempotent_replay"] is False
            assert ok2["tool_call_id"] != ok1["tool_call_id"]

        asyncio.run(_tool_conflicts())


def test_c4_c5_c6_c7_task_cas_and_approval_races_with_db_invariants(tmp_path: Path) -> None:
    app = _make_app(tmp_path, "c4_c7")
    with TestClient(app) as client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        def _spawn_waiting(key: str) -> tuple[str, str]:
            r = client.post(
                "/api/v1/copilot/tasks",
                headers=qa_h,
                json={
                    "task_type": "mock_governed_change_demo",
                    "input_payload": {"target_card_id": "CARD_EmberSlash"},
                    "idempotency_key": key,
                },
            )
            assert r.status_code == 201
            return r.json()["task_id"], r.json()["pending_approval_id"]

        t_c4, a_c4 = _spawn_waiting("race-c4")
        t_c5, a_c5 = _spawn_waiting("race-c5")
        t_c6, a_c6 = _spawn_waiting("race-c6")
        t_c7, _ = _spawn_waiting("race-c7")

        assert client.post(
            f"/api/v1/copilot/approvals/{a_c6}/approve",
            headers=designer_h,
            json={"review_reason": "ready for c6 race"},
        ).status_code == 200

        tenant_id = _get_real_tenant_id(app, t_c4)
        qa_user = AuthenticatedUser(user_id="u_qa", tenant_id=tenant_id, username="qa_demo", role=Role.QA_ENGINEER)
        designer_user = AuthenticatedUser(user_id="u_d", tenant_id=tenant_id, username="designer_demo", role=Role.LEAD_DESIGNER)

        async def _run_races() -> None:
            orch = app.state.copilot_orchestrator
            aprs = app.state.copilot_approvals

            # C-4: 2 concurrent cancels on same task
            async def _try_cancel() -> str:
                try:
                    t = await orch.cancel_task(tenant_id=tenant_id, task_id=t_c4, user=qa_user, reason="c4")
                    return f"OK:{t.status}"
                except (InvalidStateTransitionError, TaskCASConflictError) as exc:
                    return f"CONFLICT:{exc.error_code}"

            c4_res = await asyncio.gather(_try_cancel(), _try_cancel())
            assert c4_res.count("OK:CANCELLED") == 1
            assert sum(1 for x in c4_res if x.startswith("CONFLICT:")) == 1
            async with app.state.db.session_factory() as s:
                row = await s.get(CopilotTaskRun, t_c4)
                ap = await s.get(CopilotApprovalRecord, a_c4)
                assert row is not None and row.status == "CANCELLED"
                assert ap is not None and ap.status == "CANCELLED"

            # C-5: Concurrent approve vs reject on same PENDING approval
            async def _try_approve() -> str:
                try:
                    r = await aprs.approve(tenant_id=tenant_id, approval_id=a_c5, reviewer=designer_user, review_reason="yes")
                    return f"APR:{r.status}"
                except (ApprovalValidationError, InvalidStateTransitionError, TaskCASConflictError):
                    return "APR_CONFLICT"

            async def _try_reject() -> str:
                try:
                    r = await orch.reject_approval(tenant_id=tenant_id, approval_id=a_c5, reviewer=designer_user, review_reason="no")
                    return f"REJ:{r.status}"
                except (ApprovalValidationError, InvalidStateTransitionError, TaskCASConflictError):
                    return "REJ_CONFLICT"

            c5_res = await asyncio.gather(_try_approve(), _try_reject())
            wins = [x for x in c5_res if x.startswith(("APR:", "REJ:"))]
            assert len(wins) == 1, f"Approve & Reject must be mutually exclusive: {c5_res}"
            async with app.state.db.session_factory() as s:
                t5 = await s.get(CopilotTaskRun, t_c5)
                a5 = await s.get(CopilotApprovalRecord, a_c5)
                assert t5 is not None and a5 is not None
                if wins[0] == "APR:APPROVED":
                    assert a5.status == "APPROVED" and t5.status == "WAITING_APPROVAL"
                else:
                    assert a5.status == "REJECTED" and t5.status == "FAILED" and t5.error_category == "APPROVAL_REJECTED"

            # C-6: Concurrent cancel vs resume on WAITING_APPROVAL (approved) task
            async def _c6_cancel() -> str:
                try:
                    t = await orch.cancel_task(tenant_id=tenant_id, task_id=t_c6, user=qa_user, reason="c6_cancel")
                    return f"CANCELLED:{t.status}"
                except (InvalidStateTransitionError, TaskCASConflictError):
                    return "CANCEL_CONFLICT"

            async def _c6_resume() -> str:
                try:
                    t, _ = await orch.resume_task(tenant_id=tenant_id, task_id=t_c6, user=designer_user, approval_id=a_c6)
                    return f"RESUMED:{t.status}"
                except (InvalidStateTransitionError, TaskCASConflictError, ApprovalValidationError):
                    return "RESUME_CONFLICT"

            c6_res = await asyncio.gather(_c6_cancel(), _c6_resume())
            async with app.state.db.session_factory() as s:
                t6 = await s.get(CopilotTaskRun, t_c6)
                assert t6 is not None
                if "CANCELLED:CANCELLED" in c6_res:
                    assert t6.status == "CANCELLED"
                    assert app.state.copilot_tools.mock_side_effect_counts.get(t_c6, 0) == 0
                else:
                    assert t6.status == "SUCCEEDED"
                    assert app.state.copilot_tools.mock_side_effect_counts.get(t_c6) == 1

            # C-7: 5 concurrent transitions using the exact same expected_version -> 1 SQL CAS wins, 4 fail!
            t7_before = await orch.get_task(tenant_id=tenant_id, task_id=t_c7)
            v0 = int(t7_before.version)

            async def _cas_attempt(idx: int) -> str:
                try:
                    await orch._transition_task(
                        tenant_id=tenant_id,
                        task_id=t_c7,
                        target=TaskStatus.CANCELLED,
                        actor=f"actor_{idx}",
                        reason="cas_race",
                        expected_status=TaskStatus.WAITING_APPROVAL,
                        expected_version=v0,
                    )
                    return "CAS_WIN"
                except (TaskCASConflictError, InvalidStateTransitionError):
                    return "CAS_CONFLICT"

            c7_res = await asyncio.gather(*[_cas_attempt(i) for i in range(5)])
            assert c7_res.count("CAS_WIN") == 1
            assert c7_res.count("CAS_CONFLICT") == 4
            t7_after = await orch.get_task(tenant_id=tenant_id, task_id=t_c7)
            assert t7_after.status == "CANCELLED" and int(t7_after.version) == v0 + 1

        asyncio.run(_run_races())


def test_p0_3_tx_reserve_rollback_never_burns_l4_approval(tmp_path: Path, monkeypatch) -> None:
    """If DB commit fails inside TX-Reserve, approval.consumed_at MUST roll back to NULL with 0 tool rows."""
    app = _make_app(tmp_path, "p0_3_rollback")
    with TestClient(app) as client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        r = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        tid, apr_id = r.json()["task_id"], r.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_h,
            json={"review_reason": "approved"},
        ).status_code == 200

        tenant_id = _get_real_tenant_id(app, tid)
        designer = AuthenticatedUser(user_id="u_d", tenant_id=tenant_id, username="designer_demo", role=Role.LEAD_DESIGNER)

        async def _probe_rollback() -> None:
            ap_row = await app.state.copilot_approvals.get_approval(tenant_id=tenant_id, approval_id=apr_id)
            l4_args = dict(ap_row.action_payload_json)

            # Wrap session_factory to simulate commit failure inside TX-Reserve
            orig_factory = app.state.copilot_tools._session_factory

            class _FailingCommitSession:
                def __init__(self, inner: Any) -> None:
                    self._inner = inner

                async def __aenter__(self):
                    self._s = await self._inner.__aenter__()
                    orig_commit = self._s.commit

                    async def _boom():
                        raise RuntimeError("Simulated DB commit failure inside TX-Reserve")

                    self._s.commit = _boom
                    self._orig_commit = orig_commit
                    return self._s

                async def __aexit__(self, exc_type, exc, tb):
                    self._s.commit = self._orig_commit
                    return await self._inner.__aexit__(exc_type, exc, tb)

            monkeypatch.setattr(
                app.state.copilot_tools,
                "_session_factory",
                lambda: _FailingCommitSession(orig_factory()),
            )
            with pytest.raises(RuntimeError, match="Simulated DB commit failure"):
                await app.state.copilot_tools.invoke(
                    user=designer,
                    task_id=tid,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments=l4_args,
                    idempotency_key="tx-reserve-fail-key",
                    approval_id=apr_id,
                )

            # Verify atomicity: approval NOT consumed, 0 tool rows, 0 side effects!
            monkeypatch.setattr(app.state.copilot_tools, "_session_factory", orig_factory)
            async with orig_factory() as s:
                ap_after = await s.get(CopilotApprovalRecord, apr_id)
                assert ap_after is not None and ap_after.consumed_at is None
                cnt = await s.scalar(
                    select(func.count(CopilotToolCall.id)).where(
                        CopilotToolCall.tenant_id == tenant_id,
                        CopilotToolCall.idempotency_key == "tx-reserve-fail-key",
                    )
                )
                assert cnt == 0
                assert app.state.copilot_tools.mock_side_effect_counts.get(tid, 0) == 0

        asyncio.run(_probe_rollback())
