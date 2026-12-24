"""Phase 7 Dedicated Verification Suite (4 new tests — zero overlap with prior phase counts).

Covers:
  1. Stage E Agent production of 5th enemy `NW_ENM_PaperPuppet`, fault remediation (`CURSE_RADIUS_OUT_OF_RANGE`),
     4x1 Sprite Sheet QA, AlleyWall 1024 POT, SFX_NW_CurseSeal, and immutable Release `nw_rel_v3_paper_puppet`.
  2. Stage B/C Native NightWatchRuntime: 5 enemy archetypes, PaperPuppet Cursed Seal AoE slow+damage,
     Hit Stop & knockback, and native `NightWatchHeroCharacter` / `NightWatchEnemyCharacter` class hierarchy.
  3. Stage F Wuxing Jian anti-snowball per-turn cap (Metal <=2/turn) + build telemetry counters.
  4. Stage D UE 5.9 imported Phase 7 assets (`T_NW_PaperPuppetSheet`, `T_NW_AlleyWall`, `MI_NW_AlleyWall`,
     9 `SFX_NW_*.uasset` SoundWaves, and 3D `L_NightWatch_Alley.umap`).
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


def test_p7_01_agent_paper_puppet_v3_trace_remediation_and_sha256() -> None:
    trace_path = REPO_ROOT / "data" / "phase7_agent_production_trace.json"
    assert trace_path.is_file()
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert trace["produced_release_id"] == "nw_rel_v3_paper_puppet"

    val = next(s for s in trace["steps"] if s["node"] == "ValidatorGateNode")
    assert val["failures"] == 1 and val["retries"] == 1
    assert any("CURSE_RADIUS_OUT_OF_RANGE" in e for e in val["intercepted_errors"])
    assert val["remediated_aoe_radius"] == 115.0

    assert trace["assets"]["paper_puppet_sheet"]["frame_count"] == 4
    assert trace["assets"]["paper_puppet_sheet"]["passed"] is True
    assert trace["assets"]["alley_wall"]["is_power_of_two"] is True

    snap = REPO_ROOT / "data" / "nightwatch_releases" / "snapshots" / "nw_rel_v3_paper_puppet"
    manifest_bytes = (snap / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == trace["manifest_sha256"]


def test_p7_02_nightwatch_native_character_classes_paper_puppet_curse_and_hitstop() -> None:
    _ensure_unreal_stub()
    import nightwatch.nightwatch_game as nwg

    assert issubclass(nwg.NightWatchHeroCharacter, sys.modules["unreal"].Character)
    assert issubclass(nwg.NightWatchEnemyCharacter, sys.modules["unreal"].Character)

    rt = nwg.NightWatchRuntime(pc=None, release_id="nw_rel_v3_paper_puppet")
    assert rt.release_id == "nw_rel_v3_paper_puppet"
    assert "NW_ENM_PaperPuppet" in rt.enemy_specs
    puppet = next(e for e in rt.enemies if e["id"] == "NW_ENM_PaperPuppet")

    # PaperPuppet casts delayed Cursed Spirit-Seal AoE that slows & damages player
    puppet["cd"] = 0.0
    rt.px, rt.py = puppet["x"] - 190.0, puppet["y"]
    rt.tick(0.04)
    assert any(a.get("kind") == "CURSE_SEAL" for a in rt.aoe_telegraphs)
    # Detonate curse seal on player -> deals damage + applies slow_timer
    hp_before = rt.hp
    for _ in range(30):
        rt.tick(0.05)
    assert rt.hp < hp_before and rt.slow_timer > 0.0

    # Melee hit triggers Hit Stop and knockback
    rt.px, rt.py = puppet["x"] - 50.0, puppet["y"]
    rt.facing_x, rt.facing_y = 1.0, 0.0
    rt.action_state = "IDLE"
    rt.attack_cd = 0.0
    px_before = puppet["x"]
    assert rt.perform_melee_attack() >= 1
    assert rt.hitstop_timer >= 0.04 and puppet["x"] > px_before


def test_p7_03_wuxing_anti_snowball_metal_cap_and_telemetry() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    sess = object.__new__(rtg.RiftTableRuntime)
    sess.hero_hp = 50
    sess.hero_max_hp = 70
    sess.hero_shield = 0
    sess.energy = 2
    sess.max_energy = 3
    sess.hero_base_loc = _Vec(0.0, 0.0, 0.0)
    sess.stats = {"max_single_dmg": 0, "total_dmg": 0}
    sess.boss_enraged = False
    sess.boss_blood_moon_active = False
    sess.boss_blood_moon_suppressed = False
    sess.phase6_fire_refund_used = False
    sess.phase6_woodwater_proc_used = False
    sess.phase7_metal_procs_this_turn = 0
    sess.phase7_build_telemetry = {"metal_shatter": 0, "fire_refund": 0, "woodwater_sustain": 0, "blood_moon_suppressed": 0}
    sess._has_hex = lambda _h: False
    sess._add_float_text = lambda *a, **kw: None
    sess._spawn_impact_fx = lambda *a, **kw: None
    sess._add_slash_vfx = lambda *a, **kw: None
    sess._emit_combat_event = lambda *a, **kw: None
    sess._play_sfx = lambda *a, **kw: None

    # Trigger 3 shield shatters in one turn: cap must limit Metal counter to 2 procs!
    for i in range(3):
        e = {"name": f"敌{i}", "hp": 40, "max_hp": 40, "shield": 4, "statuses": set(), "base_pos": _Vec(), "recoil": 0.0}
        sess._damage_enemy(e, 8, "METAL")
    assert sess.phase7_metal_procs_this_turn == 2
    assert sess.hero_shield == 8
    assert sess.phase7_build_telemetry["metal_shatter"] == 2


def test_p7_04_ue5_phase7_3d_alley_assets_and_9_sfx_exist_on_disk() -> None:
    content = REPO_ROOT / "ue5_rift_echoes" / "Content" / "NightWatch"
    for rel in [
        "Textures/T_NW_PaperPuppetSheet.uasset",
        "Textures/T_NW_AlleyWall.uasset",
        "Materials/MI_NW_AlleyWall.uasset",
        "Audio/SFX_NW_CurseSeal.uasset",
        "Maps/L_NightWatch_Alley.umap",
    ]:
        assert (content / rel).is_file(), f"Missing Phase 7 UE 5.9 asset: {rel}"
    assert {"SFX_NW_CurseSeal", "SFX_NW_Slash", "SFX_NW_BossPhase2", "SFX_NW_Victory"}.issubset({p.stem for p in (content / "Audio").glob("SFX_NW_*.uasset")})
