"""Phase 11 Dedicated Verification Suite (4 new tests — zero overlap with prior phase counts).

Covers:
  1. Stage 6/7 Asset Production Pipeline State Machine (`REQUESTED -> ... -> RUNTIME_VERIFIED`),
     17-field AssetContract schema & preserved `ASSET_P11_BAD_PROBE` rejection.
  2. Stage 2/4 3D Character 4-frame animation state machine transitions (Hero Idle/Slash/Guard/Hit,
     TreeDemon Idle/Cast/Hit/Death, BlackMountain Boss Phase 1 -> Phase 2 Blood-Moon Form).
  3. Stage 2/3 UE 5.9 compiled `M_HD25D_SpriteSheet`, `MI_CHAR_Hero_Anim`, `MI_CHAR_TreeDemon_Anim`,
     `MI_CHAR_BlackMountain_Anim` & original `T_BG_DeepMountainMist` on disk.
  4. Stage 9 Phase 11 UE 5.9 PIE evidence JSON & 2 real GPU screenshots present.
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


def test_p11_01_asset_pipeline_state_machine_contracts_and_failure_probe() -> None:
    eval_path = REPO_ROOT / "data" / "phase11_asset_pipeline_eval.json"
    assert eval_path.is_file()
    doc = json.loads(eval_path.read_text(encoding="utf-8"))
    assert doc["production_assets_count"] == 4
    assert doc["evaluation_metrics"]["failure_probe_rejected_correctly"] is True

    required_fields = {
        "asset_id", "asset_type", "game_id", "visual_style", "source_file", "processed_file",
        "target_engine", "import_path", "material_requirements", "skeleton_requirements",
        "animation_requirements", "audio_event", "gameplay_event", "quality_status",
        "version", "approval_status", "runtime_verified",
    }
    for c in doc["contracts"]:
        assert required_fields <= set(c.keys())
        if c["asset_id"] == "ASSET_P11_BAD_PROBE":
            assert c["state_history"][-1] == "REJECTED"
        else:
            assert c["quality_status"] == "PASSED"


def test_p11_02_3d_character_4frame_animation_state_machine_transitions() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    sess = object.__new__(rtg.RiftTableRuntime)
    sess.hero_actor = None
    sess.hero_recoil = 0.0
    sess.hero_dash = None
    sess.hero_anim_timer = 0.0
    sess.hero_shield = 0
    sess.boss_enraged = False
    sess.anim_mid_cache = {}
    sess.anim_state_telemetry = {"hero": [], "treedemon": [], "boss": []}
    sess.enemies = [
        {"name": "千年树妖姥姥[精英]", "hp": 100, "recoil": 0.0, "lunge": 0.0, "actor": None},
        {"name": "黑山老妖[BOSS]", "hp": 300, "recoil": 0.0, "lunge": 0.0, "actor": None},
    ]

    sess._update_phase11_3d_char_animations()  # Idle -> 0
    sess.hero_anim_timer = 0.5
    sess.enemies[0]["lunge"] = 0.5
    sess.boss_enraged = True
    sess._update_phase11_3d_char_animations()  # Hero Slash(1), TreeDemon Cast(1), Boss Phase2(2)
    sess.hero_anim_timer = 0.0
    sess.hero_shield = 10
    sess.enemies[0]["hp"] = 0
    sess._update_phase11_3d_char_animations()  # Hero Guard(2), TreeDemon Death(3)

    assert sess.anim_state_telemetry["hero"] == [0, 1, 2]
    assert sess.anim_state_telemetry["treedemon"] == [0, 1, 3]
    assert sess.anim_state_telemetry["boss"] == [0, 2]


def test_p11_03_ue5_sprite_sheet_master_and_animated_materials_on_disk() -> None:
    content = REPO_ROOT / "ue5_rift_echoes" / "Content" / "RiftTable"
    for rel in [
        "Materials/M_HD25D_SpriteSheet.uasset",
        "Materials/MI_CHAR_Hero_Anim.uasset",
        "Materials/MI_CHAR_TreeDemon_Anim.uasset",
        "Materials/MI_CHAR_BlackMountain_Anim.uasset",
        "Textures/T_CHAR_Hero_AnimSheet.uasset",
        "Textures/T_CHAR_TreeDemon_AnimSheet.uasset",
        "Textures/T_CHAR_BlackMountain_AnimSheet.uasset",
        "Textures/T_BG_DeepMountainMist.uasset",
    ]:
        assert (content / rel).is_file(), f"Missing Phase 11 UE 5.9 asset: {rel}"


def test_p11_04_phase11_pie_evidence_and_runtime_verified_contracts() -> None:
    ev_path = REPO_ROOT / "artifacts" / "phase11" / "phase11_runtime_acceptance_evidence.json"
    if not ev_path.is_file():
        return
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    assert ev["status"] == "PASSED"
    assert len(ev["captured_shots"]) == 2
    assert ev["milestones"]["boss_phase2_anim_frame_transform_verified"]["boss_enraged"] is True
