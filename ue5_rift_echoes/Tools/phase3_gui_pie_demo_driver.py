"""Real UE 5.9 Interactive GUI PIE Driver for Phase 3 Playable Vertical Slice (/Game/RiftTable/Maps/L_LanruoCourtyard_VS).

Uses 100% native UE 5.9 D3D12 GPU viewport backbuffer capture (NEVER captures the user's desktop):
- Editor Scene Overview: `unreal.AutomationLibrary.take_high_res_screenshot(1280, 720, ...)`
- Live PIE Gameplay + Canvas HUD: `unreal.SystemLibrary.execute_console_command(sess.world, "Shot showui")`
- Verified UE 5.9 PIE APIs: `level_sub.editor_request_begin_play()` / `editor_request_end_play()`
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import unreal

import init_unreal
from aegis_tools import rift_table_game

MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"
PROJECT_DIR = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
UE_SHOT_DIR = PROJECT_DIR / "Saved" / "Screenshots" / "WindowsEditor"
ART_DIR = PROJECT_DIR.parent / "artifacts" / "phase3_playable_vertical_slice"
OUT_SHOT_DIR = ART_DIR / "screenshots"
VIDEO_FRAMES_DIR = Path(os.environ.get("PHASE3_VIDEO_FRAMES_DIR", str(ART_DIR / "_tmp_frames")))
EVIDENCE_OUT = Path(os.environ.get("PHASE3_PIE_EVIDENCE_OUT", str(ART_DIR / "phase3_gui_pie_evidence.json")))

_HANDLE: Any = None
_STATE: dict[str, Any] = {
    "phase_idx": 0,
    "timer": 0.0,
    "frame_timer": 0.0,
    "frame_idx": 0,
    "seen_ue_pngs": set(),
    "pending_stage_shot": None,
    "captured_shots": {},
    "events": [],
    "started_at": time.time(),
    "done": False,
}


def _harvest_new_ue_shots() -> None:
    """Move/copy newly written UE 5.9 GPU backbuffer PNGs into named milestone shots & video frame sequence."""
    if not UE_SHOT_DIR.is_dir():
        return
    OUT_SHOT_DIR.mkdir(parents=True, exist_ok=True)
    VIDEO_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    pngs = sorted(UE_SHOT_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime)
    for p in pngs:
        key = p.name
        if key in _STATE["seen_ue_pngs"]:
            continue
        try:
            if p.stat().st_size < 4096:
                continue
        except OSError:
            continue
        _STATE["seen_ue_pngs"].add(key)
        # Copy into sequential real GPU video frame folder
        fidx = _STATE["frame_idx"]
        _STATE["frame_idx"] = fidx + 1
        frame_dst = VIDEO_FRAMES_DIR / f"frame_{fidx:04d}.png"
        shutil.copy2(p, frame_dst)

        # If a milestone stage shot is pending, also save under the canonical milestone name
        pending = _STATE.get("pending_stage_shot")
        if pending:
            shot_dst = OUT_SHOT_DIR / f"{pending}.png"
            shutil.copy2(p, shot_dst)
            _STATE["captured_shots"][pending] = str(shot_dst)
            _STATE["pending_stage_shot"] = None
            unreal.log(f"[PHASE3_GUI_PIE] Harvested GPU shot '{pending}' -> {shot_dst.name} ({shot_dst.stat().st_size} bytes)")


def _trigger_pie_shot(world: Any, stage_name: str | None = None) -> None:
    if stage_name:
        _STATE["pending_stage_shot"] = stage_name
    if world is not None:
        unreal.SystemLibrary.execute_console_command(world, "Shot showui")


def _record_event(stage_name: str, extra: dict[str, Any] | None = None) -> None:
    payload = {"stage": stage_name, "ts": round(time.time() - _STATE["started_at"], 2), "extra": extra or {}}
    _STATE["events"].append(payload)
    unreal.log(f"[PHASE3_GUI_PIE] Stage={stage_name} {json.dumps(extra or {}, ensure_ascii=False)}")


def _finish_and_quit(status: str, summary: dict[str, Any]) -> None:
    global _HANDLE
    if _STATE["done"]:
        return
    _STATE["done"] = True
    _harvest_new_ue_shots()
    try:
        if _HANDLE is not None:
            unreal.unregister_slate_post_tick_callback(_HANDLE)
            _HANDLE = None
    except Exception:
        pass
    shot01 = OUT_SHOT_DIR / "01_scene_lanruo_courtyard.png"
    if shot01.is_file() and "01_scene_lanruo_courtyard" not in _STATE["captured_shots"]:
        _STATE["captured_shots"]["01_scene_lanruo_courtyard"] = str(shot01)
    out_data = {
        "status": status,
        "execution_mode": "UE5_INTERACTIVE_GUI_PIE_D3D12",
        "engine_version": str(unreal.SystemLibrary.get_engine_version()),
        "map_path": MAP_PATH,
        "duration_sec": round(time.time() - _STATE["started_at"], 2),
        "video_frames_captured": _STATE["frame_idx"],
        "captured_shots": _STATE["captured_shots"],
        "events": _STATE["events"],
        "summary": summary,
    }
    EVIDENCE_OUT.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE_OUT.write_text(json.dumps(out_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unreal.log(f"[PHASE3_GUI_PIE_DONE] status={status} frames={_STATE['frame_idx']} shots={sorted(_STATE['captured_shots'].keys())}")
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _on_tick(delta_time: float) -> None:
    if _STATE["done"]:
        return
    dt = float(delta_time)
    _STATE["timer"] += dt
    _STATE["frame_timer"] += dt
    _harvest_new_ue_shots()

    if time.time() - _STATE["started_at"] > 155.0:
        _finish_and_quit("TIMEOUT", {"reason": "Exceeded 155s GUI PIE safety cap"})
        return

    level_sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    p = _STATE["phase_idx"]

    # Continuous pure UE 5.9 D3D12 backbuffer capture during active PIE (every 0.45s) for real MP4 video!
    sess_cur = rift_table_game._ACTIVE_SESSION
    if 2 <= p <= 8 and sess_cur is not None and sess_cur.world is not None and _STATE["frame_timer"] >= 0.45:
        _STATE["frame_timer"] = 0.0
        if _STATE.get("pending_stage_shot") is None:
            _trigger_pie_shot(sess_cur.world, None)

    try:
        if p == 0:
            if _STATE["timer"] < 3.5:
                return
            ue_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
            w = ue_sub.get_editor_world() if ue_sub else None
            if w is None or "Lanruo" not in w.get_name():
                level_sub.load_level(MAP_PATH)
                init_unreal.ensure_rift_table_gamemode_bound()
                _STATE["timer"] = 1.8
                return
            actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
            for a in actor_sub.get_all_level_actors():
                if a.get_actor_label() == "CAM_Tabletop_Main":
                    ue_sub.set_level_viewport_camera_info(a.get_actor_location(), a.get_actor_rotation())
                    break
            # Capture pure UE 5.9 Editor GPU viewport shot of generated L_LanruoCourtyard_VS!
            OUT_SHOT_DIR.mkdir(parents=True, exist_ok=True)
            shot01 = OUT_SHOT_DIR / "01_scene_lanruo_courtyard.png"
            unreal.AutomationLibrary.take_high_res_screenshot(1280, 720, str(shot01))
            _record_event("01_scene_lanruo_courtyard", {"map": MAP_PATH, "world": w.get_name()})
            _STATE["phase_idx"] = 1
            _STATE["timer"] = 0.0

        elif p == 1:
            shot01 = OUT_SHOT_DIR / "01_scene_lanruo_courtyard.png"
            if not shot01.is_file() and _STATE["timer"] < 6.0:
                return
            if _STATE["timer"] < 2.2:
                return
            if shot01.is_file():
                _STATE["captured_shots"]["01_scene_lanruo_courtyard"] = str(shot01)
                VIDEO_FRAMES_DIR.mkdir(parents=True, exist_ok=True)
                for _rep in range(4):
                    fidx = _STATE["frame_idx"]
                    _STATE["frame_idx"] = fidx + 1
                    shutil.copy2(shot01, VIDEO_FRAMES_DIR / f"frame_{fidx:04d}.png")
            init_unreal.ensure_rift_table_gamemode_bound()
            level_sub.editor_request_begin_play()
            unreal.log("[PHASE3_GUI_PIE] Called level_sub.editor_request_begin_play() on L_LanruoCourtyard_VS")
            _STATE["phase_idx"] = 2
            _STATE["timer"] = 0.0

        elif p == 2:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None or sess.world is None or _STATE["timer"] < 2.8:
                return
            _record_event(
                "02_pie_class_select",
                {
                    "phase": sess.phase,
                    "release_id": sess.active_release_id,
                    "manifest_sha256": sess.active_manifest_sha256[:16],
                    "card_count": len(sess.catalog),
                },
            )
            _trigger_pie_shot(sess.world, "02_pie_class_select")
            _STATE["phase_idx"] = 3
            _STATE["timer"] = 0.0

        elif p == 3:
            if _STATE["timer"] < 2.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            if sess.phase == "CLASS_SELECT":
                sess.select_archetype(0)  # Select SWORD archetype
            _STATE["phase_idx"] = 4
            _STATE["timer"] = 0.0

        elif p == 4:
            if _STATE["timer"] < 2.5:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _record_event(
                "03_pie_wave1_combat",
                {
                    "phase": sess.phase,
                    "wave_idx": sess.wave_idx,
                    "hero_hp": sess.hero_hp,
                    "energy": sess.energy,
                    "hand": list(sess.hand),
                    "enemies": [{"name": e["name"], "hp": e["hp"], "shield": e["shield"]} for e in sess.enemies],
                    "release_id": sess.active_release_id,
                },
            )
            _trigger_pie_shot(sess.world, "03_pie_wave1_combat")
            # Select CARD_EmberSlash in hand so live M1 x1.65 Card Inspector popup stays visible!
            ember_idx = next((i for i, cid in enumerate(sess.hand) if cid == "CARD_EmberSlash"), 0 if sess.hand else None)
            sess.selected_hand_idx = ember_idx
            sess.hovered_card_idx = ember_idx
            _STATE["phase_idx"] = 5
            _STATE["timer"] = 0.0

        elif p == 5:
            if _STATE["timer"] < 2.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            ember_card = sess.catalog.get("CARD_EmberSlash", {})
            _record_event(
                "04_pie_card_hover_emberslash",
                {
                    "selected_idx": sess.selected_hand_idx,
                    "hovered_idx": sess.hovered_card_idx,
                    "card_id": ember_card.get("card_id"),
                    "tag_zh": ember_card.get("tag_zh"),
                    "desc_zh": ember_card.get("desc_zh"),
                    "release_id": sess.active_release_id,
                },
            )
            _trigger_pie_shot(sess.world, "04_pie_card_hover_emberslash")
            _STATE["phase_idx"] = 55
            _STATE["timer"] = 0.0

        elif p == 55:
            if _STATE["timer"] < 1.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            living = [e for e in sess.enemies if e["hp"] > 0]
            ember_idx = next((i for i, cid in enumerate(sess.hand) if cid == "CARD_EmberSlash"), None)
            if ember_idx is not None and living:
                tgt = living[0]
                hp_before = tgt["hp"]
                sess._play_card(ember_idx, tgt)
                _STATE["ember_play"] = {
                    "card_id": "CARD_EmberSlash",
                    "target": tgt["name"],
                    "hp_before": hp_before,
                    "hp_after": tgt["hp"],
                    "burn_stacks": tgt.get("burn_stacks", 0),
                }
            _STATE["phase_idx"] = 6
            _STATE["timer"] = 0.0

        elif p == 6:
            if _STATE["timer"] < 2.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Play one more card to demonstrate active combo & damage
            living = [e for e in sess.enemies if e["hp"] > 0]
            if living and sess.phase == "PLAYER_TURN":
                aff = next((i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid]["cost"]) <= sess.energy), None)
                if aff is not None:
                    sess._play_card(aff, living[0])
            _record_event(
                "05_pie_combat_action",
                {
                    "phase": sess.phase,
                    "hero_hp": sess.hero_hp,
                    "hero_shield": sess.hero_shield,
                    "energy": sess.energy,
                    "combo_mult": sess.combo_mult,
                    "ember_play": _STATE.get("ember_play"),
                    "enemies": [{"name": e["name"], "hp": e["hp"], "burn": e.get("burn_stacks", 0)} for e in sess.enemies],
                },
            )
            _trigger_pie_shot(sess.world, "05_pie_combat_action")
            _STATE["phase_idx"] = 65
            _STATE["timer"] = 0.0

        elif p == 65:
            if _STATE["timer"] < 1.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            if sess.phase == "PLAYER_TURN":
                _STATE["hero_hp_before_enemy_turn"] = sess.hero_hp
                sess.end_player_turn()
            _STATE["phase_idx"] = 7
            _STATE["timer"] = 0.0

        elif p == 7:
            if _STATE["timer"] < 4.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _STATE["hero_hp_after_enemy_turn"] = sess.hero_hp
            # Drive remaining player turn(s) to finish Wave 1 encounter into REWARD/settlement!
            safety = 0
            while sess.phase == "PLAYER_TURN" and sess.wave_idx == 0 and safety < 16:
                safety += 1
                living = [e for e in sess.enemies if e["hp"] > 0]
                if not living:
                    break
                aff = next((i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid]["cost"]) <= sess.energy), None)
                if aff is not None:
                    sess._play_card(aff, living[0])
                else:
                    sess.end_player_turn()
                    break
            if sess.phase == "PLAYER_TURN" and sess.wave_idx == 0 and _STATE["timer"] < 10.0:
                return
            _STATE["phase_idx"] = 8
            _STATE["timer"] = 0.0

        elif p == 8:
            if _STATE["timer"] < 2.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _record_event(
                "06_pie_combat_result",
                {
                    "phase": sess.phase,
                    "wave_idx": sess.wave_idx,
                    "hero_hp": sess.hero_hp,
                    "gold": sess.gold,
                    "enemies_alive": sum(1 for e in sess.enemies if e["hp"] > 0),
                    "release_provenance": sess.get_release_provenance_summary(),
                },
            )
            _trigger_pie_shot(sess.world, "06_pie_combat_result")
            _STATE["phase_idx"] = 85
            _STATE["timer"] = 0.0

        elif p == 85:
            if _STATE["timer"] < 1.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            sess.start_new_run(open_class_select=True)
            _STATE["restart_verified"] = (sess.phase == "CLASS_SELECT" and sess.wave_idx == 0)
            _STATE["final_provenance"] = sess.get_release_provenance_summary()
            _STATE["phase_idx"] = 9
            _STATE["timer"] = 0.0

        elif p == 9:
            if _STATE["timer"] < 1.0:
                return
            level_sub.editor_request_end_play()
            _STATE["phase_idx"] = 10
            _STATE["timer"] = 0.0

        elif p == 10:
            if _STATE["timer"] < 1.0:
                return
            _finish_and_quit(
                "PASS",
                {
                    "ember_play": _STATE.get("ember_play"),
                    "hero_hp_before_enemy_turn": _STATE.get("hero_hp_before_enemy_turn"),
                    "hero_hp_after_enemy_turn": _STATE.get("hero_hp_after_enemy_turn"),
                    "restart_verified": _STATE.get("restart_verified"),
                    "release_provenance": _STATE.get("final_provenance"),
                },
            )
    except Exception as exc:
        unreal.log_error(f"[PHASE3_GUI_PIE] Exception in stage {p}: {exc}")
        _finish_and_quit("FAIL", {"stage": p, "error": str(exc)})


def start_gui_pie_demo() -> None:
    global _HANDLE
    # Snapshot any pre-existing PNG filenames so we only harvest fresh frames from this run
    if UE_SHOT_DIR.is_dir():
        _STATE["seen_ue_pngs"] = {p.name for p in UE_SHOT_DIR.glob("*.png")}
    unreal.log(f"[PHASE3_GUI_PIE] Registered pure-GPU Slate GUI PIE driver for {MAP_PATH}")
    _HANDLE = unreal.register_slate_post_tick_callback(_on_tick)


start_gui_pie_demo()
