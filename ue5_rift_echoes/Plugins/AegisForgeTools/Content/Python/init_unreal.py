"""UE 5.9 Editor startup script registering AegisForgeToolset & auto-binding RiftTableGameMode."""

from __future__ import annotations

import os
import runpy

import unreal

from aegis_tools import _registration
from aegis_tools import rift_table_game  # noqa: F401 - register PIE GameMode/Controller/HUD

_registration.register()
if os.environ.get("AEGISFORGE_PIE_AUDIT") == "1":
    try:
        settings = unreal.load_object(None, "/Script/UnrealEd.Default__EditorLoadingSavingSettings")
        if settings is None:
            raise RuntimeError("Editor loading/saving settings unavailable")
        for prop in ("bAutoSaveEnable", "bAutoSaveMaps", "bAutoSaveContent"):
            settings.set_editor_property(prop, False)
            if settings.get_editor_property(prop):
                raise RuntimeError("Autosave property remains enabled: " + prop)
        unreal.log("[D2_AUDIT] autosave disabled for this editor session")
    except Exception as exc:
        unreal.log_error("[D2_AUDIT] cannot disable autosave: " + str(exc))
        raise

_LAST_BOUND_WORLD_KEY = ""
_TICK_ACCUM = 0.0
_SLATE_HANDLE = None


def ensure_rift_table_gamemode_bound() -> bool:
    """Re-bind transient Python RiftTableGameMode onto L_RiftTable_Main WorldSettings.

    UE 5.9 strips transient /Engine/PythonTypes classes from .umap WorldSettings on disk,
    so we auto-rebind it whenever L_RiftTable_Main is loaded in the Editor.
    """
    global _LAST_BOUND_WORLD_KEY
    try:
        ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        world = ed_sub.get_editor_world() if ed_sub else None
        if not world:
            return False
        world_name = world.get_name()
        ws = world.get_world_settings()
        if not ws:
            return False
        if "NightWatch" in world_name:
            from nightwatch import nightwatch_game
            cur_gm = ws.get_editor_property("default_game_mode")
            target_gm = nightwatch_game.NightWatchGameMode
            if cur_gm != target_gm:
                nightwatch_game.wire_nightwatch_gamemode()
                _LAST_BOUND_WORLD_KEY = f"{world.get_path_name()}@{id(world)}"
                return True
            return False
        if "RiftTable" not in world_name and "Lanruo" not in world_name:
            return False
        try:
            from aegis_tools import phase13_liaozhai_25d_stage
            if os.environ.get("AEGISFORGE_PIE_AUDIT") != "1":
                phase13_liaozhai_25d_stage.ensure_editor_world_phase13_upgraded()
        except Exception:
            pass
        cur_gm = ws.get_editor_property("default_game_mode")
        target_gm = rift_table_game.RiftTableGameMode
        if cur_gm != target_gm:
            ws.set_editor_property("default_game_mode", target_gm)
            _LAST_BOUND_WORLD_KEY = f"{world.get_path_name()}@{id(world)}"
            unreal.log(
                f"[AegisForgeTools] Auto-bound RiftTableGameMode onto {world_name} WorldSettings."
            )
            return True
    except Exception as exc:
        unreal.log_warning(f"[AegisForgeTools] Auto-bind GameMode skipped: {exc}")
    return False


def _on_slate_post_tick(delta_time: float) -> None:
    global _TICK_ACCUM
    if unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).is_in_play_in_editor():
        return
    if os.environ.get("AEGISFORGE_PIE_AUDIT") == "1":
        return
    _TICK_ACCUM += float(delta_time)
    if _TICK_ACCUM < 0.5:
        return
    _TICK_ACCUM = 0.0
    ensure_rift_table_gamemode_bound()


ensure_rift_table_gamemode_bound()
try:
    _SLATE_HANDLE = unreal.register_slate_post_tick_callback(_on_slate_post_tick)
except Exception as exc:
    unreal.log_warning(f"[AegisForgeTools] register_slate_post_tick_callback failed: {exc}")

unreal.log("[AegisForgeTools] Registered AegisForgeToolset & RiftTable PIE GameMode auto-binder.")

_startup_script = os.environ.get("AEGISFORGE_STARTUP_PY_SCRIPT", "").strip()
if _startup_script:
    try:
        runpy.run_path(_startup_script, run_name="__main__")
    except Exception as _exc:
        unreal.log_error(f"[AegisForgeTools] Startup script '{_startup_script}' failed: {_exc}")
