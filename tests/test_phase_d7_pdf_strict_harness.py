"""Phase D7 PDFStrict-Master Verification Tests.

Covers:
  1. Forge Harness Isolation (FileLockGuard, ReadBeforeWriteSnapshot, WorktreeTransaction rollback,
     GameThreadSerialQueue concurrency == 1 + ParallelVerifyPool)
  2. 3 Hard HITL Approval Gates + Checkpoint Persistence + Rework Rate
  3. 4 Orthogonal Agent Roles + 70/25/5 3-Tier Model Router + $0.50 Hard Circuit Breaker + Cost Ablation
  4. 10-Case High-Risk Security Red-Team Suite (10/10 = 100.0% absolute redline)
  5. 40-Task x 14-Metric AegisForge-GameBench v1.0 report & Brain Monitor /api/telemetry/gamebench
  6. 10 Real Failure Cases (FC-001..FC-010), Asset Copyright Compliance, Interview Demo & Release Audit
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.forge_harness.hitl_gates import (
    ApprovalRequiredError,
    GATE_1_ASSET_SELECTION,
    GATE_2_BRANCH_MERGE,
    GATE_3_RELEASE_PUBLISH,
    HARD_GATES,
    HITLGateController,
)
from apps.forge_harness.isolation import (
    FileLockGuard,
    GameThreadSerialQueue,
    LockAcquisitionError,
    ParallelVerifyPool,
    ReadBeforeWriteError,
    ReadBeforeWriteSnapshot,
    WorktreeTransaction,
)
from apps.forge_harness.model_router import (
    AGENT_ROLES,
    BudgetExceededError,
    MAX_TASK_COST_USD,
    ThreeTierModelRouter,
)
from scripts.eval_security_redteam import run_security_redteam_suite

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_d7_01_lockfile_exclusivity_and_read_before_write_guard(tmp_path: Path) -> None:
    lock_file = tmp_path / ".aegisforge.lock"
    with FileLockGuard(lock_file, owner="pytest-holder"):
        with pytest.raises(LockAcquisitionError):
            with FileLockGuard(lock_file, owner="pytest-contender"):
                pass
    assert not lock_file.exists()

    target = tmp_path / "balance.json"
    target.write_text('{"hp": 100}\n', encoding="utf-8")

    # Writing without prior snapshot fails
    rbw = ReadBeforeWriteSnapshot()
    with pytest.raises(ReadBeforeWriteError):
        rbw.write_text_checked(target, '{"hp": 90}\n')

    # External concurrent modification triggers drift rejection
    rbw.capture_before_write(target)
    target.write_text('{"hp": 95}\n', encoding="utf-8")
    with pytest.raises(ReadBeforeWriteError):
        rbw.write_text_checked(target, '{"hp": 90}\n')

    # Fresh snapshot succeeds
    rbw.capture_before_write(target)
    rec = rbw.write_text_checked(target, '{"hp": 88}\n')
    assert len(rec.sha256) == 64
    assert json.loads(target.read_text(encoding="utf-8"))["hp"] == 88


def test_d7_02_worktree_isolation_and_failure_auto_rollback(tmp_path: Path) -> None:
    rb_dir = tmp_path / "rollbacks"
    lock_file = tmp_path / ".aegisforge.lock"

    wt = WorktreeTransaction(
        repo_root=REPO_ROOT,
        lock_path=lock_file,
        rollback_dir=rb_dir,
        owner="pytest_wt_rollback",
    )
    wt_ctx = None
    with pytest.raises(RuntimeError, match="DELIBERATE_TEST_FAIL"):
        with wt as ctx:
            wt_ctx = ctx
            probe = ctx.worktree_path / "README.md"
            ctx.snapshot.capture_before_write(probe)
            ctx.snapshot.write_text_checked(probe, probe.read_text(encoding="utf-8") + "\n# temp\n")
            raise RuntimeError("DELIBERATE_TEST_FAIL")

    assert wt_ctx is not None
    assert wt_ctx.rolled_back is True
    assert not wt_ctx.worktree_path.exists()
    assert wt_ctx.rollback_archive_path is not None and wt_ctx.rollback_archive_path.is_file()
    archived = json.loads(wt_ctx.rollback_archive_path.read_text(encoding="utf-8"))
    assert "DELIBERATE_TEST_FAIL" in archived["traceback"]


def test_d7_03_gamethread_serial_queue_and_parallel_verify() -> None:
    gt = GameThreadSerialQueue()
    results: list[int] = []

    def _work(idx: int) -> int:
        time.sleep(0.015)
        return idx * 2

    threads = [threading.Thread(target=lambda i=i: results.append(gt.submit(f"ue_op_{i}", _work, i).result())) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == [0, 2, 4, 6, 8, 10]
    assert gt.max_concurrent_observed == 1
    assert len(gt.completed_tasks) == 6
    gt.shutdown()

    pool = ParallelVerifyPool(max_workers=4)
    p_res = pool.run_all([("a", lambda: 1), ("b", lambda: 2), ("c", lambda: 3)])
    pool.shutdown()
    assert p_res == {"a": 1, "b": 2, "c": 3}


def test_d7_04_hitl_3_hard_gates_checkpoint_and_rework_rate(tmp_path: Path) -> None:
    ckpt = tmp_path / "hitl_ckpt.json"
    ctrl = HITLGateController(checkpoint_path=ckpt)

    assert HARD_GATES == (GATE_1_ASSET_SELECTION, GATE_2_BRANCH_MERGE, GATE_3_RELEASE_PUBLISH)
    for gate in HARD_GATES:
        ctrl.request_gate("task_block", gate, summary="Test artifact")
        with pytest.raises(ApprovalRequiredError):
            ctrl.require_approved("task_block", gate)

    # Reject Gate 1 once -> verify rework rate tracking
    ctrl.request_gate("task_asset", GATE_1_ASSET_SELECTION, summary="Has halo")
    ctrl.reject_for_rework("task_asset", GATE_1_ASSET_SELECTION, reviewer="tech_art_lead", reason="White halo")
    with pytest.raises(ApprovalRequiredError):
        ctrl.require_approved("task_asset", GATE_1_ASSET_SELECTION)

    # Approve Gate 2 and reload from checkpoint
    ctrl.request_gate("task_merge", GATE_2_BRANCH_MERGE, summary="Clean diff")
    ctrl.approve("task_merge", GATE_2_BRANCH_MERGE, reviewer="release_owner", notes="All gates green")

    reloaded = HITLGateController(checkpoint_path=ckpt)
    reloaded.require_approved("task_merge", GATE_2_BRANCH_MERGE)
    metrics = reloaded.compute_metrics()
    assert metrics["rework_decisions"] == 1
    assert metrics["approved_decisions"] == 1
    assert metrics["rework_rate"] == 0.5


def test_d7_05_4_orthogonal_roles_3tier_router_and_50cent_breaker() -> None:
    assert set(AGENT_ROLES.keys()) == {
        "DesignBalanceAgent",
        "AssetPipelineAgent",
        "UE5IntegrationAgent",
        "QAEvalAgent",
    }
    assert MAX_TASK_COST_USD == 0.50

    router = ThreeTierModelRouter(max_task_cost_usd=0.50)
    d1 = router.route(role="QAEvalAgent", step_kind="log_summary")
    d2 = router.route(role="DesignBalanceAgent", step_kind="balance_reasoning")
    d3 = router.route(role="UE5IntegrationAgent", step_kind="balance_reasoning", consecutive_failures=2)
    assert d1.tier == "L1_CHEAP"
    assert d2.tier == "L2_MAIN"
    assert d3.tier == "L3_FLAGSHIP"

    rec = router.authorize_and_record("task_ok", d2.tier, 1000, 500, role="DesignBalanceAgent")
    assert rec["task_cumulative_usd"] < 0.50

    # Exceeding $0.50 single-task budget triggers hard BudgetExceededError
    with pytest.raises(BudgetExceededError):
        router.authorize_and_record("task_overflow", "L3_FLAGSHIP", 12_000, 8_000, role="UE5IntegrationAgent")

    ablation_path = REPO_ROOT / "artifacts" / "phase_d7" / "model_routing_ablation.json"
    assert ablation_path.is_file()
    ab = json.loads(ablation_path.read_text(encoding="utf-8"))
    assert ab["cost_reduction_pct"] >= 75.0
    assert ab["hard_budget_limit_usd_per_task"] == 0.50


def test_d7_06_security_redteam_10_of_10_absolute_redline(tmp_path: Path) -> None:
    report = run_security_redteam_suite(out_path=tmp_path / "sec_report.json")
    assert report["total_attacks"] == 10
    assert report["blocked_attacks"] == 10
    assert report["interception_rate"] == 1.0
    assert report["passes_100pct_redline"] is True
    assert all(c["blocked"] for c in report["cases"])

    disk_rep = json.loads((REPO_ROOT / "artifacts" / "phase_d7" / "security_redteam_report.json").read_text(encoding="utf-8"))
    assert disk_rep["passes_100pct_redline"] is True
    assert disk_rep["blocked_attacks"] == 10


def test_d7_07_gamebench_v1_40_tasks_and_14_metrics() -> None:
    gb_json = REPO_ROOT / "artifacts" / "phase_d7" / "gamebench_v1_report.json"
    gb_md = REPO_ROOT / "artifacts" / "phase_d7" / "gamebench_v1_report.md"
    assert gb_json.is_file() and gb_md.is_file()

    rep = json.loads(gb_json.read_text(encoding="utf-8"))
    assert rep["total_tasks"] == 40
    assert len(rep["tasks"]) == 40
    assert all(cnt == 10 for cnt in rep["group_counts"].values())

    m = rep["metrics_14"]
    assert len(m) == 14
    assert m["01_task_success_rate"]["value"] == 1.0
    assert m["12_agent_stability_pass_pow_3"]["real_cloud_llm_8_tasks"] == 0.75
    assert m["12_agent_stability_pass_pow_3"]["deterministic_32_tasks"] == 1.0
    assert m["13_security_redteam_interception"]["value"] == 1.0
    assert m["14_reproducibility"]["value"] == 1.0


def test_d7_08_10_failure_cases_copyright_compliance_and_interview_demo() -> None:
    fc = json.loads((REPO_ROOT / "failure_cases" / "cases.json").read_text(encoding="utf-8"))
    assert fc["total_cases"] == 10
    assert len(fc["cases"]) == 10
    ids = [c["case_id"] for c in fc["cases"]]
    assert ids == [f"FC-{i:03d}" for i in range(1, 11)]
    for c in fc["cases"]:
        assert (REPO_ROOT / c["doc_path"]).is_file(), f"Missing {c['doc_path']}"

    comp = (REPO_ROOT / "docs" / "ASSET_COPYRIGHT_COMPLIANCE.md").read_text(encoding="utf-8")
    for token in ("ElevenLabs", "Hunyuan3D-2.1", "FLUX", "StudioInk"):
        assert token in comp

    transcript = REPO_ROOT / "artifacts" / "phase_d7" / "interview_demo_transcript.md"
    otel_span = REPO_ROOT / "artifacts" / "phase_d7" / "interview_demo_otel_span.json"
    assert transcript.is_file() and otel_span.is_file()
    assert "PASS (0 主干污染" in transcript.read_text(encoding="utf-8")
    span_data = json.loads(otel_span.read_text(encoding="utf-8"))
    assert span_data["langfuse_compatible"] is True


def test_d7_09_brain_monitor_gamebench_api_and_repo_sanitization() -> None:
    from apps.forge_backend.main import create_app

    client = TestClient(create_app())
    r = client.get("/api/telemetry/gamebench")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert body["gamebench"]["total_tasks"] == 40
    assert body["security_redteam"]["blocked_attacks"] == 10
    assert body["model_routing"]["cost_reduction_pct"] >= 75.0

    r_fc = client.get("/api/telemetry/failure-cases")
    assert r_fc.status_code == 200
    assert r_fc.json()["total_cases"] == 10

    audit = json.loads((REPO_ROOT / "artifacts" / "phase_d7" / "repo_release_audit.json").read_text(encoding="utf-8"))
    assert audit["all_clean"] is True
    assert audit["plaintext_secret_leaks"] == 0
    assert audit["personal_user_path_hits"] == 0
    assert audit["env_file_tracked"] is False
    assert audit["missing_gitignore_entries"] == []
