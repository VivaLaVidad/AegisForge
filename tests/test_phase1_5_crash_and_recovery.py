"""Phase 1.5 Crash Recovery, Fault Windows (A-F), Subprocess Restart & Repeatable DB Migration Tests.

All tests execute strictly in isolated temp directories & ephemeral subprocesses;
NEVER touches production/dev databases or live port 8080 (PID 14984).
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.forge_backend.copilot.state_machine import (
    PolicyDeniedError,
    ToolExecutionInProgressError,
    UnknownToolOutcomeError,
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
from scripts.migrate_phase1_5_copilot import migrate_sqlite


def _make_settings(tmp_path: Path, name: str = "crash") -> Settings:
    return Settings(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / f'{name}_biz.db').as_posix()}",
        copilot_checkpoint_db_path=str(tmp_path / f"{name}_ckpt.db"),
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


def test_fault_b_c_adv12_started_crash_upgrade_to_unknown_outcome_and_admin_reconciliation(
    tmp_path: Path,
) -> None:
    """Covers Fault B (crash after TX-Reserve before handler) & Fault C / ADV-12 (handler ran, crash before TX-Complete)."""
    settings = _make_settings(tmp_path, "fault_bc")
    marker_file = tmp_path / "external_side_effect_counter.txt"

    app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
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

        async def _simulate_crash_before_tx_complete() -> None:
            async with app.state.db.session_factory() as s:
                task_row = await s.get(CopilotTaskRun, tid)
                ap_row = await s.get(CopilotApprovalRecord, apr_id)
                assert task_row is not None and ap_row is not None
                tenant_id = task_row.tenant_id
                l4_args = dict(ap_row.action_payload_json)

            designer = AuthenticatedUser(user_id="u_d", tenant_id=tenant_id, username="designer_demo", role=Role.LEAD_DESIGNER)
            admin = AuthenticatedUser(user_id="u_a", tenant_id=tenant_id, username="admin_demo", role=Role.ADMIN)

            # Simulate handler executing external side effect (writing marker file), then crashing before TX-Complete
            orig_spec = app.state.copilot_tools._specs["mock.apply_governed_change"]

            async def _crash_after_side_effect(_args, _ctx):
                prev = int(marker_file.read_text(encoding="utf-8")) if marker_file.exists() else 0
                marker_file.write_text(str(prev + 1), encoding="utf-8")
                raise BaseException("Simulated SIGKILL immediately after external side effect")

            app.state.copilot_tools._specs["mock.apply_governed_change"] = replace(
                orig_spec, handler=_crash_after_side_effect
            )
            try:
                with pytest.raises(BaseException, match="Simulated SIGKILL"):
                    await app.state.copilot_tools.invoke(
                        user=designer,
                        task_id=tid,
                        step_id=None,
                        tool_name="mock.apply_governed_change",
                        arguments=l4_args,
                        idempotency_key=f"{tid}:step5:apply_governed_change",
                        approval_id=apr_id,
                    )
            finally:
                app.state.copilot_tools._specs["mock.apply_governed_change"] = orig_spec

            # Confirm external marker == 1 and DB row remained STARTED (because BaseException bypassed TX-Complete)
            assert int(marker_file.read_text(encoding="utf-8")) == 1
            async with app.state.db.session_factory() as s:
                tc = await s.scalar(
                    select(CopilotToolCall).where(
                        CopilotToolCall.tenant_id == tenant_id,
                        CopilotToolCall.task_id == tid,
                        CopilotToolCall.idempotency_key == f"{tid}:step5:apply_governed_change",
                    )
                )
                assert tc is not None and tc.execution_status == "STARTED"
                tc_id = tc.id

            # Immediate re-entry while STARTED MUST NOT re-execute side effect or raise IntegrityError
            with pytest.raises(ToolExecutionInProgressError):
                await app.state.copilot_tools.invoke(
                    user=designer,
                    task_id=tid,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments=l4_args,
                    idempotency_key=f"{tid}:step5:apply_governed_change",
                    approval_id=apr_id,
                )
            assert int(marker_file.read_text(encoding="utf-8")) == 1

            # Recovery scan upgrades orphaned STARTED -> UNKNOWN_OUTCOME
            upgraded = await app.state.copilot_tools.mark_stale_started_as_unknown(
                tenant_id=tenant_id, task_id=tid
            )
            assert upgraded == 1

            # Automatic retry after upgrade is strictly forbidden (UnknownToolOutcomeError), external marker still 1!
            with pytest.raises(UnknownToolOutcomeError):
                await app.state.copilot_tools.invoke(
                    user=designer,
                    task_id=tid,
                    step_id=None,
                    tool_name="mock.apply_governed_change",
                    arguments=l4_args,
                    idempotency_key=f"{tid}:step5:apply_governed_change",
                    approval_id=apr_id,
                )
            assert int(marker_file.read_text(encoding="utf-8")) == 1

            # Non-ADMIN cannot reconcile
            with pytest.raises(PolicyDeniedError) as exc_info:
                await app.state.copilot_tools.reconcile_unknown_outcome(
                    user=designer,
                    tool_call_id=tc_id,
                    resolution="CONFIRMED_SUCCEEDED",
                    reason="unauthorized attempt",
                )
            assert exc_info.value.error_code == "RECONCILIATION_FORBIDDEN"

            # ADMIN reconciles after manual audit of external marker
            rec = await app.state.copilot_tools.reconcile_unknown_outcome(
                user=admin,
                tool_call_id=tc_id,
                resolution="CONFIRMED_SUCCEEDED",
                reason="Verified external marker=1 in audit log",
            )
            assert rec.execution_status == "SUCCEEDED"
            assert rec.result_summary_json["reconciled"] is True
            assert rec.result_summary_json["reconciled_by"] == "admin_demo"

        asyncio.run(_simulate_crash_before_tx_complete())


def test_isolated_real_subprocess_restart_recovery_zero_duplicate_steps(tmp_path: Path) -> None:
    """Spawns 2 independent OS Python child processes sharing isolated temp SQLite + Checkpoint files."""
    biz_db = (tmp_path / "sub_biz.db").as_posix()
    ckpt_db = (tmp_path / "sub_ckpt.db").as_posix()
    art_dir = (tmp_path / "art").as_posix()
    forged_json = (tmp_path / "forged.json").as_posix()
    repo_root = Path(__file__).resolve().parents[1]

    proc1_code = f"""
