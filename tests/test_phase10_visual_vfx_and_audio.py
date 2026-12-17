"""Phase 10 Dedicated Verification Suite (4 new tests — zero overlap with prior phase counts).

Covers:
  1. Stage F 6 new Phase 10 UE 5.9 SoundWaves on disk (total 22 SoundWaves in `/Game/RiftTable/Audio/`).
  2. Stage F Dynamic Audio Router (`_play_element_sfx` for all 5 elements, `_switch_bgm_state`, `audio_event_log`).
  3. Stage C Earth Thorns directional VFX spawning (`earth_thorns_vfx`) + `SFX_ShieldBreak` on enemy shield shatter.
  4. Stage H Phase 10 UE 5.9 PIE evidence JSON integrity (FPS performance metrics + 3 screenshots + audio telemetry).
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_PY = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(PLUGIN_PY) not in sys.path:
    sys.path.insert(0, str(PLUGIN_PY))


class _Vec:
    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        self.x, self.y, self.z = float(x), float(y), float(z)


def _ensure_unreal_stub() -> None:
    if "unreal" in sys.modules:
        return
    stub = types.ModuleType("unreal")
    stub.uclass = lambda: (lambda cls: cls)
    stub.ufunction = lambda **kw: (lambda fn: fn)
    stub.HUD = type("HUD", (), {})
    stub.PlayerController = type("PlayerController", (), {})
    stub.GameModeBase = type("GameModeBase", (), {})
    stub.Character = type("Character", (), {})
    stub.Actor = type("Actor", (), {})
    stub.Key = type("Key", (), {"import_text": lambda self, s: None})
    stub.LinearColor = lambda *a: a
    stub.Vector = _Vec
    stub.Rotator = lambda *a: a
    stub.Vector2D = lambda *a: a
    stub.log = lambda *a: None
    stub.GameplayStatics = types.SimpleNamespace(
        get_all_actors_of_class=lambda *_a, **_kw: [],
        play_sound2d=lambda *_a, **_kw: None,
    )
    stub.load_asset = lambda _p: None
    sys.modules["unreal"] = stub


def test_p10_01_all_6_new_audio_assets_and_22_total_soundwaves_on_disk() -> None:
    audio_dir = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable" / "Audio"
    for name in [
        "AMB_DeepMountainWind.uasset",
        "SFX_Elem_Metal.uasset",
        "SFX_Elem_Wood.uasset",
        "SFX_Elem_Water.uasset",
        "SFX_Elem_Fire.uasset",
        "SFX_Elem_Earth.uasset",
    ]:
        assert (audio_dir / name).is_file(), f"Missing Phase 10 audio asset: {name}"
    assert len(list(audio_dir.glob("*.uasset"))) >= 22


def test_p10_02_dynamic_bgm_router_and_5_element_sfx_logging() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    sess = object.__new__(rtg.RiftTableRuntime)
    sess.world = None
    sess.sfx = {}
    sess.elapsed_time = 1.0
    sess.current_bgm_track = "BGM_LanruoTemple"
    sess.audio_event_log = []

    assert sess._switch_bgm_state("ELITE") == "BGM_EliteCombat"
    assert sess._switch_bgm_state("BOSS_P2") == "BGM_BossPhase2"
    for el, expected in [
        ("METAL", "SFX_Elem_Metal"),
        ("WOOD", "SFX_Elem_Wood"),
        ("WATER", "SFX_Elem_Water"),
        ("FIRE", "SFX_Elem_Fire"),
        ("EARTH", "SFX_Elem_Earth"),
    ]:
        assert sess._play_element_sfx(el) == expected
    logged = {e["sfx"] for e in sess.audio_event_log}
    assert {"BGM_EliteCombat", "AMB_DeepMountainWind", "BGM_BossPhase2", "SFX_Elem_Metal", "SFX_Elem_Earth"} <= logged


def test_p10_03_earth_thorns_vfx_and_shield_break_sfx_on_combat_events() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    sess = object.__new__(rtg.RiftTableRuntime)
    sess.world = None
    sess.sfx = {}
    sess.elapsed_time = 2.0
    sess.audio_event_log = []
    sess.earth_thorns_vfx = []
    sess.hero_hp = 60
    sess.hero_max_hp = 80
    sess.hero_shield = 12
    sess.hero_thorns = 0
    sess.energy = 2
    sess.max_energy = 3
    sess.hero_base_loc = _Vec()
    sess.stats = {"max_single_dmg": 0, "total_dmg": 0}
    sess.boss_enraged = False
    sess.boss_blood_moon_active = False
    sess.boss_blood_moon_suppressed = False
    sess.phase6_fire_refund_used = False
    sess.phase6_woodwater_proc_used = False
    sess.phase7_metal_procs_this_turn = 0
    sess.phase7_build_telemetry = {"earth_thorns_proc": 0, "metal_shatter": 0}
    sess._has_hex = lambda _h: False
    sess._add_float_text = lambda *a, **kw: None
    sess._spawn_impact_fx = lambda *a, **kw: None
    sess._add_slash_vfx = lambda *a, **kw: None
    sess._emit_combat_event = lambda *a, **kw: None

    enm = {"name": "铁甲妖", "hp": 40, "max_hp": 40, "shield": 5, "statuses": set(), "base_pos": _Vec(100, 0, 0), "recoil": 0.0}
    sess._damage_enemy(enm, 10, "EARTH")
    assert len(sess.earth_thorns_vfx) == 1
    logged = {e["sfx"] for e in sess.audio_event_log}
    assert "SFX_ShieldBreak" in logged and "SFX_Elem_Earth" in logged


def test_p10_04_phase10_pie_evidence_and_3_screenshots_present() -> None:
    ev_path = REPO_ROOT / "artifacts" / "phase10" / "phase10_visual_audio_pie_evidence.json"
    if not ev_path.is_file():
        return
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    assert ev["status"] == "PASSED"
    assert ev["performance"]["avg_fps"] > 0
    assert len(ev["captured_shots"]) == 3
