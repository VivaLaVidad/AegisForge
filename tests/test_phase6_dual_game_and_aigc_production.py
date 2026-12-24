"""Phase 6 Dedicated Verification Suite (5 new tests — zero overlap with prior phase counts).

Covers:
  1. Stage E/F Agent production trace, fault remediation (`DASH_COOLDOWN_TOO_FAST`), Sprite Sheet QA & v2 Release SHA-256.
  2. Stage B NightWatch real action state machine, 3-hit combo, stone pillar AABB cover, Seal Gate lock/unlock.
  3. Stage B NightWatch Agent-produced ShadowYaksha pillar-crash stun, 3 functional relics, 3 upgrades & clean reset.
  4. Stage C Wuxing Jian three-build synergies, Water Blood-Moon heal suppression & 10-layer map node consequences.
  5. Stage D UE 5.9 imported multi-frame sprite sheets, ground material, 8 SFX SoundWaves & 3D Alley map on disk.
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


def test_p6_01_agent_production_trace_remediation_and_v2_release_integrity() -> None:
    trace_path = REPO_ROOT / "data" / "phase6_agent_production_trace.json"
    assert trace_path.is_file()
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert trace["produced_release_id"] == "nw_rel_v2_shadow_yaksha"

    # Verify ValidatorGateNode genuinely intercepted overtuned draft & auto-remediated
    val_step = next(s for s in trace["steps"] if s["node"] == "ValidatorGateNode")
    assert val_step["failures"] == 1
    assert val_step["retries"] == 1
    assert "DASH_COOLDOWN_TOO_FAST:0.6" in val_step["intercepted_errors"]
    assert val_step["remediated_dash_cooldown"] == 3.2

    # Verify Hero 4x2 & Yaksha 4x1 sprite sheets passed frame-by-frame QA
    assert trace["assets"]["hero_sheet"]["frame_count"] == 8
    assert trace["assets"]["hero_sheet"]["passed"] is True
    assert trace["assets"]["yaksha_sheet"]["frame_count"] == 4
    assert trace["assets"]["yaksha_sheet"]["passed"] is True
    assert len(trace["assets"]["sfx"]) == 8

    # Verify immutable Release SHA-256 on disk
    snap = REPO_ROOT / "data" / "nightwatch_releases" / "snapshots" / "nw_rel_v2_shadow_yaksha"
    manifest_bytes = (snap / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == trace["manifest_sha256"]
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    for fname, expected_sha in manifest["file_hashes"].items():
        assert hashlib.sha256((snap / fname).read_bytes()).hexdigest() == expected_sha


def test_p6_02_nightwatch_action_state_machine_3hit_combo_pillar_collision_and_seal_gate() -> None:
    _ensure_unreal_stub()
    from nightwatch.nightwatch_game import NightWatchRuntime

    rt = NightWatchRuntime(pc=None, release_id="nw_rel_v2_shadow_yaksha")
    assert rt.release_id == "nw_rel_v2_shadow_yaksha"
    assert rt.seal_gate_open is False
    assert "NW_ENM_ShadowYaksha" in rt.enemy_specs

    # Sealed East Altar Gate must block walking past seal_gate_x before 3 clues!
    rt.px, rt.py = rt.seal_gate_x - 30.0, 0.0
    for _ in range(25):
        rt.move_player(1.0, 0.0, 0.04)
    assert rt.px <= rt.seal_gate_x - rt.PLAYER_RADIUS

    # Stone Pillar AABB blocks projectile cover
    px, py, _, _ = rt.pillars[0]
    rt.projectiles.append({"x": px - 5.0, "y": py, "vx": 100.0, "vy": 0.0, "dmg": 10, "life": 2.0, "src": "TEST"})
    rt.tick(0.05)
    assert len(rt.projectiles) == 0

    # 3-Hit Combo progression + state mutual exclusion during DODGE
    rt.px, rt.py = -200.0, 0.0
    rt.perform_melee_attack()
    assert rt.combo_step == 1 and rt.action_state == "ATTACK_1"
    rt.attack_cd = 0.0
    rt.perform_melee_attack()
    assert rt.combo_step == 2 and rt.action_state == "ATTACK_2"
    rt.attack_cd = 0.0
    rt.perform_melee_attack()
    assert rt.combo_step == 3 and rt.action_state == "ATTACK_3"

    assert rt.perform_dodge() is True
    assert rt.action_state == "DODGE"
    # Attack must be blocked while in DODGE state
    rt.attack_cd = 0.0
    assert rt.perform_melee_attack() == 0


def test_p6_03_nightwatch_shadow_yaksha_pillar_stun_relics_and_reset() -> None:
    _ensure_unreal_stub()
    from nightwatch.nightwatch_game import NightWatchRuntime

    rt = NightWatchRuntime(pc=None, release_id="nw_rel_v2_shadow_yaksha")
    # Equip all 3 relics & verify real gameplay triggers
    assert rt.choose_relic(0) is True  # REL_BRONZE_BELL
    assert rt.choose_relic(1) is True  # REL_FIRE_POUCH
    assert rt.choose_relic(2) is True  # REL_IRON_MIRROR
    assert rt.iron_mirror_shield == 1

    # Iron Mirror absorbs 1 hit without HP loss
    hp_before = rt.hp
    assert rt._damage_player(15, "TEST_HIT") is False
    assert rt.hp == hp_before and rt.iron_mirror_shield == 0

    # ShadowYaksha dashing into a pillar triggers PILLAR_STUN counterplay!
    yaksha = next(e for e in rt.enemies if e["id"] == "NW_ENM_ShadowYaksha")
    px, py, hw, _ = rt.pillars[2]
    yaksha["x"], yaksha["y"] = px - hw - 16.0, py
    yaksha["dash_timer"] = 0.30
    yaksha["dash_vx"] = 420.0
    yaksha["dash_vy"] = 0.0
    rt.tick(0.05)
    assert yaksha["stun_timer"] >= 1.0
    assert any(ev["type"] == "NW_YAKSHA_PILLAR_STUN" for ev in rt.events)

    # Full run reset clears relics, shards, gate, and enemies cleanly
    rt.soul_shards = 12
    rt.seal_gate_open = True
    rt.reset_run()
    assert rt.soul_shards == 0
    assert rt.equipped_relics == []
    assert rt.seal_gate_open is False
    assert rt.phase == "EXPLORE"


def test_p6_04_wuxing_phase6_three_builds_blood_moon_counterplay_and_map_nodes() -> None:
    _ensure_unreal_stub()
    import aegis_tools.rift_table_game as rtg

    # Instantiate lightweight session without UE5 actors
    sess = object.__new__(rtg.RiftTableRuntime)
    sess.hero_hp = 50
    sess.hero_max_hp = 70
    sess.hero_shield = 0
    sess.energy = 2
    sess.max_energy = 3
    sess.gold = 20
    sess.forge_level = 0
    sess.bag_items = {"HEAL_PILL": 1}
    sess.hand = []
    sess.draw_pile = ["CARD_Strike", "CARD_Defend"]
    sess.discard_pile = []
    sess.hero_base_loc = _Vec(0.0, 0.0, 0.0)
    sess.stats = {"max_single_dmg": 0, "total_dmg": 0}
    sess.boss_enraged = True
    sess.boss_blood_moon_active = True
    sess.boss_blood_moon_suppressed = False
    sess.phase6_fire_refund_used = False
    sess.phase6_woodwater_proc_used = False
    sess.phase6_route_history = []
    sess._events = []
    sess._has_hex = lambda _h: False
    sess._add_float_text = lambda *a, **kw: None
    sess._spawn_impact_fx = lambda *a, **kw: None
    sess._add_slash_vfx = lambda *a, **kw: None
    sess._emit_combat_event = lambda ev, **kw: sess._events.append((ev, kw))
    sess._draw_cards = lambda n: sess.hand.extend(sess.draw_pile[:n])
    sess._play_sfx = lambda *a, **kw: None

    # 1. Metal shield shatter counter (+8 dmg, +4 shield)
    e_metal = {"name": "铁甲僵", "hp": 40, "max_hp": 40, "shield": 5, "statuses": set(), "base_pos": (0, 0, 0), "recoil": 0.0}
    sess._damage_enemy(e_metal, 10, "METAL")
    assert e_metal["hp"] == 27 and sess.hero_shield == 4

    # 2. Fire burn energy refund (+1 energy)
    e_fire = {"name": "焦木鬼", "hp": 40, "max_hp": 40, "shield": 0, "statuses": {"BURN"}, "base_pos": (0, 0, 0), "recoil": 0.0}
    sess._damage_enemy(e_fire, 10, "FIRE")
    assert sess.energy == 3 and sess.phase6_fire_refund_used is True

    # 3. Wood/Water sustain (+4 HP, +1 card)
    e_water = {"name": "水魅", "hp": 40, "max_hp": 40, "shield": 0, "statuses": {"WOOD"}, "base_pos": (0, 0, 0), "recoil": 0.0}
    sess._damage_enemy(e_water, 8, "WATER")
    assert sess.hero_hp == 54 and len(sess.hand) == 1

    # 4. Water hit on Boss suppresses Blood Moon heal!
    e_boss = {"name": "黑山老妖(BOSS)", "hp": 100, "max_hp": 200, "shield": 0, "statuses": set(), "base_pos": (0, 0, 0), "recoil": 0.0}
    sess._damage_enemy(e_boss, 10, "WATER")
    assert sess.boss_blood_moon_suppressed is True

    # 5. Real 10-layer map node consequences
    r_elite = sess.resolve_map_route_node("ELITE")
    r_event = sess.resolve_map_route_node("EVENT")
    r_spring = sess.resolve_map_route_node("SPRING")
    r_shop = sess.resolve_map_route_node("SHOP")
    assert r_elite["gold_gain"] == 25 and r_event["forge_level"] == 1
    assert r_spring["heal_pill_count"] == 2 and r_shop["gold_spent"] == 15
    assert len(sess.phase6_route_history) == 4


def test_p6_05_ue5_phase6_assets_and_audio_exist_on_disk() -> None:
    content = REPO_ROOT / "ue5_rift_echoes" / "Content" / "NightWatch"
    expected_assets = [
        content / "Textures" / "T_NW_HeroSheet.uasset",
        content / "Textures" / "T_NW_ShadowYakshaSheet.uasset",
        content / "Textures" / "T_NW_AlleyGround.uasset",
        content / "Materials" / "MI_NW_AlleyGround.uasset",
        content / "Maps" / "L_NightWatch_Alley.umap",
    ]
    for p in expected_assets:
        assert p.is_file(), f"Missing UE 5.9 asset: {p}"
    sfx_uassets = list((content / "Audio").glob("SFX_NW_*.uasset"))
    assert {"SFX_NW_Slash", "SFX_NW_Dodge", "SFX_NW_Hit", "SFX_NW_EnemyAttack", "SFX_NW_LanternSkill", "SFX_NW_ClueInspect", "SFX_NW_Victory", "SFX_NW_BossPhase2"}.issubset({p.stem for p in sfx_uassets}), "Missing Phase 6 SFX" #"
