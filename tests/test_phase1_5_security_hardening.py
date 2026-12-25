"""Phase 1.5 Security & API Hardening Regression Suite:
- P0-1: Production API rejects git_branch_override, execution_payload_override, simulate_* (422)
- P1-1: Task / Trace / Approval ownership & role isolation (ADV-9, HTTP + Service layer)
- P1-3 & P1-4: Overlong X-Request-ID & secret alias redaction end-to-end (ADV-11)
- P1-5 (Audit P1-4): Terminal task pending_approval_id is None & batch list_tasks (ADV-13)
- P1-6: SQL-layer expiry sync, owner filtering & pagination on list_approvals
- P2-1: Multi-interrupt workflow resume & consistent 409 APPROVAL_EXPIRED (ADV-7)
- ADV-4 (tamper single boolean) & ADV-10 (direct non-API tool invoke denied)
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import update

from apps.forge_backend.copilot.orchestrator import CopilotOrchestrator, CopilotWorkflowState
from apps.forge_backend.copilot.state_machine import (
    PermissionLevel,
    PolicyDeniedError,
    TaskAccessDeniedError,
    TaskOwnershipError,
    utc_now,
)
from apps.forge_backend.core.config import Settings
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.main import create_app
from apps.forge_backend.models.entities import CopilotApprovalRecord, CopilotTaskRun
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder


def _build(tmp_path: Path, name: str = "sec"):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / f'{name}.db').as_posix()}",
        copilot_checkpoint_db_path=str(tmp_path / f"{name}_ckpt.db"),
        ue5_adapter_mode="mock",
        tabletop_art_dir=str(tmp_path / "art"),
        forged_history_path=str(tmp_path / "forged.json"),
    )
    app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    return app, TestClient(app)


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    r = client.post(
        "/api/v1/auth/token",
        json={"tenant_slug": "copper_studio", "username": username, "password": password},
    )
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_p0_1_production_api_rejects_all_test_backdoors(tmp_path: Path) -> None:
    app, client = _build(tmp_path, "p0_1")
    with client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        # 1. All simulate_* and git_branch_override backdoors rejected with 422
        bad_payloads = [
            ("l3_isolated_patch_demo", {"target_file": "docs/a.md", "git_branch_override": "feat/spoof"}),
            ("readonly_status_check", {"simulate_error": True}),
            ("readonly_status_check", {"simulate_sleep_sec": 0.5}),
            ("mock_governed_change_demo", {"target_card_id": "CARD_EmberSlash", "simulate_l4_failure": "timeout"}),
            ("mock_governed_change_demo", {"target_card_id": "CARD_EmberSlash", "metadata": {"simulate_custom": 1}}),
            ("l3_isolated_patch_demo", {"target_file": "docs/a.md", "metadata": {"git_branch_override": "feat/x"}}),
        ]
        for idx, (t_type, payload) in enumerate(bad_payloads):
            r = client.post(
                "/api/v1/copilot/tasks",
                headers=designer_h,
                json={"task_type": t_type, "input_payload": payload, "idempotency_key": f"bd-{idx}"},
            )
            assert r.status_code == 422, f"Expected 422 for backdoor {payload}, got {r.status_code}"

        # 2. PolicyEngine ignores policy_context['git_branch'] completely when real branch is 'main'
        orig_provider = app.state.copilot_policy._git_branch_provider
        app.state.copilot_policy._git_branch_provider = lambda _root: "main"
        try:
            async def _check_policy_ignores_ctx() -> None:
                user = AuthenticatedUser(user_id="u1", tenant_id="t1", username="designer_demo", role=Role.LEAD_DESIGNER)
                dec = await app.state.copilot_policy.authorize(
                    user=user,
                    task_id="tsk_any",
                    tool_name="git.apply_isolated_mock_patch",
                    permission_level=PermissionLevel.L3,
                    arguments={"target_file": "docs/a.md", "patch_note": "ok"},
                    policy_context={"git_branch": "feat/spoofed-branch"},
                )
                assert dec.allowed is False
                assert dec.error_code == "L3_PROTECTED_BRANCH_DENIED"

            asyncio.run(_check_policy_ignores_ctx())
        finally:
            app.state.copilot_policy._git_branch_provider = orig_provider

        # 3. Public POST /resume rejects execution_payload_override with 422
        r_task = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        tid = r_task.json()["task_id"]
        apr_id = r_task.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_h,
            json={"review_reason": "approved"},
        ).status_code == 200

        r_res = client.post(
            f"/api/v1/copilot/tasks/{tid}/resume",
            headers=designer_h,
            json={"approval_id": apr_id, "execution_payload_override": {"dry_run_only": False}},
        )
        assert r_res.status_code == 422


def test_p1_1_ownership_and_cross_user_isolation_adv9_adv4_adv10(tmp_path: Path) -> None:
    app, client = _build(tmp_path, "p1_1")
    with client:
        viewer_h = _login(client, "viewer_demo", "viewer123")
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")
        admin_h = _login(client, "admin_demo", "admin123")

        # Designer creates a WAITING_APPROVAL task
        r_d = client.post(
            "/api/v1/copilot/tasks",
            headers=designer_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        assert r_d.status_code == 201
        d_tid = r_d.json()["task_id"]
        d_apr = r_d.json()["pending_approval_id"]

        # ADV-9: Same-tenant QA CANNOT cancel, read task, read trace, or read designer's approval!
        r_qa_cancel = client.post(
            f"/api/v1/copilot/tasks/{d_tid}/cancel",
            headers=qa_h,
            json={"reason": "hostile_cancel"},
        )
        assert r_qa_cancel.status_code == 403
        assert r_qa_cancel.json()["error_code"] == "TASK_OWNERSHIP_REQUIRED"

        assert client.get(f"/api/v1/copilot/tasks/{d_tid}", headers=qa_h).status_code == 403
        assert client.get(f"/api/v1/copilot/tasks/{d_tid}/trace", headers=qa_h).status_code == 403
        assert client.get(f"/api/v1/copilot/approvals/{d_apr}", headers=qa_h).status_code == 403
        assert client.get(f"/api/v1/copilot/tasks/{d_tid}/trace", headers=viewer_h).status_code == 403

        # Admin approves designer's task; QA trying to resume MUST get 403 BEFORE task moves to RUNNING!
        assert client.post(
            f"/api/v1/copilot/approvals/{d_apr}/approve",
            headers=admin_h,
            json={"review_reason": "admin approved"},
        ).status_code == 200

        r_qa_resume = client.post(
            f"/api/v1/copilot/tasks/{d_tid}/resume",
            headers=qa_h,
            json={"approval_id": d_apr},
        )
        assert r_qa_resume.status_code == 403
        # Task MUST remain WAITING_APPROVAL (not poisoned to RUNNING or FAILED!)
        assert client.get(f"/api/v1/copilot/tasks/{d_tid}", headers=designer_h).json()["status"] == "WAITING_APPROVAL"

        # ADV-4 & ADV-10 & Service-layer ownership checks directly
        async def _service_probes() -> None:
            async with app.state.db.session_factory() as session:
                t_row = await session.get(CopilotTaskRun, d_tid)
                assert t_row is not None
                real_tenant = t_row.tenant_id

            qa_user = AuthenticatedUser(user_id="u_qa", tenant_id=real_tenant, username="qa_demo", role=Role.QA_ENGINEER)
            viewer_user = AuthenticatedUser(user_id="u_v", tenant_id=real_tenant, username="viewer_demo", role=Role.VIEWER)
            designer_user = AuthenticatedUser(user_id="u_d", tenant_id=real_tenant, username="designer_demo", role=Role.LEAD_DESIGNER)

            # Direct service cancel & read denied
            try:
                await app.state.copilot_orchestrator.cancel_task(
                    tenant_id=real_tenant, task_id=d_tid, user=qa_user, reason="direct_hostile"
                )
                raise AssertionError("Expected TaskOwnershipError")
            except TaskOwnershipError:
                pass

            try:
                await app.state.copilot_trace.export_task_trace(
                    tenant_id=real_tenant, task_id=d_tid, user=viewer_user
                )
                raise AssertionError("Expected TaskAccessDeniedError")
            except TaskAccessDeniedError:
                pass

            # ADV-10: Direct non-API call to L3 tool as VIEWER denied & audited
            try:
                await app.state.copilot_tools.invoke(
                    user=viewer_user,
                    task_id=d_tid,
                    step_id=None,
                    tool_name="git.apply_isolated_mock_patch",
                    arguments={"target_file": "docs/a.md", "patch_note": "bypass"},
                    idempotency_key="adv10-direct-l3",
                )
                raise AssertionError("Expected PolicyDeniedError")
            except PolicyDeniedError as exc:
                assert exc.error_code == "INSUFFICIENT_ROLE_PERMISSION"

            # ADV-4: Single boolean tamper (dry_run_only: True -> False) denied & audited
            ap_row = await app.state.copilot_approvals.get_approval(tenant_id=real_tenant, approval_id=d_apr)
            tampered = dict(ap_row.action_payload_json)
            tampered["dry_run_only"] = False
            try:
                await app.state.copilot_tools.invoke(
                    user=designer_user,
                    task_id=d_tid,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments=tampered,
                    idempotency_key="adv4-bool-tamper",
                    approval_id=d_apr,
                )
                raise AssertionError("Expected APPROVAL_PAYLOAD_MISMATCH")
            except PolicyDeniedError as exc:
                assert exc.error_code == "APPROVAL_PAYLOAD_MISMATCH"

        asyncio.run(_service_probes())

        # Admin CAN cancel designer's task (authorized admin rule) and terminal task clears pending_approval_id (ADV-13)
        r_admin_cancel = client.post(
            f"/api/v1/copilot/tasks/{d_tid}/cancel",
            headers=admin_h,
            json={"reason": "admin_cleanup"},
        )
        assert r_admin_cancel.status_code == 200
        assert r_admin_cancel.json()["status"] == "CANCELLED"
        assert r_admin_cancel.json()["pending_approval_id"] is None


def test_p1_3_p1_4_p1_5_end_to_end_request_id_redaction_and_terminal_pending_approval(tmp_path: Path) -> None:
    _, client = _build(tmp_path, "p1_345")
    with client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        # ADV-11: Send 161-char X-Request-ID and nested alias secrets
        r_create = client.post(
            "/api/v1/copilot/tasks",
            headers={**qa_h, "X-Request-ID": "Z" * 161},
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {
                    "target_card_id": "CARD_EmberSlash",
                    "metadata": {
                        "X-API-KEY": "adv11_x_api_key_secret",
                        "JWT": "adv11_jwt_secret",
                        "auth": "adv11_auth_secret",
                        "pwd": "adv11_pwd_secret",
                        "note": "Bearer adv11_bearer_secret",
                    },
                },
            },
        )
        assert r_create.status_code == 201
        echoed_id = r_create.headers["X-Request-ID"]
        assert len(echoed_id) <= 64 and echoed_id.startswith("req_")
        body = r_create.json()
        assert body["request_id"] == echoed_id
        tid, apr_id = body["task_id"], body["pending_approval_id"]
        assert apr_id is not None

        # Approve and resume -> SUCCEEDED task MUST clear pending_approval_id (ADV-13)
        assert client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_h,
            json={"review_reason": "ok"},
        ).status_code == 200
        r_res = client.post(
            f"/api/v1/copilot/tasks/{tid}/resume",
            headers=designer_h,
            json={"approval_id": apr_id},
        )
        assert r_res.status_code == 200
        assert r_res.json()["status"] == "SUCCEEDED"
        assert r_res.json()["pending_approval_id"] is None

        # Verify GET /tasks/{id} and GET /tasks list also return pending_approval_id=None
        assert client.get(f"/api/v1/copilot/tasks/{tid}", headers=qa_h).json()["pending_approval_id"] is None
        listed = client.get("/api/v1/copilot/tasks", headers=qa_h).json()
        assert len(listed) == 1 and listed[0]["pending_approval_id"] is None

        # Export Trace JSON -> ZERO leaked secrets
        trace_str = str(client.get(f"/api/v1/copilot/tasks/{tid}/trace", headers=qa_h).json())
        for secret in (
            "adv11_x_api_key_secret",
            "adv11_jwt_secret",
            "adv11_auth_secret",
            "adv11_pwd_secret",
            "adv11_bearer_secret",
        ):
            assert secret not in trace_str, f"ADV-11 secret leaked into trace: {secret}"


def test_p1_6_sql_approval_pagination_and_expiry_filter(tmp_path: Path) -> None:
    app, client = _build(tmp_path, "p1_6")
    with client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        # 1. Create 1 OLD PENDING approval first
        r_old = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        old_pending_apr = r_old.json()["pending_approval_id"]

        # 2. Create 1 expired PENDING approval
        r_exp = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        expired_apr = r_exp.json()["pending_approval_id"]
        async def _expire_it() -> None:
            async with app.state.db.session_factory() as session:
                await session.execute(
                    update(CopilotApprovalRecord)
                    .where(CopilotApprovalRecord.id == expired_apr)
                    .values(expires_at=utc_now() - timedelta(seconds=10))
                )
                await session.commit()
        asyncio.run(_expire_it())

        # 3. Create 8 NEWER approvals and REJECT them all (> limit=5!)
        for i in range(8):
            r_new = client.post(
                "/api/v1/copilot/tasks",
                headers=qa_h,
                json={
                    "task_type": "mock_governed_change_demo",
                    "input_payload": {"target_card_id": "CARD_EmberSlash", "proposed_note": f"n-{i}"},
                },
            )
            nid = r_new.json()["pending_approval_id"]
            assert client.post(
                f"/api/v1/copilot/approvals/{nid}/reject",
                headers=designer_h,
                json={"review_reason": f"reject {i}"},
            ).status_code == 200

        # Query ?status=PENDING&limit=5&offset=0 MUST still return the old PENDING approval!
        pending_page = client.get("/api/v1/copilot/approvals?status=PENDING&limit=5&offset=0", headers=designer_h).json()
        assert [a["approval_id"] for a in pending_page] == [old_pending_apr]

        # Query ?status=EXPIRED MUST return expired_apr synced in SQL!
        expired_page = client.get("/api/v1/copilot/approvals?status=EXPIRED&limit=5&offset=0", headers=designer_h).json()
        assert [a["approval_id"] for a in expired_page] == [expired_apr]

        # Pagination over REJECTED (8 items, limit=3 -> pages of 3, 3, 2)
        p0 = client.get("/api/v1/copilot/approvals?status=REJECTED&limit=3&offset=0", headers=designer_h).json()
        p1 = client.get("/api/v1/copilot/approvals?status=REJECTED&limit=3&offset=3", headers=designer_h).json()
        p2 = client.get("/api/v1/copilot/approvals?status=REJECTED&limit=3&offset=6", headers=designer_h).json()
        all_rej = [a["approval_id"] for a in p0 + p1 + p2]
        assert len(p0) == 3 and len(p1) == 3 and len(p2) == 2 and len(set(all_rej)) == 8


def test_p2_1_approved_expiry_409_and_multi_interrupt_workflow(tmp_path: Path) -> None:
    app, client = _build(tmp_path, "p2_1")
    with client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        # 1. ADV-7: APPROVED approval that expires before resume returns consistent 409 APPROVAL_EXPIRED
        r1 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "mock_governed_change_demo", "input_payload": {"target_card_id": "CARD_EmberSlash"}},
        )
        tid1, apr1 = r1.json()["task_id"], r1.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr1}/approve",
            headers=designer_h,
            json={"review_reason": "ok"},
        ).status_code == 200

        async def _expire_approved() -> None:
            async with app.state.db.session_factory() as session:
                await session.execute(
                    update(CopilotApprovalRecord)
                    .where(CopilotApprovalRecord.id == apr1)
                    .values(expires_at=utc_now() - timedelta(seconds=5))
                )
                await session.commit()

        asyncio.run(_expire_approved())
        r_res_exp = client.post(
            f"/api/v1/copilot/tasks/{tid1}/resume",
            headers=designer_h,
            json={"approval_id": apr1},
        )
        assert r_res_exp.status_code == 409
        assert r_res_exp.json()["error_code"] == "APPROVAL_EXPIRED"
        assert client.get(f"/api/v1/copilot/tasks/{tid1}", headers=qa_h).json()["status"] == "FAILED"

        # 2. Multi-interrupt workflow: two sequential approval gates stay WAITING_APPROVAL between gate 1 and gate 2
        def _build_two_gate(orch: CopilotOrchestrator) -> StateGraph:
            g = StateGraph(CopilotWorkflowState)

            async def prep_1(state: CopilotWorkflowState) -> dict[str, Any]:
                ap = await orch._approvals.create_or_get_approval(
                    tenant_id=state["tenant_id"],
                    task_id=state["task_id"],
                    idempotency_key=f"apr-{state['task_id']}-g1",
                    requested_action="mock.apply_governed_change",
                    action_payload={"target_card_id": "CARD_EmberSlash", "change_summary": "gate1", "dry_run_only": True},
                    required_permission=PermissionLevel.L4.value,
                    requested_by=state["actor_user"]["username"],
                )
                return {"approval_id": ap.id}

            async def wait_1(state: CopilotWorkflowState) -> dict[str, Any]:
                res = interrupt({"gate": 1, "approval_id": state["approval_id"]})
                return {"resume_command": dict(res)}

            async def prep_2(state: CopilotWorkflowState) -> dict[str, Any]:
                ap = await orch._approvals.create_or_get_approval(
                    tenant_id=state["tenant_id"],
                    task_id=state["task_id"],
                    idempotency_key=f"apr-{state['task_id']}-g2",
                    requested_action="mock.apply_governed_change",
                    action_payload={"target_card_id": "CARD_EmberSlash", "change_summary": "gate2", "dry_run_only": True},
                    required_permission=PermissionLevel.L4.value,
                    requested_by=state["actor_user"]["username"],
                )
                return {"approval_id": ap.id}

            async def wait_2(state: CopilotWorkflowState) -> dict[str, Any]:
                res = interrupt({"gate": 2, "approval_id": state["approval_id"]})
                return {"resume_command": dict(res), "final_output": {"gates_completed": 2}}

            g.add_node("prep_1", prep_1)
            g.add_node("wait_1", wait_1)
            g.add_node("prep_2", prep_2)
            g.add_node("wait_2", wait_2)
            g.add_edge(START, "prep_1")
            g.add_edge("prep_1", "wait_1")
            g.add_edge("wait_1", "prep_2")
            g.add_edge("prep_2", "wait_2")
            g.add_edge("wait_2", END)
            return g

        app.state.copilot_orchestrator.register_workflow("two_gate_test", _build_two_gate, execution_mode="mock")
        r_m = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={"task_type": "two_gate_test", "input_payload": {}},
        )
        assert r_m.status_code == 201 and r_m.json()["status"] == "WAITING_APPROVAL"
        mtid, g1_apr = r_m.json()["task_id"], r_m.json()["pending_approval_id"]
        assert client.post(f"/api/v1/copilot/approvals/{g1_apr}/approve", headers=designer_h, json={"review_reason": "g1"}).status_code == 200

        # Resume after Gate 1 -> MUST pause at Gate 2 in WAITING_APPROVAL (not SUCCEEDED!)
        r_m1 = client.post(f"/api/v1/copilot/tasks/{mtid}/resume", headers=designer_h, json={"approval_id": g1_apr})
        assert r_m1.status_code == 200
        assert r_m1.json()["status"] == "WAITING_APPROVAL"
        g2_apr = r_m1.json()["pending_approval_id"]
        assert g2_apr and g2_apr != g1_apr

        # Approve & resume Gate 2 -> SUCCEEDED
        assert client.post(f"/api/v1/copilot/approvals/{g2_apr}/approve", headers=designer_h, json={"review_reason": "g2"}).status_code == 200
        r_m2 = client.post(f"/api/v1/copilot/tasks/{mtid}/resume", headers=designer_h, json={"approval_id": g2_apr})
        assert r_m2.status_code == 200
        assert r_m2.json()["status"] == "SUCCEEDED"
        assert r_m2.json()["output_summary"]["gates_completed"] == 2
        assert r_m2.json()["pending_approval_id"] is None
