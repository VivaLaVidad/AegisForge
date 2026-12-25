"""Phase 1 Persistence, Cross-Restart Recovery, Idempotent Resume, UNKNOWN_OUTCOME,
and Trace Redaction Tests (Scenarios A, B, C, D).
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path

from fastapi.testclient import TestClient

from apps.forge_backend.copilot.state_machine import UnknownSideEffectError, UnknownToolOutcomeError
from apps.forge_backend.core.config import Settings
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.main import create_app
from apps.forge_backend.models.entities import CopilotTaskRun
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'persist_biz.db').as_posix()}",
        copilot_checkpoint_db_path=str(tmp_path / "persist_ckpt.db"),
        ue5_adapter_mode="mock",
        tabletop_art_dir=str(tmp_path / "art"),
        forged_history_path=str(tmp_path / "forged.json"),
    )


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    r = client.post(
        "/api/v1/auth/token",
        json={"tenant_slug": "copper_studio", "username": username, "password": password},
    )
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_scenario_abc_pause_process_restart_recovery_and_idempotent_resume(tmp_path: Path) -> None:
    """Scenario A (Pause) -> Scenario B (Simulated Full Process Restart with brand-new app/DB/orchestrator)
    -> Scenario C (Duplicate Resume Request yields ZERO duplicate side effects).
    """
    settings = _make_settings(tmp_path)

    # ---- Process Instance 1: Create task & pause at approval gate (Scenario A) ----
    app1 = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    with TestClient(app1) as client1:
        qa_h1 = _login(client1, "qa_demo", "qa123")
        r_create = client1.post(
            "/api/v1/copilot/tasks",
            headers={**qa_h1, "X-Request-ID": "req-restart-001"},
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {
                    "target_card_id": "CARD_EmberSlash",
                    "proposed_note": "restart-check",
                    "metadata": {
                        "api_key": "sk-super-secret-value-1234567890",
                        "password": "my-secret-password",
                    },
                },
                "idempotency_key": "restart-idem-001",
            },
        )
        assert r_create.status_code == 201
        task_id = r_create.json()["task_id"]
        apr_id = r_create.json()["pending_approval_id"]
        assert r_create.json()["status"] == "WAITING_APPROVAL"
        assert Path(settings.copilot_checkpoint_db_path).is_file()

        tr_before = client1.get(f"/api/v1/copilot/tasks/{task_id}/trace", headers=qa_h1).json()
        assert tr_before["task"]["status"] == "WAITING_APPROVAL"
        assert len(tr_before["steps"]) == 4  # read -> check -> draft -> prepare_approval
        assert len(tr_before["tool_calls"]) == 3
        assert len(tr_before["approvals"]) == 1 and tr_before["approvals"][0]["status"] == "PENDING"
    # Process 1 completely torn down!

    # ---- Process Instance 2: Brand-new app connecting to same SQLite business DB & Checkpoint DB (Scenario B) ----
    app2 = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    with TestClient(app2) as client2:
        designer_h2 = _login(client2, "designer_demo", "design123")

        # Original task & approval survive process restart
        t_after_restart = client2.get(f"/api/v1/copilot/tasks/{task_id}", headers=designer_h2)
        assert t_after_restart.status_code == 200
        assert t_after_restart.json()["status"] == "WAITING_APPROVAL"

        a_after_restart = client2.get(f"/api/v1/copilot/approvals/{apr_id}", headers=designer_h2)
        assert a_after_restart.status_code == 200 and a_after_restart.json()["status"] == "PENDING"

        # Approve & resume in Process 2
        assert client2.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_h2,
            json={"review_reason": "Approved after service restart"},
        ).status_code == 200

        r_res1 = client2.post(
            f"/api/v1/copilot/tasks/{task_id}/resume",
            headers=designer_h2,
            json={"approval_id": apr_id},
        )
        assert r_res1.status_code == 200
        assert r_res1.json()["status"] == "SUCCEEDED"
        assert app2.state.copilot_tools.mock_side_effect_counts.get(task_id) == 1

        # Scenario C: Duplicate resume request does NOT re-run side effect!
        r_res2 = client2.post(
            f"/api/v1/copilot/tasks/{task_id}/resume",
            headers=designer_h2,
            json={"approval_id": apr_id},
        )
        assert r_res2.status_code == 200
        assert r_res2.json()["idempotent_replay"] is True
        assert app2.state.copilot_tools.mock_side_effect_counts.get(task_id) == 1

        # Verify Trace continuity, zero duplicate pre-approval steps, and strict secret redaction!
        tr_after = client2.get(f"/api/v1/copilot/tasks/{task_id}/trace", headers=designer_h2).json()
        assert tr_after["schema_version"] == "copilot-trace-v1"
        assert tr_after["task"]["status"] == "SUCCEEDED"
        step_names = [s["step_name"] for s in tr_after["steps"]]
        assert step_names == [
            "read_project_status",
            "run_isolated_check",
            "draft_change_proposal",
            "request_human_approval",
            "execute_governed_change",
            "verify_outcome",
        ]
        assert len(tr_after["tool_calls"]) == 5  # 3 pre-approval + 2 post-approval, zero duplicates!
        raw_trace_str = json.dumps(tr_after, ensure_ascii=False)
        assert "sk-super-secret-value-1234567890" not in raw_trace_str
        assert "my-secret-password" not in raw_trace_str
        assert tr_after["task"]["input_summary"]["metadata"]["api_key"] == "[REDACTED]"
        assert tr_after["task"]["input_summary"]["metadata"]["password"] == "[REDACTED]"


def test_scenario_d_unknown_outcome_blocks_automatic_retry(tmp_path: Path) -> None:
    """Scenario D: Side-effect tool interruption/timeout records UNKNOWN_OUTCOME and forbids auto-retry."""
    settings = _make_settings(tmp_path)
    app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
    with TestClient(app) as client:
        qa_h = _login(client, "qa_demo", "qa123")
        designer_h = _login(client, "designer_demo", "design123")

        r_start = client.post(
            "/api/v1/copilot/tasks",
            headers=qa_h,
            json={
                "task_type": "mock_governed_change_demo",
                "input_payload": {"target_card_id": "CARD_EmberSlash"},
                "idempotency_key": "unknown-out-1",
            },
        )
        tid = r_start.json()["task_id"]
        apr_id = r_start.json()["pending_approval_id"]
        assert client.post(
            f"/api/v1/copilot/approvals/{apr_id}/approve",
            headers=designer_h,
            json={"review_reason": "approved"},
        ).status_code == 200

        orig_l4_spec = app.state.copilot_tools._specs["mock.apply_governed_change"]

        async def _unknown_side_effect(_args, _ctx):
            raise UnknownSideEffectError("Injected mid-flight interruption after side-effect dispatch.")

        app.state.copilot_tools._specs["mock.apply_governed_change"] = replace(
            orig_l4_spec, handler=_unknown_side_effect
        )
        try:
            r_res = client.post(
                f"/api/v1/copilot/tasks/{tid}/resume",
                headers=designer_h,
                json={"approval_id": apr_id},
            )
            assert r_res.status_code == 200
            assert r_res.json()["status"] == "FAILED"
            assert r_res.json()["error_category"] == "UNKNOWN_SIDE_EFFECT_OUTCOME"
        finally:
            app.state.copilot_tools._specs["mock.apply_governed_change"] = orig_l4_spec

        tr = client.get(f"/api/v1/copilot/tasks/{tid}/trace", headers=designer_h).json()
        assert tr["summary"]["has_unknown_outcome"] is True
        unk_calls = [tc for tc in tr["tool_calls"] if tc["execution_status"] == "UNKNOWN_OUTCOME"]
        assert len(unk_calls) == 1

        # Re-invoking the same tool with same idempotency_key and original payload is strictly blocked!
        orig_args = dict(unk_calls[0]["arguments_summary"])

        async def _retry_probe():
            async with app.state.db.session_factory() as session:
                task_row = await session.get(CopilotTaskRun, tid)
                assert task_row is not None
                real_tenant = task_row.tenant_id
            designer_user = AuthenticatedUser(
                user_id="u_d", tenant_id=real_tenant, username="designer_demo", role=Role.LEAD_DESIGNER
            )
            try:
                await app.state.copilot_tools.invoke(
                    user=designer_user,
                    task_id=tid,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments=orig_args,
                    idempotency_key=f"{tid}:step5:apply_governed_change",
                    approval_id=apr_id,
                )
                raise AssertionError("UNKNOWN_OUTCOME tool must forbid automatic retry")
            except UnknownToolOutcomeError as exc:
                assert exc.error_code == "UNKNOWN_SIDE_EFFECT_OUTCOME"

        asyncio.run(_retry_probe())
