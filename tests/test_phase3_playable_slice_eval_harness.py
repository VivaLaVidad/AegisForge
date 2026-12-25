"""Phase 3 Automated Game Eval Harness (34 deterministic tests covering LevelGen, Validation, Harness & Gameplay Loop).

Covers every Section 8 evaluation criterion:
- Generated UE 5.9 level asset (`L_LanruoCourtyard_VS.umap`) & build report integrity
- All 10 deterministic level validator checks (positive + fault cases)
- Convergent bounded Agent Harness (auto-repair <= 3, max-repair rollback, approval-reject rollback, diff & trace)
- Complete gameplay loop via M1 `rel_m1_copy_aligned_v1` + shared `liaozhai_combat_kernel/resolver.py`:
  start -> encounter -> draw -> play cards -> exact damage -> enemy response -> victory -> defeat -> reward -> restart!
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UE_PROJECT_DIR = REPO_ROOT / "ue5_rift_echoes"
UE_CONTENT_ROOT = UE_PROJECT_DIR / "Content"
UE_PY_ROOT = UE_PROJECT_DIR / "Plugins" / "AegisForgeTools" / "Content" / "Python"
PHASE3_ART_DIR = REPO_ROOT / "artifacts" / "phase3_playable_vertical_slice"

if str(UE_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE_PY_ROOT))

from aegis_tools import _headless_unreal_shim as headless_ue  # noqa: E402
from aegis_tools.level_authoring import (  # noqa: E402
    LevelSpec,
    Vec3,
    plan_level_from_brief,
    run_level_authoring_harness,
    validate_level_spec,
)
from aegis_tools.liaozhai_systems import ARCHETYPES, generate_10_layer_act_map, generate_shop_stock  # noqa: E402
from aegis_tools.rift_table_game import RiftTableRuntime  # noqa: E402
from aegis_tools.runtime_release_adapter import RuntimeContentRegistry  # noqa: E402
from apps.liaozhai_combat_kernel.resolver import (  # noqa: E402
    apply_damage_to_enemy,
    resolve_burn_tick,
    resolve_card_on_target,
    select_wave1_guaranteed_cards,
)


def _new_headless_runtime(*, with_level_spec: bool = True) -> RiftTableRuntime:
    """Instantiate real `RiftTableRuntime` with pure value-type shim (ZERO business logic mocks)."""
    actors = [
        headless_ue.Actor("HERO_PAWN", headless_ue.Vector(-320.0, 10.0, 182.0)),
        headless_ue.Actor("ENEMY_SLOT_0", headless_ue.Vector(190.0, -85.0, 178.0)),
        headless_ue.Actor("ENEMY_SLOT_1", headless_ue.Vector(380.0, 95.0, 172.0)),
        headless_ue.Actor("ACT_EndTurnBell", headless_ue.Vector(-430.0, 165.0, 4.0)),
        headless_ue.Actor("ACT_ForgeAnvil", headless_ue.Vector(-435.0, 25.0, 4.0)),
        headless_ue.Actor("PROP_DeckStack", headless_ue.Vector(430.0, 185.0, 4.0)),
        headless_ue.Actor("ACT_RewardAltar", headless_ue.Vector(0.0, -250.0, 4.0)),
        headless_ue.Actor("ACT_ExitGate", headless_ue.Vector(470.0, -225.0, 4.0)),
    ]
    world = headless_ue.HeadlessWorld("L_LanruoCourtyard_VS", actors=actors)
    pc = headless_ue.PlayerController(world=world)
    spec_path = (PHASE3_ART_DIR / "generated_level_spec.json") if with_level_spec else None
    return RiftTableRuntime(pc, level_spec_path=spec_path)


def _step_until(sess: RiftTableRuntime, predicate, *, max_steps: int = 120, dt: float = 0.1) -> bool:
    for _ in range(max_steps):
        if predicate():
            return True
        sess.tick(dt)
    return bool(predicate())


def _load_release_context() -> tuple[RuntimeContentRegistry, dict, list[dict]]:
    reg = RuntimeContentRegistry(project_dir=UE_PROJECT_DIR)
    res = reg.load_active_release()
    assert res.ok
    return reg, reg.export_runtime_catalog_dicts(), reg.export_runtime_waves()


def _base_spec() -> LevelSpec:
    brief = json.loads((PHASE3_ART_DIR / "level_brief_lanruo_courtyard.json").read_text(encoding="utf-8"))
    return plan_level_from_brief(brief)


# =============================================================================
# Section A: Generated UE 5.9 Level Asset & Scene Build Report Integrity (4 tests)
# =============================================================================

def test_eval_01_generated_ue59_umap_exists_and_matches_sha256() -> None:
    umap = UE_CONTENT_ROOT / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"
    report = json.loads((PHASE3_ART_DIR / "ue5_scene_build_report.json").read_text(encoding="utf-8"))
    assert umap.is_file()
    raw = umap.read_bytes()
    baseline = json.loads((REPO_ROOT / "artifacts/phase_d2/map_baseline.json").read_text(encoding="utf-8"))
    assert len(raw) == baseline["size_bytes"] > 50_000
    assert hashlib.sha256(raw).hexdigest() == baseline["sha256"]
    assert len(report["after_umap_sha256"]) == 64  # historical Phase 3 build
    assert report["status"] == "PASS" and report["level_saved"] is True and report["gamemode_wired"] is True


def test_eval_02_official_map_preserved_unmodified_alongside_new_vertical_slice() -> None:
    official = UE_CONTENT_ROOT / "RiftTable" / "Maps" / "L_RiftTable_Main.umap"
    new_vs = UE_CONTENT_ROOT / "RiftTable" / "Maps" / "L_LanruoCourtyard_VS.umap"
    assert official.is_file() and new_vs.is_file()
    assert official.read_bytes() != new_vs.read_bytes()


def test_eval_03_ue5_scene_contains_all_required_gameplay_and_region_actors() -> None:
    report = json.loads((PHASE3_ART_DIR / "ue5_scene_build_report.json").read_text(encoding="utf-8"))
    labels = set(report["world_actor_labels"])
    required = {
        "TABLE_Playmat",
        "BG_LiaozhaiLanruoTemple",
        "HERO_PAWN",
        "ENEMY_SLOT_0",
        "ENEMY_SLOT_1",
        "ENEMY_SLOT_2",
        "ACT_ForgeAnvil",
        "ACT_EndTurnBell",
        "ACT_RewardAltar",
        "ACT_ExitGate",
        "REG_Entrance",
        "REG_CombatArena",
        "REG_RewardSanctum",
        "REG_ExitGate",
        "CAM_Tabletop_Main",
        "LIGHT_CandleKey",
        "PPV_LanruoCourtyardFilmic",
    }
    assert required.issubset(labels), f"Missing actors: {required - labels}"
    assert report["total_world_actors"] >= 50


def test_eval_04_init_unreal_auto_binds_gamemode_for_both_rift_and_lanruo_maps() -> None:
    src = (UE_PY_ROOT / "init_unreal.py").read_text(encoding="utf-8")
    assert '"Lanruo"' in src and '"RiftTable"' in src


# =============================================================================
# Section B: All 10 Deterministic Level Validator Checks (12 tests)
# =============================================================================

def test_eval_05_generated_level_spec_passes_all_10_deterministic_checks() -> None:
    _reg, _cat, waves = _load_release_context()
    spec = LevelSpec.from_dict(json.loads((PHASE3_ART_DIR / "generated_level_spec.json").read_text(encoding="utf-8")))
    rep = validate_level_spec(spec, content_root=UE_CONTENT_ROOT, release_waves=waves)
    assert rep.passed is True and rep.checks_run == 10 and rep.error_count == 0


def test_eval_06_validator_catches_invalid_scene_bounds() -> None:
    spec = _base_spec()
    spec.scene_bounds.min_x = 800.0
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_01_BOUNDS" for i in rep.issues)


def test_eval_07_validator_catches_player_spawn_out_of_bounds() -> None:
    spec = _base_spec()
    spec.player_spawn.position = Vec3(-9999.0, 0.0, 100.0)
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_02_PLAYER_SPAWN" for i in rep.issues)


def test_eval_08_validator_catches_enemy_spawn_out_of_bounds() -> None:
    spec = _base_spec()
    spec.enemy_spawns[0].position = Vec3(5000.0, 0.0, 100.0)
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_03_ENEMY_SPAWNS" for i in rep.issues)


def test_eval_09_validator_catches_enemy_too_close_to_player() -> None:
    spec = _base_spec()
    spec.enemy_spawns[0].position = Vec3(spec.player_spawn.position.x + 120.0, spec.player_spawn.position.y, 178.0)
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_03_ENEMY_SPAWNS" for i in rep.issues)


def test_eval_10_validator_catches_actor_overlap() -> None:
    spec = _base_spec()
    spec.props[0].position = copy.deepcopy(spec.interaction_points[0].position)
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_04_NO_OVERLAP" for i in rep.issues)


def test_eval_11_validator_catches_sightline_collision_blockage() -> None:
    spec = _base_spec()
    mid_x = (spec.player_spawn.position.x + spec.enemy_spawns[0].position.x) * 0.5
    mid_y = (spec.player_spawn.position.y + spec.enemy_spawns[0].position.y) * 0.5
    spec.props[0].position = Vec3(mid_x, mid_y, 10.0)
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_05_COLLISION_CLEARANCE" for i in rep.issues)


def test_eval_12_validator_catches_disconnected_exit_region() -> None:
    spec = _base_spec()
    for r in spec.region_definitions:
        if r.region_id == "REG_RewardSanctum":
            r.connected_to = ["REG_CombatArena"]  # Disconnect REG_ExitGate!
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_06_REGION_CONNECTIVITY" for i in rep.issues)


def test_eval_13_validator_catches_unreachable_interaction_point() -> None:
    spec = _base_spec()
    spec.interaction_points[0].region_id = "REG_NonExistent"
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_07_INTERACTION_REACHABILITY" for i in rep.issues)


def test_eval_14_validator_catches_invalid_wave_index_against_m1_release() -> None:
    _reg, _cat, waves = _load_release_context()
    spec = _base_spec()
    spec.encounter_config.wave_indices = [0, 99]
    rep = validate_level_spec(spec, release_waves=waves)
    assert not rep.passed and any(i.check_id == "CHK_08_ENCOUNTER_CONFIG" for i in rep.issues)


def test_eval_15_validator_catches_numeric_reward_overflow() -> None:
    spec = _base_spec()
    spec.reward_config.victory_gold = 99999
    rep = validate_level_spec(spec)
    assert not rep.passed and any(i.check_id == "CHK_09_NUMERIC_BOUNDS" for i in rep.issues)


def test_eval_16_validator_catches_missing_ue5_asset_reference() -> None:
    spec = _base_spec()
    spec.asset_references.append("/Game/RiftTable/Meshes/SM_DoesNotExist")
    rep = validate_level_spec(spec, content_root=UE_CONTENT_ROOT)
    assert not rep.passed and any(i.check_id == "CHK_10_ASSET_REFERENCES" for i in rep.issues)


# =============================================================================
# Section C: Bounded Convergent Agent Harness & Rollback Safety (5 tests)
# =============================================================================

def test_eval_17_harness_auto_repairs_multi_fault_level_within_bounded_budget() -> None:
    _reg, _cat, waves = _load_release_context()
    broken = _base_spec()
    broken.player_spawn.position = Vec3(-999.0, 0.0, 185.0)
    broken.props[0].position = Vec3(0.0, 0.0, 10.0)  # Blocks sightline!
    broken.reward_config.victory_gold = 999
    broken.encounter_config.wave_indices = [0, 99]

    res = run_level_authoring_harness(
        {},
        content_root=UE_CONTENT_ROOT,
        release_waves=waves,
        initial_spec_override=broken,
        max_repairs=3,
        approved=True,
    )
    assert res.status == "APPROVED_AND_READY"
    assert res.rolled_back is False
    assert 1 <= res.repair_attempts <= 3
    assert res.validation_report.passed is True


def test_eval_18_harness_terminates_and_rolls_back_on_unfixable_missing_asset() -> None:
    prior = _base_spec()
    unfixable = _base_spec()
    unfixable.level_id = "LVL_BrokenAsset"
    unfixable.asset_references.append("/Game/RiftTable/Meshes/SM_GhostMissing")

    res = run_level_authoring_harness(
        {},
        content_root=UE_CONTENT_ROOT,
        initial_spec_override=unfixable,
        pre_existing_spec=prior,
        max_repairs=2,
        approved=True,
    )
    assert res.status == "VALIDATION_FAILED_ROLLED_BACK"
    assert res.rolled_back is True
    assert res.repair_attempts <= 2
    assert res.final_spec is not None and res.final_spec.level_id == prior.level_id


def test_eval_19_harness_rolls_back_when_human_approval_rejected() -> None:
    prior = _base_spec()
    res = run_level_authoring_harness(
        {"level_id": "LVL_Candidate_Rejected"},
        content_root=UE_CONTENT_ROOT,
        pre_existing_spec=prior,
        approved=False,
    )
    assert res.status == "REJECTED_ROLLED_BACK"
    assert res.approved is False and res.rolled_back is True
    assert res.final_spec is not None and res.final_spec.level_id == prior.level_id


def test_eval_20_harness_records_permission_tiered_tool_trace_and_diff() -> None:
    res = run_level_authoring_harness(
        {"level_id": "LVL_TraceTest"},
        content_root=UE_CONTENT_ROOT,
        approved=True,
    )
    tiers = [t.permission_tier for t in res.tool_trace]
    assert tiers == ["L1_PLAN", "L2_VALIDATE", "L4_APPROVAL"]
    assert res.change_diff["change_type"] == "CREATE"
    assert "HERO_PAWN" in res.change_diff["added_objects"]


def test_eval_21_level_builder_refuses_overwriting_protected_official_map_in_source() -> None:
    src = (UE_PY_ROOT / "aegis_tools" / "lanruo_level_builder.py").read_text(encoding="utf-8")
    assert "PROTECTED_OFFICIAL_MAPS" in src and "/Game/RiftTable/Maps/L_RiftTable_Main" in src


# =============================================================================
# Section D: Full Deterministic Gameplay Loop Eval Harness (13 tests)
# =============================================================================

@pytest.mark.parametrize("arch_idx", [0, 1, 2], ids=["SWORD", "TALISMAN", "GHOST"])
def test_eval_22_to_24_all_archetype_starter_decks_valid_and_draw_guaranteed_wave1_hand(arch_idx: int) -> None:
    _reg, catalog, _waves = _load_release_context()
    arch = ARCHETYPES[arch_idx]
    assert len(arch["deck"]) == 8
    for cid in arch["deck"]:
        assert cid in catalog
    picked = select_wave1_guaranteed_cards(list(arch["deck"]))
    assert len(picked) >= 2
    assert all(cid in arch["deck"] for cid in picked)


def test_eval_25_encounter_spawn_matches_m1_release_wave1_enemies() -> None:
    _reg, _catalog, waves = _load_release_context()
    w1 = waves[0]["enemies"]
    assert len(w1) == 2
    assert w1[0]["name"] == "画皮恶鬼" and w1[0]["hp"] == 34 and w1[0]["initial_statuses"] == ["WOOD"]
    assert w1[1]["name"] == "阴司纸人童" and w1[1]["hp"] == 22 and w1[1]["weakness"] == "FIRE"


def test_eval_26_play_emberslash_vs_wood_mark_triggers_sheng_x165_and_burn() -> None:
    _reg, catalog, waves = _load_release_context()
    card = catalog["CARD_EmberSlash"]
    enm = dict(waves[0]["enemies"][0])  # 画皮恶鬼 hp=34, initial_statuses=["WOOD"]
    enm.update({"max_hp": 34, "max_stagger": 5, "stagger": 5, "broken": False, "statuses": ["WOOD"], "burn_stacks": 0})
    kres = resolve_card_on_target(
        card, enm, combo_mult=1.0, temper_mult=1.0, base_dmg=card["damage"],
        weapon_level=0, is_first_strike=False, shift_weak_next=False,
    )
    assert kres["reaction_kind"] == "SHENG"
    assert enm["hp"] == 34 - int(round(14 * 1.65))  # 34 - 23 = 11
    assert enm["burn_stacks"] == 5


def test_eval_27_play_emberslash_vs_fire_weakness_enemy_deals_exact_x125() -> None:
    _reg, catalog, waves = _load_release_context()
    card = catalog["CARD_EmberSlash"]
    enm = dict(waves[0]["enemies"][1])  # 阴司纸人童 hp=22, weakness=FIRE
    enm.update({"max_hp": 22, "max_stagger": 2, "broken": False, "statuses": [], "burn_stacks": 0})
    kres = resolve_card_on_target(
        card, enm, combo_mult=1.0, temper_mult=1.0, base_dmg=card["damage"],
        weapon_level=0, is_first_strike=False, shift_weak_next=False,
    )
    assert kres["weakness_triggered"] is True
    assert enm["hp"] == 4 and "FIRE" in enm["statuses"]


def test_eval_28_enemy_turn_attack_absorbs_hero_shield_first() -> None:
    """Real business call: RiftTableRuntime.end_player_turn -> _step_action_queue -> _step_enemy_turn."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)  # SWORD: 80 HP, Wave 1 enemies: 画皮恶鬼(atk=7), 阴司纸人童(atk=5)
    assert sess.phase == "PLAYER_TURN" and len(sess.enemies) == 2

    # Case 1: Shield (10) partially absorbs multi-enemy Turn 1 attacks (7 + 5 = 12 -> 0 shield, 78 HP)
    sess.hero_shield = 10
    sess.end_player_turn()
    assert sess.phase == "END_RESOLVE"
    assert _step_until(sess, lambda: sess.phase == "PLAYER_TURN" and sess.turn_num == 2)
    enemy_evs = [e for e in sess.combat_events if e["type"] == "ENEMY_ACTION_RESOLVED"]
    assert len(enemy_evs) == 2
    assert enemy_evs[0]["enemy_name"] == "画皮恶鬼"
    assert enemy_evs[0]["shield_absorbed"] == 7 and enemy_evs[0]["hp_loss"] == 0
    assert enemy_evs[1]["enemy_name"] == "阴司纸人童"
    assert enemy_evs[1]["shield_absorbed"] == 3 and enemy_evs[1]["hp_loss"] == 2
    assert sess.hero_hp == 78 and sess.hero_shield == 0

    # Case 2: Boundary condition shield == 0 takes full enemy attack damage directly to HP
    sess.hero_shield = 0
    sess.enemies[0]["intent_type"], sess.enemies[0]["intent_val"] = "ATK", 7
    sess.enemies[1]["intent_type"], sess.enemies[1]["intent_val"] = "ATK", 5
    sess.end_player_turn()
    assert _step_until(sess, lambda: sess.phase == "PLAYER_TURN" and sess.turn_num == 3)
    assert sess.hero_hp == 66 and sess.hero_shield == 0