import json
from fastapi.testclient import TestClient
from apps.forge_backend.core.config import Settings
from apps.forge_backend.main import create_app
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder

settings = Settings(
    database_url="sqlite+aiosqlite:///{biz_db}",
    copilot_checkpoint_db_path="{ckpt_db}",
    ue5_adapter_mode="mock",
    tabletop_art_dir="{art_dir}",
    forged_history_path="{forged_json}",
)
app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
with TestClient(app) as c:
    tok = c.post("/api/v1/auth/token", json={{"tenant_slug":"copper_studio","username":"qa_demo","password":"qa123"}}).json()["access_token"]
    h = {{"Authorization": f"Bearer {{tok}}"}}
    r = c.post("/api/v1/copilot/tasks", headers=h, json={{"task_type":"mock_governed_change_demo","input_payload":{{"target_card_id":"CARD_EmberSlash"}},"idempotency_key":"subproc-restart-1"}})
    assert r.status_code == 201
    print(json.dumps({{"task_id": r.json()["task_id"], "approval_id": r.json()["pending_approval_id"], "status": r.json()["status"]}}))
"""
    p1 = subprocess.run(
        [sys.executable, "-c", proc1_code],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    out1 = json.loads(p1.stdout.strip().splitlines()[-1])
    assert out1["status"] == "WAITING_APPROVAL"
    tid = out1["task_id"]
    apr_id = out1["approval_id"]

    # Process 1 has completely terminated; now spawn Process 2 from scratch!
    proc2_code = f"""
import json
from fastapi.testclient import TestClient
from apps.forge_backend.core.config import Settings
from apps.forge_backend.main import create_app
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder

