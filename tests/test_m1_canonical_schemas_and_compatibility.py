"""M1 Regression Suite 1: Canonical Entity Schemas, Legacy Lossless Compatibility & Rule Validator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from apps.forge_backend.game_data.loaders.canonical_loader import CanonicalGameDataLoader
from apps.forge_backend.game_data.release.release_manager import ContentReleaseManager
from apps.forge_backend.game_data.schemas.entities import (
    BestiaryCatalogSpec,
    CardEntitySpec,
    EnemyEntitySpec,
    EventsCatalogSpec,
)
from apps.forge_backend.game_data.validators.rules import validate_game_data_bundle

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_m1_all_real_entities_pass_strict_schema_with_lossless_roundtrip() -> None:
    """All 24 cards, 5 waves (10 enemies), and 4 events must parse strictly and round-trip losslessly."""
    raw_cards = json.loads((REPO_ROOT / "data" / "canonical" / "card_catalog.json").read_text(encoding="utf-8"))
    raw_bestiary = json.loads((REPO_ROOT / "data" / "canonical" / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    raw_events = json.loads((REPO_ROOT / "data" / "canonical" / "liaozhai_events.json").read_text(encoding="utf-8"))

    assert len(raw_cards) == 24
    assert len(raw_bestiary["waves"]) == 5
    assert sum(len(w["enemies"]) for w in raw_bestiary["waves"]) == 10
    assert len(raw_events["events"]) == 4

    cards = [CardEntitySpec.model_validate(c) for c in raw_cards]
    assert [c.to_runtime_dict() for c in cards] == raw_cards

    bestiary = BestiaryCatalogSpec.model_validate(raw_bestiary)
    assert bestiary.to_runtime_dict() == raw_bestiary

    events = EventsCatalogSpec.model_validate(raw_events)
    assert events.to_runtime_dict() == raw_events


def test_m1_real_card_fields_and_status_enums_preserved_without_renaming() -> None:
    """Verify real fields (break_power, self_cost_hp) and real status enums are preserved."""
    loader = CanonicalGameDataLoader(repo_root=REPO_ROOT)
    bundle = loader.load_bundle()
    by_id = {c.card_id: c for c in bundle.cards}

    assert by_id["CARD_EarthQuake"].break_power == 2
    assert by_id["CARD_EarthQuake"].retain is True
    assert by_id["CARD_BloodPactSlash"].self_cost_hp == 6
    assert by_id["CARD_PactForge_Storm"].self_cost_hp == 4
    assert by_id["CARD_BaguaMirror"].apply_status == "THORNS_12"
    assert by_id["CARD_AnvilTemper"].apply_status == "TEMPER"
    assert by_id["CARD_FlowingWater"].apply_status == "FLOW_DRAW"
    assert by_id["CARD_SoulHarvest"].apply_status == "KILL_MAXHP"
    assert by_id["CARD_Overclock"].apply_status == "SELF_BURN_3"
    assert by_id["CARD_ShieldSlam"].apply_status == "SHIELD_SLAM"

    # Enemy schema MUST NOT require legacy-absent enemy_id or boss fields
    raw_enemy = bundle.bestiary.waves[0].enemies[0].to_runtime_dict()
    assert "enemy_id" not in raw_enemy
    assert "boss" not in raw_enemy
    reparsed = EnemyEntitySpec.model_validate(raw_enemy)
    assert reparsed.name == raw_enemy["name"]
    assert reparsed.resolved_enemy_id(wave_num=1) == "ENM_W1_S0"


def test_m1_schema_rejects_wrong_enums_dangerous_keys_and_invalid_ranges() -> None:
    """Reject mistaken enum names (THORNS_6, TEMPER_NEXT), dangerous keys, and out-of-range stats."""
    base_card = CanonicalGameDataLoader(repo_root=REPO_ROOT).load_card_dicts()[0]

    for bad_status in ("THORNS_6", "TEMPER_NEXT", "INVALID_CMD"):
        bad = dict(base_card)
        bad["apply_status"] = bad_status
        with pytest.raises(ValidationError):
            CardEntitySpec.model_validate(bad)

    for bad_key in ("__proto__", "override", "git_branch_override", "simulate_failure", "eval", "hp_cost"):
        bad = dict(base_card)
        bad[bad_key] = "evil"
        with pytest.raises(ValidationError):
            CardEntitySpec.model_validate(bad)

    neg_cost = dict(base_card)
    neg_cost["cost"] = -1
    with pytest.raises(ValidationError):
        CardEntitySpec.model_validate(neg_cost)

    # Safe unknown extension key IS preserved losslessly in extensions
    ext_card = dict(base_card)
    ext_card["custom_art_hint"] = "ink_gold"
    parsed = CardEntitySpec.model_validate(ext_card)
    assert parsed.extensions["custom_art_hint"] == "ink_gold"
    assert parsed.to_runtime_dict()["custom_art_hint"] == "ink_gold"


def test_m1_rule_validator_detects_baseline_copy_drift_and_passes_copy_aligned_v1() -> None:
    """Baseline v0 must report exact 9 drift findings across 7 cards (0 on CARD_EarthQuake); v1 reports 0."""
    mgr = ContentReleaseManager(REPO_ROOT / "data" / "releases")

    _m0, bundle_v0 = mgr.verify_snapshot_integrity("rel_m1_baseline_v0")
    rep_v0 = validate_game_data_bundle(bundle_v0, strict_copy_as_blocker=False)
    assert rep_v0.passed is True
    assert rep_v0.blocker_count == 0
    assert rep_v0.copy_drift_count == 9
    drifted_ids = {f.entity_ref for f in rep_v0.findings}
    assert drifted_ids == {
        "CARD_EmberSlash",
        "CARD_LavaBurst",
        "CARD_BronzeArc",
        "CARD_Superconduct",
        "CARD_FrostJar",
        "CARD_ClockShield",
        "CARD_AnvilTemper",
    }
    assert "CARD_EarthQuake" not in drifted_ids

    rep_v0_strict = validate_game_data_bundle(bundle_v0, strict_copy_as_blocker=True)
    assert rep_v0_strict.passed is False
    assert rep_v0_strict.blocker_count == 9

    _m1, bundle_v1 = mgr.verify_snapshot_integrity("rel_m1_copy_aligned_v1")
    rep_v1_strict = validate_game_data_bundle(bundle_v1, strict_copy_as_blocker=True)
    assert rep_v1_strict.passed is True
    assert rep_v1_strict.blocker_count == 0
    assert rep_v1_strict.warning_count == 0
    assert rep_v1_strict.copy_drift_count == 0
