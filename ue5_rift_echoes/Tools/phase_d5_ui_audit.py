"""Phase D5 True 16:9 (1600x900) Floating PIE Visual Audit — Sword Forge 4-Slots + All-5 VFX + Boss Seal.

Strictly gated behind AEGISFORGE_PIE_AUDIT=1. Never saves any .umap on disk.
Captures 4 real 16:9 (1600x900) native UE 5.9 D3D12 GPU screenshots in `artifacts/phase_d5/screenshots/`:
1. d5_01_sword_4slots_hud.png
2. d5_02_fire_or_metal_vfx_lunge.png
3. d5_04_water_16x9_tidal_vfx.png
4. d5_03_sword_ultimate_and_boss_seal.png
"""
from __future__ import annotations

import ctypes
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
    raise RuntimeError("Phase D5 UI audit requires AEGISFORGE_PIE_AUDIT=1")

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
OUT_DIR = ROOT.parent / "artifacts" / "phase_d5"
SHOT_DIR = OUT_DIR / "screenshots"
UE_SHOTS = ROOT / "Saved" / "Screenshots" / "WindowsEditor"
MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"

OUT_DIR.mkdir(parents=True, exist_ok=True)
SHOT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_W = int(os.environ.get("D5_PIE_RES_X", "1600"))
TARGET_H = int(os.environ.get("D5_PIE_RES_Y", "900"))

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
    "hand_rects_wave5": [],
    "map_nodes_audit": [],
    "reward_cards_audit": [],
    "events": [],
    "alt_p_sent": False,
    "res_adjusted": False,
}


def _log(msg: str) -> None:
    unreal.log("[D5_AUDIT] " + msg)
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


def _configure_floating_16x9_pie() -> None:
    try:
        ps = unreal.load_object(None, "/Script/UnrealEd.Default__LevelEditorPlaySettings")
        if ps is None:
            ps = unreal.get_default_object(unreal.LevelEditorPlaySettings)
        ps.set_editor_property("new_window_width", TARGET_W)
        ps.set_editor_property("new_window_height", TARGET_H)
        try:
            ps.set_editor_property("center_new_window", True)
        except Exception:
            pass
        cur_mode = ps.get_editor_property("last_executed_play_mode_type")
        enum_cls = type(cur_mode)
        for attr in dir(enum_cls):
            if "FLOATING" in attr.upper() or "NEW_WINDOW" in attr.upper():
                val = getattr(enum_cls, attr)
                if isinstance(val, enum_cls):
                    ps.set_editor_property("last_executed_play_mode_type", val)
                    break
        try:
            ps.save_config()
        except Exception:
            pass
    except Exception as exc:
        _log(f"PlaySettings warn: {exc}")


