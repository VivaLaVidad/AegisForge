"""Tests for ConfigGen Bounded Self-Correction & Cross-Restart LangGraph HITL Checkpointer."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.forge_backend.agents.config_gen_graph import (
    ConfigGenOrchestrator,
    DeterministicSelfHealingGenerator,
)
from apps.forge_backend.core.database import DatabaseManager
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.mcp.registry import UE5MCPToolRegistry
from apps.forge_backend.mcp.ue5_adapter import MockUE5Adapter
from apps.forge_backend.models.entities import Tenant
from apps.forge_backend.rag.chunker import load_gdd_directory
from apps.forge_backend.rag.hybrid_retriever import GDDHybridRetriever
from apps.forge_backend.rag.onnx_embedder import DeterministicHashEmbedder
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.services.governance import GovernanceTransactionService

REPO_ROOT = Path(__file__).resolve().parents[1]
SEED_PATH = REPO_ROOT / "data" / "seed_datatables" / "default_bundle.json"
DOCS_DIR = REPO_ROOT / "docs_gdd"


async def _setup_env(tmp_path: Path):
    app_db = DatabaseManager(f"sqlite+aiosqlite:///{(tmp_path / 'app.db').as_posix()}")
    await app_db.init_schema()
    async with app_db.session_factory() as session:
        t = Tenant(slug="copper_studio", name="Copper Studio")
        session.add(t)
        await session.commit()
        tid = t.id

    bundle = DataTableBundle.load_from_file(SEED_PATH)
    adapter = MockUE5Adapter(bundle)
    gov = GovernanceTransactionService(app_db.session_factory)
    mcp = UE5MCPToolRegistry(adapter=adapter, session_factory=app_db.session_factory, sandbox_mode=True)
    chunks = load_gdd_directory(DOCS_DIR, tenant_id=tid)
    retriever = GDDHybridRetriever(chunks, embedder=DeterministicHashEmbedder())
    cp_path = tmp_path / "langgraph_checkpoints.db"
    return app_db, tid, adapter, gov, mcp, retriever, cp_path


@pytest.mark.asyncio
async def test_config_gen_self_heals_zero_icd_loop_and_resumes_after_simulated_process_restart(
    tmp_path: Path,
) -> None:
    app_db, tid, adapter, gov, mcp, retriever, cp_path = await _setup_env(tmp_path)
    initial_sha = adapter.get_current_bundle().compute_sha256()

    # Instance 1: starts workflow, Round 1 proposes 0.0s ICD loop -> caught -> Round 2 self-heals -> pauses at HITL!
    orch_before_restart = ConfigGenOrchestrator(
        checkpoint_db_path=cp_path,
        retriever=retriever,
        adapter=adapter,
        governance=gov,
        mcp_registry=mcp,
        generator=DeterministicSelfHealingGenerator(inject_initial_defect="zero_icd_loop"),
        sim_runs=120,
    )
    start_res = await orch_before_restart.start_run(
        tenant_id=tid,
        requirement="新增一件受击触发过热新星遗物，严禁与吸血形成永动机",
        thread_id="restart-proof-thread-1",
    )
    assert start_res["paused_for_hitl"] is True
    assert start_res["final_status"] == "WAITING_APPROVAL"
    assert start_res["attempt"] == 2  # Round 1 rejected by validator, Round 2 self-healed!
    assert start_res["interrupt_payload"]["sim_verdict"] == "BALANCED"
    # Before approval, UE5 DataTable MUST remain untouched!
    assert adapter.get_current_bundle().compute_sha256() == initial_sha

    # SIMULATE FULL PROCESS RESTART: discard first orchestrator completely and create brand-new one!
    del orch_before_restart
    orch_after_restart = ConfigGenOrchestrator(
        checkpoint_db_path=cp_path,
        retriever=retriever,
        adapter=adapter,
        governance=gov,
        mcp_registry=mcp,
        generator=DeterministicSelfHealingGenerator(inject_initial_defect="zero_icd_loop"),
        sim_runs=120,
    )
    resume_res = await orch_after_restart.resume_after_hitl(
        thread_id="restart-proof-thread-1",
        approved=True,
        reviewer_id="lead-designer-01",
        comment="SimCore 120 runs BALANCED, approved after restart",
    )
    assert resume_res["final_status"] == "APPLIED"
    # Verify new relic RLC_OverheatNova_T2 is now live in UE5 DataTable!
    updated_names = [r.row_name for r in adapter.get_current_bundle().relics_and_synergies]
    assert "RLC_OverheatNova_T2" in updated_names

    # Verify one-click rollback restores original SHA-256 cleanly
    backup_snap_id = resume_res["applied_result"]["result"]["pre_patch_snapshot_id"]
    admin_user = AuthenticatedUser(
        user_id="lead-designer-01",
        tenant_id=tid,
        username="lead",
        role=Role.LEAD_DESIGNER,
    )
    rb = await mcp.call_tool(
        user=admin_user,
        tool_name="ue5.rollback_datatable_snapshot",
        arguments={"snapshot_id": backup_snap_id, "idempotency_key": "rb-hitl-1"},
    )
    assert rb["result"]["sha256_verified"] is True
    assert adapter.get_current_bundle().compute_sha256() == initial_sha
    await app_db.dispose()


@pytest.mark.asyncio
async def test_config_gen_self_heals_resell_arbitrage_and_handles_hitl_rejection(
    tmp_path: Path,
) -> None:
    app_db, tid, adapter, gov, mcp, retriever, cp_path = await _setup_env(tmp_path)
    initial_sha = adapter.get_current_bundle().compute_sha256()

    orch = ConfigGenOrchestrator(
        checkpoint_db_path=cp_path,
        retriever=retriever,
        adapter=adapter,
        governance=gov,
        mcp_registry=mcp,
        generator=DeterministicSelfHealingGenerator(inject_initial_defect="resell_arbitrage"),
        sim_runs=80,
    )
    start_res = await orch.start_run(
        tenant_id=tid,
        requirement="新增一件过热新星遗物并核验防折后倒卖刷钱",
        thread_id="reject-thread-1",
    )
    assert start_res["paused_for_hitl"] is True
    assert start_res["attempt"] == 2

    resume_res = await orch.resume_after_hitl(
        thread_id="reject-thread-1",
        approved=False,
        reviewer_id="lead-designer-01",
        comment="Temporarily hold for next sprint",
    )
    assert resume_res["final_status"] == "REJECTED"
    assert adapter.get_current_bundle().compute_sha256() == initial_sha
    await app_db.dispose()


@pytest.mark.asyncio
async def test_config_gen_fails_closed_after_3_unfixable_attempts(tmp_path: Path) -> None:
    app_db, tid, adapter, gov, mcp, retriever, cp_path = await _setup_env(tmp_path)
    orch = ConfigGenOrchestrator(
        checkpoint_db_path=cp_path,
        retriever=retriever,
        adapter=adapter,
        governance=gov,
        mcp_registry=mcp,
        generator=DeterministicSelfHealingGenerator(inject_initial_defect="always_broken"),
        sim_runs=80,
    )
    res = await orch.start_run(
        tenant_id=tid,
        requirement="测试故意无法修复的零冷却配置",
        thread_id="fail-closed-thread",
        max_attempts=3,
    )
    assert res["paused_for_hitl"] is False
    assert res["final_status"] == "FAILED_CLOSED"
    assert res["attempt"] == 3
    assert len(res["applied_result"]["last_errors"]) > 0
    await app_db.dispose()
