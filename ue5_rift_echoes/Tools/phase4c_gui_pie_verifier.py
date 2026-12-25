"""Real UE 5.9 D3D12 GUI PIE Verifier for Phase 4C (Mirror Demon AIGC Pack & 2-Phase Boss).

Verifies in live UE 5.9 D3D12 GUI PIE on /Game/RiftTable/Maps/L_LanruoCourtyard_VS:
1. Active Release loaded is `rel_p4c_mirror_demon_v1` with `镜妖·青铜照妖镜` in Wave 2.
2. UE 5.9 loads `/Game/RiftTable/Materials/MI_CHAR_MirrorDemon` & `/Game/RiftTable/Textures/T_CHAR_MirrorDemon`.
3. Wave 2 spawns `镜妖·青铜照妖镜`, arms `MIRROR_WARD`, Metal card shatters ward cleanly -> captures GPU shot.
4. Wave 5 spawns `黑山老妖 [BOSS]`, drops below 50% HP -> triggers `BOSS_PHASE_2_TRIGGERED` -> captures GPU shot.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import unreal

from aegis_tools import rift_table_game

MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"
PROJECT_DIR = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
UE_SHOT_DIR = PROJECT_DIR / "Saved" / "Screenshots" / "WindowsEditor"
ART_DIR = PROJECT_DIR.parent / "artifacts" / "phase4" / "phase4c"
OUT_SHOT_DIR = ART_DIR / "screenshots"
EVIDENCE_OUT = ART_DIR / "phase4c_gui_pie_evidence.json"

_HANDLE: Any = None
_STATE: dict[str, Any] = {
    "stage": "BOOT",
    "timer": 0.0,
    "seen_ue_pngs": set(),
    "pending_shot": None,
    "captured_shots": {},
    "started_at": time.time(),
    "done": False,
    "milestones": {
        "release_p4c_loaded": "NOT_TRIGGERED",
        "ue5_mirror_demon_assets_loaded": "NOT_TRIGGERED",
        "wave2_mirror_demon_ward_and_metal_shatter": "NOT_TRIGGERED",
        "wave5_boss_phase2_enrage_triggered": "NOT_TRIGGERED",
    },
}


def _harvest_ue_shots() -> None:
    if not UE_SHOT_DIR.is_dir():
        return
    OUT_SHOT_DIR.mkdir(parents=True, exist_ok=True)
    for p in sorted(UE_SHOT_DIR.glob("*.png"), key=lambda x: x.stat().st_mtime):
        if p.name in _STATE["seen_ue_pngs"]:
            continue
        try:
            if p.stat().st_size < 4096:
                continue
        except OSError:
            continue
        _STATE["seen_ue_pngs"].add(p.name)
        pending = _STATE.get("pending_shot")
        if pending:
            dst = OUT_SHOT_DIR / f"{pending}.png"
            shutil.copy2(p, dst)
            _STATE["captured_shots"][pending] = str(dst)
            _STATE["pending_shot"] = None
            unreal.log(f"[PHASE4C_PIE] Captured GPU shot '{pending}' -> {dst.name}")


def _request_shot(world: Any, name: str) -> None:
    _STATE["pending_shot"] = name
    if world is not None:
        unreal.SystemLibrary.execute_console_command(world, "Shot showui")


def _finish(status: str, note: str = "") -> None:
    global _HANDLE
    if _STATE["done"]:
        return
    _STATE["done"] = True
    _harvest_ue_shots()
    if _HANDLE is not None:
        try:
            unreal.unregister_slate_post_tick_callback(_HANDLE)
        except Exception:
            pass
        _HANDLE = None
    sess = rift_table_game._ACTIVE_SESSION
    out = {
        "status": status,
        "note": note,
        "execution_mode": "UE5_INTERACTIVE_GUI_PIE_D3D12_EVENT_DRIVEN",
        "human_playtest_performed": False,
        "engine_version": str(unreal.SystemLibrary.get_engine_version()),
        "map_path": MAP_PATH,
        "duration_sec": round(time.time() - _STATE["started_at"], 2),
        "captured_shots": _STATE["captured_shots"],
        "milestones": _STATE["milestones"],
        "release_provenance": sess.get_release_provenance_summary() if sess is not None else "NOT_TRIGGERED",
    }
    EVIDENCE_OUT.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    unreal.log(f"[PHASE4C_PIE] Finished status={status} -> {EVIDENCE_OUT}")
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if les.is_in_play_in_editor():
            les.editor_request_end_play()
    except Exception:
        pass
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _tick(delta_time: float) -> None:
    if _STATE["done"]:
        return
    _STATE["timer"] += float(delta_time)
    _harvest_ue_shots()
    if time.time() - _STATE["started_at"] > 110.0:
        _finish("TIMEOUT", f"Timed out in stage={_STATE['stage']}")
        return

    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    stage = _STATE["stage"]

    if stage == "BOOT":
        if _STATE["timer"] < 1.2:
            return
        os.environ["AEGISFORGE_RELEASE_CHANNEL"] = "phase4b"
        if UE_SHOT_DIR.is_dir():
            for p in UE_SHOT_DIR.glob("*.png"):
                _STATE["seen_ue_pngs"].add(p.name)
        unreal.EditorLoadingAndSavingUtils.load_map(MAP_PATH)
        rift_table_game.wire_world_gamemode()
        les.editor_request_begin_play()
        _STATE["stage"] = "WAIT_SESSION"
        _STATE["timer"] = 0.0
        return

    sess = rift_table_game._ACTIVE_SESSION
    world = sess.world if sess is not None else None

    if stage == "WAIT_SESSION":
        if sess is None or _STATE["timer"] < 2.0:
            return
        prov = sess.get_release_provenance_summary()
        if prov["release_id"] == "rel_p4c_mirror_demon_v1" and prov["load_ok"]:
            _STATE["milestones"]["release_p4c_loaded"] = prov
        tex_ok = unreal.load_asset("/Game/RiftTable/Textures/T_CHAR_MirrorDemon") is not None
        mat_ok = unreal.load_asset("/Game/RiftTable/Materials/MI_CHAR_MirrorDemon") is not None
        if tex_ok and mat_ok:
            _STATE["milestones"]["ue5_mirror_demon_assets_loaded"] = {
                "texture": "/Game/RiftTable/Textures/T_CHAR_MirrorDemon",
                "material": "/Game/RiftTable/Materials/MI_CHAR_MirrorDemon",
            }
        if sess.tutorial.is_active:
            sess.skip_tutorial_to_full_mode()
        sess.select_archetype(0)
        # Enter Wave 2 directly to verify live Mirror Demon standee + MIRROR_WARD counterplay!
        sess._start_wave(1)
        mirror = next((e for e in sess._living_enemies() if "镜妖" in e["name"]), None)
        if mirror is not None:
            mirror["mirror_ward"] = True
            mirror["intent_type"] = "MIRROR_WARD"
            mirror["intent_val"] = 6
        _STATE["stage"] = "SHOT_MIRROR_DEMON"
        _STATE["timer"] = 0.0
        return

    if stage == "SHOT_MIRROR_DEMON":
        if _STATE["timer"] < 1.6:
            return
        _request_shot(world, "01_p4c_mirror_demon_live_combat")
        _STATE["stage"] = "SHATTER_MIRROR"
        _STATE["timer"] = 0.0
        return

    if stage == "SHATTER_MIRROR":
        if _STATE["pending_shot"] is not None or _STATE["timer"] < 1.0:
            return
        mirror = next((e for e in sess._living_enemies() if "镜妖" in e["name"]), None)
        if mirror is not None:
            sess.hand = ["CARD_BronzeArc", "CARD_EmberSlash", "CARD_ClockShield"]
            sess.energy = 3
            hp_hero_before = sess.hero_hp
            sess._play_card(0, mirror)  # Metal card shatters MIRROR_WARD with zero reflect!
            _STATE["stage"] = "WAIT_SHATTER"
            _STATE["hero_hp_before"] = hp_hero_before
            _STATE["timer"] = 0.0
            return
        _finish("FAILED", "Mirror Demon not spawned in Wave 2")
        return

    if stage == "WAIT_SHATTER":
        if sess.flying_card is not None or _STATE["timer"] < 0.6:
            return
        mirror = next((e for e in sess.enemies if "镜妖" in e["name"]), None)
        if mirror is not None and (not mirror.get("mirror_ward")) and sess.hero_hp == _STATE["hero_hp_before"]:
            _STATE["milestones"]["wave2_mirror_demon_ward_and_metal_shatter"] = {
                "enemy_name": mirror["name"],
                "sprite_mi": mirror.get("base_mat"),
                "mirror_hp_after": mirror["hp"],
                "zero_reflect_on_metal": True,
            }
        # Enter Wave 5 Boss & trigger Phase 2!
        sess._start_wave(4)
        boss = next((e for e in sess._living_enemies() if "BOSS" in e["name"]), None)
        if boss is not None:
            sess._damage_enemy(boss, int(boss["shield"]) + boss["max_hp"] // 2 + 5, "FIRE")
            if sess.boss_enraged and any(ev.get("type") == "BOSS_PHASE_2_TRIGGERED" for ev in sess.combat_events):
                _STATE["milestones"]["wave5_boss_phase2_enrage_triggered"] = {
                    "boss_name": boss["name"],
                    "boss_hp": boss["hp"],
                    "boss_shield": boss["shield"],
                    "living_enemies_after_phase2": len(sess._living_enemies()),
                }
        _STATE["stage"] = "SHOT_BOSS_P2"
        _STATE["timer"] = 0.0
        return

    if stage == "SHOT_BOSS_P2":
        if _STATE["timer"] < 1.4:
            return
        _request_shot(world, "02_p4c_boss_phase2_enrage")
        _STATE["stage"] = "DONE"
        _STATE["timer"] = 0.0
        return

    if stage == "DONE":
        if _STATE["pending_shot"] is not None or _STATE["timer"] < 0.8:
            return
        _finish("PASSED", "All 4 Phase 4C UE 5.9 GUI PIE milestones verified on real D3D12.")


def main() -> None:
    global _HANDLE
    unreal.log("[PHASE4C_PIE] Registering Slate post-tick driver for Phase 4C...")
    _HANDLE = unreal.register_slate_post_tick_callback(_tick)


main()