settings = Settings(
    database_url="sqlite+aiosqlite:///{biz_db}",
    copilot_checkpoint_db_path="{ckpt_db}",
    ue5_adapter_mode="mock",
    tabletop_art_dir="{art_dir}",
    forged_history_path="{forged_json}",
)
app = create_app(settings=settings, embedder_override=DeterministicHashEmbedder())
with TestClient(app) as c:
    tok = c.post("/api/v1/auth/token", json={{"tenant_slug":"copper_studio","username":"designer_demo","password":"design123"}}).json()["access_token"]
    h = {{"Authorization": f"Bearer {{tok}}"}}
    assert c.post("/api/v1/copilot/approvals/{apr_id}/approve", headers=h, json={{"review_reason":"proc2 ok"}}).status_code == 200
    r1 = c.post("/api/v1/copilot/tasks/{tid}/resume", headers=h, json={{"approval_id":"{apr_id}"}})
    assert r1.status_code == 200 and r1.json()["status"] == "SUCCEEDED"
    assert r1.json()["pending_approval_id"] is None
    r2 = c.post("/api/v1/copilot/tasks/{tid}/resume", headers=h, json={{"approval_id":"{apr_id}"}})
    assert r2.status_code == 200 and r2.json()["idempotent_replay"] is True
    tr = c.get("/api/v1/copilot/tasks/{tid}/trace", headers=h).json()
    print(json.dumps({{
        "steps": [s["step_name"] for s in tr["steps"]],
        "tool_calls": len(tr["tool_calls"]),
        "side_effect_count": app.state.copilot_tools.mock_side_effect_counts.get("{tid}"),
    }}))
"""
    p2 = subprocess.run(
        [sys.executable, "-c", proc2_code],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    out2 = json.loads(p2.stdout.strip().splitlines()[-1])
    assert out2["steps"] == [
        "read_project_status",
        "run_isolated_check",
        "draft_change_proposal",
        "request_human_approval",
        "execute_governed_change",
        "verify_outcome",
    ]
    assert out2["tool_calls"] == 5
    assert out2["side_effect_count"] == 1


def test_repeatable_sqlite_migration_script_on_legacy_pre_phase1_5_db(tmp_path: Path) -> None:
    """Verifies scripts/migrate_phase1_5_copilot.py dry-run, apply, and idempotent re-run on isolated SQLite DB."""
    legacy_db = tmp_path / "legacy_pre_1_5.db"
    conn = sqlite3.connect(str(legacy_db))
    try:
        conn.execute(
            """
            CREATE TABLE copilot_task_runs (
                id VARCHAR(40) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL,
                task_type VARCHAR(64) NOT NULL,
                status VARCHAR(24) NOT NULL,
                idempotency_key VARCHAR(128) NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO copilot_task_runs VALUES ('tsk_old', 't1', 'readonly_status_check', 'SUCCEEDED', 'old-idem')"
        )
        conn.commit()
    finally:
        conn.close()

    # 1. Dry-run does NOT alter schema
    res_dry = migrate_sqlite(legacy_db, dry_run=True)
    assert res_dry["status"] == "DRY_RUN_PENDING" and res_dry["applied"] is False

    # 2. Apply adds request_hash VARCHAR(64) while preserving existing row
    res_apply = migrate_sqlite(legacy_db, dry_run=False)
    assert res_apply["status"] == "MIGRATED" and res_apply["applied"] is True
    assert "request_hash" in res_apply["columns"]

    # 3. Re-running is strictly idempotent
    res_again = migrate_sqlite(legacy_db, dry_run=False)
    assert res_again["status"] == "ALREADY_MIGRATED" and res_again["applied"] is False

    # Existing row preserved with NULL request_hash
    conn = sqlite3.connect(str(legacy_db))
    try:
        row = conn.execute("SELECT id, request_hash FROM copilot_task_runs WHERE id='tsk_old'").fetchone()
        assert row == ("tsk_old", None)
    finally:
        conn.close()
