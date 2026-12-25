"""Phase 15 — Product Quality, Boss P1/P2 Cycle, QA Agent, Content Agent & Release Isolation Tests."""
from __future__ import annotations

import json
import types
from pathlib import Path

from apps.forge_backend.agents.phase15_content_agent import build_content_agent_ledger
from apps.forge_backend.agents.phase15_qa_agent import run_qa_audit
from apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark import run_single_eight_bot
from apps.forge_backend.game_data.balance.six_policy_crn import _install_headless_unreal_shim
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager

REPO_ROOT = Path(__file__).resolve().parents[1]
RELEASES_ROOT = REPO_ROOT / "data" / "releases"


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


def test_p15_candidate_release_isolated_and_frostjar_rebalanced():
    default_ptr = json.loads((RELEASES_ROOT / "active_release.json").read_text(encoding="utf-8"))
    assert default_ptr["active_release_id"] == "rel_m1_copy_aligned_v1"

    p15_ptr = json.loads((RELEASES_ROOT / "channels" / "phase15_active_release.json").read_text(encoding="utf-8"))
    assert p15_ptr["active_release_id"] == "rel_p15_product_quality_candidate_v1"

    mgr = ContentReleaseManager(RELEASES_ROOT)
    manifest, bundle = mgr.verify_snapshot_integrity("rel_p15_product_quality_candidate_v1")
    assert manifest.release_id == "rel_p15_product_quality_candidate_v1"
    frost = next(c for c in bundle.cards if c.card_id == "CARD_FrostJar")
    assert frost.shield == 4


def test_p15_boss_learnable_3_turn_cycle():
    _install_headless_unreal_shim()
    from aegis_tools import rift_table_game as rtg

    sess = rtg.RiftTableRuntime(_make_dummy_pc(), release_channel="phase15", enable_onboarding=False)
    sess.select_archetype(0)
    sess.current_layer = 9
    sess._start_wave(4)
    boss = next(e for e in sess.enemies if "BOSS" in e["name"])

    sess.turn_num = 1
    sess._roll_enemy_intents()
    assert boss["intent_type"] == "ATTACK"

    sess.turn_num = 2
    sess._roll_enemy_intents()
    assert boss["intent_type"] == "HEAVY"
    assert boss.get("boss_charge_window") is True

    boss["phase2_triggered"] = True
    sess.turn_num = 3
    sess._roll_enemy_intents()
    assert boss["intent_type"] == "MULTI_HIT"


def test_p15_content_agent_ledger_verifies_143_assets(tmp_path: Path):
    # Isolate pytest output to tmp_path so running pytest never mutates tracked artifacts/phase15/content_agent_ledger.json
    out = tmp_path / "content_agent_ledger.json"
    ledger = build_content_agent_ledger(out)
    assert ledger["status"] == "VERIFIED_INTACT"
    assert ledger["verified_intact_assets"] == 143
    assert ledger["anomalies"] == []


def test_p15_expert_and_basic_bot_smoke():
    for pol in ("basic_bot", "expert_bot"):
        out = run_single_eight_bot(policy=pol, release_channel="phase15", seed=2026105, archetype_idx=0)
        assert out.release_id == "rel_p15_product_quality_candidate_v1"
        assert out.final_phase in {"VICTORY", "DEFEAT"}
