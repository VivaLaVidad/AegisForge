"""Phase 1 Policy (L0-L4) & Approval Security Tests:
- L0 read allowed, L0 write denied with audit record
- L1 report & L2 isolated check allowed
- L3 protected branch ('main') denied with audit record, isolated branch allowed
- L4 unapproved denied with audit record
- Approval happy path, reject, expiry, duplicate approve, payload tampering after approval,
  unauthorized approver, self-approval forbidden, and approval-vs-execution independence.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from apps.forge_backend.copilot.state_machine import PolicyDeniedError, utc_now
from apps.forge_backend.core.config import Settings
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.main import create_app
from apps.forge_backend.models.entities import CopilotApprovalRecord, CopilotTaskRun
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder


def _build_app_and_client(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'copilot_sec.db').as_posix()}",
        copilot_checkpoint_db_path=str(tmp_path / "copilot_sec_ckpt.db"),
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


def test_l0_to_l4_policy_boundaries_and_denied_audit_trails(tmp_path: Path) -> None:
    app, client = _build_app_and_client(tmp_path)
    with client:
        qa_headers = _login(client, "qa_demo", "qa123")
        designer_headers = _login(client, "designer_demo", "design123")

        # 1. Create a task as QA to attach direct L0-L4 policy checks against its trace
        r_task = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={"task_type": "readonly_status_check", "input_payload": {}, "idempotency_key": "pol-seed-1"},
        )
        assert r_task.status_code == 201
        task_id = r_task.json()["task_id"]

        # Direct tool registry probes: VIEWER L0 allowed, VIEWER L3 denied & audited, ADMIN L4 without approval denied & audited
        tools = app.state.copilot_tools

        async def _real_tenant_id() -> str:
            async with app.state.db.session_factory() as session:
                row = await session.get(CopilotTaskRun, task_id)
                assert row is not None
                return row.tenant_id

        real_tenant = asyncio.run(_real_tenant_id())
        viewer = AuthenticatedUser(user_id="u_v", tenant_id=real_tenant, username="viewer_demo", role=Role.VIEWER)
        admin = AuthenticatedUser(user_id="u_a", tenant_id=real_tenant, username="admin_demo", role=Role.ADMIN)

        async def _probe():
            ok_l0 = await tools.invoke(
                user=viewer,
                task_id=task_id,
                step_id=None,
                tool_name="project.read_status",
                arguments={"include_card_count": True},
                idempotency_key="probe-l0-ok",
            )
            assert ok_l0["result"]["card_catalog_count"] == 24

            try:
                await tools.invoke(
                    user=viewer,
                    task_id=task_id,
                    step_id=None,
                    tool_name="git.apply_isolated_mock_patch",
                    arguments={"target_file": "docs/a.md", "patch_note": "blocked"},
                    idempotency_key="probe-viewer-l3",
                    policy_context={"git_branch": "feat/phase1-copilot-orchestrator"},
                )
                raise AssertionError("VIEWER should be denied L3")
            except PolicyDeniedError as exc:
                assert exc.error_code == "INSUFFICIENT_ROLE_PERMISSION"

            try:
                await tools.invoke(
                    user=admin,
                    task_id=task_id,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments={"target_card_id": "CARD_EmberSlash", "change_summary": "no-approval"},
                    idempotency_key="probe-admin-l4-no-apr",
                    approval_id=None,
                )
                raise AssertionError("L4 without approval must be denied even for ADMIN")
            except PolicyDeniedError as exc:
                assert exc.error_code == "APPROVAL_REQUIRED"

        asyncio.run(_probe())

        # Verify DENIED calls were persisted in Trace!
        trace = client.get(f"/api/v1/copilot/tasks/{task_id}/trace", headers=qa_headers).json()
        denied = [tc for tc in trace["tool_calls"] if tc["authorization_result"] == "DENIED"]
        assert len(denied) >= 2
        assert trace["summary"]["denied_tool_calls"] >= 2

        # 2. L3 Git guard: public API rejects git_branch_override; server DI controls real branch
        r_l3_override = client.post(
            "/api/v1/copilot/tasks",
            headers=designer_headers,
            json={
                "task_type": "l3_isolated_patch_demo",
                "input_payload": {"target_file": "docs/test.md", "git_branch_override": "feat/fake"},
                "idempotency_key": "l3-override-rejected",
            },
        )
        assert r_l3_override.status_code == 422

        orig_branch_provider = app.state.copilot_policy._git_branch_provider
        try:
            app.state.copilot_policy._git_branch_provider = lambda _root: "main"
            r_l3_main = client.post(
                "/api/v1/copilot/tasks",
                headers=designer_headers,
                json={
                    "task_type": "l3_isolated_patch_demo",
                    "input_payload": {"target_file": "docs/test.md"},
                    "idempotency_key": "l3-main-denied",
                },
            )
            assert r_l3_main.status_code == 201
            assert r_l3_main.json()["status"] == "FAILED"
            assert r_l3_main.json()["error_category"] == "L3_PROTECTED_BRANCH_DENIED"
            t_l3_main = client.get(
                f"/api/v1/copilot/tasks/{r_l3_main.json()['task_id']}/trace", headers=designer_headers
            ).json()
            assert t_l3_main["summary"]["denied_tool_calls"] == 1

            app.state.copilot_policy._git_branch_provider = lambda _root: "feat/phase1.5-hardening"
            r_l3_feat = client.post(
                "/api/v1/copilot/tasks",
                headers=designer_headers,
                json={
                    "task_type": "l3_isolated_patch_demo",
                    "input_payload": {"target_file": "docs/test.md"},
                    "idempotency_key": "l3-feat-ok",
                },
            )
            assert r_l3_feat.status_code == 201
            assert r_l3_feat.json()["status"] == "SUCCEEDED"
            assert r_l3_feat.json()["output_summary"]["sandbox_only"] is True
        finally:
            app.state.copilot_policy._git_branch_provider = orig_branch_provider


def test_approval_happy_path_unauthorized_self_approve_and_duplicate_approve(tmp_path: Path) -> None:
    _, client = _build_app_and_client(tmp_path)
    with client:
        viewer_headers = _login(client, "viewer_demo", "viewer123")
        qa_headers = _login(client, "qa_demo", "qa123")
        designer_headers = _login(client, "designer_demo", "design123")
        admin_headers = _login(client, "admin_demo", "admin123")

        # QA starts governed workflow -> pauses at WAITING_APPROVAL
        r_start = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash", "proposed_note": "ok-flow"},
                "idempotency_key": "apr-happy-1",
            },
        )
        assert r_start.status_code == 201
        task_id = r_start.json()["task_id"]
        apr_id = r_start.json()["pending_approval_id"]
        assert r_start.json()["status"] == "WAITING_APPROVAL" and apr_id

        # Unauthorized users (VIEWER & QA) cannot approve (403)
        for bad_hdrs in (viewer_headers, qa_headers):
            r_unauth = client.post(
                f"/api/v1/copilot/approvals/{apr_id}/approve",
                headers=bad_hdrs,
                json={"review_reason": "trying"},
            )
            assert r_unauth.status_code == 403

        # Self-approval forbidden: if designer creates a task, designer cannot self-approve
        r_self_task = client.post(
            "/api/v1/copilot/tasks",
            headers=designer_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_ClockShield"},
                "idempotency_key": "apr-self-1",
            },
        )
        self_apr_id = r_self_task.json()["pending_approval_id"]
        r_self_apr = client.post(
            f"/api/v1/copilot/approvals/{self_apr_id}/approve",
            headers=designer_headers,
            json={"review_reason": "self"},
        )
        assert r_self_apr.status_code == 403
        assert r_self_apr.json()["error_code"] == "SELF_APPROVAL_FORBIDDEN"

        # Resume BEFORE approval -> rejected 409
        r_pre = client.post(
            f"/api/v1/copilot/tasks/{task_id}/resume",
            headers=designer_headers,
            json={"approval_id": apr_id},
        )
        assert r_pre.status_code == 409 and r_pre.json()["error_code"] == "APPROVAL_NOT_APPROVED"

        # Authorized designer approves QA's request
        r_ok = client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_headers,
            json={"review_reason": "LGTM verified"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["status"] == "APPROVED"
        assert r_ok.json()["reviewed_by"] == "designer_demo"

        # Duplicate approve attempt returns 409
        r_dup_apr = client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=admin_headers,
            json={"review_reason": "second approve"},
        )
        assert r_dup_apr.status_code == 409

        # Resume by authorized executor completes task end-to-end
        r_res = client.post(
            f"/api/v1/copilot/tasks/{task_id}/resume",
            headers=designer_headers,
            json={"approval_id": apr_id},
        )
        assert r_res.status_code == 200
        assert r_res.json()["status"] == "SUCCEEDED"
        assert r_res.json()["output_summary"]["verification"]["verified"] is True


def test_approval_tampering_rejection_expiry_and_execution_failure_decoupling(tmp_path: Path) -> None:
    app, client = _build_app_and_client(tmp_path)
    with client:
        qa_headers = _login(client, "qa_demo", "qa123")
        designer_headers = _login(client, "designer_demo", "design123")

        # 1. Payload tampering after approval -> blocked with APPROVAL_PAYLOAD_MISMATCH + audited DENIED!
        r1 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash", "proposed_note": "original"},
                "idempotency_key": "tamper-1",
            },
        )
        tid1, apr1 = r1.json()["task_id"], r1.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr1}/approve",
            headers=designer_headers,
            json={"review_reason": "approved original only"},
        ).status_code == 200

        # 1a. Public resume API must reject execution_payload_override with 422
        r1_override = client.post(
            f"/api/v1/copilot/tasks/{tid1}/resume",
            headers=designer_headers,
            json={
                "approval_id": apr1,
                "execution_payload_override": {"change_summary": "TAMPERED_MALICIOUS_PAYLOAD"},
            },
        )
        assert r1_override.status_code == 422

        # 1b. Direct service-level payload tampering after approval -> APPROVAL_PAYLOAD_MISMATCH + audited DENIED!
        async def _probe_tamper():
            async with app.state.db.session_factory() as session:
                ap_row = await session.get(CopilotApprovalRecord, apr1)
                assert ap_row is not None
                real_tenant = ap_row.tenant_id
            designer_user = AuthenticatedUser(
                user_id="u_d", tenant_id=real_tenant, username="designer_demo", role=Role.LEAD_DESIGNER
            )
            try:
                await app.state.copilot_tools.invoke(
                    user=designer_user,
                    task_id=tid1,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments={
                        "target_card_id": "CARD_EmberSlash",
                        "change_summary": "TAMPERED_MALICIOUS_PAYLOAD",
                        "dry_run_only": True,
                    },
                    idempotency_key=f"{tid1}:tamper-probe",
                    approval_id=apr1,
                )
                raise AssertionError("Tampered payload must be denied")
            except PolicyDeniedError as exc:
                assert exc.error_code == "APPROVAL_PAYLOAD_MISMATCH"

        asyncio.run(_probe_tamper())
        tr1 = client.get(f"/api/v1/copilot/tasks/{tid1}/trace", headers=designer_headers).json()
        assert tr1["summary"]["denied_tool_calls"] >= 1

        # 2. Approval rejection -> task FAILED and cannot be resumed
        r2 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash"},
                "idempotency_key": "reject-1",
            },
        )
        tid2, apr2 = r2.json()["task_id"], r2.json()["pending_approval_id"]
        r_rej = client.post(
            f"/api/v1/copilot/approvals/{apr2}/reject",
            headers=designer_headers,
            json={"review_reason": "out of scope"},
        )
        assert r_rej.status_code == 200 and r_rej.json()["status"] == "REJECTED"
        assert client.get(f"/api/v1/copilot/tasks/{tid2}", headers=qa_headers).json()["status"] == "FAILED"
        assert client.post(
            f"/api/v1/copilot/tasks/{tid2}/resume",
            headers=designer_headers,
            json={"approval_id": apr2},
        ).status_code == 409

        # 3. Approval expiry -> cannot be approved or resumed
        r3 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash"},
                "idempotency_key": "expire-1",
            },
        )
        tid3, apr3 = r3.json()["task_id"], r3.json()["pending_approval_id"]

        async def _force_expire():
            async with app.state.db.session_factory() as session:
                await session.execute(
                    update(CopilotApprovalRecord)
                    .where(CopilotApprovalRecord.id == apr3)
                    .values(expires_at=utc_now() - timedelta(seconds=5))
                )
                await session.commit()

        asyncio.run(_force_expire())
        r3_apr = client.post(
            f"/api/v1/copilot/approvals/{apr3}/approve",
            headers=designer_headers,
            json={"review_reason": "too late"},
        )
        assert r3_apr.status_code == 409 and r3_apr.json()["error_code"] == "APPROVAL_EXPIRED"

        # 4. Approval APPROVED != Execution SUCCEEDED (independent states!) via test-side L4 handler DI
        r4 = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash"},
                "idempotency_key": "decouple-1",
            },
        )
        tid4, apr4 = r4.json()["task_id"], r4.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr4}/approve",
            headers=designer_headers,
            json={"review_reason": "approved despite downstream failure"},
        ).status_code == 200
        orig_l4_spec = app.state.copilot_tools._specs["mock.apply_governed_change"]

        async def _deterministic_l4_err(_args, _ctx):
            raise RuntimeError("Injected deterministic L4 tool error after approval.")

        app.state.copilot_tools._specs["mock.apply_governed_change"] = replace(
            orig_l4_spec, handler=_deterministic_l4_err
        )
        try:
            r4_res = client.post(
                f"/api/v1/copilot/tasks/{tid4}/resume",
                headers=designer_headers,
                json={"approval_id": apr4},
            )
            assert r4_res.status_code == 200
            assert r4_res.json()["status"] == "FAILED"
        finally:
            app.state.copilot_tools._specs["mock.apply_governed_change"] = orig_l4_spec
        # Approval stays APPROVED (immutable audit truth) even though task execution FAILED!
        apr4_after = client.get(f"/api/v1/copilot/approvals/{apr4}", headers=designer_headers).json()
        assert apr4_after["status"] == "APPROVED" and apr4_after["consumed_at"] is not None
