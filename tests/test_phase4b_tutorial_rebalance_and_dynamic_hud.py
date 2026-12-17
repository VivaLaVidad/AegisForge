"""Phase 4B Automated Verification Suite:
- T0-T5 Progressive Interactive Tutorial & Persistence (10 acceptance cases)
- Named Release Channel `phase4b` (`rel_p4_core_rebalance_v1`), Rollback & Fail-Closed Integrity
- Dynamic Release-Driven Card Text Overlay (`format_card_dynamic_overlay`)
- Six-Policy Paired CRN Real-Runtime Smoke Test
"""

from __future__ import annotations

import json
import shutil
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UE5_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE5_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE5_PY_ROOT))

from aegis_tools.runtime_release_adapter import ReleaseLocator, RuntimeContentRegistry
from aegis_tools.tutorial_controller import (
    TutorialController,
    TutorialStage,
    TutorialStatus,
    format_card_dynamic_overlay,
)
from apps.forge_backend.game_data.balance.six_policy_crn import (
    _install_headless_unreal_shim,
    run_single_policy_simulation,
)


def _make_headless_runtime(
    tmp_path: Path,
    *,
    release_channel: str | None = "phase4b",
    enable_onboarding: bool = True,
    progress_file: Path | None = None,
):
    _install_headless_unreal_shim()
    from aegis_tools import rift_table_game as rtg

    pc = types.SimpleNamespace(
        get_world=lambda: object(),
        set_view_target_with_blend=lambda *a, **k: None,
        set_editor_property=lambda *a, **k: None,
        get_mouse_position=lambda: (0.0, 0.0),
        get_viewport_size=lambda: (1280, 720),
        was_input_key_just_pressed=lambda k: False,
        was_input_key_just_released=lambda k: False,
        is_input_key_down=lambda k: False,
        project_world_location_to_screen=lambda loc, rel=False: None,
    )
    pf = progress_file or (tmp_path / "tutorial_progress.json")
    return rtg.RiftTableRuntime(
        pc,
        release_channel=release_channel,
        tutorial_progress_path=pf,
        enable_onboarding=enable_onboarding,
    )


def _flush_card_flight(sess) -> None:
    for _ in range(12):
        if getattr(sess, "flying_card", None) is None and getattr(sess, "hitstop_timer", 0.0) <= 0.0:
            break
        sess.tick(0.10)


# ==============================================================================
# 1. T0-T5 PROGRESSIVE INTERACTIVE TUTORIAL TESTS
# ==============================================================================


def test_p4b_tutorial_01_first_boot_enters_t0_and_hides_non_essential_ui(tmp_path: Path) -> None:
    sess = _make_headless_runtime(tmp_path, release_channel="phase4b", enable_onboarding=True)
    assert sess.tutorial.is_active is True
    assert sess.tutorial.status == TutorialStatus.IN_PROGRESS
    assert sess.tutorial.stage == TutorialStage.T0_INTRO
    assert sess.active_release_id.startswith("rel_p4")

    vis = sess.tutorial.get_ui_visibility()
    assert vis["show_skip_tutorial"] is True
    assert vis["show_combo"] is False
    assert vis["show_relics"] is False
    assert vis["show_mulligan"] is False
    assert vis["show_shift_elem"] is False
    assert vis["show_piles"] is False
    assert vis["show_wuxing_tags"] is False


