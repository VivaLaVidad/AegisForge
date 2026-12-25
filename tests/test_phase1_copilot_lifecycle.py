"""Phase 1 Lifecycle Tests: task creation, querying, completion, failure, cancel, timeout,
illegal state transitions, strict schema validation, idempotency, and X-Request-ID correlation.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.forge_backend.copilot.state_machine import (
    InvalidStateTransitionError,
    TaskStatus,
    validate_task_transition,
)
from apps.forge_backend.core.config import Settings
from apps.forge_backend.main import create_app
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder


def _build_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'copilot_life.db').as_posix()}",
        copilot_checkpoint_db_path=str(tmp_path / "copilot_ckpt.db"),
        ue5_adapter_mode="mock",
        tabletop_art_dir=str(tmp_path / "art"),
        forged_history_path=str(tmp_path / "forged.json"),
    )
    app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    return TestClient(app)


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    r = client.post(
        "/api/v1/auth/token",
        json={"tenant_slug": "copper_studio", "username": username, "password": password},
    )
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_task_state_machine_rejects_all_illegal_transitions() -> None:
    assert validate_task_transition(TaskStatus.PENDING, TaskStatus.RUNNING) == TaskStatus.RUNNING
    assert validate_task_transition(TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL) == TaskStatus.WAITING_APPROVAL
    for terminal in (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.TIMED_OUT):
        for target in TaskStatus:
            with pytest.raises(InvalidStateTransitionError):
                validate_task_transition(terminal, target, task_id="tsk_unit")
    with pytest.raises(InvalidStateTransitionError):
        validate_task_transition(TaskStatus.PENDING, TaskStatus.SUCCEEDED, task_id="tsk_unit")


def test_lifecycle_create_query_complete_idempotency_and_request_id(tmp_path: Path) -> None:
    with _build_client(tmp_path) as client:
        qa_headers = _login(client, "qa_demo", "qa123")
        viewer_headers = _login(client, "viewer_demo", "viewer123")

        # 1. Unknown / privilege-escalation fields rejected with 422
        r_bad = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "readonly_status_check",
                "input_payload": {},
                "permission_level": "L4",  # forbidden extra field!
            },
        )
        assert r_bad.status_code == 422

        # 2. Normal creation & completion with custom X-Request-ID correlation
        req_headers = {**qa_headers, "X-Request-ID": "req-phase1-life-001"}
        r1 = client.post(
            "/api/v1/copilot/tasks",
            headers=req_headers,
            json={
                "task_type": "readonly_status_check",
                "input_payload": {"include_card_count": True},
                "idempotency_key": "idem-life-001",
            },
        )
        assert r1.status_code == 201
        assert r1.headers["X-Request-ID"] == "req-phase1-life-001"
        body = r1.json()
        assert body["status"] == "SUCCEEDED"
        assert body["execution_mode"] == "real_readonly"
        assert body["token_usage"] is None
        assert body["request_id"] == "req-phase1-life-001"
        assert body["output_summary"]["card_catalog_count"] == 24
        assert [h["to_status"] for h in body["status_history"]] == ["PENDING", "RUNNING", "SUCCEEDED"]

        # 3. Duplicate HTTP submission with same idempotency_key returns 200 without re-executing
        r_dup = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "readonly_status_check",
                "input_payload": {"include_card_count": True},
                "idempotency_key": "idem-life-001",
            },
        )
        assert r_dup.status_code == 200
        assert r_dup.json()["task_id"] == body["task_id"]
        assert r_dup.json()["idempotent_replay"] is True

        # 4. Cross-user isolation (P1-1): VIEWER cannot read QA's task (403) or create tasks (403);
        #    owner (QA) and ADMIN can read & list!
        admin_headers = _login(client, "admin_demo", "admin123")
        r_viewer_get = client.get(f"/api/v1/copilot/tasks/{body['task_id']}", headers=viewer_headers)
        assert r_viewer_get.status_code == 403
        r_viewer_list = client.get("/api/v1/copilot/tasks?status=SUCCEEDED", headers=viewer_headers)
        assert r_viewer_list.status_code == 200 and len(r_viewer_list.json()) == 0

        r_owner_get = client.get(f"/api/v1/copilot/tasks/{body['task_id']}", headers=qa_headers)
        assert r_owner_get.status_code == 200 and r_owner_get.json()["task_id"] == body["task_id"]
        r_admin_list = client.get("/api/v1/copilot/tasks?status=SUCCEEDED", headers=admin_headers)
        assert r_admin_list.status_code == 200 and len(r_admin_list.json()) == 1

        r_viewer_create = client.post(
            "/api/v1/copilot/tasks",
            headers=viewer_headers,
            json={"task_type": "readonly_status_check", "input_payload": {}},
        )
        assert r_viewer_create.status_code == 403


def test_lifecycle_failure_timeout_and_cancel_blocks_resume(tmp_path: Path) -> None:
    with _build_client(tmp_path) as client:
        app = client.app
        qa_headers = _login(client, "qa_demo", "qa123")
        designer_headers = _login(client, "designer_demo", "design123")
        orig_read_spec = app.state.copilot_tools._specs["project.read_status"]

        # Production API must explicitly reject simulate_* test backdoors with 422
        r_backdoor = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "readonly_status_check",
                "input_payload": {"simulate_error": True},
                "idempotency_key": "idem-backdoor-rejected",
            },
        )
        assert r_backdoor.status_code == 422

        # 1. Deterministic step failure via test-side tool DI -> FAILED with error_category & summary
        async def _failing_read(_args, _ctx):
            raise RuntimeError("Injected deterministic step failure.")

        app.state.copilot_tools._specs["project.read_status"] = replace(orig_read_spec, handler=_failing_read)
        try:
            r_fail = client.post(
                "/api/v1/copilot/tasks",
                headers=qa_headers,
                json={
                    "task_type": "readonly_status_check",
                    "input_payload": {},
                    "idempotency_key": "idem-fail-001",
                },
            )
            assert r_fail.status_code == 201
            fbody = r_fail.json()
            assert fbody["status"] == "FAILED"
            assert fbody["error_category"] == "RUNTIME_ERROR"
            assert "Injected deterministic step failure" in (fbody["error_summary"] or "")
        finally:
            app.state.copilot_tools._specs["project.read_status"] = orig_read_spec

        # 2. Execution timeout via test-side slow tool DI -> TIMED_OUT
        async def _slow_read(_args, _ctx):
            await asyncio.sleep(2.2)
            return {}

        app.state.copilot_tools._specs["project.read_status"] = replace(orig_read_spec, handler=_slow_read)
        try:
            r_to = client.post(
                "/api/v1/copilot/tasks",
                headers=qa_headers,
                json={
                    "task_type": "readonly_status_check",
                    "input_payload": {},
                    "timeout_seconds": 1,
                    "idempotency_key": "idem-timeout-001",
                },
            )
            assert r_to.status_code == 201
            tbody = r_to.json()
            assert tbody["status"] == "TIMED_OUT"
            assert tbody["error_category"] == "TIMEOUT"
        finally:
            app.state.copilot_tools._specs["project.read_status"] = orig_read_spec

        # 3. Cancel WAITING_APPROVAL task -> cascades approval CANCELLED & blocks any resume!
        r_wait = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_headers,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash"},
                "idempotency_key": "idem-cancel-001",
            },
        )
        assert r_wait.status_code == 201
        wbody = r_wait.json()
        assert wbody["status"] == "WAITING_APPROVAL"
        apr_id = wbody["pending_approval_id"]
        assert apr_id

        r_cancel = client.post(
            f"/api/v1/copilot/tasks/{wbody['task_id']}/cancel",
            headers=qa_headers,
            json={"reason": "operator_aborted"},
        )
        assert r_cancel.status_code == 200
        assert r_cancel.json()["status"] == "CANCELLED"

        # Approval cascaded to CANCELLED
        r_apr = client.get(f"/api/v1/copilot/approvals/{apr_id}", headers=designer_headers)
        assert r_apr.status_code == 200 and r_apr.json()["status"] == "CANCELLED"

        # Attempting to cancel again or resume cancelled task returns 409 Conflict
        r_cancel_again = client.post(
            f"/api/v1/copilot/tasks/{wbody['task_id']}/cancel",
            headers=qa_headers,
            json={"reason": "again"},
        )
        assert r_cancel_again.status_code == 409
        assert r_cancel_again.json()["error_code"] == "INVALID_STATE_TRANSITION"

        r_resume_cancelled = client.post(
            f"/api/v1/copilot/tasks/{wbody['task_id']}/resume",
            headers=designer_headers,
            json={"approval_id": apr_id},
        )
        assert r_resume_cancelled.status_code == 409
        assert r_resume_cancelled.json()["error_code"] == "INVALID_STATE_TRANSITION"
