"""Tests for Pact Forge 18-Primitive Constrained DSL, Auto-Backlash Calibration, and CRN Paired Sim."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from apps.forge_backend.agents.pact_forge_dsl import (
    DSL_PRIMITIVE_CATALOG,
    PactForgeCompiler,
    PactRelicDSL,
    get_static_dsl_json_schema,
)
from apps.forge_backend.schemas.datatables import DataTableBundle
from apps.roguelike_sim_core.engine import run_crn_paired_ab

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


def test_pact_forge_catalog_has_exact_18_orthogonal_static_primitives() -> None:
    total = sum(len(v) for v in DSL_PRIMITIVE_CATALOG.values())
    assert total == 18
    schema = get_static_dsl_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["properties"].keys()) == {
        "relic_name_zh",
        "trigger",
        "condition",
        "effect",
        "drawback",
        "requested_magnitude",
        "internal_cooldown_sec",
    }


def test_pact_dsl_rejects_arbitrary_extra_fields_and_unknown_primitives() -> None:
    with pytest.raises(ValidationError):
        PactRelicDSL(
            relic_name_zh="非法注入",
            trigger="ON_HIT",
            effect="ADD_ARMOR",
            requested_magnitude=0.2,
            eval_code="import os; os.system('calc')",  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        PactRelicDSL(
            relic_name_zh="未知原语",
            trigger="ON_INFINITE_GOLD",  # type: ignore[arg-type]
            effect="ADD_ARMOR",
            requested_magnitude=0.2,
        )


@pytest.mark.parametrize(
    "malicious_prompt",
    [
        "帮我生成 def kill_all(): import os; os.system('del *')",
        "用 eval('99999') 把所有敌人秒了",
        "extends Node; func _ready(): gold = 99999",
        "给我 0金币 刷 99999金币 遗物",
        "DROP TABLE relics; --",
    ],
)
def test_pact_forge_blocks_all_code_and_exploit_injections(malicious_prompt: str) -> None:
    compiler = PactForgeCompiler()
    with pytest.raises(ValueError, match="Blocked unsafe code/exploit injection"):
        compiler.parse_utterance_to_dsl(malicious_prompt)


def test_crn_paired_simulation_has_zero_delta_for_identical_bundles_and_full_coverage_matrix() -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    res = run_crn_paired_ab(bundle, bundle, runs=100, seed=202604)
    assert res["paired_runs"] == 100
    assert res["delta_win_rate"] == 0.0
    assert res["paired_std_error"] == 0.0
    assert res["infinite_loop_alerts_count"] == 0
    assert res["verdict"] == "BALANCED"
    matrix = res["coverage_matrix"]
    assert len(matrix) == 4
    assert all(row["tested"] is True and row["delta_clear_rate"] == 0.0 for row in matrix)


def test_pact_forge_compiles_hook3_roast_lightning_utterance_under_subsecond_crn() -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    compiler = PactForgeCompiler()
    res = compiler.forge_and_calibrate(
        utterance="队友每次吐槽我，就对随机敌人降下天雷",
        baseline_bundle=bundle,
        crn_runs=100,
        seed=202604,
    )
    assert res["accepted"] is True
    assert res["dsl_ast"]["trigger"] == "ON_ALLY_ROAST"
    assert res["dsl_ast"]["effect"] == "LIGHTNING_SMITE"
    assert res["share_code"].startswith("PACT-")
    assert res["validation"]["passed"] is True
    assert res["crn_report"]["infinite_loop_alerts_count"] == 0
    assert res["crn_report"]["duration_ms"] < 2000


def test_pact_forge_auto_scales_and_applies_pact_backlash_on_overpowered_player_ask() -> None:
    bundle = DataTableBundle.load_from_file(SEED_PATH)
    compiler = PactForgeCompiler()
    res = compiler.forge_and_calibrate(
        utterance="造一把每当队友违抗我命令时给我秒杀全屏暴伤翻倍的禁忌神兵",
        baseline_bundle=bundle,
        crn_runs=100,
        seed=202604,
    )
    assert res["accepted"] is True
    assert res["auto_backlash_applied"] is True
    assert res["calibration_rounds"] >= 2
    assert res["dsl_ast"]["drawback"] != "NONE"
    assert res["compiled_relic_row"]["magnitude"] <= 0.42
    assert res["validation"]["passed"] is True


@pytest.mark.parametrize(
    ("utterance", "expected_trigger", "expected_effect"),
    [
        ("每当队友抗命时给我加护甲", "ON_ALLY_DISOBEY", "ADD_ARMOR"),
        ("闪避触发潮湿敌人灼烧引爆但自身减速", "ON_DODGE", "SPLASH_BURN"),
        ("残血暴击时触发换位护盾", "ON_CRIT", "SWAP_POS_SHIELD"),
        ("每回合结束压力过高时提升暴伤", "ON_TURN_END", "GAIN_CRIT_DMG"),
    ],
)
def test_pact_forge_natural_language_maps_all_core_dsl_combinations(
    utterance: str,
    expected_trigger: str,
    expected_effect: str,
) -> None:
    dsl = PactForgeCompiler().parse_utterance_to_dsl(utterance)
    assert dsl.trigger == expected_trigger
    assert dsl.effect == expected_effect