def test_p4b_tutorial_02_exact_stage_progression_t0_through_t5_to_completed(tmp_path: Path) -> None:
    pf = tmp_path / "tut.json"
    sess = _make_headless_runtime(tmp_path, enable_onboarding=True, progress_file=pf)
    assert sess.tutorial.stage == TutorialStage.T0_INTRO

    # T0 -> T1: dismiss intro banner -> T1_ATTACK
    sess.tutorial.advance_from_t0()
    assert sess.tutorial.stage == TutorialStage.T1_ATTACK

    # T1 guardrail: cannot end turn before playing a T1 attack while energy > 0
    ok_end, reason = sess.tutorial.is_action_allowed("END_TURN", hand=sess.hand, catalog=sess.catalog, energy=sess.energy)
    assert ok_end is False
    assert reason

    # Play attack in T1 -> advances cleanly to T2_DEFEND
    enm = sess._living_enemies()[0]
    atk_idx = next(i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid].get("damage", 0)) > 0)
    sess._play_card(atk_idx, enm)
    _flush_card_flight(sess)
    assert sess.tutorial.stage == TutorialStage.T2_DEFEND

    # T2 guardrail: must gain shield before ending turn
    ok_end_t2, _ = sess.tutorial.is_action_allowed("END_TURN", hand=sess.hand, catalog=sess.catalog, energy=sess.energy)
    assert ok_end_t2 is False

    # Play shield card in T2 -> end turn -> enemy attacks into shield -> advances to T3!
    shd_idx = next(i for i, cid in enumerate(sess.hand) if int(sess.catalog[cid].get("shield", 0)) > 0)
    sess._play_card(shd_idx, None)
    _flush_card_flight(sess)
    assert sess.hero_shield > 0
    sess.end_player_turn()
    while sess.phase in {"END_RESOLVE", "ENEMY_TURN"}:
        sess.tick(0.25) if sess.phase == "END_RESOLVE" else sess._step_enemy_turn(0.5)
    assert sess.tutorial.stage == TutorialStage.T3_COMBAT_LOOP

    # Clear T3 combat loop -> T4 Wu Xing Sheng
    sess._on_wave_cleared()
    assert sess.tutorial.stage == TutorialStage.T4_WUXING_SHENG

    # T4: play WOOD primer then FIRE detonator to trigger SHENG ×1.65!
    enm = sess._living_enemies()[0]
    wood_idx = next(i for i, cid in enumerate(sess.hand) if sess.catalog[cid]["element"] == "WOOD")
    sess._play_card(wood_idx, enm)
    _flush_card_flight(sess)
    assert "WOOD" in enm["statuses"]
    fire_idx = next(i for i, cid in enumerate(sess.hand) if sess.catalog[cid]["element"] == "FIRE")
    sess._play_card(fire_idx, enm)
    _flush_card_flight(sess)
    assert any(ev.get("event") == "T4_SHENG_TRIGGERED" for ev in sess.tutorial.event_log)
    # If Wood->Fire ×1.65 killed 藤影画皮 directly, we already advanced to T5; otherwise clear T4
    if sess.tutorial.stage == TutorialStage.T4_WUXING_SHENG:
        sess._on_wave_cleared()
    assert sess.tutorial.stage == TutorialStage.T5_SOLO_ENCOUNTER
    sess._on_wave_cleared()
    assert sess.tutorial.status == TutorialStatus.COMPLETED
    assert sess.tutorial.is_active is False
    assert sess.phase == "CLASS_SELECT"
    assert pf.is_file()
    saved = json.loads(pf.read_text(encoding="utf-8"))
    assert saved["status"] == "COMPLETED"


def test_p4b_tutorial_03_skip_and_relaunch_persistence(tmp_path: Path) -> None:
    pf = tmp_path / "tut_skip.json"
    sess1 = _make_headless_runtime(tmp_path, enable_onboarding=True, progress_file=pf)
    assert sess1.tutorial.is_active is True
    sess1.skip_tutorial_to_full_mode()
    assert sess1.tutorial.status == TutorialStatus.SKIPPED
    assert sess1.tutorial.is_active is False
    assert sess1.phase == "CLASS_SELECT"

    # Relaunch: should NOT re-enter tutorial
    sess2 = _make_headless_runtime(tmp_path, enable_onboarding=True, progress_file=pf)
    assert sess2.tutorial.status == TutorialStatus.SKIPPED
    assert sess2.tutorial.is_active is False
    assert sess2.phase == "CLASS_SELECT"

    # Replay tutorial explicitly restarts from T0
    sess2.start_tutorial(restart_from_t0=True)
    assert sess2.tutorial.is_active is True
    assert sess2.tutorial.stage == TutorialStage.T0_INTRO


