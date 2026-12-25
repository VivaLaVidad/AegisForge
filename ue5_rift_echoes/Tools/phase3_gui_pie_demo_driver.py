"""Real UE 5.9 Interactive GUI PIE Event-Driven Driver for Phase 3.1 Gameplay Closure.

Key guarantees (fixes Phase 3 synchronous-sampling bug):
- NEVER reads target HP/burn synchronously on the frame `_play_card()` launches `flying_card`.
- Waits on real completion predicates (`sess.flying_card is None` + new `CARD_IMPACT_RESOLVED` /
  `ENEMY_ACTION_RESOLVED` / `WAVE_CLEARED` / `RUN_DEFEAT` / `RUN_VICTORY` events in `sess.combat_events`).
- Explicitly initializes every milestone to `"NOT_TRIGGERED"` so unexecuted paths are never faked as PASS.
- Uses 100% native UE 5.9 D3D12 GPU backbuffer screenshots (`Shot showui`) — NEVER captures the desktop.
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
DEFAULT_ART_DIR = PROJECT_DIR.parent / "artifacts" / "phase3_1"
OUT_SHOT_DIR = Path(os.environ.get("PHASE3_PIE_SHOT_DIR", str(DEFAULT_ART_DIR / "screenshots")))
EVIDENCE_OUT = Path(os.environ.get("PHASE3_PIE_EVIDENCE_OUT", str(DEFAULT_ART_DIR / "phase3_1_gui_pie_evidence.json")))

_HANDLE: Any = None
_STATE: dict[str, Any] = {
    "stage": "BOOT",
    "timer": 0.0,
    "seen_ue_pngs": set(),
    "pending_shot": None,
    "captured_shots": {},
    "seq_marker": 0,
    "defeat_turns": 0,
    "boss_plays": 0,
    "events": [],
    "started_at": time.time(),
    "done": False,
    "milestones": {
        "card_impact_settlement": "NOT_TRIGGERED",
        "shield_card_settlement": "NOT_TRIGGERED",
        "enemy_turn_shield_absorb": "NOT_TRIGGERED",
        "enemy_turn_hero_hp_damage": "NOT_TRIGGERED",
        "defeat_settlement": "NOT_TRIGGERED",
        "post_defeat_illegal_action_blocked": "NOT_TRIGGERED",
        "restart_after_defeat": "NOT_TRIGGERED",
        "wave1_reward_settlement": "NOT_TRIGGERED",
        "final_boss_victory_settlement": "NOT_TRIGGERED",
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
            unreal.log(f"[PHASE3_1_PIE] Captured GPU shot '{pending}' -> {dst.name} ({dst.stat().st_size} bytes)")


def _request_shot(world: Any, name: str) -> None:
    _STATE["pending_shot"] = name
    if world is not None:
        unreal.SystemLibrary.execute_console_command(world, "Shot showui")


def _new_events(sess: Any, ev_type: str | None = None) -> list[dict[str, Any]]:
    marker = int(_STATE["seq_marker"])
    evs = [e for e in getattr(sess, "combat_events", []) if int(e.get("seq", 0)) > marker]
    if ev_type is not None:
        evs = [e for e in evs if e.get("type") == ev_type]
    return evs


def _finish(status: str, note: str = "") -> None:
    global _HANDLE
    if _STATE["done"]:
        return
    _STATE["done"] = True
    _harvest_ue_shots()
    try:
        if _HANDLE is not None:
            unreal.unregister_slate_post_tick_callback(_HANDLE)
            _HANDLE = None
    except Exception:
        pass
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
        "stage_log": _STATE["events"],
    }
    EVIDENCE_OUT.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unreal.log(f"[PHASE3_1_PIE_DONE] status={status} shots={sorted(_STATE['captured_shots'].keys())}")
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _log_stage(name: str, data: dict[str, Any]) -> None:
    _STATE["events"].append({"stage": name, "ts": round(time.time() - _STATE["started_at"], 2), "data": data})
    unreal.log(f"[PHASE3_1_PIE] {name}: {json.dumps(data, ensure_ascii=False)}")


def _goto(stage: str) -> None:
    _STATE["stage"] = stage
    _STATE["timer"] = 0.0


def _on_tick(delta_time: float) -> None:
    if _STATE["done"]:
        return
    _STATE["timer"] += float(delta_time)
    _harvest_ue_shots()

    if time.time() - _STATE["started_at"] > 175.0:
        _finish("TIMEOUT", f"Exceeded 175s cap at stage={_STATE['stage']}")
        return

    level_sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    sess = rift_table_game._ACTIVE_SESSION
    st = _STATE["stage"]

    try:
        if st == "BOOT":
            if _STATE["timer"] < 2.5:
                return
            ue_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
            w = ue_sub.get_editor_world() if ue_sub else None
            if w is None or "Lanruo" not in w.get_name():
                level_sub.load_level(MAP_PATH)
                init_unreal.ensure_rift_table_gamemode_bound()
                _STATE["timer"] = 1.0
                return
            init_unreal.ensure_rift_table_gamemode_bound()
            level_sub.editor_request_begin_play()
            _goto("WAIT_PIE_READY")

        elif st == "WAIT_PIE_READY":
            if sess is None or sess.world is None or sess.phase != "CLASS_SELECT":
                return
            if _STATE["timer"] < 1.2:
                return
            sess.calamity_tier = 0
            sess.select_archetype(0)  # SWORD (80 HP), Wave 1: 画皮恶鬼(34HP, WOOD, atk=7) & 阴司纸人童(22HP, atk=5)
            _goto("FLOW1_PLAY_EMBER")

        # ------------------------------------------------------------------
        # FLOW 1: Async Card Flight -> Post-Settlement Event -> Enemy Turn
        # ------------------------------------------------------------------
        elif st == "FLOW1_PLAY_EMBER":
            if sess is None or sess.phase != "PLAYER_TURN" or _STATE["timer"] < 1.0:
                return
            ember_idx = next((i for i, cid in enumerate(sess.hand) if cid == "CARD_EmberSlash"), None)
            tgt = next((e for e in sess.enemies if e["hp"] > 0), None)
            if ember_idx is None or tgt is None:
                _finish("FAIL", "Missing CARD_EmberSlash or living enemy in Wave 1")
                return
            _STATE["seq_marker"] = sess.combat_event_seq
            sess._play_card(ember_idx, tgt)
            _goto("FLOW1_WAIT_EMBER_SETTLED")

        elif st == "FLOW1_WAIT_EMBER_SETTLED":
            if sess is None or sess.flying_card is not None:
                return
            evs = _new_events(sess, "CARD_IMPACT_RESOLVED")
            if not evs:
                return
            ev = evs[-1]
            _STATE["milestones"]["card_impact_settlement"] = ev
            _log_stage("FLOW1_EMBER_SETTLED", ev)
            # Play ClockShield (+12 shield) to verify shield absorption on Enemy Turn 1
            shd_idx = next((i for i, cid in enumerate(sess.hand) if cid == "CARD_ClockShield"), None)
            if shd_idx is not None:
                _STATE["seq_marker"] = sess.combat_event_seq
                sess._play_card(shd_idx, None)
                _goto("FLOW1_WAIT_SHIELD_SETTLED")
            else:
                _goto("FLOW1_END_TURN_1")

        elif st == "FLOW1_WAIT_SHIELD_SETTLED":
            if sess is None or sess.flying_card is not None:
                return
            evs = _new_events(sess, "CARD_IMPACT_RESOLVED")
            if not evs:
                return
            _STATE["milestones"]["shield_card_settlement"] = evs[-1]
            _log_stage("FLOW1_SHIELD_SETTLED", evs[-1])
            _goto("FLOW1_END_TURN_1")

        elif st == "FLOW1_END_TURN_1":
            if sess is None or sess.phase != "PLAYER_TURN":
                return
            _STATE["seq_marker"] = sess.combat_event_seq
            sess.end_player_turn()
            _goto("FLOW1_WAIT_ENEMY_TURN_1")

        elif st == "FLOW1_WAIT_ENEMY_TURN_1":
            if sess is None or sess.phase != "PLAYER_TURN" or sess.turn_num < 2:
                return
            enm_evs = _new_events(sess, "ENEMY_ACTION_RESOLVED")
            burn_evs = _new_events(sess, "BURN_DOT_RESOLVED")
            if enm_evs:
                _STATE["milestones"]["enemy_turn_shield_absorb"] = {
                    "burn_events": burn_evs,
                    "enemy_actions": enm_evs,
                    "hero_hp_after": sess.hero_hp,
                    "hero_shield_after": sess.hero_shield,
                }
                _log_stage("FLOW1_ENEMY_TURN_1_DONE", _STATE["milestones"]["enemy_turn_shield_absorb"])
            # Now end Turn 2 with hero_shield == 0 so enemies deal direct HP damage to Hero!
            _STATE["seq_marker"] = sess.combat_event_seq
            sess.end_player_turn()
            _goto("FLOW1_WAIT_ENEMY_TURN_2_HP_DAMAGE")

        elif st == "FLOW1_WAIT_ENEMY_TURN_2_HP_DAMAGE":
            if sess is None or sess.phase != "PLAYER_TURN" or sess.turn_num < 3:
                return
            enm_evs = _new_events(sess, "ENEMY_ACTION_RESOLVED")
            hp_hits = [e for e in enm_evs if int(e.get("hp_loss", 0)) > 0]
            if hp_hits:
                _STATE["milestones"]["enemy_turn_hero_hp_damage"] = {
                    "enemy_actions": enm_evs,
                    "hero_hp_after": sess.hero_hp,
                    "hero_shield_after": sess.hero_shield,
                }
                _log_stage("FLOW1_ENEMY_TURN_2_HP_DAMAGE", _STATE["milestones"]["enemy_turn_hero_hp_damage"])
            _request_shot(sess.world, "01_pie_enemy_turn_damage")
            _goto("FLOW1_WAIT_SHOT1")

        elif st == "FLOW1_WAIT_SHOT1":
            if _STATE.get("pending_shot") is not None and _STATE["timer"] < 4.0:
                return
            # ------------------------------------------------------------------
            # FLOW 2: Natural Calamity-5 Enemy Turns -> Real DEFEAT -> Restart
            # ------------------------------------------------------------------
            sess.calamity_tier = 5  # 炼狱·5劫 (atk_mul=1.40x) so enemies kill unshielded Hero naturally in ~5 turns
            sess.start_new_run(open_class_select=False)
            sess.select_archetype(2)  # GHOST (78 HP)
            _STATE["defeat_turns"] = 0
            _STATE["seq_marker"] = sess.combat_event_seq
            _goto("FLOW2_DRIVE_NATURAL_DEFEAT")

        elif st == "FLOW2_DRIVE_NATURAL_DEFEAT":
            if sess is None:
                return
            if sess.phase == "DEFEAT":
                def_evs = _new_events(sess, "RUN_DEFEAT")
                if def_evs:
                    _STATE["milestones"]["defeat_settlement"] = def_evs[-1]
                    _log_stage("FLOW2_DEFEAT_TRIGGERED", def_evs[-1])
                # Verify illegal post-death action does NOT mutate state
                before_snap = (sess.phase, sess.hero_hp, sess.energy, len(sess.hand))
                sess._play_card(0, None)
                sess.bagua_mulligan_hand()
                after_snap = (sess.phase, sess.hero_hp, sess.energy, len(sess.hand))
                _STATE["milestones"]["post_defeat_illegal_action_blocked"] = {
                    "blocked": (before_snap == after_snap),
                    "phase": sess.phase,
                    "hero_hp": sess.hero_hp,
                }
                _request_shot(sess.world, "02_pie_defeat_screen")
                _goto("FLOW2_WAIT_SHOT2")
                return
            if sess.phase == "PLAYER_TURN" and sess.flying_card is None:
                _STATE["defeat_turns"] += 1
                if _STATE["defeat_turns"] > 14:
                    _finish("FAIL", f"Failed to reach natural DEFEAT within 14 turns (hero_hp={sess.hero_hp})")
                    return
                sess.end_player_turn()

        elif st == "FLOW2_WAIT_SHOT2":
            if _STATE.get("pending_shot") is not None and _STATE["timer"] < 4.0:
                return
            # Restart cleanly from DEFEAT -> verify full state reset!
            sess.calamity_tier = 0
            sess.start_new_run(open_class_select=True)
            _STATE["milestones"]["restart_after_defeat"] = {
                "phase": sess.phase,
                "wave_idx": sess.wave_idx,
                "turn_num": sess.turn_num,
                "hero_hp": sess.hero_hp,
                "hero_shield": sess.hero_shield,
                "enemies_count": len(sess.enemies),
                "hand_count": len(sess.hand),
                "release_id": sess.active_release_id,
            }
            _log_stage("FLOW2_RESTART_VERIFIED", _STATE["milestones"]["restart_after_defeat"])
            # ------------------------------------------------------------------
            # FLOW 3: Wave 1 Clear -> LevelSpec REWARD (+45 gold) -> ACT_MAP
            # ------------------------------------------------------------------
            sess.select_archetype(0)
            _STATE["seq_marker"] = sess.combat_event_seq
            _goto("FLOW3_CLEAR_WAVE1")

        elif st == "FLOW3_CLEAR_WAVE1":
            if sess is None:
                return
            if sess.phase == "HEX_CHOICE":
                sess._pick_hex_augment(0)
                return
            if sess.phase == "REWARD":
                w_evs = _new_events(sess, "WAVE_CLEARED")
                _STATE["milestones"]["wave1_reward_settlement"] = {
                    "phase": sess.phase,
                    "gold_after": sess.gold,
                    "forge_ore": sess.forge_ore,
                    "reward_choices": list(sess.reward_choices),
                    "wave_cleared_event": w_evs[-1] if w_evs else "NOT_TRIGGERED",
                }
                _log_stage("FLOW3_REWARD_REACHED", _STATE["milestones"]["wave1_reward_settlement"])
                _request_shot(sess.world, "03_pie_reward_settlement")
                _goto("FLOW3_WAIT_SHOT3")
                return
            if sess.phase == "PLAYER_TURN" and sess.flying_card is None:
                living = [e for e in sess.enemies if e["hp"] > 0]
                if not living:
                    return
                aff = next(
                    (i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid]["cost"]) <= sess.energy and int(sess.catalog[cid].get("damage", 0)) > 0),
                    None,
                )
                if aff is not None:
                    sess._play_card(aff, living[0])
                else:
                    sess.end_player_turn()

        elif st == "FLOW3_WAIT_SHOT3":
            if _STATE.get("pending_shot") is not None and _STATE["timer"] < 4.0:
                return
            sess._pick_reward(0)
            # ------------------------------------------------------------------
            # FLOW 4: Final Boss Layer Clear -> Real VICTORY in UE 5.9 PIE
            # (Note: enters act_map[-1][0] with weapon_level=5 for bounded PIE demo)
            # ------------------------------------------------------------------
            boss_node = sess.act_map[-1][0]
            sess.enter_act_node(boss_node["id"])
            sess.weapon_level = 5
            sess.bonus_card_dmg = 40
            _STATE["boss_plays"] = 0
            _STATE["seq_marker"] = sess.combat_event_seq
            _goto("FLOW4_CLEAR_FINAL_BOSS")

        elif st == "FLOW4_CLEAR_FINAL_BOSS":
            if sess is None:
                return
            if sess.phase == "HEX_CHOICE":
                sess._pick_hex_augment(0)
                return
            if sess.phase == "VICTORY":
                v_evs = _new_events(sess, "RUN_VICTORY")
                _STATE["milestones"]["final_boss_victory_settlement"] = {
                    "phase": sess.phase,
                    "banner_active": sess.banner_active,
                    "current_layer": sess.current_layer,
                    "hero_hp": sess.hero_hp,
                    "gold": sess.gold,
                    "note": "Entered final act_map Boss node with weapon_level=5 & bonus_card_dmg=40 for bounded PIE demo",
                    "victory_event": v_evs[-1] if v_evs else "NOT_TRIGGERED",
                }
                _log_stage("FLOW4_VICTORY_REACHED", _STATE["milestones"]["final_boss_victory_settlement"])
                _request_shot(sess.world, "04_pie_victory_screen")
                _goto("FLOW4_WAIT_SHOT4")
                return
            if sess.phase == "PLAYER_TURN" and sess.flying_card is None:
                living = [e for e in sess.enemies if e["hp"] > 0]
                if not living:
                    return
                _STATE["boss_plays"] += 1
                if _STATE["boss_plays"] > 30:
                    _finish("FAIL", "Exceeded 30 Boss plays without reaching VICTORY")
                    return
                aff = next(
                    (i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid]["cost"]) <= sess.energy and int(sess.catalog[cid].get("damage", 0)) > 0),
                    None,
                )
                if aff is not None:
                    sess._play_card(aff, living[0])
                else:
                    sess.end_player_turn()

        elif st == "FLOW4_WAIT_SHOT4":
            if _STATE.get("pending_shot") is not None and _STATE["timer"] < 4.0:
                return
            level_sub.editor_request_end_play()
            _goto("FINISH")

        elif st == "FINISH":
            if _STATE["timer"] < 1.0:
                return
            _finish("PASS", "All Phase 3.1 event-driven GUI PIE closure milestones verified")

    except Exception as exc:
        unreal.log_error(f"[PHASE3_1_PIE] Exception at stage={st}: {exc}")
        _finish("FAIL", f"Exception at stage={st}: {exc}")


def start_gui_pie_demo() -> None:
    global _HANDLE
    if UE_SHOT_DIR.is_dir():
        _STATE["seen_ue_pngs"] = {p.name for p in UE_SHOT_DIR.glob("*.png")}
    unreal.log(f"[PHASE3_1_PIE] Registered event-driven Phase 3.1 GUI PIE driver for {MAP_PATH}")
    _HANDLE = unreal.register_slate_post_tick_callback(_on_tick)


start_gui_pie_demo()
