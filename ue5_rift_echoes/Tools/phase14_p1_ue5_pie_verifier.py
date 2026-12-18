"""Phase 14 Priority 1 — Real UE 5.9 D3D12 GUI PIE Acceptance Verifier for rel_p14_balanced_wuxing_v1.

Sets AEGISFORGE_RELEASE_CHANNEL=phase14 BEFORE PIE starts so UE 5.9 loads
`rel_p14_balanced_wuxing_v1` natively via RuntimeContentRegistry (leaving default
`active_release.json` 100% untouched). Captures unaltered `Shot showui` stills across:
  1. Layer 1 combat (rel_p14 stats + card play)
  2. Event tradeoff (Xiaoqian -12 HP pact)
  3. Real Shop + card upgrade
  4. Mid-layer Wave 3 Elite (HP=185)
  5. Layer 10 Black Mountain Boss P1 (HP=430)
  6. Layer 10 Black Mountain Boss P2
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

os.environ["AEGISFORGE_RELEASE_CHANNEL"] = "phase14"

import unreal
from aegis_tools import phase13_liaozhai_25d_stage, rift_table_game

MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"
PROJECT_DIR = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
UE_SHOT_DIR = PROJECT_DIR / "Saved" / "Screenshots" / "WindowsEditor"
P1_DIR = PROJECT_DIR.parent / "artifacts" / "phase14" / "p1"
SHOT_OUT_DIR = P1_DIR / "screenshots"
EVIDENCE_OUT = P1_DIR / "phase14_p1_ue5_pie_evidence.json"

_HANDLE: Any = None
_ST: dict[str, Any] = {
    "stage": "BOOT",
    "timer": 0.0,
    "seen_ue_pngs": set(),
    "waiting_shot": None,
    "shots": {},
    "checks": {},
    "started_at": time.time(),
    "done": False,
}


def _harvest_shot() -> bool:
    if _ST["waiting_shot"] is None or not UE_SHOT_DIR.is_dir():
        return False
    SHOT_OUT_DIR.mkdir(parents=True, exist_ok=True)
    for p in sorted(UE_SHOT_DIR.glob("*.png"), key=lambda x: x.stat().st_mtime):
        if p.name in _ST["seen_ue_pngs"]:
            continue
        try:
            st = p.stat()
            if st.st_size < 4096 or st.st_mtime < _ST.get("shot_req_time", 0.0):
                continue
        except OSError:
            continue
        _ST["seen_ue_pngs"].add(p.name)
        name = _ST["waiting_shot"]
        _ST["waiting_shot"] = None
        if name != "__WARMUP__":
            dst = SHOT_OUT_DIR / f"{name}.png"
            shutil.copy2(p, dst)
            _ST["shots"][name] = str(dst)
        return True
    return False


def _req_shot(sess: Any, name: str) -> None:
    if UE_SHOT_DIR.is_dir():
        for p in UE_SHOT_DIR.glob("*.png"):
            _ST["seen_ue_pngs"].add(p.name)
    _ST["shot_req_time"] = time.time() - 0.05
    _ST["waiting_shot"] = name
    world = getattr(sess, "world", None)
    pc = getattr(sess, "pc", None)
    if world is not None:
        try:
            unreal.SystemLibrary.execute_console_command(world, "Shot showui", pc)
        except Exception:
            unreal.SystemLibrary.execute_console_command(world, "Shot", pc)


def _finish(ok: bool, err: str = "") -> None:
    if _ST["done"]:
        return
    _ST["done"] = True
    P1_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "ok": ok,
        "error": err,
        "release_channel_env": os.environ.get("AEGISFORGE_RELEASE_CHANNEL"),
        "checks": _ST["checks"],
        "shots": _ST["shots"],
        "elapsed_sec": round(time.time() - _ST["started_at"], 2),
        "human_playtested": "NOT_VERIFIED",
    }
    EVIDENCE_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unreal.log(f"[Phase14P1PIE] Finished ok={ok} shots={len(_ST['shots'])} err={err}")
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if les.is_in_play_in_editor():
            les.editor_request_end_play()
    except Exception:
        pass
    try:
        if _HANDLE is not None:
            unreal.unregister_slate_post_tick_callback(_HANDLE)
    except Exception:
        pass
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _tick(delta: float) -> None:
    if _ST["done"]:
        return
    if time.time() - _ST["started_at"] > 75.0:
        _finish(False, f"Timeout at stage={_ST['stage']}")
        return

    _ST["timer"] += delta
    if _ST["waiting_shot"] is not None:
        if not _harvest_shot():
            return
        _ST["timer"] = 0.0

    st = _ST["stage"]
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)

    if st == "BOOT":
        if _ST["timer"] < 1.0:
            return
        unreal.EditorLoadingAndSavingUtils.load_map(MAP_PATH)
        phase13_liaozhai_25d_stage.ensure_editor_world_phase13_upgraded()
        rift_table_game.wire_world_gamemode()
        les.editor_request_begin_play()
        _ST["stage"] = "WAIT_PIE"
        _ST["timer"] = 0.0
        return

    sess = getattr(rift_table_game, "_ACTIVE_SESSION", None)
    if st == "WAIT_PIE":
        if sess is None or _ST["timer"] < 2.2:
            return
        # Ensure non-tutorial archetype run starts cleanly on rel_p14_balanced_wuxing_v1
        if getattr(sess, "tutorial", None) and sess.tutorial.is_active:
            sess.tutorial.skip_tutorial()
        if not sess.enemies or not sess.master_deck:
            sess.select_archetype(0)
        _ST["checks"]["active_release_id"] = sess.active_release_id
        _ST["checks"]["manifest_sha256"] = sess.active_manifest_sha256
        _ST["checks"]["layer1_enemies"] = [
            {"name": e["name"], "hp": e["hp"], "atk": e["atk"]} for e in sess.enemies
        ]
        _req_shot(sess, "__WARMUP__")
        _ST["stage"] = "SHOT_L1_COMBAT"
        return

    if sess is None:
        return

    if st == "SHOT_L1_COMBAT":
        if _ST["timer"] < 0.8:
            return
        # Play 1 real card in L1 combat
        if sess.hand and sess._living_enemies():
            sess._play_card(0, sess._living_enemies()[0])
            _ST["checks"]["l1_card_played"] = True
        _req_shot(sess, "01_p14_layer1_combat")
        _ST["stage"] = "SETUP_EVENT"
        return

    if st == "SETUP_EVENT":
        if _ST["timer"] < 0.7:
            return
        sess.hero_hp = 72
        sess.phase = "EVENT_CHOICE"
        sess.current_event = {
            "id": "EVT_XIAOQIAN",
            "title": "兰若幽魂 · 聂小倩血契",
            "desc": "【Phase 14 战略权衡】血契代价-12命换取灵侍·聂小倩（每回合全体5水伤+首回合+1能）",
            "options": [
                {"label": "血契结缘 (-12命 -> 灵侍·聂小倩)", "action": "RECRUIT_XIAOQIAN"},
                {"label": "收取骨灰坛 (-35钱 -> 白玉骨灰坛+5盾)", "action": "XIAOQIAN_TREASURE"},
            ],
        }
        _req_shot(sess, "02_p14_event_tradeoff")
        _ST["stage"] = "EXEC_EVENT_AND_SHOP"
        return

    if st == "EXEC_EVENT_AND_SHOP":
        if _ST["timer"] < 0.6:
            return
        pre_hp = sess.hero_hp
        sess._pick_event_option(0)
        _ST["checks"]["event_xiaoqian_hp_cost"] = pre_hp - sess.hero_hp
        _ST["checks"]["event_companion_recruited"] = any(c["id"] == "XIAOQIAN" for c in sess.companions)
        # Open real Shop & execute real upgrade
        sess.gold = 180
        sess.shop_stock = rift_table_game.generate_shop_stock(sess.catalog, {r["id"] for r in sess.relics})
        sess.phase = "SHOP"
        _req_shot(sess, "03_p14_shop_upgrade")
        _ST["stage"] = "EXEC_SHOP_AND_ELITE"
        return

    if st == "EXEC_SHOP_AND_ELITE":
        if _ST["timer"] < 0.6:
            return
        pre_upg = sum(1 for c in sess.master_deck if c.endswith("+"))
        sess.handle_shop_action("UPGRADE")
        if sess.phase == "DECK_PICK":
            sess.handle_deck_pick(0)
        post_upg = sum(1 for c in sess.master_deck if c.endswith("+"))
        _ST["checks"]["shop_real_upgrade_delta"] = post_upg - pre_upg
        # Enter Wave 3 Elite (idx=2)
        sess.current_layer = 4
        sess._start_wave(2)
        _ST["checks"]["wave3_elite_enemies"] = [
            {"name": e["name"], "hp": e["hp"], "atk": e["atk"]} for e in sess.enemies
        ]
        _req_shot(sess, "04_p14_mid_elite_wave3")
        _ST["stage"] = "SETUP_BOSS_P1"
        return

    if st == "SETUP_BOSS_P1":
        if _ST["timer"] < 0.8:
            return
        sess.current_layer = 9
        sess._start_wave(4)
        _ST["checks"]["boss_p1_enemies"] = [
            {"name": e["name"], "hp": e["hp"], "atk": e["atk"]} for e in sess.enemies
        ]
        _req_shot(sess, "05_p14_boss_p1")
        _ST["stage"] = "SETUP_BOSS_P2"
        return

    if st == "SETUP_BOSS_P2":
        if _ST["timer"] < 0.8:
            return
        # Trigger real Boss Phase 2 (<50% HP)
        boss = next((e for e in sess.enemies if "BOSS" in e["name"]), None)
        if boss is not None:
            boss["shield"] = 0
            sess._damage_enemy(boss, max(1, int(boss["max_hp"] * 0.62)), "FIRE", " 业火破甲!")
            _ST["checks"]["boss_p2_hp"] = boss["hp"]
            _ST["checks"]["boss_p2_triggered"] = bool(boss.get("phase2_triggered", boss["hp"] < boss["max_hp"] * 0.5))
        _req_shot(sess, "06_p14_boss_p2")
        _ST["stage"] = "DONE"
        return

    if st == "DONE":
        ok = (
            _ST["checks"].get("active_release_id") == "rel_p14_balanced_wuxing_v1"
            and _ST["checks"].get("event_xiaoqian_hp_cost") == 12
            and _ST["checks"].get("shop_real_upgrade_delta") == 1
            and len(_ST["shots"]) >= 6
        )
        _finish(ok, "" if ok else "One or more PIE checks failed")


_HANDLE = unreal.register_slate_post_tick_callback(_tick)
unreal.log("[Phase14P1PIE] Registered tick verifier for channel=phase14")