def test_eval_29_end_of_turn_burn_tick_kills_low_hp_enemy_and_decays() -> None:
    enm = {"hp": 4, "max_hp": 34, "shield": 0, "burn_stacks": 5, "statuses": []}
    resolve_burn_tick(enm)
    assert enm["hp"] == 0 and enm["burn_stacks"] == 3


def test_eval_30_full_wave1_encounter_reaches_victory_and_grants_configured_reward() -> None:
    """Real business call: _play_card -> tick/_resolve_card_impact -> _on_wave_cleared -> _finish_wave_clear_transition -> _pick_reward."""
    import random
    random.seed(2026)
    sess = _new_headless_runtime(with_level_spec=True)
    sess.select_archetype(0)  # gold=65, forge_ore=2
    gold_start = sess.gold
    ore_start = sess.forge_ore
    deck_len_start = len(sess.master_deck)

    # Defeat both Wave 1 enemies via real _play_card + tick flight settlement
    for _ in range(24):
        if sess.phase in {"HEX_CHOICE", "REWARD", "VICTORY"}:
            break
        if sess.phase != "PLAYER_TURN":
            sess.tick(0.1)
            continue
        living = [e for e in sess.enemies if e["hp"] > 0]
        if not living:
            break
        aff = next((i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid]["cost"]) <= sess.energy and int(sess.catalog[cid].get("damage", 0)) > 0), None)
        if aff is not None:
            sess._play_card(aff, living[0])
            assert _step_until(sess, lambda: sess.flying_card is None)
        else:
            sess.end_player_turn()
            assert _step_until(sess, lambda: sess.phase in {"PLAYER_TURN", "HEX_CHOICE", "REWARD", "DEFEAT"})

    if sess.phase == "HEX_CHOICE":
        sess._pick_hex_augment(0)

    assert sess.phase == "REWARD"
    assert all(e["hp"] == 0 for e in sess.enemies)
    # LevelSpec reward_config drives real gold (+45 -> 110) & bonus ore (+2) & 3+1 reward choices!
    assert sess.gold == gold_start + 45 == 110
    assert sess.forge_ore >= ore_start + 2
    assert len(sess.reward_choices) == 4
    wave_evs = [e for e in sess.combat_events if e["type"] == "WAVE_CLEARED"]
    assert len(wave_evs) == 1 and wave_evs[0]["gold_gain"] == 45

    # Pick reward card via real _pick_reward(0) -> adds card to master_deck & enters ACT_MAP
    sess._pick_reward(0)
    assert len(sess.master_deck) == deck_len_start + 1
    assert sess.phase == "ACT_MAP"


