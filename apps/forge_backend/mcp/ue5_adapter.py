"""UE5 Engine Bridge Adapter: Offline MockUE5Adapter + Live UE5 Python Daemon Adapter."""

from __future__ import annotations

import copy
import hashlib
import json
from abc import ABC, abstractmethod
from typing import Any

import httpx

from apps.forge_backend.schemas.datatables import TABLE_NAME_MAP, DataTableBundle


class UE5BridgeAdapter(ABC):
    """Unified engine bridge contract decoupling Python backend from UE5 runtime."""

    @abstractmethod
    async def list_datatables(self, content_dir: str) -> list[str]: ...

    @abstractmethod
    async def read_datatable_rows(self, table_name: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def inspect_chamber_scene_graph(self, chamber_id: str) -> dict[str, Any]: ...

    @abstractmethod
    async def check_navmesh_portal_and_assets(self, chamber_id: str) -> dict[str, Any]: ...

    @abstractmethod
    async def get_pie_telemetry_snapshot(self, include_logs: bool = True) -> dict[str, Any]: ...

    @abstractmethod
    async def start_chamber_pie(
        self,
        chamber_id: str,
        relic_loadout: list[str],
        timeout_sec: int = 30,
        headless: bool = False,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def stop_pie(self, reason: str) -> dict[str, Any]: ...

    @abstractmethod
    async def inject_roguelike_fault(
        self,
        fault_code: str,
        target_id: str,
        sandbox_mode: bool,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def capture_pie_and_vlm_inspect(
        self,
        run_id: str,
        capture_ui_card: bool = True,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def patch_datatable_rows(
        self,
        table_name: str,
        patch_rows: list[dict[str, Any]],
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def replace_datatable_rows(
        self,
        table_name: str,
        full_rows: list[dict[str, Any]],
    ) -> dict[str, Any]: ...

    @abstractmethod
    def get_current_bundle(self) -> DataTableBundle: ...


class MockUE5Adapter(UE5BridgeAdapter):
    """High-fidelity offline UE5 chamber twin for CI, chaos injection, and local testing."""

    def __init__(self, initial_bundle: DataTableBundle) -> None:
        self._bundle = copy.deepcopy(initial_bundle)
        self._pie_active = False
        self._active_chamber_id: str | None = None
        self._active_relic_loadout: list[str] = []
        self._missing_material_props: set[str] = set()
        self._blocked_portals: set[str] = set()
        self._active_faults: dict[str, str] = {}
        self._ue_log_errors: list[str] = []

    def get_current_bundle(self) -> DataTableBundle:
        return copy.deepcopy(self._bundle)

    async def list_datatables(self, content_dir: str) -> list[str]:
        return [f"{content_dir.rstrip('/')}/{name}" for name in TABLE_NAME_MAP]

    async def read_datatable_rows(self, table_name: str) -> list[dict[str, Any]]:
        attr = TABLE_NAME_MAP.get(table_name)
        if attr is None:
            raise ValueError(f"Unsupported DataTable: {table_name}")
        rows = getattr(self._bundle, attr)
        return [row.model_dump(mode="json") for row in rows]

    async def inspect_chamber_scene_graph(self, chamber_id: str) -> dict[str, Any]:
        chamber = next(
            (c for c in self._bundle.chamber_layouts if c.row_name == chamber_id),
            None,
        )
        if chamber is None:
            raise ValueError(f"Chamber '{chamber_id}' not found in DT_ChamberLayouts")
        return {
            "chamber_id": chamber.row_name,
            "room_type": chamber.room_type,
            "dimensions_m": [18.0, 18.0],
            "portal_xy": list(chamber.portal_xy),
            "props": [p.model_dump(mode="json") for p in chamber.semantic_props],
        }

    async def check_navmesh_portal_and_assets(self, chamber_id: str) -> dict[str, Any]:
        chamber = next(
            (c for c in self._bundle.chamber_layouts if c.row_name == chamber_id),
            None,
        )
        if chamber is None:
            raise ValueError(f"Chamber '{chamber_id}' not found")
        portal_reachable = not (chamber.portal_blocked or chamber_id in self._blocked_portals)
        missing_assets = [
            p.prop_id
            for p in chamber.semantic_props
            if p.prop_id in self._missing_material_props
        ]
        return {
            "chamber_id": chamber_id,
            "navmesh_portal_reachable": portal_reachable,
            "missing_material_props": missing_assets,
            "passed": portal_reachable and len(missing_assets) == 0,
        }

    async def get_pie_telemetry_snapshot(self, include_logs: bool = True) -> dict[str, Any]:
        procs_per_sec = 48 if "FAULT_01_INFINITE_PROC_LOOP" in self._active_faults else 4
        return {
            "pie_active": self._pie_active,
            "chamber_id": self._active_chamber_id,
            "fps": 92.0,
            "vram_mb": 1420,
            "procs_per_sec": procs_per_sec,
            "active_faults": dict(self._active_faults),
            "console_error_count": len(self._ue_log_errors),
            "console_errors": list(self._ue_log_errors) if include_logs else [],
        }

    async def start_chamber_pie(
        self,
        chamber_id: str,
        relic_loadout: list[str],
        timeout_sec: int = 30,
        headless: bool = False,
    ) -> dict[str, Any]:
        self._pie_active = True
        self._active_chamber_id = chamber_id
        self._active_relic_loadout = list(relic_loadout)
        return {
            "status": "STARTED",
            "chamber_id": chamber_id,
            "relic_loadout": self._active_relic_loadout,
            "headless": headless,
            "load_time_ms": 480,
            "timeout_sec": timeout_sec,
        }

    async def stop_pie(self, reason: str) -> dict[str, Any]:
        self._pie_active = False
        self._active_faults.clear()
        self._blocked_portals.clear()
        self._missing_material_props.clear()
        self._ue_log_errors.clear()
        return {"status": "STOPPED", "reason": reason}

    async def inject_roguelike_fault(
        self,
        fault_code: str,
        target_id: str,
        sandbox_mode: bool,
    ) -> dict[str, Any]:
        if not sandbox_mode:
            raise PermissionError("Chaos fault injection is forbidden outside SANDBOX_MODE=true")
        self._active_faults[fault_code] = target_id
        if fault_code == "FAULT_02_PORTAL_NAVMESH_BLOCKED":
            self._blocked_portals.add(target_id)
        elif fault_code == "FAULT_04_MISSING_PROP_MATERIAL":
            self._missing_material_props.add(target_id)
        elif fault_code == "FAULT_03_FK_BROKEN_AFFIX":
            self._ue_log_errors.append(f"Error: DataTable Row Not Found -> {target_id}")
        return {
            "injected": True,
            "fault_code": fault_code,
            "target_id": target_id,
            "sandbox_isolated": True,
        }

    async def capture_pie_and_vlm_inspect(
        self,
        run_id: str,
        capture_ui_card: bool = True,
    ) -> dict[str, Any]:
        payload = f"{run_id}:{self._active_chamber_id}:{capture_ui_card}".encode("utf-8")
        digest = hashlib.sha256(payload).hexdigest()
        vlm_warnings = []
        if self._missing_material_props:
            vlm_warnings.append(
                f"Detected untextured default grid mesh on props: {sorted(self._missing_material_props)}"
            )
        return {
            "run_id": run_id,
            "artifact_sha256": digest,
            "capture_ui_card": capture_ui_card,
            "vlm_warning_count": len(vlm_warnings),
            "vlm_warnings": vlm_warnings,
        }

    async def patch_datatable_rows(
        self,
        table_name: str,
        patch_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        attr = TABLE_NAME_MAP.get(table_name)
        if attr is None:
            raise ValueError(f"Unsupported DataTable: {table_name}")
        raw = self._bundle.model_dump(mode="json")
        existing_rows: list[dict[str, Any]] = raw[attr]
        index_by_name = {r["row_name"]: idx for idx, r in enumerate(existing_rows)}
        for patch in patch_rows:
            name = patch["row_name"]
            if name in index_by_name:
                existing_rows[index_by_name[name]] = patch
            else:
                existing_rows.append(patch)
                index_by_name[name] = len(existing_rows) - 1
        raw[attr] = existing_rows
        self._bundle = DataTableBundle.model_validate(raw)
        return {
            "table_name": table_name,
            "patched_count": len(patch_rows),
            "bundle_sha256": self._bundle.compute_sha256(),
        }

    async def replace_datatable_rows(
        self,
        table_name: str,
        full_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        attr = TABLE_NAME_MAP.get(table_name)
        if attr is None:
            raise ValueError(f"Unsupported DataTable: {table_name}")
        raw = self._bundle.model_dump(mode="json")
        raw[attr] = full_rows
        self._bundle = DataTableBundle.model_validate(raw)
        return {
            "table_name": table_name,
            "row_count": len(full_rows),
            "bundle_sha256": self._bundle.compute_sha256(),
        }


class LiveUE5HttpAdapter(UE5BridgeAdapter):
    """HTTP bridge forwarding MCP actions to UE5 Python Editor Scripting daemon."""

    def __init__(self, base_url: str, fallback_bundle: DataTableBundle) -> None:
        self._base_url = base_url.rstrip("/")
        self._bundle = copy.deepcopy(fallback_bundle)

    def get_current_bundle(self) -> DataTableBundle:
        return copy.deepcopy(self._bundle)

    async def _post(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(f"{self._base_url}/{endpoint.lstrip('/')}", json=payload)
            resp.raise_for_status()
            return resp.json()

    async def list_datatables(self, content_dir: str) -> list[str]:
        data = await self._post("/editor/list_datatables", {"content_dir": content_dir})
        return list(data.get("assets", []))

    async def read_datatable_rows(self, table_name: str) -> list[dict[str, Any]]:
        data = await self._post("/editor/read_datatable", {"table_name": table_name})
        return list(data.get("rows", []))

    async def inspect_chamber_scene_graph(self, chamber_id: str) -> dict[str, Any]:
        return await self._post("/editor/inspect_chamber", {"chamber_id": chamber_id})

    async def check_navmesh_portal_and_assets(self, chamber_id: str) -> dict[str, Any]:
        return await self._post("/editor/check_navmesh", {"chamber_id": chamber_id})

    async def get_pie_telemetry_snapshot(self, include_logs: bool = True) -> dict[str, Any]:
        return await self._post("/pie/telemetry", {"include_logs": include_logs})

    async def start_chamber_pie(
        self,
        chamber_id: str,
        relic_loadout: list[str],
        timeout_sec: int = 30,
        headless: bool = False,
    ) -> dict[str, Any]:
        return await self._post(
            "/pie/start",
            {
                "chamber_id": chamber_id,
                "relic_loadout": relic_loadout,
                "timeout_sec": timeout_sec,
                "headless": headless,
            },
        )

    async def stop_pie(self, reason: str) -> dict[str, Any]:
        return await self._post("/pie/stop", {"reason": reason})

    async def inject_roguelike_fault(
        self,
        fault_code: str,
        target_id: str,
        sandbox_mode: bool,
    ) -> dict[str, Any]:
        if not sandbox_mode:
            raise PermissionError("Sandbox mode required for fault injection")
        return await self._post(
            "/pie/inject_fault",
            {"fault_code": fault_code, "target_id": target_id},
        )

    async def capture_pie_and_vlm_inspect(
        self,
        run_id: str,
        capture_ui_card: bool = True,
    ) -> dict[str, Any]:
        return await self._post(
            "/pie/capture",
            {"run_id": run_id, "capture_ui_card": capture_ui_card},
        )

    async def patch_datatable_rows(
        self,
        table_name: str,
        patch_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return await self._post(
            "/editor/patch_datatable",
            {"table_name": table_name, "patch_rows": patch_rows},
        )

    async def replace_datatable_rows(
        self,
        table_name: str,
        full_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return await self._post(
            "/editor/replace_datatable",
            {"table_name": table_name, "full_rows": full_rows},
        )


class OptimisticLockError(RuntimeError):
    """Raised when expected_revision does not match the current bundle revision."""


class UE59DualChannelBridge:
    """UE 5.9 Dual-Channel Bridge (Native MCP :8000/mcp + Remote Control :30010) with Plan-Apply-Revert.

    Features:
    - Exact UE 5.9 Streamable HTTP MCP JSON-RPC 2.0 payload builder (respecting Tool Search).
    - Exact UE 5.9 PUT /remote/batch DataTable Fill + Force-Save payload builder.
    - Plan-Apply-Revert atomic batch execution with expected_revision optimistic lock and EffectJournal
      automatic full rollback if any step fails mid-flight.
    """

    def __init__(
        self,
        adapter: UE5BridgeAdapter,
        *,
        native_mcp_url: str = "http://127.0.0.1:8000/mcp",
        remote_control_url: str = "http://127.0.0.1:30010",
    ) -> None:
        self._adapter = adapter
        self.native_mcp_url = native_mcp_url.rstrip("/")
        self.remote_control_url = remote_control_url.rstrip("/")
        self._revision: int = 1
        self._effect_journals: list[dict[str, Any]] = []

    @property
    def current_revision(self) -> int:
        return self._revision

    @property
    def effect_journals(self) -> list[dict[str, Any]]:
        return list(self._effect_journals)

    @staticmethod
    def build_remote_control_batch_payload(
        dt_asset_path: str,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Build exact UE 5.9 PUT http://127.0.0.1:30010/remote/batch DataTable Fill + Save request."""
        dt_obj_name = dt_asset_path.rstrip("/").split("/")[-1]
        dt_object_path = (
            dt_asset_path if "." in dt_obj_name else f"{dt_asset_path}.{dt_obj_name}"
        )
        return {
            "Requests": [
                {
                    "RequestId": 1,
                    "URL": "/remote/object/call",
                    "Verb": "PUT",
                    "Body": {
                        "objectPath": "/Script/Engine.Default__DataTableFunctionLibrary",
                        "functionName": "FillDataTableFromJSONString",
                        "parameters": {
                            "DataTable": dt_object_path,
                            "JSONString": json.dumps(rows, ensure_ascii=False),
                        },
                        "generateTransaction": True,
                    },
                },
                {
                    "RequestId": 2,
                    "URL": "/remote/object/call",
                    "Verb": "PUT",
                    "Body": {
                        "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary",
                        "functionName": "ExecutePythonCommandEx",
                        "parameters": {
                            "PythonCommand": (
                                "import unreal; sub = "
                                "unreal.get_editor_subsystem(unreal.EditorAssetSubsystem); "
                                f"sub.save_asset('{dt_asset_path}', only_if_is_dirty=False)"
                            ),
                            "ExecutionMode": "ExecuteStatement",
                            "FileExecutionScope": "Private",
                        },
                        "generateTransaction": False,
                    },
                },
            ]
        }

    @staticmethod
    def build_native_mcp_call_payload(
        toolset_name: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        request_id: int = 1,
    ) -> dict[str, Any]:
        """Build UE 5.9 Streamable HTTP MCP JSON-RPC payload respecting bEnableToolSearch=True."""
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {
                "name": "call_tool",
                "arguments": {
                    "toolset": toolset_name,
                    "tool": tool_name,
                    "arguments": arguments,
                },
            },
        }

    async def apply_change_plan_atomic(
        self,
        *,
        plan_id: str,
        expected_revision: int,
        operations: list[dict[str, Any]],
        inject_failure_at_step: int | None = None,
    ) -> dict[str, Any]:
        """Execute a multi-step Change Plan with optimistic lock & automatic EffectJournal rollback."""
        if expected_revision != self._revision:
            raise OptimisticLockError(
                f"Revision mismatch: expected {expected_revision}, actual {self._revision}"
            )

        pre_bundle = self._adapter.get_current_bundle()
        pre_sha = pre_bundle.compute_sha256()
        applied_steps: list[dict[str, Any]] = []

        try:
            for idx, op in enumerate(operations):
                if inject_failure_at_step is not None and idx == inject_failure_at_step:
                    raise ValueError(f"Injected mid-flight failure at step {idx} ({op.get('table_name')})")
                table_name = str(op["table_name"])
                patch_rows = list(op["patch_rows"])
                res = await self._adapter.patch_datatable_rows(table_name, patch_rows)
                applied_steps.append(
                    {
                        "step": idx,
                        "table_name": table_name,
                        "patched_count": res["patched_count"],
                    }
                )
        except Exception as exc:
            # Atomic rollback across all touched tables back to exact pre_bundle state
            for table_name, attr in TABLE_NAME_MAP.items():
                original_rows = [r.model_dump(mode="json") for r in getattr(pre_bundle, attr)]
                await self._adapter.replace_datatable_rows(table_name, original_rows)
            restored_sha = self._adapter.get_current_bundle().compute_sha256()
            journal = {
                "plan_id": plan_id,
                "status": "ROLLED_BACK",
                "error": str(exc),
                "pre_sha256": pre_sha,
                "post_sha256": restored_sha,
                "rollback_verified": restored_sha == pre_sha,
                "completed_steps_before_failure": len(applied_steps),
                "revision": self._revision,
            }
            self._effect_journals.append(journal)
            return journal

        self._revision += 1
        post_sha = self._adapter.get_current_bundle().compute_sha256()
        journal = {
            "plan_id": plan_id,
            "status": "COMMITTED",
            "pre_sha256": pre_sha,
            "post_sha256": post_sha,
            "applied_steps": applied_steps,
            "revision": self._revision,
        }
        self._effect_journals.append(journal)
        return journal

    async def probe_ue59_endpoints(self) -> dict[str, Any]:
        """Non-destructive health check against live UE 5.9 Native MCP (:8000) & Remote Control (:30010)."""
        status: dict[str, Any] = {
            "native_mcp_url": self.native_mcp_url,
            "remote_control_url": self.remote_control_url,
            "native_mcp_reachable": False,
            "remote_control_reachable": False,
        }
        async with httpx.AsyncClient(timeout=1.5) as client:
            try:
                r1 = await client.get(f"{self.remote_control_url}/remote/info")
                status["remote_control_reachable"] = r1.status_code < 500
            except Exception:
                pass
            try:
                r2 = await client.post(
                    self.native_mcp_url,
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                )
                status["native_mcp_reachable"] = r2.status_code < 500
            except Exception:
                pass
        return status

    async def sync_live_viewport_move(
        self,
        *,
        actor_label: str,
        col: int,
        row: int,
    ) -> dict[str, Any]:
        """Push a live 5x7 unit grid move to UE 5.9 Remote Control (:30010); gracefully degrades if editor closed."""
        py_cmd = (
            "from aegis_tools.forge_toolset import AegisForgeToolset; "
            f"AegisForgeToolset.move_unit_to_grid({json.dumps(actor_label)}, {int(col)}, {int(row)})"
        )
        payload = {
            "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary",
            "functionName": "ExecutePythonCommandEx",
            "parameters": {
                "PythonCommand": py_cmd,
                "ExecutionMode": "ExecuteStatement",
                "FileExecutionScope": "Private",
            },
            "generateTransaction": True,
        }
        return await self._try_remote_control_call(payload, action="move_unit_to_grid")

    async def sync_live_viewport_spawn_relic(
        self,
        *,
        relic_name: str,
        share_code: str,
        col: int = 3,
        row: int = 3,
    ) -> dict[str, Any]:
        """Spawn a gleaming forged relic pedestal live inside UE 5.9 viewport via Remote Control (:30010)."""
        py_cmd = (
            "from aegis_tools.forge_toolset import AegisForgeToolset; "
            f"AegisForgeToolset.spawn_forged_relic_pedestal("
            f"{json.dumps(relic_name)}, {json.dumps(share_code)}, {int(col)}, {int(row)})"
        )
        payload = {
            "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary",
            "functionName": "ExecutePythonCommandEx",
            "parameters": {
                "PythonCommand": py_cmd,
                "ExecutionMode": "ExecuteStatement",
                "FileExecutionScope": "Private",
            },
            "generateTransaction": True,
        }
        return await self._try_remote_control_call(payload, action="spawn_forged_relic")

    async def sync_live_board_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        """Batch-sync all units, danger telegraphs, gold stash, and elemental FX rings to UE 5.9 in one RPC."""
        snap_str = json.dumps(snapshot, ensure_ascii=False)
        py_cmd = (
            "import importlib, aegis_tools.forge_toolset as ft; "
            f"ft.AegisForgeToolset.sync_board_snapshot({json.dumps(snap_str)})"
        )
        payload = {
            "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary",
            "functionName": "ExecutePythonCommandEx",
            "parameters": {
                "PythonCommand": py_cmd,
                "ExecutionMode": "ExecuteStatement",
                "FileExecutionScope": "Private",
            },
            "generateTransaction": False,
        }
        return await self._try_remote_control_call(payload, action="sync_board_snapshot")

    async def switch_live_camera(self, camera_label: str) -> dict[str, Any]:
        """Snap the active UE 5.9 Level Editor viewport to a named diorama camera preset."""
        py_cmd = (
            "import aegis_tools.forge_toolset as ft; "
            f"ft.AegisForgeToolset.switch_camera_preset({json.dumps(camera_label)})"
        )
        payload = {
            "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary",
            "functionName": "ExecutePythonCommandEx",
            "parameters": {
                "PythonCommand": py_cmd,
                "ExecutionMode": "ExecuteStatement",
                "FileExecutionScope": "Private",
            },
            "generateTransaction": False,
        }
        return await self._try_remote_control_call(payload, action="switch_camera_preset")

    async def rebuild_live_diorama(self, save_level: bool = True) -> dict[str, Any]:
        """Reload forge_toolset.py inside the open UE 5.9 Editor and rebuild the handcrafted 5x7 diorama."""
        py_cmd = (
            "import importlib, aegis_tools.forge_toolset as ft; "
            "importlib.reload(ft); "
            f"ft.AegisForgeToolset.build_5x7_chamber_whitebox('CHM_CopperForge_01', {bool(save_level)})"
        )
        payload = {
            "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary",
            "functionName": "ExecutePythonCommandEx",
            "parameters": {
                "PythonCommand": py_cmd,
                "ExecutionMode": "ExecuteStatement",
                "FileExecutionScope": "Private",
            },
            "generateTransaction": False,
        }
        return await self._try_remote_control_call(payload, action="rebuild_live_diorama", timeout_sec=15.0)

    async def _try_remote_control_call(
        self,
        payload: dict[str, Any],
        *,
        action: str,
        timeout_sec: float = 2.5,
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=timeout_sec) as client:
                resp = await client.put(
                    f"{self.remote_control_url}/remote/object/call",
                    json=payload,
                )
                if resp.status_code < 400:
                    return {
                        "ue59_synced": True,
                        "action": action,
                        "endpoint": f"{self.remote_control_url}/remote/object/call",
                        "ue59_response": resp.json(),
                    }
                return {
                    "ue59_synced": False,
                    "action": action,
                    "reason": f"HTTP {resp.status_code}: {resp.text[:160]}",
                }
        except Exception as exc:
            return {
                "ue59_synced": False,
                "action": action,
                "reason": f"UE 5.9 editor offline or RemoteControl not running ({type(exc).__name__})",
            }