def test_p4b_tutorial_04_corrupt_progress_json_recovers_safely_and_defeat_retries(tmp_path: Path) -> None:
    pf = tmp_path / "corrupt_tut.json"
    pf.write_text("{corrupt_json_not_valid!!!", encoding="utf-8")
    sess = _make_headless_runtime(tmp_path, enable_onboarding=True, progress_file=pf)
    assert sess.tutorial.is_active is True
    assert sess.tutorial.stage == TutorialStage.T0_INTRO

    # Simulate defeat during tutorial -> retry resets stage cleanly
    sess.hero_hp = 0
    sess._enter_defeat()
    assert sess.phase == "DEFEAT"
    assert sess.tutorial.stage_defeated is True
    sess.retry_tutorial_stage()
    assert sess.phase == "PLAYER_TURN"
    assert sess.hero_hp == sess.hero_max_hp
    assert sess.tutorial.stage == TutorialStage.T0_INTRO


# ==============================================================================
# 2. RELEASE CHANNEL, ROLLBACK & FAIL-CLOSED INTEGRITY TESTS
# ==============================================================================


def test_p4b_release_01_channel_loads_rebalanced_v1_while_m1_default_remains_intact() -> None:
    reg = RuntimeContentRegistry(project_dir=REPO_ROOT / "ue5_rift_echoes")
    m1_res = reg.load_active_release(channel=None)
    assert m1_res.ok is True
    assert m1_res.active_release_id == "rel_m1_copy_aligned_v1"
    m1_cards = reg.export_runtime_catalog_dicts()
    assert int(m1_cards["CARD_EmberSlash"]["damage"]) == 14

    p4_res = reg.load_active_release(channel="phase4b")
    assert p4_res.ok is True
    assert p4_res.active_release_id.startswith("rel_p4")
    p4_cards = reg.export_runtime_catalog_dicts()
    assert len(p4_cards) == 24
    # Attack / Defense separation verified on live Release payload
    assert int(p4_cards["CARD_EmberSlash"]["damage"]) == 7
    assert int(p4_cards["CARD_EmberSlash"]["shield"]) == 0
    assert int(p4_cards["CARD_ClockShield"]["damage"]) == 0
    assert int(p4_cards["CARD_ClockShield"]["shield"]) == 8
    # Zero stale ×2 in Phase 4B Release descriptions
    for cid, cdef in p4_cards.items():
        assert "×2" not in str(cdef.get("desc_zh", "")), f"Stale ×2 found in {cid}"


