"""Tests for Roguelike 4-Table Strict Pydantic Contracts & 4-Layer ConfigValidator."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from apps.forge_backend.agents.config_validator import ConfigValidator
from apps.forge_backend.schemas.datatables import DataTableBundle, RelicSynergyRow

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_datatables" / "default_bundle.json"


def _load_seed() -> DataTableBundle:
    return DataTableBundle.load_from_file(SEED_PATH)


def test_seed_bundle_loads_and_passes_all_4_validation_layers() -> None:
    bundle = _load_seed()
    assert bundle.art_style_preset == "handcrafted_clockwork_diorama"
    assert len(bundle.relics_and_synergies) == 8
    assert len(bundle.enemies_and_affixes) == 6
    assert len(bundle.chamber_layouts) == 4
    assert len(bundle.mystery_events_and_personas) == 3

    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is True, f"Unexpected issues: {report.issues}"
    assert report.bundle_sha256 is not None and len(report.bundle_sha256) == 64


def test_canonical_sha256_is_deterministic() -> None:
    b1 = _load_seed()
    b2 = _load_seed()
    assert b1.compute_sha256() == b2.compute_sha256()


def test_strict_pydantic_rejects_extra_fields_on_relic() -> None:
    raw = _load_seed().model_dump(mode="json")
    raw["relics_and_synergies"][0]["unexpected_hack_field"] = 999
    report = ConfigValidator.validate_raw(raw)
    assert report.is_valid is False
    assert any(i.layer == "L1_SCHEMA" for i in report.issues)


def test_relic_row_name_prefix_enforced() -> None:
    raw = _load_seed().relics_and_synergies[0].model_dump(mode="json")
    raw["row_name"] = "BAD_PrefixRelic"
    with pytest.raises(ValidationError):
        RelicSynergyRow.model_validate(raw)


def test_mystery_agenda_weights_must_sum_to_one() -> None:
    raw = _load_seed().model_dump(mode="json")
    raw["mystery_events_and_personas"][0]["hidden_agenda_weights"] = {"A": 0.2, "B": 0.2}
    report = ConfigValidator.validate_raw(raw)
    assert report.is_valid is False
    assert any(i.layer == "L1_SCHEMA" for i in report.issues)


def test_chamber_floor_bounds_validated() -> None:
    raw = _load_seed().model_dump(mode="json")
    raw["chamber_layouts"][0]["floor_min"] = 8
    raw["chamber_layouts"][0]["floor_max"] = 2
    report = ConfigValidator.validate_raw(raw)
    assert report.is_valid is False


def test_layer2_catches_broken_foreign_key_in_chamber_enemy_pool() -> None:
    bundle = _load_seed()
    bundle.chamber_layouts[0].enemy_pool_ids.append("AFX_NonExistentGhost_99")
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is False
    assert any(i.code == "FK_BROKEN_ENEMY_REF" for i in report.issues)


def test_layer2_catches_duplicate_row_names() -> None:
    bundle = _load_seed()
    dup = copy.deepcopy(bundle.relics_and_synergies[0])
    bundle.relics_and_synergies.append(dup)
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is False
    assert any(i.code == "DUPLICATE_ROW_NAME" for i in report.issues)


def test_layer3_blocks_zero_internal_cooldown() -> None:
    bundle = _load_seed()
    bundle.relics_and_synergies[0].internal_cooldown_sec = 0.0
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is False
    assert any(i.code == "ICD_BELOW_SAFE_FLOOR" for i in report.issues)


def test_layer3_catches_directed_trigger_cycle_infinite_loop() -> None:
    bundle = _load_seed()
    # Create an A -> B -> A recursive trigger cycle with low ICD and no shared mutex tag
    relic_a = RelicSynergyRow(
        row_name="RLC_LoopAlpha_T2",
        display_name="永动引信甲",
        rarity="RARE",
        trigger_event="ON_TAKE_DAMAGE",
        effect_type="SELF_DAMAGE_CRIT",
        emitted_trigger_events=["ON_STATUS_COMBO"],
        damage_bucket="ADDITIVE",
        magnitude=0.20,
        internal_cooldown_sec=0.20,
        mutex_tags=["TAG_ALPHA_ONLY"],
        buy_price_gold=120,
        sell_price_gold=50,
    )
    relic_b = RelicSynergyRow(
        row_name="RLC_LoopBeta_T2",
        display_name="永动引信乙",
        rarity="RARE",
        trigger_event="ON_STATUS_COMBO",
        effect_type="CHAIN_SHOCK",
        emitted_trigger_events=["ON_TAKE_DAMAGE"],
        damage_bucket="ADDITIVE",
        magnitude=0.20,
        internal_cooldown_sec=0.20,
        mutex_tags=["TAG_BETA_ONLY"],
        buy_price_gold=120,
        sell_price_gold=50,
    )
    bundle.relics_and_synergies.extend([relic_a, relic_b])
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is False
    assert any(i.code == "INFINITE_PROC_CYCLE_RISK" for i in report.issues)


def test_layer3_allows_safe_guarded_cycle_with_high_icd_and_shared_mutex() -> None:
    bundle = _load_seed()
    relic_a = RelicSynergyRow(
        row_name="RLC_SafeAlpha_T2",
        display_name="受控引信甲",
        rarity="RARE",
        trigger_event="ON_TAKE_DAMAGE",
        effect_type="SELF_DAMAGE_CRIT",
        emitted_trigger_events=["ON_STATUS_COMBO"],
        damage_bucket="ADDITIVE",
        magnitude=0.20,
        internal_cooldown_sec=0.50,
        mutex_tags=["LOOP_LOCK_SHARED"],
        buy_price_gold=120,
        sell_price_gold=50,
    )
    relic_b = RelicSynergyRow(
        row_name="RLC_SafeBeta_T2",
        display_name="受控引信乙",
        rarity="RARE",
        trigger_event="ON_STATUS_COMBO",
        effect_type="CHAIN_SHOCK",
        emitted_trigger_events=["ON_TAKE_DAMAGE"],
        damage_bucket="ADDITIVE",
        magnitude=0.20,
        internal_cooldown_sec=0.50,
        mutex_tags=["LOOP_LOCK_SHARED"],
        buy_price_gold=120,
        sell_price_gold=50,
    )
    bundle.relics_and_synergies.extend([relic_a, relic_b])
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is True


def test_layer3_blocks_relic_resell_arbitrage_exploit() -> None:
    bundle = _load_seed()
    # Buy=100, global_max_discount=0.20 -> discounted buy=80; sell=85 creates infinite gold exploit!
    bundle.relics_and_synergies[0].buy_price_gold = 100
    bundle.relics_and_synergies[0].sell_price_gold = 85
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is False
    assert any(i.code == "RELIC_RESELL_ARBITRAGE" for i in report.issues)


def test_layer4_blocks_multiplicative_damage_overflow() -> None:
    bundle = _load_seed()
    bundle.relics_and_synergies[1].damage_bucket = "MULTIPLICATIVE"
    bundle.relics_and_synergies[1].magnitude = 0.90
    report = ConfigValidator.validate_bundle(bundle)
    assert report.is_valid is False
    assert any(i.code == "MULTIPLIER_OVERFLOW_RISK" for i in report.issues)