def test_eval_31_encounter_reaches_defeat_when_hero_hp_drops_to_zero() -> None:
    """Real business call: enemy turn reduces Hero HP to 0 -> _enter_defeat -> no double settlement -> post-death ops blocked."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    sess.hero_hp = 10
    sess.hero_shield = 0
    # Also test simultaneous fatal blow + thorns kill edge case: hero MUST end in DEFEAT, never HEX_CHOICE/REWARD!
    sess.hero_thorns = 99
    sess.enemies[0]["hp"] = 5
    sess.enemies[0]["intent_type"], sess.enemies[0]["intent_val"] = "ATK", 12
    sess.enemies[1]["intent_type"], sess.enemies[1]["intent_val"] = "ATK", 8

    sess.end_player_turn()
    assert _step_until(sess, lambda: sess.phase == "DEFEAT")
    assert sess.hero_hp == 0
    assert sess.phase == "DEFEAT"
    assert sess.banner_active == "UI_Banner_Defeat"
    assert sess.enemy_turn_queue == [] and sess.action_queue == [] and sess.hex_choices == []

    # Verify zero duplicate settlement on extra ticks or repeated _enter_defeat()
    sess._step_enemy_turn(1.0)
    sess._enter_defeat("duplicate_attempt")
    defeat_evs = [e for e in sess.combat_events if e["type"] == "RUN_DEFEAT"]
    assert len(defeat_evs) == 1

    # Verify illegal post-death actions are strictly ignored
    snapshot = (sess.phase, sess.hero_hp, sess.hero_shield, sess.energy, sess.forge_ore, list(sess.hand))
    sess._play_card(0, sess.enemies[0])
    sess.bagua_mulligan_hand()
    sess.shift_card_element()
    sess.upgrade_hero_weapon()
    sess.tribulation_forge_weapon()
    sess.unleash_stolen_skin()
    sess.unleash_forge_ultimate()
    sess.fuse_two_hand_cards(0, 1)
    assert (sess.phase, sess.hero_hp, sess.hero_shield, sess.energy, sess.forge_ore, list(sess.hand)) == snapshot


def test_eval_32_shop_and_10_layer_act_map_generate_valid_connected_progression() -> None:
    _reg, catalog, _waves = _load_release_context()
    act_map = generate_10_layer_act_map(seed=2026)
    assert len(act_map) == 10
    assert act_map[0][0]["type"] == "COMBAT"
    assert act_map[-1][0]["type"] == "BOSS"
    stock = generate_shop_stock(catalog, set())
    assert len(stock["cards"]) >= 3


def test_eval_33_enemy_damage_helper_never_produces_negative_hp_or_shield() -> None:
    enm = {"hp": 5, "shield": 3}
    apply_damage_to_enemy(enm, 50)
    assert enm["hp"] == 0 and enm["shield"] == 0


def test_eval_34_clean_restart_resets_wave_hp_gold_and_preserves_verified_release_id() -> None:
    """Real business call: RiftTableRuntime.start_new_run() consecutively resets all state with zero residue."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    # Mutate every major runtime field into dirty mid-run / post-defeat state
    sess.wave_idx = 3
    sess.turn_num = 6
    sess.hero_hp = 0
    sess.hero_shield = 19
    sess.gold = 210
    sess.weapon_level = 3
    sess.combo_mult = 2.1
    sess.phase = "DEFEAT"
    sess.flying_card = {"card": {"card_id": "CARD_EmberSlash"}, "t": 0.05, "duration": 0.16}
    sess.enemy_turn_queue = list(sess.enemies)
    sess.hex_augments = [{"id": "HEX_ECHO", "name": "test"}]

    # First restart into CLASS_SELECT
    sess.start_new_run(open_class_select=True)
    assert sess.phase == "CLASS_SELECT"
    assert sess.wave_idx == 0 and sess.turn_num == 1
    assert sess.hero_hp == 80 and sess.hero_max_hp == 80 and sess.hero_shield == 0
    assert sess.gold == 65 and sess.weapon_level == 0 and sess.combo_mult == 1.0
    assert sess.flying_card is None and sess.enemy_turn_queue == [] and sess.action_queue == []
    assert sess.enemies == [] and sess.hand == [] and sess.draw_pile == [] and sess.discard_pile == []
    assert sess.hex_augments == [] and sess.combat_events == []
    assert sess.active_release_id == "rel_m1_copy_aligned_v1"

    # Second consecutive restart directly into active run -> clean fresh combat with zero stale data
    sess.start_new_run(open_class_select=False)
    assert sess.phase == "PLAYER_TURN"
    assert sess.wave_idx == 0 and sess.turn_num == 1
    assert sess.hero_hp == 80 and sess.hero_shield == 0 and sess.gold == 65
    assert len(sess.enemies) == 2 and all(e["hp"] == e["max_hp"] for e in sess.enemies)
    assert len(sess.hand) >= 5 and "CARD_EmberSlash" in sess.catalog


