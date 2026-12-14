"""12-Tool UE5 Forge MCP Registry with L0/L1/L2 RBAC, 4-state audit ledger, and atomic rollback."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.forge_backend.core.security import AuthenticatedUser, Role
from apps.forge_backend.mcp.ue5_adapter import UE5BridgeAdapter
from apps.forge_backend.models.entities import (
    ConfigApprovalRequest,
    DataTableSnapshot,
    MCPToolExecution,
)
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.roguelike_sim_core.engine import run_monte_carlo_balance_sim


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    privilege_level: str  # L0 / L1 / L2
    allowed_roles: frozenset[Role]
    description: str
    input_schema: dict[str, Any]


ALL_ROLES = frozenset({Role.VIEWER, Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN})
SANDBOX_ROLES = frozenset({Role.QA_ENGINEER, Role.LEAD_DESIGNER, Role.ADMIN})
WRITE_ROLES = frozenset({Role.LEAD_DESIGNER, Role.ADMIN})

TOOL_SPECS: tuple[MCPToolSpec, ...] = (
    MCPToolSpec(
        name="ue5.list_datatables",
        privilege_level="L0",
        allowed_roles=ALL_ROLES,
        description="List UE5 DataTable assets under the specified Content directory (read-only).",
        input_schema={
            "type": "object",
            "properties": {"content_dir": {"type": "string", "default": "/Game/RiftEchoes/DataTables"}},
        },
    ),
    MCPToolSpec(
        name="ue5.read_datatable_rows",
        privilege_level="L0",
        allowed_roles=ALL_ROLES,
        description="Read all JSON rows from one of the 4 authoritative Roguelike UE5 DataTables.",
        input_schema={
            "type": "object",
            "required": ["table_name"],
            "properties": {"table_name": {"type": "string"}},
        },
    ),
    MCPToolSpec(
        name="ue5.inspect_chamber_scene_graph",
        privilege_level="L0",
        allowed_roles=ALL_ROLES,
        description="Inspect semantic interactive props and portal coordinates in an 18m x 18m chamber.",
        input_schema={
            "type": "object",
            "required": ["chamber_id"],
            "properties": {"chamber_id": {"type": "string"}},
        },
    ),
    MCPToolSpec(
        name="ue5.check_navmesh_portal_and_assets",
        privilege_level="L0",
        allowed_roles=ALL_ROLES,
        description="Verify spawn-to-portal NavMesh reachability and detect missing prop materials.",
        input_schema={
            "type": "object",
            "required": ["chamber_id"],
            "properties": {"chamber_id": {"type": "string"}},
        },
    ),
    MCPToolSpec(
        name="ue5.get_pie_telemetry_snapshot",
        privilege_level="L0",
        allowed_roles=ALL_ROLES,
        description="Capture read-only UE5 PIE runtime telemetry (FPS, VRAM, procs/sec, console errors).",
        input_schema={
            "type": "object",
            "properties": {"include_logs": {"type": "boolean", "default": True}},
        },
    ),
    MCPToolSpec(
        name="sim.run_roguelike_balance_sim",
        privilege_level="L1",
        allowed_roles=SANDBOX_ROLES,
        description="Run headless 1000-run 4-archetype Roguelike balance & infinite-loop simulation.",
        input_schema={
            "type": "object",
            "properties": {
                "runs": {"type": "integer", "default": 1000},
                "seed": {"type": "integer", "default": 42},
                "candidate_bundle": {"type": "object"},
            },
        },
    ),
    MCPToolSpec(
        name="ue5.start_chamber_pie",
        privilege_level="L1",
        allowed_roles=SANDBOX_ROLES,
        description="Start a 0.5s single-chamber UE5 PIE test run with explicit relic loadout.",
        input_schema={
            "type": "object",
            "required": ["chamber_id"],
            "properties": {
                "chamber_id": {"type": "string"},
                "relic_loadout": {"type": "array", "items": {"type": "string"}},
                "timeout_sec": {"type": "integer", "default": 30},
                "headless": {"type": "boolean", "default": False},
            },
        },
    ),
    MCPToolSpec(
        name="ue5.stop_pie",
        privilege_level="L1",
        allowed_roles=SANDBOX_ROLES,
        description="Idempotently stop the active UE5 PIE session and clean up sandbox faults.",
        input_schema={
            "type": "object",
            "properties": {"reason": {"type": "string", "default": "test_completed"}},
        },
    ),
    MCPToolSpec(
        name="ue5.inject_roguelike_fault",
        privilege_level="L1",
        allowed_roles=frozenset({Role.QA_ENGINEER, Role.ADMIN}),
        description="Inject one of the 6 Roguelike chaos faults inside isolated SANDBOX_MODE.",
        input_schema={
            "type": "object",
            "required": ["fault_code", "target_id"],
            "properties": {
                "fault_code": {"type": "string"},
                "target_id": {"type": "string"},
            },
        },
    ),
    MCPToolSpec(
        name="ue5.capture_pie_and_vlm_inspect",
        privilege_level="L1",
        allowed_roles=SANDBOX_ROLES,
        description="Capture SHA-256 chamber & relic-card UI evidence with optional cloud VLM check.",
        input_schema={
            "type": "object",
            "required": ["run_id"],
            "properties": {
                "run_id": {"type": "string"},
                "capture_ui_card": {"type": "boolean", "default": True},
            },
        },
    ),
    MCPToolSpec(
        name="ue5.patch_datatable_rows",
        privilege_level="L2",
        allowed_roles=WRITE_ROLES,
        description="Atomically patch UE5 DataTable after verified HITL approval with pre-patch snapshot.",
        input_schema={
            "type": "object",
            "required": ["table_name", "patch_rows", "approval_request_id"],
            "properties": {
                "table_name": {"type": "string"},
                "patch_rows": {"type": "array", "items": {"type": "object"}},
                "approval_request_id": {"type": "string"},
                "idempotency_key": {"type": "string"},
            },
        },
    ),
    MCPToolSpec(
        name="ue5.rollback_datatable_snapshot",
        privilege_level="L2",
        allowed_roles=WRITE_ROLES,
        description="Atomically rollback UE5 DataTable to a historical SHA-256 snapshot.",
        input_schema={
            "type": "object",
            "required": ["snapshot_id"],
            "properties": {
                "snapshot_id": {"type": "string"},
                "idempotency_key": {"type": "string"},
            },
        },
    ),
)

TOOL_SPEC_BY_NAME: dict[str, MCPToolSpec] = {spec.name: spec for spec in TOOL_SPECS}


class MCPPermissionDenied(PermissionError):
    """Raised when caller lacks RBAC privilege or verified HITL approval."""


class UE5MCPToolRegistry:
    """Executes the 12 governed UE5 MCP tools with two-phase short-tx audit persistence."""

    def __init__(
        self,
        *,
        adapter: UE5BridgeAdapter,
        session_factory: async_sessionmaker[AsyncSession],
        sandbox_mode: bool = True,
    ) -> None:
        self._adapter = adapter
        self._session_factory = session_factory
        self._sandbox_mode = sandbox_mode

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "privilege_level": spec.privilege_level,
                "allowed_roles": sorted(r.value for r in spec.allowed_roles),
                "description": spec.description,
                "inputSchema": spec.input_schema,
            }
            for spec in TOOL_SPECS
        ]

    async def call_tool(
        self,
        *,
        user: AuthenticatedUser,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        spec = TOOL_SPEC_BY_NAME.get(tool_name)
        if spec is None:
            raise ValueError(f"Unknown MCP tool: {tool_name}")
        if user.role not in spec.allowed_roles:
            raise MCPPermissionDenied(
                f"Role '{user.role.value}' cannot invoke {spec.privilege_level} tool '{tool_name}'."
            )

        idem_key = str(arguments.get("idempotency_key") or f"auto-{uuid.uuid4()}")
        args_json = json.dumps(arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        args_sha = hashlib.sha256(args_json.encode("utf-8")).hexdigest()

        # Short TX 1: Check idempotent replay or insert STARTED audit row (no external IO inside TX!)
        async with self._session_factory() as session:
            existing = await session.scalar(
                select(MCPToolExecution).where(
                    MCPToolExecution.tenant_id == user.tenant_id,
                    MCPToolExecution.idempotency_key == idem_key,
                )
            )
            if existing is not None and existing.status == "SUCCEEDED":
                return {
                    "idempotent_replay": True,
                    "execution_id": existing.id,
                    "result": existing.result_summary_json or {},
                }

            exec_row = MCPToolExecution(
                tenant_id=user.tenant_id,
                actor_user_id=user.user_id,
                tool_name=tool_name,
                privilege_level=spec.privilege_level,
                idempotency_key=idem_key,
                args_sha256=args_sha,
                status="STARTED",
            )
            session.add(exec_row)
            await session.commit()
            exec_id = exec_row.id

        # Execute external engine/sim IO OUTSIDE database transaction
        t0 = time.perf_counter()
        try:
            result = await self._dispatch(user=user, tool_name=tool_name, arguments=arguments)
            duration_ms = int((time.perf_counter() - t0) * 1000)
            async with self._session_factory() as session:
                await session.execute(
                    update(MCPToolExecution)
                    .where(MCPToolExecution.id == exec_id)
                    .values(
                        status="SUCCEEDED",
                        duration_ms=duration_ms,
                        result_summary_json=result,
                    )
                )
                await session.commit()
            return {"idempotent_replay": False, "execution_id": exec_id, "result": result}
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            err_code = type(exc).__name__[:64]
            async with self._session_factory() as session:
                await session.execute(
                    update(MCPToolExecution)
                    .where(MCPToolExecution.id == exec_id)
                    .values(status="FAILED", duration_ms=duration_ms, error_code=err_code)
                )
                await session.commit()
            raise

    async def _dispatch(
        self,
        *,
        user: AuthenticatedUser,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        if tool_name == "ue5.list_datatables":
            assets = await self._adapter.list_datatables(
                str(arguments.get("content_dir", "/Game/RiftEchoes/DataTables"))
            )
            return {"assets": assets}
        if tool_name == "ue5.read_datatable_rows":
            rows = await self._adapter.read_datatable_rows(str(arguments["table_name"]))
            return {"table_name": arguments["table_name"], "rows": rows}
        if tool_name == "ue5.inspect_chamber_scene_graph":
            return await self._adapter.inspect_chamber_scene_graph(str(arguments["chamber_id"]))
        if tool_name == "ue5.check_navmesh_portal_and_assets":
            return await self._adapter.check_navmesh_portal_and_assets(str(arguments["chamber_id"]))
        if tool_name == "ue5.get_pie_telemetry_snapshot":
            return await self._adapter.get_pie_telemetry_snapshot(
                bool(arguments.get("include_logs", True))
            )
        if tool_name == "sim.run_roguelike_balance_sim":
            bundle = (
                DataTableBundle.model_validate(arguments["candidate_bundle"])
                if "candidate_bundle" in arguments and arguments["candidate_bundle"]
                else self._adapter.get_current_bundle()
            )
            sim_res = run_monte_carlo_balance_sim(
                bundle,
                runs=int(arguments.get("runs", 1000)),
                seed=int(arguments.get("seed", 42)),
            )
            return sim_res.to_dict()
        if tool_name == "ue5.start_chamber_pie":
            return await self._adapter.start_chamber_pie(
                chamber_id=str(arguments["chamber_id"]),
                relic_loadout=list(arguments.get("relic_loadout", [])),
                timeout_sec=int(arguments.get("timeout_sec", 30)),
                headless=bool(arguments.get("headless", False)),
            )
        if tool_name == "ue5.stop_pie":
            return await self._adapter.stop_pie(str(arguments.get("reason", "completed")))
        if tool_name == "ue5.inject_roguelike_fault":
            return await self._adapter.inject_roguelike_fault(
                fault_code=str(arguments["fault_code"]),
                target_id=str(arguments["target_id"]),
                sandbox_mode=self._sandbox_mode,
            )
        if tool_name == "ue5.capture_pie_and_vlm_inspect":
            return await self._adapter.capture_pie_and_vlm_inspect(
                run_id=str(arguments["run_id"]),
                capture_ui_card=bool(arguments.get("capture_ui_card", True)),
            )
        if tool_name == "ue5.patch_datatable_rows":
            return await self._handle_l2_patch(user=user, arguments=arguments)
        if tool_name == "ue5.rollback_datatable_snapshot":
            return await self._handle_l2_rollback(user=user, arguments=arguments)
        raise ValueError(f"Unhandled tool: {tool_name}")

    async def _handle_l2_patch(
        self,
        *,
        user: AuthenticatedUser,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        approval_id = str(arguments["approval_request_id"])
        table_name = str(arguments["table_name"])
        patch_rows = list(arguments["patch_rows"])

        # Mandatory HITL approval gate
        async with self._session_factory() as session:
            approval = await session.scalar(
                select(ConfigApprovalRequest).where(
                    ConfigApprovalRequest.id == approval_id,
                    ConfigApprovalRequest.tenant_id == user.tenant_id,
                )
            )
            if approval is None or approval.status != "APPROVED":
                raise MCPPermissionDenied(
                    f"L2 write blocked: approval_request_id '{approval_id}' is not APPROVED."
                )

        # Backup pre-patch full table rows into immutable DataTableSnapshot before touching UE5
        before_rows = await self._adapter.read_datatable_rows(table_name)
        canonical_before = json.dumps(
            before_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        before_sha = hashlib.sha256(canonical_before.encode("utf-8")).hexdigest()

        async with self._session_factory() as session:
            max_seq = await session.scalar(
                select(func.max(DataTableSnapshot.version_seq)).where(
                    DataTableSnapshot.tenant_id == user.tenant_id,
                    DataTableSnapshot.table_name == table_name,
                )
            )
            snap = DataTableSnapshot(
                tenant_id=user.tenant_id,
                table_name=table_name,
                version_seq=(max_seq or 0) + 1,
                payload_json={"rows": before_rows},
                payload_sha256=before_sha,
                created_by=user.user_id,
                source_reason=f"Pre-patch backup before approval {approval_id}",
            )
            session.add(snap)
            await session.commit()
            backup_snapshot_id = snap.id

        patch_result = await self._adapter.patch_datatable_rows(table_name, patch_rows)
        patch_result["pre_patch_snapshot_id"] = backup_snapshot_id
        patch_result["pre_patch_sha256"] = before_sha
        return patch_result

    async def _handle_l2_rollback(
        self,
        *,
        user: AuthenticatedUser,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        snapshot_id = str(arguments["snapshot_id"])
        async with self._session_factory() as session:
            snap = await session.scalar(
                select(DataTableSnapshot).where(
                    DataTableSnapshot.id == snapshot_id,
                    DataTableSnapshot.tenant_id == user.tenant_id,
                )
            )
            if snap is None:
                raise ValueError(f"Snapshot '{snapshot_id}' not found for tenant.")
            rows = snap.payload_json.get("rows")
            if not isinstance(rows, list):
                raise ValueError(f"Snapshot '{snapshot_id}' does not store full rollback rows.")
            table_name = snap.table_name
            expected_sha = snap.payload_sha256

        res = await self._adapter.replace_datatable_rows(table_name, rows)
        restored_rows = await self._adapter.read_datatable_rows(table_name)
        restored_sha = hashlib.sha256(
            json.dumps(
                restored_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        res["rolled_back_to_snapshot_id"] = snapshot_id
        res["sha256_verified"] = restored_sha == expected_sha
        res["restored_sha256"] = restored_sha
        return res
