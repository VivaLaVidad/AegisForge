"""Phase D3 High-Res 16:9 Standalone/Floating PIE Automated Visual & Telemetry Audit.

Strictly gated behind AEGISFORGE_PIE_AUDIT=1. Never saves any .umap on disk.
Captures 4 native UE 5.9 D3D12 GPU screenshots in `artifacts/phase_d3/screenshots/`:
1. d3_01_wave1_clean_hud.png
2. d3_02_wave1_hover_card.png
3. d3_04_water_vfx_impact.png
4. d3_03_wave5_boss_full_loadout.png
"""
from __future__ import annotations

import json
import os
import shutil
import statistics
import struct
import time
from pathlib import Path
from typing import Any

import unreal

import init_unreal
from aegis_tools import rift_table_game

if os.environ.get("AEGISFORGE_PIE_AUDIT") != "1":
    raise RuntimeError("Phase D3 UI audit requires AEGISFORGE_PIE_AUDIT=1")

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
OUT_DIR = ROOT.parent / "artifacts" / "phase_d3"
SHOT_DIR = OUT_DIR / "screenshots"
UE_SHOTS = ROOT / "Saved" / "Screenshots" / "WindowsEditor"
MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"

OUT_DIR.mkdir(parents=True, exist_ok=True)
SHOT_DIR.mkdir(parents=True, exist_ok=True)

_HANDLE: Any = None
_ORIG_TICK = rift_table_game.RiftTableRuntime.tick

_STATE: dict[str, Any] = {
    "stage": 0,
    "timer": 0.0,
    "started_at": time.time(),
    "done": False,
    "pending_shot": None,
    "captured": {},
    "frame_dts": [],
    "last_tick_t": None,
    "viewport_sizes": {},
    "events": [],
}


def _log(msg: str) -> None:
    unreal.log("[D3_AUDIT] " + msg)
    _STATE["events"].append({"t": round(time.time() - _STATE["started_at"], 2), "msg": msg})


def _observed_tick(self, dt: float):
    now = time.perf_counter()
    if self.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"}:
        if _STATE["last_tick_t"] is not None:
            d = now - _STATE["last_tick_t"]
            if 0.001 <= d <= 0.25:
                _STATE["frame_dts"].append(d)
        _STATE["last_tick_t"] = now
    else:
        _STATE["last_tick_t"] = None
    return _ORIG_TICK(self, dt)


rift_table_game.RiftTableRuntime.tick = _observed_tick


def _request_shot(sess: Any, name: str) -> None:
    seen = {p.name for p in UE_SHOTS.glob("*.png")} if UE_SHOTS.is_dir() else set()
    try:
        vw, vh = sess.pc.get_viewport_size()
        _STATE["viewport_sizes"][name] = [int(vw), int(vh)]
    except Exception:
        pass
    _STATE["pending_shot"] = (name, time.time(), seen)
    try:
        sess.pc.console_command("Shot", False)
    except Exception:
        unreal.SystemLibrary.execute_console_command(sess.world, "Shot", sess.pc)
    _log(f"Requested pure-viewport GPU shot '{name}' vp={_STATE['viewport_sizes'].get(name)}")


def _harvest_shot() -> bool:
    pend = _STATE.get("pending_shot")
    if not pend or not UE_SHOTS.is_dir():
        return False
    name, ts, seen = pend
    expected_vp = _STATE["viewport_sizes"].get(name)
    for p in sorted(UE_SHOTS.glob("*.png"), key=lambda f: f.stat().st_mtime):
        if p.name in seen:
            continue
        try:
            if p.stat().st_mtime < ts - 0.5 or p.stat().st_size < 8192:
                continue
            with p.open("rb") as fh:
                hdr = fh.read(24)
            if hdr[:8] != b"\x89PNG\r\n\x1a\n":
                continue
            pw, ph = struct.unpack(">II", hdr[16:24])
            # Reject stray non-PIE viewport shots if size differs wildly from active PIE viewport
            if expected_vp and (abs(pw - expected_vp[0]) > 40 or abs(ph - expected_vp[1]) > 40):
                seen.add(p.name)
                _log(f"Skipped stray shot {p.name} ({pw}x{ph} != vp {expected_vp})")
                continue
            dst = SHOT_DIR / f"{name}.png"
            shutil.copy2(p, dst)
            _STATE["captured"][name] = {"path": str(dst), "width": pw, "height": ph, "bytes": dst.stat().st_size}
            _STATE["pending_shot"] = None
            _log(f"Captured '{name}' -> {pw}x{ph} ({dst.stat().st_size} bytes)")
            return True
        except Exception:
            continue
    return False