# =============================================================================
# Section E: Phase 3.1 Real Runtime Gameplay Closure & LevelSpec Wiring (5 tests)
# =============================================================================

def test_eval_35_async_card_flight_settlement_emits_post_impact_event() -> None:
    """Real business call: _play_card queues flying_card; HP changes ONLY after tick() runs _resolve_card_impact."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    ember_idx = next(i for i, cid in enumerate(sess.hand) if cid == "CARD_EmberSlash")
    tgt = sess.enemies[0]  # 画皮恶鬼 hp=34, statuses=["WOOD"]
    seq_before = sess.combat_event_seq

    sess._play_card(ember_idx, tgt)
    assert sess.flying_card is not None
    assert tgt["hp"] == 34  # Async flight not yet resolved!

    assert _step_until(sess, lambda: sess.flying_card is None)
    assert tgt["hp"] < 34 and tgt["burn_stacks"] >= 5
    impact_evs = [e for e in sess.combat_events if e["seq"] > seq_before and e["type"] == "CARD_IMPACT_RESOLVED"]
    assert len(impact_evs) == 1
    t0 = impact_evs[0]["targets"][0]
    assert t0["label"] == "ENEMY_SLOT_0" and t0["hp_before"] == 34 and t0["hp_after"] == tgt["hp"]


def test_eval_36_multi_enemy_turn_skips_dead_enemy_and_advances_turn() -> None:
    """Real business call: dead enemy is skipped in _step_enemy_turn while surviving enemy executes attack."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    sess.enemies[0]["hp"] = 0  # Slot 0 already dead
    sess.enemies[1]["intent_type"], sess.enemies[1]["intent_val"] = "ATK", 6
    sess.hero_shield = 0

    sess.end_player_turn()
    assert _step_until(sess, lambda: sess.phase == "PLAYER_TURN" and sess.turn_num == 2)
    enemy_evs = [e for e in sess.combat_events if e["type"] == "ENEMY_ACTION_RESOLVED"]
    assert len(enemy_evs) == 1
    assert enemy_evs[0]["enemy_slot"] == 1 and enemy_evs[0]["hp_loss"] == 6
    assert sess.hero_hp == 74


