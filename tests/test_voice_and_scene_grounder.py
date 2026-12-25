"""Tests for zero-VRAM fast voice interrupt router & ChamberSceneGraph spatial grounding."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.forge_backend.chamber_graph.scene_grounder import ChamberSceneGrounder
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.forge_backend.voice_asr_vad.fast_interrupt import (
    SenseVoiceCPUTranscriber,
    VoiceFastInterruptRouter,
)

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


@pytest.mark.parametrize(
    ("utterance", "expected_action"),
    [
        ("停！脚下红圈快闪！", "CANCEL_AND_DODGE"),
        ("别扔了！躲开！", "CANCEL_AND_DODGE"),
        ("阿枢快闪！", "CANCEL_AND_DODGE"),
        ("别打死留着！", "HOLD_FIRE"),
        ("快撤回！", "RETREAT_TO_PLAYER"),
    ],
)
def test_emergency_voice_commands_hit_zero_token_fast_path_under_10ms(
    utterance: str, expected_action: str
) -> None:
    decision = VoiceFastInterruptRouter.evaluate(utterance)
    assert decision.is_fast_interrupt is True
    assert decision.action == expected_action
    assert decision.llm_tokens_used == 0
    assert decision.route_latency_ms < 10.0


def test_rich_tactical_combo_utterance_routes_to_slow_brain_grounder() -> None:
    utterance = "阿枢，先别秒那只残血盾卫，用聚风铜匣把它拽去左边青铜引雷桩，等我挂上潮湿你再引爆！"
    decision = VoiceFastInterruptRouter.evaluate(utterance)
    assert decision.is_fast_interrupt is False

    bundle = DataTableBundle.load_from_file(SEED_PATH)
    chamber = bundle.chamber_layouts[0]
    grounded = ChamberSceneGrounder.ground_command(
        utterance=utterance,
        chamber=chamber,
        equipped_relics=bundle.relics_and_synergies[:3],
    )
    assert grounded.matched_prop is not None
    assert grounded.matched_prop.prop_id == "PROP_ElectroPillar_NW"
    assert grounded.tactical_mode == "PULL_TO_PROP_AND_COMBO"
    assert grounded.detected_synergy == "ELECTRO_CHARGED"
    assert grounded.wait_for_status_tag == "WET"
    assert grounded.confidence >= 0.95


@pytest.mark.parametrize(
    ("slang", "expected_prop_id"),
    [
        ("拉到左电柱旁边", "PROP_ElectroPillar_NW"),
        ("去右冰瓮那儿卡位", "PROP_FrostJar_NE"),
        ("撤到中间铁砧高台净化", "PROP_QuenchAnvil_Center"),
        ("把狗引到北门陷阱踩地刺", "PROP_SpikePlate_N"),
    ],
)
def test_chamber_scene_grounder_maps_colloquial_slang_with_100_pct_accuracy(
    slang: str, expected_prop_id: str
) -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    chamber = bundle.chamber_layouts[0]
    grounded = ChamberSceneGrounder.ground_command(
        utterance=slang,
        chamber=chamber,
        equipped_relics=bundle.relics_and_synergies[:4],
    )
    assert grounded.matched_prop is not None
    assert grounded.matched_prop.prop_id == expected_prop_id


def test_sensevoice_cpu_transcriber_enforces_zero_vram() -> None:
    transcriber = SenseVoiceCPUTranscriber(model_path=None)
    assert transcriber.execution_provider == "CPUExecutionProvider"
    assert transcriber.vram_mib_footprint == 0
    out = transcriber.transcribe_or_passthrough(text_fallback="  左铜桩引雷  ")
    assert out["text"] == "左铜桩引雷"
    assert out["vram_mib"] == 0
