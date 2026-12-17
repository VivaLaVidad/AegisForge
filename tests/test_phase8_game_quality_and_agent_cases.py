"""Phase 8 Dedicated Verification Suite (4 new tests — zero overlap with prior phase counts).

Covers:
  1. Stage E Agent Cases 1-3 (`NW_ENM_BloodMask` guard duration fault remediation, 4x1 sprite sheet QA,
     ShadowYaksha telegraph 0.55s -> 0.85s upgrade, immutable `nw_rel_v4_blood_mask` SHA-256).
  2. Stage B BloodMask Golden Guard melee reflection -> Spirit Lantern [E] shatter -> 3rd-hit Guaranteed Crit.
  3. Stage F Run Quality Telemetry tracking (`attacks_attempted`, `crits_landed`, `dodges_avoided_hit`, `dmg_by_enemy`).
  4. Stage D2 UE 5.9 Standard Lit PBR Master Material `M_NW_LitSurface`, `T_NW_BloodMaskSheet`, 10 SFX SoundWaves & Map.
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
        if not hasattr(sys.modules["unreal"], "Character"):
            sys.modules["unreal"].Character = type("Character", (), {})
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
    stub.log_warning = lambda *a: None
    stub.GameplayStatics = types.SimpleNamespace(
        get_all_actors_of_class=lambda *_a, **_kw: [],
        play_sound_2d=lambda *_a, **_kw: None,
    )
    stub.load_asset = lambda _p: None
    sys.modules["unreal"] = stub


def test_p8_01_agent_cases_blood_mask_telegraph_fix_and_v4_sha256() -> None:
    ev_path = REPO_ROOT / "data" / "phase8_agent_cases_evidence.json"
    assert ev_path.is_file()
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    assert ev["produced_release_id"] == "nw_rel_v4_blood_mask"
    assert ev["case1_new_elite_design"]["auto_remediated"] is True
    assert ev["case1_new_elite_design"]["final_guard_duration_sec"] == 2.0
    assert ev["case2_aigc_asset_qa"]["blood_mask_sheet"]["frame_count"] == 4
    assert ev["case2_aigc_asset_qa"]["blood_mask_sheet"]["passed"] is True
    assert ev["case3_shadow_yaksha_telegraph_fix"]["before"]["dash_telegraph_sec"] == 0.55
    assert ev["case3_shadow_yaksha_telegraph_fix"]["after"]["dash_telegraph_sec"] == 0.85

    snap = REPO_ROOT / "data" / "nightwatch_releases" / "snapshots" / "nw_rel_v4_blood_mask"
    manifest_bytes = (snap / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == ev["manifest_sha256"]


def test_p8_02_blood_mask_guard_reflect_lantern_shatter_and_3rd_hit_crit() -> None:
    _ensure_unreal_stub()
    from nightwatch.nightwatch_game import NightWatchRuntime

    rt = NightWatchRuntime(pc=None)
    assert rt.release_id == "nw_rel_v4_blood_mask"
    bmask = next(e for e in rt.enemies if e["id"] == "NW_ENM_BloodMask")
    rt.enemies = [bmask]
    bmask["guard_timer"] = 2.0
    rt.px, rt.py = bmask["x"] - 60.0, bmask["y"]
    rt.facing_x, rt.facing_y = 1.0, 0.0

    # Melee into Golden Mask Guard reflects 5 dmg back to hero!
    hp_before = rt.hp
    assert rt.perform_melee_attack() == 0
    assert rt.hp == hp_before - 5

    # Spirit Lantern [E] shatters Golden Mask Guard!
    rt.action_state = "IDLE"
    assert rt.perform_lantern_skill() >= 1
    assert bmask["guard_timer"] == 0.0

    # 3-hit combo lands Guaranteed Crit on 3rd hit!
    rt.combo_step = 2
    rt.combo_window = 0.8
    rt.attack_cd = 0.0
    rt.action_state = "IDLE"
    assert rt.perform_melee_attack() >= 1
    assert rt.run_telemetry["crits_landed"] >= 1


def test_p8_03_run_quality_telemetry_and_shadow_yaksha_upgraded_telegraph() -> None:
    _ensure_unreal_stub()
    from nightwatch.nightwatch_game import NightWatchRuntime

    rt = NightWatchRuntime(pc=None)
    yaksha = next(e for e in rt.enemies if e["id"] == "NW_ENM_ShadowYaksha")
    assert yaksha["dash_telegraph_sec"] == 0.85
    assert yaksha["dual_rail_warning"] is True

    # Verify dodge i-frames increment dodges_avoided_hit telemetry
    rt.perform_dodge()
    assert rt._damage_player(12, "TEST_STRIKE") is False
    assert rt.run_telemetry["dodges_avoided_hit"] == 1


def test_p8_04_ue5_phase8_lit_material_blood_mask_and_10_sfx_on_disk() -> None:
    content = REPO_ROOT / "ue5_rift_echoes" / "Content" / "NightWatch"
    for rel in [
        "Materials/M_NW_LitSurface.uasset",
        "Materials/MI_NW_AlleyGround.uasset",
        "Materials/MI_NW_AlleyWall.uasset",
        "Textures/T_NW_BloodMaskSheet.uasset",
        "Audio/SFX_NW_MaskRoar.uasset",
        "Maps/L_NightWatch_Alley.umap",
    ]:
        assert (content / rel).is_file(), f"Missing Phase 8 UE 5.9 asset: {rel}"
    assert len(list((content / "Audio").glob("SFX_NW_*.uasset"))) == 10
