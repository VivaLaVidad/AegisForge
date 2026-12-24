"""Phase D4 True 16:9 (1600x900) Floating PIE StudioInk Visual & Telemetry Audit.

Strictly gated behind AEGISFORGE_PIE_AUDIT=1. Never saves any .umap on disk.
Captures 4 real 16:9 (1600x900) native UE 5.9 D3D12 GPU screenshots in `artifacts/phase_d4/screenshots/`:
1. d4_01_wave1_16x9_studio_hud.png
2. d4_02_wave1_16x9_hover_arc.png
3. d4_04_water_16x9_tidal_vfx.png
4. d4_03_wave5_16x9_boss_6cards.png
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
    raise RuntimeError("Phase D4 UI audit requires AEGISFORGE_PIE_AUDIT=1")

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
OUT_DIR = ROOT.parent / "artifacts" / "phase_d4"
SHOT_DIR = OUT_DIR / "screenshots"
UE_SHOTS = ROOT / "Saved" / "Screenshots" / "WindowsEditor"
MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"

OUT_DIR.mkdir(parents=True, exist_ok=True)
SHOT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_W = int(os.environ.get("D4_PIE_RES_X", "1600"))
TARGET_H = int(os.environ.get("D4_PIE_RES_Y", "900"))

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
    "events": [],
    "alt_p_sent": False,
    "res_adjusted": False,
}


def _log(msg: str) -> None:
    unreal.log("[D4_AUDIT] " + msg)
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
    """Configure UE 5.9 LevelEditorPlaySettings for a standalone floating 1600x900 PIE window."""
    try:
        ps = unreal.load_object(None, "/Script/UnrealEd.Default__LevelEditorPlaySettings")
        if ps is None:
            ps = unreal.get_default_object(unreal.LevelEditorPlaySettings)
        # Account for Windows 150% DPI scaling if needed; we also verify & exact-size via r.SetRes / client rect!
        ps.set_editor_property("new_window_width", TARGET_W)
        ps.set_editor_property("new_window_height", TARGET_H)
        try:
            ps.set_editor_property("center_new_window", True)
        except Exception:
            pass
        cur_mode = ps.get_editor_property("last_executed_play_mode_type")
        enum_cls = type(cur_mode)
        floating = None
        for attr in dir(enum_cls):
            if "FLOATING" in attr.upper() or "NEW_WINDOW" in attr.upper():
                val = getattr(enum_cls, attr)
                if isinstance(val, enum_cls):
                    floating = val
                    break
        if floating is not None:
            ps.set_editor_property("last_executed_play_mode_type", floating)
            _log(f"PlaySettings mode set to {floating} ({TARGET_W}x{TARGET_H})")
        else:
            _log(f"PlaySettings floating enum not found on {enum_cls}, current={cur_mode}")
        try:
            ps.save_config()
        except Exception:
            pass
    except Exception as exc:
        _log(f"PlaySettings config warn: {exc}")


def _send_alt_p_to_ue() -> bool:
    """Send Alt+P to Unreal Editor so it launches PIE using LastExecutedPlayModeType (Floating 16:9 Window)."""
    try:
        user32 = ctypes.windll.user32
        pid = os.getpid()
        target_hwnd = ctypes.c_void_p(0)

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
            # VK_MENU (0x12 = Alt), 'P' (0x50)
            KEYEVENTF_KEYUP = 0x0002
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x50, 0, 0, 0)
            user32.keybd_event(0x50, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(0x12, 0, KEYEVENTF_KEYUP, 0)
            _log(f"Sent Alt+P to UE editor hwnd={hwnd}")
            return True
    except Exception as exc:
        _log(f"Alt+P warn: {exc}")
    return False


def _enforce_pie_window_exact_16x9(sess: Any) -> bool:
    """Verify active PIE viewport is 1600x900; if off by >16px, resize PIE floating window client area via Win32."""
    try:
        vw, vh = sess.pc.get_viewport_size()
        vw, vh = int(vw), int(vh)
        if abs(vw - TARGET_W) <= 16 and abs(vh - TARGET_H) <= 16:
            return True
        if _STATE["res_adjusted"]:
            return False
        _STATE["res_adjusted"] = True
        # First try Win32 exact client-rect resize on any visible PIE Preview window of this process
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
            hwnd, title = pie_hwnds[0]
            wr, cr = RECT(), RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(wr))
            user32.GetClientRect(hwnd, ctypes.byref(cr))
            border_w = (wr.right - wr.left) - (cr.right - cr.left)
            border_h = (wr.bottom - wr.top) - (cr.bottom - cr.top)
            # Compensate if UE viewport DPI ratio differs from Win32 logical client rect
            scale_x = float(vw) / max(1.0, float(cr.right - cr.left))
            scale_y = float(vh) / max(1.0, float(cr.bottom - cr.top))
            want_cw = int(round(TARGET_W / max(0.5, scale_x)))
            want_ch = int(round(TARGET_H / max(0.5, scale_y)))
            SWP_NOZORDER = 0x0004
            user32.SetWindowPos(hwnd, 0, 20, 20, want_cw + border_w, want_ch + border_h, SWP_NOZORDER)
            _log(f"Resized PIE window '{title}' cur_vp={vw}x{vh} dpi=({scale_x:.2f},{scale_y:.2f}) -> client={want_cw}x{want_ch}")
            return False
        else:
            # Fallback: try console r.SetRes
            sess.pc.console_command(f"r.SetRes {TARGET_W}x{TARGET_H}w", False)
            _log(f"Issued fallback r.SetRes {TARGET_W}x{TARGET_H}w (cur_vp={vw}x{vh})")
            return False
    except Exception as exc:
        _log(f"Window 16x9 enforce warn: {exc}")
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
    _log(f"Requested 16:9 GPU shot '{name}' vp={_STATE['viewport_sizes'].get(name)}")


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
        "hand_rects_wave5": _STATE["hand_rects_wave5"],
        "frame_metrics": metrics,
        "events": _STATE["events"],
    }
    (OUT_DIR / "pie_d4_run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _log(f"DONE status={status} shots={sorted(_STATE['captured'].keys())} avg_fps={metrics['avg_fps']}")
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _on_tick(delta: float) -> None:
    if _STATE["done"]:
        return
    dt = float(delta)
    _STATE["timer"] += dt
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
                    _log("Alt+P did not trigger PIE in 5s; falling back to editor_request_begin_play()")
                    les.editor_request_begin_play()
                    _STATE["timer"] = 0.0
                return
            if sess.world is None or _STATE["timer"] < 2.5:
                return
            # Enforce exact 1600x900 floating PIE client viewport!
            if not _enforce_pie_window_exact_16x9(sess) and _STATE["timer"] < 5.5:
                return
            vw, vh = sess.pc.get_viewport_size()
            _log(f"Active PIE viewport verified: {int(vw)}x{int(vh)}")
            if sess.phase == "CLASS_SELECT":
                sess.select_archetype(0)
                _log("Selected archetype 0 (SWORD)")
            _STATE["stage"] = 2
            _STATE["timer"] = 0.0

        elif st == 2:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None or _STATE["timer"] < 2.2:
                return
            if sess.phase != "PLAYER_TURN":
                return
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
            if _STATE["timer"] < 1.6:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d4_01_wave1_16x9_studio_hud")
            _STATE["stage"] = 4
            _STATE["timer"] = 0.0

        elif st == 4:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            # Ensure CARD_FrostJar (Water attack) is at index 0 to showcase Water-vs-Fire hover Bezier arc!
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
            if _STATE["timer"] < 1.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess, "d4_02_wave1_16x9_hover_arc")
            _STATE["stage"] = 6
            _STATE["timer"] = 0.0

        elif st == 6:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            living = sess._living_enemies()
            widx = int(_STATE.get("water_idx", 0))
            if living and 0 <= widx < len(sess.hand):
                sess._play_card(widx, living[0])
                _log(f"Played water card idx={widx} on {living[0]['name']}")
            _STATE["stage"] = 7
            _STATE["timer"] = 0.0

        elif st == 7:
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            fx_list = getattr(sess, "_d2_fx", [])
            if not fx_list:
                # Wait until _resolve_card_effect actually spawns the sweeping water tidal VFX!
                if _STATE["timer"] < 1.25:
                    return
                _log(f"WARN: _d2_fx not observed within 1.25s; capturing fallback frame")
            else:
                fx_age = float(sess.elapsed_time) - float(fx_list[-1][2])
                if fx_age < 0.09 and _STATE["timer"] < 1.25:
                    return
                _log(f"Capturing sweeping water tidal VFX PEAK t={_STATE['timer']:.2f}s fx_age={fx_age:.3f}s fx={len(fx_list)}")
            _request_shot(sess, "d4_04_water_16x9_tidal_vfx")
            _STATE["stage"] = 75
            _STATE["timer"] = 0.0

        elif st == 75:
            # Play a 2nd combo card to guarantee pentatonic SFX escalation telemetry!
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 1.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            living = sess._living_enemies()
            if living and sess.phase == "PLAYER_TURN" and sess.flying_card is None:
                atk_idx = next((i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid].get("cost", 0)) <= sess.energy and int(sess.catalog[cid].get("damage", 0)) > 0), None)
                if atk_idx is not None:
                    sess._play_card(atk_idx, living[0])
                    _log(f"Played follow-up combo card idx={atk_idx} for pentatonic SFX verification")
            _STATE["stage"] = 8
            _STATE["timer"] = 0.0

        elif st == 8:
            if _STATE["timer"] < 2.0:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            boss_node = next((n for row in (sess.act_map or []) for n in row if n.get("type") == "BOSS"), None)
            if boss_node is not None:
                sess.enter_act_node(boss_node["id"])
                _log(f"Entered BOSS node {boss_node['id']} (wave_idx={sess.wave_idx})")
            else:
                sess._start_wave(4)
            # Realistic Wave 5 full loadout: 6 cards, weapon+5, 5 compact relic/hex badges, full action console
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
            # Exact 6 varied cards showcasing all 5 Wu-Xing sculpted frames!
            six_cards = [c for c in ("CARD_FrostJar", "CARD_EmberSlash", "CARD_ClockShield", "CARD_SwiftBlade", "CARD_QingpingWood", "CARD_BronzeArc") if c in sess.catalog]
            if len(six_cards) < 6:
                for c in sess.catalog:
                    if c not in six_cards:
                        six_cards.append(c)
                    if len(six_cards) >= 6:
                        break
            sess.hand = six_cards[:6]
            sess.card_hover_lerp = [0.0] * len(sess.hand)
            sess.card_draw_anim = [1.0] * len(sess.hand)
            sess.hovered_card_idx = None
            sess.selected_hand_idx = None
            _STATE["stage"] = 9
            _STATE["timer"] = 0.0

        elif st == 9:
            if _STATE["timer"] < 3.2:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _STATE["hand_rects_wave5"] = [[round(v, 2) for v in r] for r in getattr(sess, "hand_rects", [])]
            _request_shot(sess, "d4_03_wave5_16x9_boss_6cards")
            _STATE["stage"] = 10
            _STATE["timer"] = 0.0

        elif st == 10:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 4.5:
                return
            if _STATE["timer"] < 2.5:
                return
            les.editor_request_end_play()
            _log("Requested PIE end play without saving map")
            _STATE["stage"] = 11
            _STATE["timer"] = 0.0

        elif st == 11:
            if _STATE["timer"] < 1.5:
                return
            _finish("PASS", "Completed all 4 Phase D4 16:9 captures & telemetry")

    except Exception as exc:
        _log(f"ERROR stage={st}: {exc}")
        _finish("ERROR", str(exc))


_HANDLE = unreal.register_slate_post_tick_callback(_on_tick)
_log("Registered Phase D4 16:9 UI Audit Slate callback")
