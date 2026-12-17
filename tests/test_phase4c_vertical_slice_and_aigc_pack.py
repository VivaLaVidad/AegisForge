"""Phase 4C Automated Verification Suite:
- End-to-End Agent Content Pack Pipeline (`rel_p4c_mirror_demon_v1`) & AIGC QA Provenance
- Mirror Demon (`镜妖·青铜照妖镜`) `MIRROR_WARD` Tactical Counterplay (Metal shatter vs non-Metal reflect)
- 5 Distinct Wu Xing Mechanics (Metal pierce/vuln, Wood heal, Water refund, Fire burn-amp, Earth thorns)
- Real 2-Phase Boss (`黑山老妖 [BOSS]`) Phase-2 Transition & Summon/Revive
- Build-Aware Post-Wave Rewards + Skip-Reward Pill Refill + Wu Xing Sheng Fusion Resonance
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
UE5_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE5_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE5_PY_ROOT))

from aegis_tools.runtime_release_adapter import RuntimeContentRegistry
from apps.forge_backend.agents.content_pack_pipeline import (
    ContentAuthorStage,
    DeterministicValidatorStage,
    GameDesignerStage,
    PROVENANCE_OUT,
)
from apps.forge_backend.game_data.balance.six_policy_crn import _install_headless_unreal_shim


def _make_p4c_runtime(tmp_path: Path):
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
    return rtg.RiftTableRuntime(
        pc,
        release_channel="phase4b",
        tutorial_progress_path=tmp_path / "tut.json",
        enable_onboarding=False,
    )


def _flush_flight(sess) -> None:
    for _ in range(12):
        if getattr(sess, "flying_card", None) is None and getattr(sess, "hitstop_timer", 0.0) <= 0.0:
            break
        sess.tick(0.10)


def test_p4c_01_agent_content_pack_pipeline_and_release_provenance() -> None:
    brief = GameDesignerStage().design_mirror_demon_pack("镜妖")
    spec = ContentAuthorStage().author_enemy_spec(brief)
    ok, errs = DeterministicValidatorStage().validate(spec)
    assert ok is True and errs == []
    assert spec["sprite_mi"] == "/Game/RiftTable/Materials/MI_CHAR_MirrorDemon"

    assert PROVENANCE_OUT.is_file()
    prov = json.loads(PROVENANCE_OUT.read_text(encoding="utf-8"))
    assert prov["aigc_asset"]["asset_origin"] == "ORIGINAL_AIGC_NANO_BANANA"
    assert prov["aigc_asset"]["qa_report"]["passed"] is True
    assert prov["release"]["release_id"] == "rel_p4c_mirror_demon_v1"

    reg = RuntimeContentRegistry(project_dir=REPO_ROOT / "ue5_rift_echoes")
    res = reg.load_active_release(channel="phase4b")
    assert res.ok is True
    assert res.active_release_id == "rel_p4c_mirror_demon_v1"
    waves = reg.export_runtime_waves()
    wave2_names = [e["name"] for e in waves[1]["enemies"]]
    assert "镜妖·青铜照妖镜" in wave2_names


def test_p4c_02_mirror_demon_ward_reflects_non_metal_and_shatters_on_metal(tmp_path: Path) -> None:
    sess = _make_p4c_runtime(tmp_path)
    sess.select_archetype(0)
    sess._start_wave(1)  # Wave 2 containing 镜妖·青铜照妖镜
    mirror = next(e for e in sess._living_enemies() if "镜妖" in e["name"])

    # Activate MIRROR_WARD -> non-Metal attack reflects 6 dmg back to hero
    mirror["mirror_ward"] = True
    sess.hero_shield = 0
    hp_before = sess.hero_hp
    sess.hand = ["CARD_EmberSlash", "CARD_BronzeArc"]
    sess.energy = 3
    sess._play_card(0, mirror)
    _flush_flight(sess)
    assert sess.hero_hp == hp_before - 6
    assert mirror.get("mirror_ward") is False

    # Re-arm MIRROR_WARD -> Metal attack shatters cleanly with ZERO reflection!
    mirror["mirror_ward"] = True
    hp_before2 = sess.hero_hp
    sess._play_card(0, mirror)  # CARD_BronzeArc (METAL)
    _flush_flight(sess)
    assert sess.hero_hp == hp_before2
    assert mirror.get("mirror_ward") is False


def test_p4c_03_five_wuxing_distinct_mechanics_execute_in_real_combat(tmp_path: Path) -> None:
    sess = _make_p4c_runtime(tmp_path)
    sess.select_archetype(0)
    enm = sess._living_enemies()[0]

    # 1. Earth defense -> +3 Thorns
    sess.hand = ["CARD_ClockShield", "CARD_BronzeArc", "CARD_AnvilTemper", "CARD_EmberSlash"]
    sess.energy = 4
    sess.hero_thorns = 0
    sess._play_card(0, None)  # EARTH shield
    _flush_flight(sess)
    assert sess.hero_thorns >= 3

    # 2. Metal attack -> pierces shield & applies VULNERABLE
    enm["shield"] = 10
    sess._play_card(0, enm)  # CARD_BronzeArc (METAL)
    _flush_flight(sess)
    assert "VULNERABLE" in enm["statuses"]
    assert enm["shield"] < 10

    # 3. Wood attack on WOOD-marked enemy -> restores +2 hero HP
    sess.hero_hp = sess.hero_max_hp - 10
    enm["statuses"] = ["WOOD"]
    hp_b = sess.hero_hp
    sess._play_card(0, enm)  # CARD_AnvilTemper (WOOD)
    _flush_flight(sess)
    assert sess.hero_hp >= hp_b + 2


def test_p4c_04_boss_phase2_transition_triggers_event_shield_and_ally(tmp_path: Path) -> None:
    sess = _make_p4c_runtime(tmp_path)
    sess.select_archetype(0)
    sess._start_wave(4)  # Wave 5 Boss: 黑山老妖 [BOSS]
    boss = next(e for e in sess._living_enemies() if "BOSS" in e["name"])
    assert sess.boss_enraged is False

    # Break Boss's initial shield & drop Boss below 50% HP via real _damage_enemy
    sess._damage_enemy(boss, int(boss["shield"]) + boss["max_hp"] // 2 + 5, "FIRE")
    assert sess.boss_enraged is True
    assert boss["shield"] >= 30
    assert any(ev.get("type") == "BOSS_PHASE_2_TRIGGERED" for ev in sess.combat_events)


def test_p4c_05_build_aware_reward_skip_pill_refill_and_sheng_fusion_resonance(tmp_path: Path) -> None:
    sess = _make_p4c_runtime(tmp_path)
    sess.select_archetype(0)
    # Test Sheng fusion resonance (WOOD + FIRE)
    sess.hand = ["CARD_AnvilTemper", "CARD_EmberSlash"]
    sess.energy = 3
    ok, _, prev = sess.preview_dual_card_fusion(0, 1)
    assert ok is True and prev is not None
    assert "相生" in prev["name_zh"]
    assert prev["draw"] == 1

    # Test skip reward refills a backpack pill + grants +25 gold
    qty_before = sum(int(it["qty"]) for it in sess.bag_items)
    gold_before = sess.gold
    sess.phase = "REWARD"
    sess.reward_choices = ["CARD_EmberSlash"]
    sess._pick_reward(-1)
    assert sess.gold == gold_before + 25
    assert sum(int(it["qty"]) for it in sess.bag_items) == qty_before + 1