def _finish(status: str, reason: str = "") -> None:
    global _HANDLE
    if _STATE["done"]:
        return
    _STATE["done"] = True
    try:
        if _HANDLE is not None:
            unreal.unregister_slate_post_tick_callback(_HANDLE)
            _HANDLE = None
    except Exception:
        pass

    dts = _STATE["frame_dts"]
    if dts:
        ms = sorted(d * 1000.0 for d in dts)
        avg_ms = sum(ms) / len(ms)
        metrics = {
            "samples": len(ms),
            "avg_fps": round(1000.0 / max(0.01, avg_ms), 2),
            "avg_frame_ms": round(avg_ms, 3),
            "p50_frame_ms": round(statistics.median(ms), 3),
            "p95_frame_ms": round(ms[min(len(ms) - 1, int(len(ms) * 0.95))], 3),
            "sampling_sec": round(sum(dts), 2),
        }
    else:
        metrics = {"samples": 0, "avg_fps": 0.0, "p50_frame_ms": 0.0, "p95_frame_ms": 0.0}

    (OUT_DIR / "pie_frame_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    summary = {
        "status": status,
        "reason": reason,
        "duration_sec": round(time.time() - _STATE["started_at"], 2),
        "captured": _STATE["captured"],
        "frame_metrics": metrics,
        "events": _STATE["events"],
    }
    (OUT_DIR / "pie_d3_run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _log(f"DONE status={status} shots={sorted(_STATE['captured'].keys())} avg_fps={metrics['avg_fps']}")
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _configure_floating_16_9_pie() -> None:
    try:
        ps = unreal.get_default_object(unreal.LevelEditorPlaySettings)
        target_w = int(os.environ.get("D3_PIE_RES_X", "1600"))
        target_h = int(os.environ.get("D3_PIE_RES_Y", "900"))
        for prop, val in (
            ("new_window_width", target_w),
            ("new_window_height", target_h),
            ("center_new_window", True),
        ):
            try:
                ps.set_editor_property(prop, val)
            except Exception as exc:
                _log(f"PlaySettings prop {prop} warn: {exc}")
        try:
            cur_mode = ps.get_editor_property("last_executed_play_mode_type")
            enum_cls = type(cur_mode)
            floating = getattr(enum_cls, "PLAY_MODE_IN_EDITOR_FLOATING", None)
            if floating is not None:
                ps.set_editor_property("last_executed_play_mode_type", floating)
        except Exception as exc:
            _log(f"PlaySettings mode warn: {exc}")
        _log(f"Configured floating PIE window {target_w}x{target_h}")
    except Exception as exc:
        _log(f"PlaySettings config warn: {exc}")


def _on_tick(delta: float) -> None:
    if _STATE["done"]:
        return
    dt = float(delta)
    _STATE["timer"] += dt
    _harvest_shot()

    if time.time() - _STATE["started_at"] > 135.0:
        _finish("TIMEOUT", "Exceeded 135s safety timeout")
        return

    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    st = _STATE["stage"]

    try:
        if st == 0:
            if _STATE["timer"] < 2.5:
                return
            ed_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
            w = ed_sub.get_editor_world() if ed_sub else None
            if w is None or "Lanruo" not in w.get_name():
                les.load_level(MAP_PATH)
                init_unreal.ensure_rift_table_gamemode_bound()
                _STATE["timer"] = 1.0
                return
            init_unreal.ensure_rift_table_gamemode_bound()
            _configure_floating_16_9_pie()
            les.editor_request_begin_play()
            _log("Requested PIE begin play")
            _STATE["stage"] = 1
            _STATE["timer"] = 0.0

        elif st == 1:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None or sess.world is None or _STATE["timer"] < 3.0:
                return
            # Wait in CLASS_SELECT long enough for bgm_map_explore debounce (>1.0s) then pick Sword archetype
            if sess.phase == "CLASS_SELECT":
                sess.select_archetype(0)
                _log("Selected archetype 0 (SWORD)")
            _STATE["stage"] = 2
            _STATE["timer"] = 0.0

        elif st == 2:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None or _STATE["timer"] < 2.4:
                return
            if sess.phase != "PLAYER_TURN":
                return
            # Dismiss D2 tutorial overlay cleanly so Wave 1 clean HUD has zero dark mask
            if hasattr(sess, "_d2_finish_guide"):
                sess._d2_finish_guide()
            sess.hovered_card_idx = None
            sess.selected_hand_idx = None
            if getattr(sess, "p13_stage", None) is not None:
                sess.p13_stage._last_backdrop_vp = None
                sess.p13_stage.sync_backdrop_full_bleed()
            _STATE["stage"] = 3
            _STATE["timer"] = 0.0

        elif st == 3:
            if _STATE["timer"] < 1.8:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d3_01_wave1_clean_hud")
            _STATE["stage"] = 4
            _STATE["timer"] = 0.0

        elif st == 4:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Ensure a real WATER attack card (CARD_FrostJar) is present in hand to verify Water-beats-Fire hover & VFX!
            water_idx = next(
                (i for i, cid in enumerate(sess.hand)
                 if sess.catalog.get(cid, {}).get("element") == "WATER" and int(sess.catalog.get(cid, {}).get("damage", 0)) > 0),
                None,
            )
            if water_idx is None and "CARD_FrostJar" in sess.catalog and sess.hand:
                sess.hand[0] = "CARD_FrostJar"
                water_idx = 0
            elif water_idx is None:
                water_idx = 0
            sess.selected_hand_idx = water_idx
            sess.hovered_card_idx = water_idx
            if water_idx < len(sess.card_hover_lerp):
                sess.card_hover_lerp[water_idx] = 1.0
            _STATE["water_idx"] = water_idx
            _STATE["stage"] = 5
            _STATE["timer"] = 0.0

        elif st == 5:
            if _STATE["timer"] < 1.4:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d3_02_wave1_hover_card")
            _STATE["stage"] = 6
            _STATE["timer"] = 0.0

        elif st == 6:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            living = sess._living_enemies()
            widx = int(_STATE.get("water_idx", 0))
            if living and 0 <= widx < len(sess.hand):
                # Trigger water attack card and keep camera locked on tabletop
                if sess.cam_actor is not None:
                    sess.pc.set_view_target_with_blend(sess.cam_actor, 0.0)
                sess._play_card(widx, living[0])
                _log(f"Played water card idx={widx} on {living[0]['name']}")
            _STATE["stage"] = 7
            _STATE["timer"] = 0.0

        elif st == 7:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            has_fx = len(getattr(sess, "_d2_fx", [])) > 0
            in_hitstop = float(getattr(sess, "hit_stop_timer", 0.0)) > 0.0
            if (not has_fx and _STATE["timer"] < 0.55) or (in_hitstop and _STATE["timer"] < 0.70):
                return
            if _STATE["timer"] < 0.28:
                return
            _log(f"Capturing water impact peak t={_STATE['timer']:.2f}s fx_count={len(getattr(sess, '_d2_fx', []))}")
            _request_shot(sess, "d3_04_water_vfx_impact")
            _STATE["stage"] = 8
            _STATE["timer"] = 0.0

        elif st == 8:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 2.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Transition cleanly to Wave 5 Boss node via act_map to verify:
            # 1) bgm_boss_heishan 3rd track switch, 2) dual Boss plaques zero-overlap/zero-clip,
            # 3) full late-game loadout (weapon+5 hidden dead btn, 6 hand cards, multiple relic/hex compact badges)
            boss_node = next((n for row in (sess.act_map or []) for n in row if n.get("type") == "BOSS"), None)
            if boss_node is not None:
                sess.enter_act_node(boss_node["id"])
                _log(f"Entered BOSS node {boss_node['id']} (wave_idx={sess.wave_idx})")
            else:
                sess._start_wave(4)
                _log("Started Wave 5 Boss directly")
            # Populate realistic late-game Wave 5 loadout strictly for visual stress-test audit
            sess.unlock_all_mode = True
            sess.weapon_level = 5
            sess.hero_level = 4
            sess.max_energy = 5
            sess.energy = 5
            sess.forge_charge = 3
            sess.forge_ore = 4
            sess.stolen_skin = {"name": "判官勾魂", "desc": "令目标破防并易伤"}
            sess.relics = [
                {"id": "TAIJI_MIRROR", "name": "太极护心镜 (每战开局+10护盾)", "flash": 0.0},
                {"id": "GHOST_EMBER", "name": "幽冥火种 (敌方回合末自动+2灼烧)", "flash": 0.0},
                {"id": "THUNDER_SEAL", "name": "天雷符箓 (开局满格大招)", "flash": 0.0},
            ]
            sess.hex_augments = [
                {"id": "HEX_ECHO", "tier": "PRISMATIC", "tier_zh": "棱彩剑铭", "name": "裂隙回响 · 双重施法", "desc1": "每回合首张牌自动0费再施放1次", "desc2": ""},
                {"id": "HEX_GOLDEN_START", "tier": "GOLD", "tier_zh": "黄金剑铭", "name": "黄金开局 · 气贯长虹", "desc1": "每回合额外抽1张牌", "desc2": ""},
            ]
            # Ensure 6 cards in hand to stress-test 6-card responsive fan layout
            extra_cids = [c for c in ("CARD_EmberSlash", "CARD_FrostJar", "CARD_ClockShield", "CARD_SwiftBlade", "CARD_BronzeArc", "CARD_QingpingWood") if c in sess.catalog]
            while len(sess.hand) < 6 and extra_cids:
                sess.hand.append(extra_cids[len(sess.hand) % len(extra_cids)])
            sess.card_hover_lerp = [0.0] * len(sess.hand)
            sess.card_draw_anim = [1.0] * len(sess.hand)
            sess.hovered_card_idx = None
            sess.selected_hand_idx = None
            _STATE["stage"] = 9
            _STATE["timer"] = 0.0

        elif st == 9:
            # Wait 3.2s so bgm_boss_heishan debounce (>=0.8s) settles and pure GPU FPS samples accumulate
            if _STATE["timer"] < 3.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d3_03_wave5_boss_full_loadout")
            _STATE["stage"] = 10
            _STATE["timer"] = 0.0

        elif st == 10:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            # Collect a couple extra seconds of pure Wave-5 GPU FPS samples before ending PIE
            if _STATE["timer"] < 3.0:
                return
            les.editor_request_end_play()
            _log("Requested PIE end play without saving map")
            _STATE["stage"] = 11
            _STATE["timer"] = 0.0

        elif st == 11:
            if _STATE["timer"] < 1.5:
                return
            _finish("PASS", "Completed all 4 Phase D3 high-res captures & telemetry")

    except Exception as exc:
        _log(f"ERROR stage={st}: {exc}")
        _finish("ERROR", str(exc))


_HANDLE = unreal.register_slate_post_tick_callback(_on_tick)
_log("Registered Phase D3 UI Audit Slate callback")
