"""Tests for 12-Tool UE5 Forge MCP Server, L0/L1/L2 RBAC, audit ledger, and atomic rollback."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from apps.forge_backend.core.database import DatabaseManager
from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.mcp.registry import UE5MCPToolRegistry
from apps.forge_backend.mcp.server import JSONRPCMCPHandler
from apps.forge_backend.mcp.ue5_adapter import MockUE5Adapter
from apps.forge_backend.models.entities import MCPToolExecution, Tenant
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.services.governance import GovernanceTransactionService

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


async def _build_mcp_env(tmp_path: Path):
    db = DatabaseManager(f"sqlite+aiosqlite:///{(tmp_path / 'mcp.db').as_posix()}")
    await db.init_schema()
    async with db.session_factory() as session:
        t = Tenant(slug="mcp_studio", name="MCP Studio")
        session.add(t)
        await session.commit()
        tid = t.id

    bundle = DataTableBundle.load_from_file(SEED_PATH)
    adapter = MockUE5Adapter(bundle)
    registry = UE5MCPToolRegistry(
        adapter=adapter,
        session_factory=db.session_factory,
        sandbox_mode=True,
    )
    handler = JSONRPCMCPHandler(registry)
    gov = GovernanceTransactionService(db.session_factory)
    return db, tid, adapter, registry, handler, gov


def _user(tid: str, role: Role) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=f"u-{role.value.lower()}",
        tenant_id=tid,
        username=role.value.lower(),
        role=role,
    )


@pytest.mark.asyncio
async def test_mcp_initialize_ping_and_12_tools_list(tmp_path: Path) -> None:
    db, tid, _, _, handler, _ = await _build_mcp_env(tmp_path)
    viewer = _user(tid, Role.VIEWER)

    r_init = await handler.handle_request(
        payload={"jsonrpc": "2.0", "id": 1, "method": "initialize"}, user=viewer
    )
    assert r_init["result"]["serverInfo"]["name"] == "aegisforge-ue5-mcp"

    r_ping = await handler.handle_request(
        payload={"jsonrpc": "2.0", "id": 2, "method": "ping"}, user=viewer
    )
    assert r_ping["result"]["pong"] is True

    r_list = await handler.handle_request(
        payload={"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, user=viewer
    )
    tools = r_list["result"]["tools"]
    assert len(tools) == 12
    levels = {t["name"]: t["privilege_level"] for t in tools}
    assert levels["ue5.read_datatable_rows"] == "L0"
    assert levels["ue5.inject_roguelike_fault"] == "L1"
    assert levels["ue5.patch_datatable_rows"] == "L2"
    assert levels["ue5.rollback_datatable_snapshot"] == "L2"
    await db.dispose()


@pytest.mark.asyncio
async def test_mcp_l0_read_tools_and_audit_ledger_commit(tmp_path: Path) -> None:
    db, tid, _, _, handler, _ = await _build_mcp_env(tmp_path)
    viewer = _user(tid, Role.VIEWER)

    r_list = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "ue5.list_datatables", "arguments": {"idempotency_key": "l0-list"}},
        },
        user=viewer,
    )
    assert len(r_list["result"]["structuredContent"]["result"]["assets"]) == 4

    r_scene = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "ue5.inspect_chamber_scene_graph",
                "arguments": {"chamber_id": "CHM_Combat_BronzeKiln_01"},
            },
        },
        user=viewer,
    )
    props = r_scene["result"]["structuredContent"]["result"]["props"]
    assert any(p["prop_id"] == "PROP_ElectroPillar_NW" for p in props)

    # Verify audit ledger actually committed (fixing legacy OpsPilot commit bug!)
    async with db.session_factory() as session:
        rows = (await session.scalars(select(MCPToolExecution))).all()
        assert len(rows) == 2
        assert all(row.status == "SUCCEEDED" for row in rows)
    await db.dispose()


@pytest.mark.asyncio
async def test_mcp_blocks_unauthorized_l1_and_l2_calls(tmp_path: Path) -> None:
    db, tid, _, _, handler, _ = await _build_mcp_env(tmp_path)
    viewer = _user(tid, Role.VIEWER)
    qa = _user(tid, Role.QA_ENGINEER)

    r_v_sim = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 20,
            "method": "tools/call",
            "params": {"name": "sim.run_roguelike_balance_sim", "arguments": {"runs": 40}},
        },
        user=viewer,
    )
    assert r_v_sim["error"]["code"] == -32003

    r_qa_patch = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 21,
            "method": "tools/call",
            "params": {
                "name": "ue5.patch_datatable_rows",
                "arguments": {
                    "table_name": "DT_RelicsAndSynergies",
                    "patch_rows": [],
                    "approval_request_id": "fake-id",
                },
            },
        },
        user=qa,
    )
    assert r_qa_patch["error"]["code"] == -32003
    await db.dispose()


@pytest.mark.asyncio
async def test_mcp_l1_chaos_fault_injection_detected_by_navmesh_and_vlm(tmp_path: Path) -> None:
    db, tid, _, _, handler, _ = await _build_mcp_env(tmp_path)
    qa = _user(tid, Role.QA_ENGINEER)

    # Start PIE -> inject blocked portal & missing material -> check deterministic detection -> stop
    r_start = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 30,
            "method": "tools/call",
            "params": {
                "name": "ue5.start_chamber_pie",
                "arguments": {
                    "chamber_id": "CHM_Combat_BronzeKiln_01",
                    "relic_loadout": ["RLC_HydroCrossbow_T1"],
                },
            },
        },
        user=qa,
    )
    assert r_start["result"]["structuredContent"]["result"]["load_time_ms"] < 1000

    await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 31,
            "method": "tools/call",
            "params": {
                "name": "ue5.inject_roguelike_fault",
                "arguments": {
                    "fault_code": "FAULT_02_PORTAL_NAVMESH_BLOCKED",
                    "target_id": "CHM_Combat_BronzeKiln_01",
                },
            },
        },
        user=qa,
    )
    await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 32,
            "method": "tools/call",
            "params": {
                "name": "ue5.inject_roguelike_fault",
                "arguments": {
                    "fault_code": "FAULT_04_MISSING_PROP_MATERIAL",
                    "target_id": "PROP_FrostJar_NE",
                },
            },
        },
        user=qa,
    )

    r_check = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 33,
            "method": "tools/call",
            "params": {
                "name": "ue5.check_navmesh_portal_and_assets",
                "arguments": {"chamber_id": "CHM_Combat_BronzeKiln_01"},
            },
        },
        user=qa,
    )
    check_res = r_check["result"]["structuredContent"]["result"]
    assert check_res["passed"] is False
    assert check_res["navmesh_portal_reachable"] is False
    assert "PROP_FrostJar_NE" in check_res["missing_material_props"]

    r_cap = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 34,
            "method": "tools/call",
            "params": {"name": "ue5.capture_pie_and_vlm_inspect", "arguments": {"run_id": "qa-01"}},
        },
        user=qa,
    )
    assert r_cap["result"]["structuredContent"]["result"]["vlm_warning_count"] == 1

    await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 35,
            "method": "tools/call",
            "params": {"name": "ue5.stop_pie", "arguments": {"reason": "done"}},
        },
        user=qa,
    )
    await db.dispose()


@pytest.mark.asyncio
async def test_mcp_l2_patch_requires_hitl_approval_and_supports_atomic_sha256_rollback(
    tmp_path: Path,
) -> None:
    db, tid, adapter, _, handler, gov = await _build_mcp_env(tmp_path)
    designer = _user(tid, Role.LEAD_DESIGNER)
    initial_sha = adapter.get_current_bundle().compute_sha256()

    # 1. Create PENDING approval request -> L2 patch MUST be rejected until APPROVED!
    req = await gov.create_approval_request(
        tenant_id=tid,
        langgraph_thread_id="thread-l2-test",
        table_name="DT_RelicsAndSynergies",
        diff_patch_json={"row_name": "RLC_HydroCrossbow_T1", "magnitude": 24.0},
        idempotency_key="l2-approval-1",
    )
    patched_row = adapter.get_current_bundle().relics_and_synergies[0].model_dump(mode="json")
    patched_row["magnitude"] = 24.0

    r_blocked = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 40,
            "method": "tools/call",
            "params": {
                "name": "ue5.patch_datatable_rows",
                "arguments": {
                    "table_name": "DT_RelicsAndSynergies",
                    "patch_rows": [patched_row],
                    "approval_request_id": req.id,
                    "idempotency_key": "patch-before-approve",
                },
            },
        },
        user=designer,
    )
    assert r_blocked["error"]["code"] == -32003

    # 2. Approve via CAS -> L2 patch succeeds and records pre-patch backup snapshot
    decision = await gov.approve_with_cas(
        tenant_id=tid, approval_id=req.id, reviewer_id=designer.user_id
    )
    assert decision.won_cas is True

    r_ok = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 41,
            "method": "tools/call",
            "params": {
                "name": "ue5.patch_datatable_rows",
                "arguments": {
                    "table_name": "DT_RelicsAndSynergies",
                    "patch_rows": [patched_row],
                    "approval_request_id": req.id,
                    "idempotency_key": "patch-after-approve",
                },
            },
        },
        user=designer,
    )
    patch_out = r_ok["result"]["structuredContent"]["result"]
    assert patch_out["bundle_sha256"] != initial_sha
    assert adapter.get_current_bundle().relics_and_synergies[0].magnitude == 24.0
    backup_snap_id = patch_out["pre_patch_snapshot_id"]

    # 3. One-click rollback restores exact original magnitude & bundle SHA-256!
    r_rb = await handler.handle_request(
        payload={
            "jsonrpc": "2.0",
            "id": 42,
            "method": "tools/call",
            "params": {
                "name": "ue5.rollback_datatable_snapshot",
                "arguments": {
                    "snapshot_id": backup_snap_id,
                    "idempotency_key": "rollback-001",
                },
            },
        },
        user=designer,
    )
    rb_out = r_rb["result"]["structuredContent"]["result"]
    assert rb_out["sha256_verified"] is True
    assert adapter.get_current_bundle().compute_sha256() == initial_sha
    assert adapter.get_current_bundle().relics_and_synergies[0].magnitude == 18.0
    await db.dispose()