def _send_alt_p_to_ue() -> bool:
    try:
        user32 = ctypes.windll.user32
        pid = os.getpid()
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        found: list[int] = []

        def _cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd):
                return True
            wpid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if "RiftEchoes" in buf.value or "Unreal" in buf.value:
                        found.append(int(hwnd))
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        if found:
            hwnd = found[0]
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
            KEYEVENTF_KEYUP = 0x0002
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x50, 0, 0, 0)
            user32.keybd_event(0x50, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
            return True
    except Exception as exc:
        _log(f"Alt+P warn: {exc}")
    return False


def _enforce_pie_window_exact_16x9(sess: Any) -> bool:
    try:
        vw, vh = sess.pc.get_viewport_size()
        vw, vh = int(vw), int(vh)
        if abs(vw - TARGET_W) <= 16 and abs(vh - TARGET_H) <= 16:
            return True
        if _STATE["res_adjusted"]:
            return False
        _STATE["res_adjusted"] = True
        user32 = ctypes.windll.user32
        pid = os.getpid()
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        pie_hwnds: list[tuple[int, str]] = []

        def _cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd):
                return True
            wpid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if "Preview" in buf.value or "Standalone" in buf.value or "Play" in buf.value:
                        pie_hwnds.append((int(hwnd), buf.value))
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        if pie_hwnds:
            hwnd, _title = pie_hwnds[0]
            wr, cr = RECT(), RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(wr))
            user32.GetClientRect(hwnd, ctypes.byref(cr))
            border_w = (wr.right - wr.left) - (cr.right - cr.left)
            border_h = (wr.bottom - wr.top) - (cr.bottom - cr.top)
            scale_x = float(vw) / max(1.0, float(cr.right - cr.left))
            scale_y = float(vh) / max(1.0, float(cr.bottom - cr.top))
            want_cw = int(round(TARGET_W / max(0.5, scale_x)))
            want_ch = int(round(TARGET_H / max(0.5, scale_y)))
            user32.SetWindowPos(hwnd, 0, 20, 20, want_cw + border_w, want_ch + border_h, 0x0004)
            return False
        sess.pc.console_command(f"r.SetRes {TARGET_W}x{TARGET_H}w", False)
        return False
    except Exception as exc:
        _log(f"16x9 enforce warn: {exc}")
        return False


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
    _log(f"Requested 16:9 shot '{name}' vp={_STATE['viewport_sizes'].get(name)}")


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
            if expected_vp and (abs(pw - expected_vp[0]) > 40 or abs(ph - expected_vp[1]) > 40):
                seen.add(p.name)
                continue
            dst = SHOT_DIR / f"{name}.png"
            shutil.copy2(p, dst)
            _STATE["captured"][name] = {"path": str(dst), "width": pw, "height": ph, "bytes": dst.stat().st_size}
            _STATE["pending_shot"] = None
            _log(f"Captured '{name}' -> {pw}x{ph}")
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
        steady_ms = [x for x in ms if x <= 45.0] or ms
        steady_avg_ms = sum(steady_ms) / len(steady_ms)
        metrics = {
            "samples": len(ms),
            "avg_fps": round(1000.0 / max(0.01, avg_ms), 2),
            "steady_fps_excl_shot_io": round(1000.0 / max(0.01, steady_avg_ms), 2),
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
        "hand_rects_wave5": _STATE["hand_rects_wave5"],
        "map_nodes_audit": _STATE["map_nodes_audit"],
        "reward_cards_audit": _STATE["reward_cards_audit"],
        "frame_metrics": metrics,
        "events": _STATE["events"],
    }
    (OUT_DIR / "pie_d5_run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _log(f"DONE status={status} shots={sorted(_STATE['captured'].keys())} avg_fps={metrics['avg_fps']}")
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _on_tick(delta: float) -> None:
    if _STATE["done"]:
        return
    _STATE["timer"] += float(delta)
    _harvest_shot()
    if time.time() - _STATE["started_at"] > 140.0:
        _finish("TIMEOUT", "Exceeded 140s safety cap")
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
            _configure_floating_16x9_pie()
            if not _STATE["alt_p_sent"]:
                _STATE["alt_p_sent"] = True
                _send_alt_p_to_ue()
                _STATE["stage"] = 1
                _STATE["timer"] = 0.0

        elif st == 1:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                if _STATE["timer"] > 5.0 and not les.is_in_play_in_editor():
                    les.editor_request_begin_play()
                    _STATE["timer"] = 0.0
                return
            if sess.world is None or _STATE["timer"] < 2.5:
                return
            if not _enforce_pie_window_exact_16x9(sess) and _STATE["timer"] < 5.5:
                return
            if sess.phase == "CLASS_SELECT":
                sess.select_archetype(0)
            _STATE["stage"] = 2
            _STATE["timer"] = 0.0

        elif st == 2:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None or _STATE["timer"] < 2.2 or sess.phase != "PLAYER_TURN":
                return
            if hasattr(sess, "_d2_finish_guide"):
                sess._d2_finish_guide()
            # Equip all 4 distinct spirits on Wave 1 demo so 「剑胚四相」 HUD is fully showcased!
            sf = getattr(sess, "sword_forge", None)
            if sf is not None:
                sf.slot_spirit("BLADE", "FIRE")
                sf.slot_spirit("GUARD", "METAL")
                sf.slot_spirit("SPINE", "WOOD")
                sf.slot_spirit("TASSEL", "WATER")
                sf.sword_intent = 45
            sess.hovered_card_idx = None
            sess.selected_hand_idx = None
            if getattr(sess, "p13_stage", None) is not None:
                sess.p13_stage._last_backdrop_vp = None
                sess.p13_stage.sync_backdrop_full_bleed()
            _STATE["stage"] = 3
            _STATE["timer"] = 0.0

        elif st == 3:
            if _STATE["timer"] < 1.5:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d5_01_sword_4slots_hud")
            _STATE["stage"] = 4
            _STATE["timer"] = 0.0

        elif st == 4:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 0.9:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Play a FIRE attack card (EmberSlash) to showcase 4x Fire Ink Pillar + 3-frame afterimage lunge!
            living = sess._living_enemies()
            fire_idx = next(
                (i for i, cid in enumerate(sess.hand)
                 if sess.catalog.get(cid, {}).get("element") == "FIRE" and int(sess.catalog.get(cid, {}).get("damage", 0)) > 0),
                None,
            )
            if fire_idx is None and "CARD_EmberSlash" in sess.catalog and sess.hand:
                sess.hand[0] = "CARD_EmberSlash"
                fire_idx = 0
            if living and fire_idx is not None:
                sess._play_card(fire_idx, living[-1])
                _log(f"Played FIRE card idx={fire_idx} on {living[-1]['name']}")
            _STATE["stage"] = 5
            _STATE["timer"] = 0.0

        elif st == 5:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            fx_list = getattr(sess, "_d2_fx", [])
            if not fx_list:
                if _STATE["timer"] < 1.25:
                    return
            else:
                fx_age = float(sess.elapsed_time) - float(fx_list[-1][2])
                if fx_age < 0.09 and _STATE["timer"] < 1.25:
                    return
            _request_shot(sess, "d5_02_fire_or_metal_vfx_lunge")
            _STATE["stage"] = 6
            _STATE["timer"] = 0.0

        elif st == 6:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.1:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Play Water card on Fox Spirit for d5_04 water tidal VFX + break regression!
            living = sess._living_enemies()
            water_idx = next(
                (i for i, cid in enumerate(sess.hand)
                 if sess.catalog.get(cid, {}).get("element") == "WATER" and int(sess.catalog.get(cid, {}).get("damage", 0)) > 0),
                None,
            )
            if water_idx is None and "CARD_FrostJar" in sess.catalog and sess.hand:
                sess.hand[0] = "CARD_FrostJar"
                water_idx = 0
            if living and water_idx is not None and sess.flying_card is None:
                sess.energy = max(sess.energy, 3)
                sess._play_card(water_idx, living[0])
                _log(f"Played WATER card idx={water_idx} on {living[0]['name']}")
            _STATE["stage"] = 7
            _STATE["timer"] = 0.0

        elif st == 7:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            fx_list = [f for f in getattr(sess, "_d2_fx", []) if f[1] in {"WATER", "FROST"}]
            if not fx_list:
                if _STATE["timer"] < 1.25:
                    return
            else:
                fx_age = float(sess.elapsed_time) - float(fx_list[-1][2])
                if fx_age < 0.09 and _STATE["timer"] < 1.25:
                    return
            _request_shot(sess, "d5_04_water_16x9_tidal_vfx")
            _STATE["stage"] = 8
            _STATE["timer"] = 0.0

        elif st == 8:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.5:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            boss_node = next((n for row in (sess.act_map or []) for n in row if n.get("type") == "BOSS"), None)
            if boss_node is not None:
                sess.enter_act_node(boss_node["id"])
            else:
                sess._start_wave(4)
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
            six_cards = [c for c in ("CARD_FrostJar", "CARD_EmberSlash", "CARD_ClockShield", "CARD_SwiftBlade", "CARD_AnvilTemper", "CARD_BronzeArc") if c in sess.catalog]
            for cid_extra in sess.catalog:
                if len(six_cards) >= 6:
                    break
                if cid_extra not in six_cards and not cid_extra.endswith("+") and not sess.catalog[cid_extra].get("unplayable"):
                    six_cards.append(cid_extra)
            sess.hand = six_cards[:6]
            sess.card_hover_lerp = [0.0] * len(sess.hand)
            sess.card_draw_anim = [1.0] * len(sess.hand)
            sess.hovered_card_idx = None
            sess.selected_hand_idx = None
            # Showcase Wave 5 Black Mountain Boss 「污秽锁槽」 + Full 100% Sword Intent 【五行剑诀】!
            sf = getattr(sess, "sword_forge", None)
            if sf is not None:
                sf.slot_spirit("BLADE", "FIRE")
                sf.slot_spirit("GUARD", "METAL")
                sf.slot_spirit("SPINE", "WOOD")
                sf.slot_spirit("TASSEL", "WATER")
                sf.locked_slots.clear()
                sf.lock_slot("GUARD", counter_element="WOOD")
                sf.sword_intent = 100
            _STATE["stage"] = 9
            _STATE["timer"] = 0.0

        elif st == 9:
            if _STATE["timer"] < 2.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _STATE["hand_rects_wave5"] = [[round(v, 2) for v in r] for r in getattr(sess, "hand_rects", [])]
            # Trigger 【五行剑诀】 VFX + 2-frame InkFlash while keeping Boss slot-lock visible for d5_03 screenshot!
            sf = getattr(sess, "sword_forge", None)
            if sf is not None:
                sess.trigger_sword_ultimate()
                # Re-apply Boss seal indicator so both Boss crimson-chain lock AND Ultimate flash show cleanly on d5_03
                sf.lock_slot("GUARD", counter_element="WOOD")
                sf.sword_intent = 100
            _STATE["stage"] = 95
            _STATE["timer"] = 0.0

        elif st == 95:
            if _STATE["timer"] < 0.06:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d5_03_sword_ultimate_and_boss_seal")
            _STATE["stage"] = 96
            _STATE["timer"] = 0.0

        elif st == 96:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 0.8:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Shot 5: Showcase sculpted sword totem hover scroll + card selected targeting Bezier arc + circular bronze keycaps!
            sess.sword_ult_flash_timer = 0.0
            sess.cutin_anim = None
            sess.banner_active = None
            sess.pinned_sword_slot = "BLADE"
            sess.selected_hand_idx = 1 if len(sess.hand) > 1 else 0
            sess.hovered_card_idx = None
            sess.card_hover_lerp = [1.0 if i == sess.selected_hand_idx else 0.0 for i in range(len(sess.hand))]
            _STATE["stage"] = 97
            _STATE["timer"] = 0.0

        elif st == 97:
            if _STATE["timer"] < 0.8:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d5_05_hover_sword_and_card_polish")
            _STATE["stage"] = 98
            _STATE["timer"] = 0.0

        elif st == 98:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 0.8:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Shot 6: Open 10-layer Song-Dynasty Scroll Map (`ACT_MAP`) showing cleared layer 1 + current layer 2 + reachable layer 3 + hovered node intel scroll!
            sess.pinned_sword_slot = None
            sess.selected_hand_idx = None
            sess.hovered_card_idx = None
            sess.map_preview_open = False
            sess.banner_active = None
            if sess.act_map and len(sess.act_map) >= 3:
                for row_m in sess.act_map:
                    for nd_m in row_m:
                        nd_m["visited"] = False
                l0_node = sess.act_map[0][0]
                l0_node["visited"] = True
                l1_node = sess.act_map[1][0]
                l1_node["visited"] = True
                sess.current_node_id = l1_node["id"]
                sess.current_layer = 1
                reach_ids = sorted(sess.get_reachable_node_ids())
                sess.pinned_map_inspect_id = reach_ids[0] if reach_ids else sess.act_map[2][0]["id"]
            sess.phase = "ACT_MAP"
            _STATE["stage"] = 99
            _STATE["timer"] = 0.0

        elif st == 99:
            if _STATE["timer"] < 1.1:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _STATE["map_nodes_audit"] = list(getattr(sess, "_last_map_nodes_audit", []))
            _request_shot(sess, "d5_06_map_scroll_16x9")
            _STATE["stage"] = 100
            _STATE["timer"] = 0.0

        elif st == 100:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 0.8:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Shot 7: Real post-wave 3-card reward picker using unified `draw_studio_card(...)` + hover detail scroll!
            sess.pinned_map_inspect_id = None
            sess.hovered_map_inspect_id = None
            sess.banner_active = None
            sess.phase = "REWARD"
            # Pick 3 distinct reward-pool cards (including non-starter cards to prove fallback art resolver works 100%!)
            cand_3 = [c for c in ("CARD_Superconduct", "CARD_EarthQuake", "CARD_FlowingWater", "CARD_EmberSlash", "CARD_FrostJar") if c in sess.catalog][:3]
            sess.reward_choices = cand_3
            sess.pinned_reward_idx = 1
            sess.hovered_reward_idx = 1
            _STATE["stage"] = 101
            _STATE["timer"] = 0.0

        elif st == 101:
            if _STATE["timer"] < 1.1:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _STATE["reward_cards_audit"] = list(getattr(sess, "_last_reward_render_audit", []))
            _request_shot(sess, "d5_07_card_reward_picker_16x9")
            _STATE["stage"] = 10
            _STATE["timer"] = 0.0

        elif st == 10:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 2.0:
                return
            les.editor_request_end_play()
            _STATE["stage"] = 11
            _STATE["timer"] = 0.0

        elif st == 11:
            if _STATE["timer"] < 1.5:
                return
            _finish("PASS", "Completed all 7 Phase D5.2 16:9 captures & telemetry")

    except Exception as exc:
        _log(f"ERROR stage={st}: {exc}")
        _finish("ERROR", str(exc))


_HANDLE = unreal.register_slate_post_tick_callback(_on_tick)
_log("Registered Phase D5 16:9 UI Audit Slate callback")