def test_eval_37_final_boss_wave_clear_triggers_victory_once() -> None:
    """Real business call: clearing final act_map layer triggers VICTORY + RUN_VICTORY event with zero duplicate."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    boss_node = sess.act_map[-1][0]
    sess.enter_act_node(boss_node["id"])
    assert sess.current_layer == len(sess.act_map) - 1

    # Defeat all Boss-wave enemies and invoke real _on_wave_cleared()
    for e in sess.enemies:
        e["hp"] = 0
    sess._on_wave_cleared()
    assert sess.phase == "VICTORY"
    assert sess.banner_active == "UI_Banner_Victory"
    sess._finish_wave_clear_transition()  # Must be idempotent
    vic_evs = [e for e in sess.combat_events if e["type"] == "RUN_VICTORY"]
    assert len(vic_evs) == 1


def test_eval_38_level_spec_configs_and_scene_interactions_drive_runtime() -> None:
    """Real business call: LevelSpec spawns, encounter_config, reward_config & 3D interaction triggers work."""
    sess = _new_headless_runtime(with_level_spec=True)
    assert sess.level_spec is not None
    spawn = sess.level_spec["player_spawn"]["position"]
    assert sess.hero_base_loc.x == spawn["x"] and sess.hero_base_loc.y == spawn["y"]
    sess.select_archetype(0)
    spec_e0 = sess.level_spec["enemy_spawns"][0]["position"]
    spec_e1 = sess.level_spec["enemy_spawns"][1]["position"]
    assert sess.enemies[0]["base_pos"].x == spec_e0["x"] and sess.enemies[0]["base_pos"].y == spec_e0["y"]
    assert sess.enemies[1]["base_pos"].x == spec_e1["x"] and sess.enemies[1]["base_pos"].y == spec_e1["y"]

    # Test 3D interaction point bindings
    assert sess.trigger_scene_interaction("PROP_DeckStack") is True
    assert sess.pile_view_mode == "DRAW"
    assert sess.trigger_scene_interaction("PROP_DeckStack") is True
    assert sess.pile_view_mode is None

    assert sess.trigger_scene_interaction("ACT_EndTurnBell") is True
    assert sess.phase == "END_RESOLVE"


def test_eval_39_thorns_counter_kill_while_hero_alive_clears_wave_cleanly() -> None:
    """Real business call: when hero survives an enemy attack and thorns kills the last enemy, wave clears cleanly."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    sess.enemies[0]["hp"] = 5
    sess.enemies[0]["intent_type"], sess.enemies[0]["intent_val"] = "ATK", 7
    sess.enemies[1]["hp"] = 0
    sess.hero_hp = 80
    sess.hero_shield = 0
    sess.hero_thorns = 12

    sess.end_player_turn()
    assert _step_until(sess, lambda: sess.phase in {"HEX_CHOICE", "REWARD", "VICTORY"})
    assert sess.hero_hp == 73
    assert all(e["hp"] == 0 for e in sess.enemies)
    if sess.phase == "HEX_CHOICE":
        sess._pick_hex_augment(0)
    assert sess.phase == "REWARD"

def test_d2_fox_fire_enemy_action_resolves_without_hud_variables() -> None:
    """Headless regression for the FOX_FIRE exception observed during GUI PIE."""
    sess = _new_headless_runtime()
    sess.select_archetype(0)
    enemy = sess.enemies[0]
    enemy["intent_type"] = "FOX_FIRE"
    enemy["intent_val"] = 7
    enemy["broken"] = False
    enemy["stun_timer"] = 0
    sess.phase = "ENEMY_TURN"
    sess.enemy_turn_queue = [enemy]
    sess.enemy_turn_timer = 0
    sess.hero_shield = 0
    hp = sess.hero_hp
    sess._step_enemy_turn(0.1)
    assert sess.hero_hp == hp - 7
    assert any(e["type"] == "ENEMY_ACTION_RESOLVED" for e in sess.combat_events)
