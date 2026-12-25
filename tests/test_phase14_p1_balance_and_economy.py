"""Phase 14 Priority 1 — Balance, Economy, AI Balance Agent & Candidate Release Tests."""
from __future__ import annotations

import json
import types
from pathlib import Path

import pytest

from apps.forge_backend.agents.phase14_balance_agent import (
    CANDIDATE_RELEASE_ID,
    OFFICIAL_BASELINE_RELEASE_ID,
    PARENT_RELEASE_ID,
    RELEASES_ROOT,
    BalancePatchProposal,
    BalancePatchValidator,
    diagnose_and_propose_patches,
)
from apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark import (
    EIGHT_BOT_POLICIES,
    run_single_eight_bot,
)
from apps.forge_backend.game_data.balance.six_policy_crn import _install_headless_unreal_shim
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_dummy_pc():
    return types.SimpleNamespace(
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


def test_p14_candidate_release_isolated_and_verified():
    """Verify rel_p14_balanced_wuxing_v1 is sealed with SHA-256 and NEVER overwrites active_release.json."""
    default_ptr = json.loads((RELEASES_ROOT / "active_release.json").read_text(encoding="utf-8"))
    assert default_ptr["active_release_id"] == OFFICIAL_BASELINE_RELEASE_ID

    p14_ptr = json.loads((RELEASES_ROOT / "channels" / "phase14_active_release.json").read_text(encoding="utf-8"))
    assert p14_ptr["active_release_id"] == CANDIDATE_RELEASE_ID
    assert p14_ptr["previous_release_id"] == OFFICIAL_BASELINE_RELEASE_ID

    mgr = ContentReleaseManager(RELEASES_ROOT)
    manifest, bundle = mgr.verify_snapshot_integrity(CANDIDATE_RELEASE_ID)
    assert manifest.release_id == CANDIDATE_RELEASE_ID
    assert len(bundle.cards) == 24


def test_p14_max_hp_cap_and_strategic_event_tradeoffs():
    """Verify rel_p14 enforces +25 MaxHP cap, 28% Rest heal, and non-zero event costs."""
    _install_headless_unreal_shim()
    from aegis_tools import rift_table_game as rtg

    sess = rtg.RiftTableRuntime(_make_dummy_pc(), release_channel="phase14", enable_onboarding=False)
    assert sess.active_release_id == CANDIDATE_RELEASE_ID
    sess.select_archetype(0)
    init_mhp = sess.initial_max_hp

    # MaxHP cap enforced strictly at initial + 25
    sess._add_max_hp_capped(100)
    assert sess.hero_max_hp == init_mhp + 25

    # Event RECRUIT_XIAOQIAN costs 12 HP and grants Turn-1-only +1 energy
    sess.hero_hp = 70
    sess.phase = "EVENT_CHOICE"
    sess.current_event = {"id": "EVT_TEST", "options": [{"action": "RECRUIT_XIAOQIAN"}]}
    sess._pick_event_option(0)
    assert sess.hero_hp == 58
    assert any(c["id"] == "XIAOQIAN" for c in sess.companions)

    # Rest heals 28% (not 42%)
    sess.hero_hp = 20
    sess.phase = "REST"
    sess.handle_rest_choice(0)
    expected_heal = int(round(sess.hero_max_hp * 0.28))
    assert sess.hero_hp == 20 + expected_heal


def test_p14_real_shop_upgrade_mutates_master_deck():
    """Verify real handle_shop_action('UPGRADE') + handle_deck_pick() upgrades a card to '+'."""
    _install_headless_unreal_shim()
    from aegis_tools import rift_table_game as rtg

    sess = rtg.RiftTableRuntime(_make_dummy_pc(), release_channel="phase14", enable_onboarding=False)
    sess.select_archetype(0)
    sess.gold = 200
    sess.shop_stock = rtg.generate_shop_stock(sess.catalog, {r["id"] for r in sess.relics})
    sess.phase = "SHOP"
    pre_upgraded = sum(1 for c in sess.master_deck if c.endswith("+"))
    sess.handle_shop_action("UPGRADE")
    assert sess.phase == "DECK_PICK"
    sess.handle_deck_pick(0)
    post_upgraded = sum(1 for c in sess.master_deck if c.endswith("+"))
    assert post_upgraded == pre_upgraded + 1
    assert sess.phase == "SHOP"


def test_p14_balance_agent_rejection_gates():
    """Verify deterministic BalancePatchValidator catches all 6 invalid/unsafe patch classes."""
    parent_dir = RELEASES_ROOT / "snapshots" / PARENT_RELEASE_ID
    cards = json.loads((parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    cards_by_id = {c["card_id"]: c for c in cards}
    waves = bestiary["waves"]

    p1_dir = REPO_ROOT / "artifacts" / "phase14" / "p1"
    base_diag = json.loads((p1_dir / "baseline_8bot_diagnostic.json").read_text(encoding="utf-8"))
    p4c_diag = json.loads((p1_dir / "p4c_8bot_diagnostic.json").read_text(encoding="utf-8"))

    _anoms, proposals, rejected_cases = diagnose_and_propose_patches(base_diag, p4c_diag, cards_by_id, waves)
    validator = BalancePatchValidator(cards_by_id, waves)

    for p in proposals:
        res = validator.validate(p)
        assert res.validation_status == "VALIDATED"

    statuses = [validator.validate(rp).validation_status for rp in rejected_cases]
    assert statuses == [
        "REJECTED_INSUFFICIENT_EVIDENCE",
        "REJECTED_NONEXISTENT_PARAMETER",
        "REJECTED_OUT_OF_RANGE",
        "REJECTED_INFINITE_LOOP_RISK",
        "REJECTED_ARCHETYPE_REGRESSION",
        "REJECTED_SIM_GAME_MISMATCH",
    ]


def test_p14_channel_rollback_and_isolation():
    """Verify loading channel='default' still resolves rel_m1_copy_aligned_v1 untouched."""
    _install_headless_unreal_shim()
    from aegis_tools import rift_table_game as rtg

    s_def = rtg.RiftTableRuntime(_make_dummy_pc(), release_channel="default", enable_onboarding=False)
    s_p14 = rtg.RiftTableRuntime(_make_dummy_pc(), release_channel="phase14", enable_onboarding=False)
    assert s_def.active_release_id == OFFICIAL_BASELINE_RELEASE_ID
    assert s_p14.active_release_id == CANDIDATE_RELEASE_ID
    assert s_def.catalog["CARD_ClockShield"]["shield"] != s_p14.catalog["CARD_ClockShield"]["shield"]


def test_p14_eight_bot_policies_legal_smoke():
    """Smoke-test all 8 policies execute cleanly on rel_p14_balanced_wuxing_v1 with zero crashes."""
    assert len(EIGHT_BOT_POLICIES) == 8
    for pol in EIGHT_BOT_POLICIES:
        out = run_single_eight_bot(policy=pol, release_channel="phase14", seed=2026105, archetype_idx=0)
        assert out.release_id == CANDIDATE_RELEASE_ID
        assert out.final_phase in {"VICTORY", "DEFEAT"}
        assert out.turns >= 1
