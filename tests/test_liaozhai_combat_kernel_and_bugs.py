"""Characterization, cross-end parity, and 3-bug regression tests for `apps.liaozhai_combat_kernel`."""

from __future__ import annotations

import ast
import copy
import sys
from pathlib import Path

from apps.forge_backend.services.card_art_renderer import CARD_CATALOG
from apps.liaozhai_combat_kernel.resolver import (
    FIRST_STRIKE_WEAPON_BONUS,
    apply_damage_to_enemy,
    resolve_burn_tick,
    resolve_card_on_target,
    select_wave1_guaranteed_cards,
)


def _make_enemy(**overrides: object) -> dict:
    base = {
        "slot": 0,
        "name": "测试妖魔",
        "hp": 100,
        "max_hp": 100,
        "shield": 20,
        "atk": 10,
        "element": "WOOD",
        "weakness": "METAL",
        "stagger": 2,
        "max_stagger": 2,
        "broken": False,
        "statuses": [],
        "burn_stacks": 0,
    }
    base.update(overrides)
    return base


def test_wuxing_sheng_all_five_side_effects_and_x165_mult() -> None:
    # 1) WOOD -> FIRE: x1.65 + 5 burn (stagger=5 so reaction bonus break does not trigger break x1.35)
    e_wood = _make_enemy(statuses=["WOOD"], shield=0, weakness="WATER", stagger=5)
    r_wf = resolve_card_on_target(
        {"element": "FIRE", "damage": 10, "apply_status": "NONE"},
        e_wood,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=10,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert r_wf["reaction_kind"] == "SHENG" and r_wf["reaction_name"] == "木生火"
    assert r_wf["hit_damages"] == [16]  # round(10 * 1.65) = 16
    assert e_wood["burn_stacks"] == 5

    # 2) FIRE -> EARTH: +8 hero shield
    e_fire = _make_enemy(statuses=["FIRE"], shield=0, weakness="WATER")
    r_fe = resolve_card_on_target(
        {"element": "EARTH", "damage": 10, "apply_status": "NONE"},
        e_fire,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=10,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert r_fe["hero_shield_delta"] == 8

    # 3) EARTH -> METAL: shatter enemy shield
    e_earth = _make_enemy(statuses=["EARTH"], shield=30, weakness="FIRE", stagger=5)
    r_em = resolve_card_on_target(
        {"element": "METAL", "damage": 10, "apply_status": "NONE"},
        e_earth,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=10,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert r_em["shattered_shield"] is True and e_earth["shield"] == 0 and e_earth["hp"] == 84

    # 4) METAL -> WATER: apply FROST
    e_metal = _make_enemy(statuses=["METAL"], shield=0, weakness="FIRE")
    resolve_card_on_target(
        {"element": "WATER", "damage": 10, "apply_status": "NONE"},
        e_metal,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=10,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert "FROST" in e_metal["statuses"]

    # 5) WATER -> WOOD: +6 heal + 1 draw
    e_water = _make_enemy(statuses=["WATER"], shield=0, weakness="FIRE")
    r_ww = resolve_card_on_target(
        {"element": "WOOD", "damage": 10, "apply_status": "NONE"},
        e_water,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=10,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert r_ww["hero_heal_delta"] == 6 and r_ww["draw_delta"] == 1


def test_wuxing_ke_shatters_shield_and_weakness_x125_is_mutually_exclusive() -> None:
    # Enemy has WOOD mark AND weakness=METAL -> METAL card triggers KE (x1.55) ONLY, NOT x1.55*1.25!
    e = _make_enemy(statuses=["WOOD"], shield=25, weakness="METAL", stagger=3)
    res = resolve_card_on_target(
        {"element": "METAL", "damage": 10, "apply_status": "NONE", "break_power": 1},
        e,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=10,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert res["reaction_kind"] == "KE"
    assert res["weakness_triggered"] is False
    assert e["shield"] == 0
    assert res["hit_damages"] == [16]  # round(10 * 1.55) = 16 (not 19!)
    # Still reduces stagger by break_power (1) + reaction bonus (1) = 2
    assert e["stagger"] == 1


def test_multihit_sword_dance_shares_resolved_multiplier_and_breaks_once() -> None:
    # CARD_SwordDance (hits=3) resolves reaction/stagger once outside the hit loop
    e = _make_enemy(statuses=["EARTH"], shield=10, weakness="METAL", stagger=4)
    res = resolve_card_on_target(
        {"element": "METAL", "damage": 6, "hits": 3, "apply_status": "NONE", "break_power": 1},
        e,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=6,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
    )
    assert res["reaction_kind"] == "SHENG"
    assert len(res["hit_damages"]) == 3
    assert res["hit_damages"] == [10, 10, 10]  # round(6 * 1.65) = 10 on all 3 hits
    assert e["stagger"] == 2  # reduced once by (1 + 1), NOT 3 times!


def test_bug3_regression_aoe_break_bonus_never_pollutes_subsequent_targets() -> None:
    """Regression for TD-P0-04 Bug 3:
    When an AoE breaks enemy 1 with CINNABAR_PEN (+14) and HEX_EXECUTIONER (+18),
    enemy 1 gets the +32 break bonus, and enemy 2 MUST NOT inherit it.
    """
    e1 = _make_enemy(slot=0, hp=100, shield=0, weakness="METAL", stagger=1)
    e2 = _make_enemy(slot=1, hp=100, shield=0, weakness="FIRE", stagger=3)
    aoe_card = {"element": "METAL", "damage": 10, "target": "ALL_ENEMIES", "apply_status": "NONE", "break_power": 1}

    shared_base_dmg = 10
    r1 = resolve_card_on_target(
        aoe_card,
        e1,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=shared_base_dmg,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
        has_cinnabar_pen=True,
        has_hex_executioner=True,
    )
    r2 = resolve_card_on_target(
        aoe_card,
        e2,
        combo_mult=1.0,
        temper_mult=1.0,
        base_dmg=shared_base_dmg,
        weapon_level=0,
        is_first_strike=True,
        shift_weak_next=False,
        has_cinnabar_pen=True,
        has_hex_executioner=True,
    )
    assert r1["broke_now"] is True
    assert r1["cinnabar_bonus_applied"] is True and r1["executioner_bonus_applied"] is True
    # Enemy 1: (10 + 14 + 18) * 1.25 (weak) * 1.35 (broken) = 71
    assert r1["hit_damages"] == [71]
    # Enemy 2: NOT broken, NOT weak -> strictly base_dmg 10 * 1.0 = 10 (zero pollution!)
    assert r2["broke_now"] is False
    assert r2["hit_damages"] == [10]


def test_bug2_regression_wave1_guaranteed_draw_works_for_all_3_archetypes() -> None:
    """Regression for TD-P0-04 Bug 2:
    Replaces non-existent `CARD_BrassBastion` so all 3 starter archetypes guarantee
    1 real shield card + 1 real attack card at the top of the Wave 1 draw pile.
    """
    py_dir = str(Path(__file__).resolve().parents[1] / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python")
    if py_dir not in sys.path:
        sys.path.insert(0, py_dir)
    from aegis_tools.liaozhai_systems import ARCHETYPES

    cat = {c["card_id"]: c for c in CARD_CATALOG}
    for arch in ARCHETYPES:
        reordered = select_wave1_guaranteed_cards(list(arch["deck"]))
        assert len(reordered) == len(arch["deck"])
        top_two = reordered[-2:]  # draw pops from tail
        assert any(int(cat[cid]["shield"]) > 0 for cid in top_two), f"{arch['id']} missing shield in {top_two}"
        assert any(int(cat[cid]["damage"]) > 0 for cid in top_two), f"{arch['id']} missing attack in {top_two}"


def test_bug1_regression_judge_forge_bless_allows_outside_combat_and_runs_before_phase_change() -> None:
    """Regression for TD-P0-04 Bug 1:
    Verify `JUDGE_FORGE_BLESS` invokes `trigger_live_aigc_card_forge(allow_outside_combat=True)`
    and `trigger_live_aigc_card_forge` supports `allow_outside_combat=True`.
    """
    src = (Path(__file__).resolve().parents[1] / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python" / "aegis_tools" / "rift_table_game.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    # Confirm method signature supports allow_outside_combat
    found_sig = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "trigger_live_aigc_card_forge":
            arg_names = [a.arg for a in node.args.args]
            assert "allow_outside_combat" in arg_names
            found_sig = True
            break
    assert found_sig
    # Confirm JUDGE_FORGE_BLESS calls trigger_live_aigc_card_forge(allow_outside_combat=True) before setting ACT_MAP
    j_idx = src.index('elif act == "JUDGE_FORGE_BLESS":')
    block = src[j_idx : j_idx + 350]
    forge_pos = block.index("self.trigger_live_aigc_card_forge(allow_outside_combat=True)")
    phase_pos = block.index('self.phase = "ACT_MAP"')
    assert forge_pos < phase_pos


def test_burn_tick_absorbs_shield_first_and_decays_by_70_percent() -> None:
    e = _make_enemy(hp=50, shield=4, burn_stacks=10)
    burn_dmg, absorbed, hp_loss = resolve_burn_tick(e)
    assert (burn_dmg, absorbed, hp_loss) == (10, 4, 6)
    assert e["shield"] == 0 and e["hp"] == 44 and e["burn_stacks"] == 7


def test_cross_end_single_source_of_truth_wiring() -> None:
    """Confirm both UE5 runtime (`rift_table_game.py`) and CRN auditor (`balance_auditor.py`)
    import and call `apps.liaozhai_combat_kernel.resolver`.
    """
    ue_src = (Path(__file__).resolve().parents[1] / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python" / "aegis_tools" / "rift_table_game.py").read_text(encoding="utf-8")
    aud_src = (Path(__file__).resolve().parents[1] / "apps" / "forge_backend" / "services" / "balance_auditor.py").read_text(
        encoding="utf-8"
    )
    assert "from apps.liaozhai_combat_kernel.resolver import" in ue_src
    assert "resolve_card_on_target(" in ue_src
    assert "from apps.liaozhai_combat_kernel.resolver import" in aud_src
    assert "resolve_card_on_target(" in aud_src
    assert FIRST_STRIKE_WEAPON_BONUS == [0, 5, 10, 16, 22, 30]