def test_p4b_release_02_tampered_manifest_fails_closed_without_silent_m1_fallback(tmp_path: Path) -> None:
    rel_copy = tmp_path / "releases"
    shutil.copytree(REPO_ROOT / "data" / "releases", rel_copy)
    # Tamper with currently active phase4b channel snapshot card_catalog.json after sealing
    ch_ptr = json.loads((rel_copy / "channels" / "phase4b_active_release.json").read_text(encoding="utf-8"))
    active_rid = ch_ptr["active_release_id"]
    tampered_file = rel_copy / "snapshots" / active_rid / "card_catalog.json"
    tampered_file.write_text(tampered_file.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    reg = RuntimeContentRegistry()
    res = reg.load_active_release(releases_root=rel_copy, channel="phase4b")
    assert res.ok is False
    assert res.active_release_id != "rel_m1_copy_aligned_v1"


def test_p4b_release_03_channel_rollback_to_m1_pointer_succeeds(tmp_path: Path) -> None:
    rel_copy = tmp_path / "releases"
    shutil.copytree(REPO_ROOT / "data" / "releases", rel_copy)
    # Roll back channel pointer to rel_m1_copy_aligned_v1
    m1_ptr = json.loads((rel_copy / "active_release.json").read_text(encoding="utf-8"))
    (rel_copy / "channels" / "phase4b_active_release.json").write_text(
        json.dumps(m1_ptr, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    reg = RuntimeContentRegistry()
    res = reg.load_active_release(releases_root=rel_copy, channel="phase4b")
    assert res.ok is True
    assert res.active_release_id == "rel_m1_copy_aligned_v1"


# ==============================================================================
# 3. DYNAMIC RELEASE-DRIVEN CARD TEXT OVERLAY TESTS
# ==============================================================================


def test_p4b_hud_dynamic_card_overlay_matches_live_release_across_releases() -> None:
    reg_m1 = RuntimeContentRegistry(project_dir=REPO_ROOT / "ue5_rift_echoes")
    reg_m1.load_active_release(channel=None)
    m1_ember = reg_m1.export_runtime_catalog_dicts()["CARD_EmberSlash"]

    reg_p4 = RuntimeContentRegistry(project_dir=REPO_ROOT / "ue5_rift_echoes")
    reg_p4.load_active_release(channel="phase4b")
    p4_cards = reg_p4.export_runtime_catalog_dicts()
    p4_ember = p4_cards["CARD_EmberSlash"]
    p4_shield = p4_cards["CARD_ClockShield"]

    ov_m1 = format_card_dynamic_overlay(m1_ember)
    ov_p4 = format_card_dynamic_overlay(p4_ember)
    ov_shd = format_card_dynamic_overlay(p4_shield)
    ov_upg = format_card_dynamic_overlay(p4_ember, is_upgraded=True, effective_elem="METAL")

    assert "14" in ov_m1["stats_line"]
    assert "7" in ov_p4["stats_line"]
    assert "×1.65" in "".join(ov_p4["desc_lines"])
    assert "×2" not in "".join(ov_p4["desc_lines"])
    assert ov_shd["damage"] == 0 and ov_shd["shield"] == 8
    assert "盾8" in ov_shd["stats_line"]
    assert ov_upg["name_zh"].endswith("+")
    assert ov_upg["elem_zh"] == "金"


# ==============================================================================
# 4. SIX-POLICY PAIRED CRN SMOKE TEST ON REAL RUNTIME
# ==============================================================================


def test_p4b_crn_smoke_real_runtime_executes_both_releases_deterministically() -> None:
    out_m1 = run_single_policy_simulation("element_strategy_bot", "default", seed=20260401, archetype_idx=0)
    out_p4 = run_single_policy_simulation("element_strategy_bot", "phase4b", seed=20260401, archetype_idx=0)
    assert out_m1.release_id == "rel_m1_copy_aligned_v1"
    assert out_p4.release_id.startswith("rel_p4")
    assert out_m1.turns > 0 and out_p4.turns > 0
    assert out_p4.cards_played > 0
    assert out_p4.final_phase in {"VICTORY", "DEFEAT"}


def test_p4b_regression_t4_highlight_never_crashes_across_all_stages(tmp_path: Path) -> None:
    sess = _make_headless_runtime(tmp_path, enable_onboarding=True)
    for st in TutorialStage:
        sess.tutorial.stage = st
        sess._load_tutorial_stage_encounter()
        idx = sess.tutorial.get_highlighted_card_index(sess.hand, sess.catalog, sess.enemies)
        assert idx is None or (0 <= idx < len(sess.hand))


def test_p4b_regression_offline_dual_card_fusion_synthesizes_valid_card(tmp_path: Path) -> None:
    sess = _make_headless_runtime(tmp_path, enable_onboarding=False)
    sess.select_archetype(0)
    n_before = len(sess.hand)
    deck_before = len(sess.master_deck)
    e_before = sess.energy
    assert n_before >= 2

    # 1. Preview returns valid capped fused card without mutating hand
    ok_p, reason_p, prev = sess.preview_dual_card_fusion(0, 1)
    assert ok_p is True and reason_p == "" and prev is not None
    assert int(prev["damage"]) <= 22 and int(prev["shield"]) <= 18
    assert len(sess.hand) == n_before

    # 2. Execute fusion: costs 1 energy, combat-scoped (does NOT bloat master_deck), sets per-combat cap
    assert sess.fuse_two_hand_cards(0, 1) is True
    assert len(sess.hand) == n_before - 1
    assert len(sess.master_deck) == deck_before
    assert sess.energy == e_before - 1
    assert sess.fusion_used_this_combat is True
    fused_id = sess.hand[-1]
    assert fused_id.startswith("CARD_Fused_")
    fused_card = sess.catalog[fused_id]
    assert fused_card.get("is_fused") is True
    ov = format_card_dynamic_overlay(fused_card)
    assert ov["name_zh"] == fused_card["name_zh"]

    # 3. Anti-exploit: cannot fuse a second time in the same combat
    ok2, reason2, _ = sess.preview_dual_card_fusion(0, len(sess.hand) - 1)
    assert ok2 is False and "1 次" in reason2

    # 4. Anti-exploit: even if per-combat flag reset, cannot re-fuse an already-fused card
    sess.fusion_used_this_combat = False
    sess.energy = 3
    ok3, reason3, _ = sess.preview_dual_card_fusion(0, len(sess.hand) - 1)
    assert ok3 is False and "不可再次熔炼" in reason3


def test_p4b_regression_backpack_pills_and_map_preview_work_in_combat(tmp_path: Path) -> None:
    sess = _make_headless_runtime(tmp_path, enable_onboarding=False)
    sess.select_archetype(0)
    assert len(sess.bag_items) == 3

    # Full-HP guard: 九转回春丹 must NOT be wasted at full HP!
    assert sess.hero_hp == sess.hero_max_hp
    assert sess.use_bag_item(0) is False
    assert sess.bag_items[0]["qty"] == 1

    # Damaged HP -> consumes pill cleanly
    sess.hero_hp = 50
    assert sess.use_bag_item(0) is True  # 九转回春丹 +25 HP
    assert sess.hero_hp == 75
    assert sess.bag_items[0]["qty"] == 0
    assert sess.use_bag_item(0) is False  # depleted

    shd_before = sess.hero_shield
    assert sess.use_bag_item(1) is True  # 玄铁护心符 +14 Shield
    assert sess.hero_shield == shd_before + 14

    e_before = sess.energy
    h_before = len(sess.hand)
    assert sess.use_bag_item(2) is True  # 五行引灵散 +1 Energy & draw 2
    assert sess.energy == min(sess.max_energy + 1, e_before + 1)
    assert len(sess.hand) >= h_before + 1
    assert len(sess.vfx_rings) > 0 and len(sess.vfx_sparks) > 0

    # Blocked outside PLAYER_TURN
    sess.phase = "ENEMY_TURN"
    assert sess.use_bag_item(0) is False

    # Reset cleanly on new run
    sess.start_new_run(open_class_select=True)
    assert all(int(it["qty"]) == 1 for it in sess.bag_items)
    assert sess.bag_items_used_this_run == 0


def test_p4b_enemy_differentiation_heavy_charge_and_curse_paper_multi_turn(tmp_path: Path) -> None:
    sess = _make_headless_runtime(tmp_path, release_channel="phase4b", enable_onboarding=False)
    sess.select_archetype(0)
    assert len(sess.hand) >= 4
    # End Turn 1 -> advance to Turn 2 where 画皮恶鬼 telegraphs HEAVY and 阴司纸人童 telegraphs CURSE_PAPER
    sess.end_player_turn()
    while sess.phase in {"END_RESOLVE", "ENEMY_TURN"}:
        sess.tick(0.25) if sess.phase == "END_RESOLVE" else sess._step_enemy_turn(0.5)
    assert sess.phase == "PLAYER_TURN"
    assert sess.turn_num == 2
    assert len(sess.hand) >= 4  # Continuous multi-turn hand integrity check!
    intents = {e["name"]: (e["intent_type"], e["intent_val"]) for e in sess._living_enemies()}
    assert any("画皮" in n and it == "HEAVY" for n, (it, _) in intents.items())
    assert any("纸人" in n and it == "CURSE_PAPER" for n, (it, _) in intents.items())

    # End Turn 2 -> 阴司纸人童 slips CARD_CursedPaper into discard pile!
    sess.end_player_turn()
    while sess.phase in {"END_RESOLVE", "ENEMY_TURN"}:
        sess.tick(0.25) if sess.phase == "END_RESOLVE" else sess._step_enemy_turn(0.5)
    assert "CARD_CursedPaper" in sess.discard_pile or "CARD_CursedPaper" in sess.hand or "CARD_CursedPaper" in sess.draw_pile
