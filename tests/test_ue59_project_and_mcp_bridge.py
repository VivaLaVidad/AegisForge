"""Tests for UE 5.9 Zero-Compiler Project Configs, AegisForgeTools Plugin AST Rules, and Dual-Channel MCP Bridge."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from apps.forge_backend.core.config import Settings
from apps.forge_backend.mcp.ue5_adapter import (
    MockUE5Adapter,
    OptimisticLockError,
    UE59DualChannelBridge,
)
from apps.forge_backend.schemas.datatables import DataTableBundle

REPO_ROOT = Path(__file__).resolve().parents[1]
UE_ROOT = REPO_ROOT / "ue5_rift_echoes"
SEED_PATH = REPO_ROOT / "data" / "seed_datatables" / "default_bundle.json"


def test_ue59_uproject_enforces_zero_compiler_target_allow_list() -> None:
    uproj = json.loads((UE_ROOT / "RiftEchoes.uproject").read_text(encoding="utf-8"))
    assert uproj["EngineAssociation"] == "5.9"
    plugins_by_name = {p["Name"]: p for p in uproj["Plugins"]}

    # Editor-only isolation required for zero-MSVC packaging on non-default Runtime-module plugins
    for editor_only in (
        "ModelContextProtocol",
        "AllToolsets",
        "MCPClientToolset",
        "AIAssistant",
        "RemoteControl",
        "GeometryScripting",
        "AegisForgeTools",
    ):
        assert editor_only in plugins_by_name
        assert plugins_by_name[editor_only]["Enabled"] is True
        assert plugins_by_name[editor_only]["TargetAllowList"] == ["Editor"]

    for gameplay_plugin in ("StateTree", "GameplayStateTree", "SmartObjects", "PythonScriptPlugin"):
        assert plugins_by_name[gameplay_plugin]["Enabled"] is True


def test_default_engine_ini_locks_lightweight_deferred_and_1ms_libwebsockets() -> None:
    text = (UE_ROOT / "Config" / "DefaultEngine.ini").read_text(encoding="utf-8")
    required_lines = [
        "r.ForwardShading=False",
        "r.DynamicGlobalIlluminationMethod=0",
        "r.Nanite=0",
        "r.Shadow.Virtual.Enable=0",
        "r.MegaLights.Supported=0",
        "r.Substrate=False",
        "r.128BitBPPSCompilation.Allow=False",
        "r.SceneColorFormat=3",
        "r.CustomDepth=3",
        "r.Streaming.PoolSize=768",
        "DefaultBindAddress=127.0.0.1",
        "ThreadTargetFrameTimeInSeconds=0.001",
    ]
    for line in required_lines:
        assert line in text, f"Missing required UE 5.9 INI rule: {line}"
    # RemoteControlSettings must NEVER be placed inside DefaultEngine.ini (UE 5.8/5.9 trap)
    assert "RemoteControlSettings" not in text


def test_default_remote_control_ini_uses_minimal_privilege_whitelist() -> None:
    text = (UE_ROOT / "Config" / "DefaultRemoteControl.ini").read_text(encoding="utf-8")
    assert "[/Script/RemoteControlCommon.RemoteControlSettings]" in text
    assert "RemoteControlHttpServerPort=30010" in text
    assert "bRestrictServerAccess=True" in text
    assert "bEnableRemotePythonExecution=True" in text
    assert "bAllowAnyRemoteFunctionCall=False" in text
    assert "PythonScriptLibrary" in text
    assert "DataTableFunctionLibrary" in text


def test_default_scalability_and_mcp_user_settings_prevent_vram_and_context_tax() -> None:
    scal = (UE_ROOT / "Config" / "DefaultScalability.ini").read_text(encoding="utf-8")
    assert "r.Streaming.PoolSize=768" in scal
    assert "r.RenderTargetPoolMin=200" in scal

    mcp_ini = (UE_ROOT / "Config" / "DefaultEditorPerProjectUserSettings.ini").read_text(
        encoding="utf-8"
    )
    assert "bAutoStartServer=True" in mcp_ini
    assert "ServerPortNumber=8000" in mcp_ini
    assert "bEnableToolSearch=True" in mcp_ini


def test_port_isolation_separates_ue59_mcp_8000_fastapi_8080_and_remote_control_30010() -> None:
    cfg = Settings()
    assert cfg.api_port == 8080
    assert ":8000/mcp" in cfg.ue59_mcp_url
    assert ":30010" in cfg.ue59_remote_control_url


def test_aegis_forge_toolset_obeys_ue59_python_ast_and_modern_subsystem_rules() -> None:
    src_path = (
        UE_ROOT
        / "Plugins"
        / "AegisForgeTools"
        / "Content"
        / "Python"
        / "aegis_tools"
        / "forge_toolset.py"
    )
    source = src_path.read_text(encoding="utf-8")
    # Valid Python syntax & zero deprecated EditorLevelLibrary AST references
    tree = ast.parse(source)
    assert tree is not None
    referenced_attrs = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    }
    assert "EditorLevelLibrary" not in referenced_attrs
    # Zero blocking calls forbidden by UE 5.9 MCP execute_python AST guard
    for forbidden in ("time.sleep", "subprocess.run", "urllib.request.urlopen", "import *"):
        assert forbidden not in source
    # Mandatory UE 5.9 modern patterns
    assert "EditorActorSubsystem" in source
    assert "EditorAssetSubsystem" in source
    assert "ScopedEditorTransaction" in source
    assert "only_if_is_dirty=False" in source

    # Verify exact UE 5.9 Registration([Class]) list signature in __init__.py
    init_src = (src_path.parent / "__init__.py").read_text(encoding="utf-8")
    assert "Registration([" in init_src


def test_remote_control_batch_and_native_mcp_payload_builders() -> None:
    rc_payload = UE59DualChannelBridge.build_remote_control_batch_payload(
        "/Game/AegisForge/Data/DT_Relics",
        [{"Name": "RLC_Test_T1", "Magnitude": 0.25}],
    )
    assert len(rc_payload["Requests"]) == 2
    assert rc_payload["Requests"][0]["Body"]["functionName"] == "FillDataTableFromJSONString"
    assert rc_payload["Requests"][0]["Body"]["parameters"]["DataTable"].endswith(
        "DT_Relics.DT_Relics"
    )
    assert rc_payload["Requests"][1]["Body"]["functionName"] == "ExecutePythonCommandEx"
    assert "only_if_is_dirty=False" in rc_payload["Requests"][1]["Body"]["parameters"]["PythonCommand"]

    mcp_payload = UE59DualChannelBridge.build_native_mcp_call_payload(
        "aegis_tools.forge_toolset.AegisForgeToolset",
        "export_chamber_semantic_graph",
        {"chamber_id": "CHM_CopperForge_01"},
    )
    assert mcp_payload["method"] == "tools/call"
    assert mcp_payload["params"]["name"] == "call_tool"
    assert mcp_payload["params"]["arguments"]["tool"] == "export_chamber_semantic_graph"


@pytest.mark.asyncio
async def test_ue59_bridge_atomic_change_plan_commits_and_enforces_optimistic_lock() -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    adapter = MockUE5Adapter(bundle)
    bridge = UE59DualChannelBridge(adapter)

    row = bundle.relics_and_synergies[0].model_dump(mode="json")
    row["magnitude"] = 0.22
    journal = await bridge.apply_change_plan_atomic(
        plan_id="plan-commit-1",
        expected_revision=1,
        operations=[{"table_name": "DT_RelicsAndSynergies", "patch_rows": [row]}],
    )
    assert journal["status"] == "COMMITTED"
    assert journal["revision"] == 2
    assert bridge.current_revision == 2

    # Stale expected_revision=1 must fail with OptimisticLockError
    with pytest.raises(OptimisticLockError):
        await bridge.apply_change_plan_atomic(
            plan_id="plan-stale",
            expected_revision=1,
            operations=[{"table_name": "DT_RelicsAndSynergies", "patch_rows": [row]}],
        )


@pytest.mark.asyncio
async def test_ue59_bridge_mid_flight_failure_triggers_exact_sha256_effect_journal_rollback() -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    adapter = MockUE5Adapter(bundle)
    bridge = UE59DualChannelBridge(adapter)
    pre_sha = adapter.get_current_bundle().compute_sha256()

    row1 = bundle.relics_and_synergies[0].model_dump(mode="json")
    row1["magnitude"] = 0.21
    row2 = bundle.relics_and_synergies[1].model_dump(mode="json")
    row2["magnitude"] = 0.19

    # Step 0 succeeds, step 1 fails mid-flight -> full atomic rollback to pre_sha!
    journal = await bridge.apply_change_plan_atomic(
        plan_id="plan-mid-fail",
        expected_revision=1,
        operations=[
            {"table_name": "DT_RelicsAndSynergies", "patch_rows": [row1]},
            {"table_name": "DT_RelicsAndSynergies", "patch_rows": [row2]},
        ],
        inject_failure_at_step=1,
    )
    assert journal["status"] == "ROLLED_BACK"
    assert journal["rollback_verified"] is True
    assert journal["completed_steps_before_failure"] == 1
    assert adapter.get_current_bundle().compute_sha256() == pre_sha
    assert bridge.current_revision == 1
