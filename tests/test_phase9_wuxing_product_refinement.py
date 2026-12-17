"""Phase 9 Dedicated Verification Suite (4 new tests — zero overlap with prior phase counts).

Covers:
  1. Stage F AI Balance Analyst evidence, validator fault probe (`SHIELD_OUT_OF_RANGE:99`),
     bounded Earth shield adjustments & immutable `rel_p9_premium_v1` SHA-256 (default active release untouched!).
  2. Stage B CJK width-aware text wrapping (`_wrap_cjk_lines`) & default `dev_overlay_enabled == False`.
  3. Stage D Earth Thorns counterplay (`PHASE9_EARTH_THORNS_PROC`) when playing EARTH with shield >= 8.
  4. Stage E UE 5.9 imported 3rd Chapter Backdrop (`T_BG_DeepMountainMist` / `MI_BG_DeepMountainMist`) & 6 new WAV audio tracks.
"""

from __future__ import annotations

import hashlib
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
        play_sound_2d=lambda *_a, **_kw: None,
    )
    stub.load_asset = lambda _p: None
    sys.modules["unreal"] = stub


def test_p9_01_ai_balance_analyst_and_immutable_rel_p9_premium_v1() -> None:
    ev_path = REPO_ROOT / "data" / "phase9_balance_analyst_evidence.json"
    assert ev_path.is_file()
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    assert ev["produced_release_id"] == "rel_p9_premium_v1"
    assert "SHIELD_OUT_OF_RANGE:99" in ev["validator_fault_probe_intercepted"]
    assert len(ev["applied_card_changes"]) >= 1
    assert len(ev["audio_pack"]) == 6

    # Default active_release.json must remain strictly untouched (rel_m1_copy_aligned_v1)
    active = json.loads((REPO_ROOT / "data" / "releases" / "active_release.json").read_text(encoding="utf-8"))
    assert active["active_release_id"] == "rel_m1_copy_aligned_v1"

    snap = REPO_ROOT / "data" / "releases" / "snapshots" / "rel_p9_premium_v1"
    manifest_bytes = (snap / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == ev["manifest_sha256"]


def test_p9_02_cjk_text_wrapping_prevents_card_and_tooltip_overflow() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    long_desc = "造成7点离火伤害并挂【火印】，火克金破防，对【木印】触发木生火×1.65并挂5灼烧！"
    lines = rtg.RiftTableHUD._wrap_cjk_lines(long_desc, max_units=16)
    assert len(lines) >= 3
    for ln in lines:
        visual_w = sum(2 if ord(ch) > 127 else 1 for ch in ln)
        assert visual_w <= 16


def test_p9_03_earth_thorns_counterplay_triggers_with_shield_threshold() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    sess = object.__new__(rtg.RiftTableRuntime)
    sess.hero_hp = 60
    sess.hero_max_hp = 80
    sess.hero_shield = 10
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
    sess.phase7_build_telemetry = {"earth_thorns_proc": 0}
    sess._has_hex = lambda _h: False
    sess._add_float_text = lambda *a, **kw: None
    sess._spawn_impact_fx = lambda *a, **kw: None
    sess._add_slash_vfx = lambda *a, **kw: None
    sess._emit_combat_event = lambda *a, **kw: None
    sess._play_sfx = lambda *a, **kw: None

    enm = {"name": "妖卒", "hp": 40, "max_hp": 40, "shield": 0, "statuses": set(), "base_pos": _Vec(), "recoil": 0.0}
    sess._damage_enemy(enm, 6, "EARTH")
    assert sess.hero_thorns == 4
    assert sess.phase7_build_telemetry["earth_thorns_proc"] == 1


def test_p9_04_ue5_phase9_chapter3_backdrop_and_6_audio_tracks_on_disk() -> None:
    content = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable"
    for rel in [
        "Textures/T_BG_DeepMountainMist.uasset",
        "Materials/MI_BG_DeepMountainMist.uasset",
        "Audio/BGM_EliteCombat.uasset",
        "Audio/BGM_BossPhase2.uasset",
        "Audio/SFX_ShieldBreak.uasset",
        "Audio/SFX_RelicGet.uasset",
        "Audio/SFX_Victory.uasset",
        "Audio/SFX_Defeat.uasset",
    ]:
        assert (content / rel).is_file(), f"Missing Phase 9 UE 5.9 asset: {rel}"
