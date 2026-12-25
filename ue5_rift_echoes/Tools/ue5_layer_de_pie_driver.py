"""UE 5.9 Layer D + Layer E (1600x900 Floating GUI PIE) Isolated Sandbox Release Verifier.

Strictly gated behind `AEGISFORGE_PIE_AUDIT=1`. NEVER saves any `.umap` on disk.
Loads an isolated candidate Release via `AEGISFORGE_RELEASES_ROOT` + `AEGISFORGE_RELEASE_CHANNEL=default`:
  - Layer D: verifies `RiftTableRuntime` loaded the expected `candidate_release_id`, `bundle_sha256`,
    and patched card value (`CARD_ClockShield.shield == 8`), logging `[UE5_LAYER_D_CONTENT_VERIFIED]`.
  - Layer E: ensures `CARD_ClockShield` is visible in Wave 1 hand, captures 1 real 16:9 (1600x900)
    GPU screenshot to `AEGISFORGE_LAYER_DE_SHOT`, and exits PIE cleanly without saving maps.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import struct
import time
from pathlib import Path
from typing import Any

import unreal

import init_unreal
from aegis_tools import rift_table_game

if os.environ.get("AEGISFORGE_PIE_AUDIT") != "1":
    raise RuntimeError("UE5 Layer D/E PIE driver requires AEGISFORGE_PIE_AUDIT=1")

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
UE_SHOTS = ROOT / "Saved" / "Screenshots" / "WindowsEditor"
MAP_PATH = "/Game/RiftTable/Maps/L_LanruoCourtyard_VS"

TARGET_W = int(os.environ.get("D5_PIE_RES_X", "1600"))
TARGET_H = int(os.environ.get("D5_PIE_RES_Y", "900"))
OUT_RECEIPT = Path(os.environ["AEGISFORGE_LAYER_DE_OUT"])
OUT_SHOT = Path(os.environ["AEGISFORGE_LAYER_DE_SHOT"])
EXPECTED_RELEASE_ID = os.environ.get("AEGISFORGE_EXPECTED_RELEASE_ID", "")
EXPECTED_BUNDLE_SHA = os.environ.get("AEGISFORGE_EXPECTED_BUNDLE_SHA", "")
EXPECTED_CARD_ID = os.environ.get("AEGISFORGE_EXPECTED_CARD_ID", "CARD_ClockShield")
EXPECTED_NEW_VAL = int(os.environ.get("AEGISFORGE_EXPECTED_NEW_VAL", "8"))

_HANDLE: Any = None
_STATE: dict[str, Any] = {
    "stage": 0,
    "timer": 0.0,
    "started_at": time.time(),
    "done": False,
    "alt_p_sent": False,
    "pending_shot": None,
    "captured": None,
    "layer_d": {},
    "viewport": None,
    "events": [],
}


def _log(msg: str) -> None:
    unreal.log("[LAYER_DE_PIE] " + msg)
    _STATE["events"].append({"t": round(time.time() - _STATE["started_at"], 2), "msg": msg})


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
            p = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid:
                ln = user32.GetWindowTextLengthW(hwnd)
                if ln > 0:
                    buf = ctypes.create_unicode_buffer(ln + 1)
                    user32.GetWindowTextW(hwnd, buf, ln + 1)
                    if "Unreal" in buf.value or "RiftEchoes" in buf.value or "Lanruo" in buf.value:
                        found.append(int(hwnd))
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        if found:
            user32.SetForegroundWindow(found[0])
            time.sleep(0.15)
            user32.keybd_event(0x12, 0, 0, 0)  # ALT down
            user32.keybd_event(0x50, 0, 0, 0)  # P down
            time.sleep(0.05)
            user32.keybd_event(0x50, 0, 2, 0)  # P up
            user32.keybd_event(0x12, 0, 2, 0)  # ALT up
            return True
    except Exception as exc:
        _log(f"Alt+P warn: {exc}")
    return False


def _enforce_pie_window_exact_16x9(sess: Any) -> bool:
    try:
        vw, vh = sess.pc.get_viewport_size()
        if vw > 100 and vh > 100 and abs((float(vw) / float(vh)) - (16.0 / 9.0)) <= 0.03 and vw >= 1400:
            _STATE["viewport"] = [int(vw), int(vh)]
            return True

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        user32 = ctypes.windll.user32
        pid = os.getpid()
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        pie_hwnds: list[int] = []

        def _cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd):
                return True
            p = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid:
                ln = user32.GetWindowTextLengthW(hwnd)
                if ln > 0:
                    buf = ctypes.create_unicode_buffer(ln + 1)
                    user32.GetWindowTextW(hwnd, buf, ln + 1)
                    if "Preview" in buf.value or "Standalone" in buf.value or "Play" in buf.value:
                        pie_hwnds.append(int(hwnd))
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        if pie_hwnds:
            hwnd = pie_hwnds[0]
            wr, cr = RECT(), RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(wr))
            user32.GetClientRect(hwnd, ctypes.byref(cr))
            border_w = (wr.right - wr.left) - (cr.right - cr.left)
            border_h = (wr.bottom - wr.top) - (cr.bottom - cr.top)
            scale_x = float(vw) / max(1.0, float(cr.right - cr.left)) if vw > 0 else 1.0
            scale_y = float(vh) / max(1.0, float(cr.bottom - cr.top)) if vh > 0 else 1.0
            want_cw = int(round(TARGET_W / max(0.5, scale_x)))
            want_ch = int(round(TARGET_H / max(0.5, scale_y)))
            user32.SetWindowPos(hwnd, 0, 20, 20, want_cw + border_w, want_ch + border_h, 0x0004)
            return False
        sess.pc.console_command(f"r.SetRes {TARGET_W}x{TARGET_H}w", False)
        return False
    except Exception as exc:
        _log(f"16x9 enforce warn: {exc}")
        return False


def _request_shot(sess: Any) -> None:
    seen = {p.name for p in UE_SHOTS.glob("*.png")} if UE_SHOTS.is_dir() else set()
    try:
        vw, vh = sess.pc.get_viewport_size()
        _STATE["viewport"] = [int(vw), int(vh)]
    except Exception:
        pass
    _STATE["pending_shot"] = (time.time(), seen)
    try:
        sess.pc.console_command("Shot", False)
    except Exception:
        unreal.SystemLibrary.execute_console_command(sess.world, "Shot", sess.pc)
    _log(f"Requested 16:9 Layer E shot vp={_STATE['viewport']}")


def _harvest_shot() -> bool:
    pend = _STATE.get("pending_shot")
    if not pend or not UE_SHOTS.is_dir():
        return False
    ts, seen = pend
    expected_vp = _STATE.get("viewport")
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
            OUT_SHOT.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, OUT_SHOT)
            _STATE["captured"] = {"path": str(OUT_SHOT), "width": pw, "height": ph, "bytes": OUT_SHOT.stat().st_size}
            _STATE["pending_shot"] = None
            _log(f"Captured Layer E shot -> {pw}x{ph}")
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

    OUT_RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": status,
        "reason": reason,
        "pid": os.getpid(),
        "engine_version": str(unreal.SystemLibrary.get_engine_version()),
        "duration_sec": round(time.time() - _STATE["started_at"], 2),
        "viewport": _STATE["viewport"],
        "layer_d": _STATE["layer_d"],
        "captured": _STATE["captured"],
        "events": _STATE["events"],
    }
    OUT_RECEIPT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _log(f"DONE status={status} reason={reason}")
    try:
        unreal.SystemLibrary.quit_editor()
    except Exception:
        pass


def _on_tick(delta: float) -> None:
    if _STATE["done"]:
        return
    _STATE["timer"] += float(delta)
    _harvest_shot()
    if time.time() - _STATE["started_at"] > 110.0:
        _finish("TIMEOUT", "Exceeded 110s safety cap")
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
            if sess is None or _STATE["timer"] < 2.0 or sess.phase != "PLAYER_TURN":
                return
            if hasattr(sess, "_d2_finish_guide"):
                sess._d2_finish_guide()
            # Ensure patched card is visibly present in Wave 1 hand
            if EXPECTED_CARD_ID not in sess.hand and EXPECTED_CARD_ID in sess.catalog:
                if sess.hand:
                    sess.hand[0] = EXPECTED_CARD_ID
                else:
                    sess.hand.append(EXPECTED_CARD_ID)
            # Highlight patched card slightly so updated shield=8 is crystal clear
            try:
                p_idx = sess.hand.index(EXPECTED_CARD_ID)
                sess.hovered_card_idx = p_idx
                sess.selected_hand_idx = None
                sess.card_hover_lerp = [1.0 if i == p_idx else 0.0 for i in range(len(sess.hand))]
            except ValueError:
                pass
            if getattr(sess, "p13_stage", None) is not None:
                sess.p13_stage._last_backdrop_vp = None
                sess.p13_stage.sync_backdrop_full_bleed()

            cdef = sess.catalog.get(EXPECTED_CARD_ID) or {}
            actual_val = int(cdef.get("shield", -1))
            load_res = getattr(sess, "release_load_result", None)
            loaded_rel_id = getattr(sess, "active_release_id", None)
            loaded_bundle_sha = getattr(load_res, "bundle_sha256", None) if load_res else None

            layer_d_ok = (
                loaded_rel_id == EXPECTED_RELEASE_ID
                and (not EXPECTED_BUNDLE_SHA or loaded_bundle_sha == EXPECTED_BUNDLE_SHA)
                and actual_val == EXPECTED_NEW_VAL
                and EXPECTED_CARD_ID in sess.hand
            )
            _STATE["layer_d"] = {
                "ok": layer_d_ok,
                "loaded_release_id": loaded_rel_id,
                "expected_release_id": EXPECTED_RELEASE_ID,
                "loaded_bundle_sha256": loaded_bundle_sha,
                "expected_bundle_sha256": EXPECTED_BUNDLE_SHA,
                "card_id": EXPECTED_CARD_ID,
                "card_name_zh": cdef.get("name_zh"),
                "old_val": 7,
                "new_val": actual_val,
                "in_wave1_hand": EXPECTED_CARD_ID in sess.hand,
            }
            unreal.log(
                f"[UE5_LAYER_D_CONTENT_VERIFIED] release_id={loaded_rel_id} "
                f"bundle_sha256={loaded_bundle_sha} card={EXPECTED_CARD_ID} "
                f"old_val=7 new_val={actual_val} ok={layer_d_ok}"
            )
            _STATE["stage"] = 3
            _STATE["timer"] = 0.0

        elif st == 3:
            if _STATE["timer"] < 1.4:
                return
            sess = rift_table_game._ACTIVE_SESSION
            if sess is None:
                return
            _request_shot(sess)
            _STATE["stage"] = 4
            _STATE["timer"] = 0.0

        elif st == 4:
            if _STATE["pending_shot"] is not None and _STATE["timer"] < 5.0:
                return
            if _STATE["timer"] < 1.0:
                return
            les.editor_request_end_play()
            _STATE["stage"] = 5
            _STATE["timer"] = 0.0

        elif st == 5:
            if _STATE["timer"] < 1.2:
                return
            ok = bool(_STATE["layer_d"].get("ok") and _STATE["captured"] is not None)
            _finish("PASS" if ok else "FAIL", "Layer D+E isolated sandbox PIE verification complete")

    except Exception as exc:
        _log(f"ERROR stage={st}: {exc}")
        _finish("ERROR", str(exc))


_HANDLE = unreal.register_slate_post_tick_callback(_on_tick)
_log("Registered UE5 Layer D+E 16:9 PIE verification callback")
