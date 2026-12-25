"""Phase B — Tier-2 Neuro-Symbolic Invariants Unit Tests."""
from __future__ import annotations

from apps.forge_backend.agents.phase_b_tier2_guardrails import (
    TurnLoopGuard,
    check_boss_integrity,
    check_meta_inflation_guard,
    check_pareto_dominance,
    check_power_budget_drift,
    check_resource_positive_cycle,
    check_trigger_dag_and_primitives,
    compute_shannon_entropy_norm,
)


def test_invariant_1_resource_positive_cycle_and_turn_loop_guard():
    # Negative: 0-cost draw-1 +1 energy without HP cost -> REJECTED
    bad_pool = [{"card_id": "BAD_LOOP", "cost": 0, "draw": 1, "energy_gain": 1, "exhaust": False}]
    ok, code = check_resource_positive_cycle(bad_pool)
    assert not ok and "REJECTED_RESOURCE_POSITIVE_CYCLE" in code

    # Positive: normal 1-cost card -> OK
    good_pool = [{"card_id": "GOOD_CARD", "cost": 1, "draw": 1, "energy_gain": 0, "exhaust": False}]
    ok2, _ = check_resource_positive_cycle(good_pool)
    assert ok2

    # Runtime TurnLoopGuard
    guard = TurnLoopGuard(max_plays=12)
    ok_g, _ = guard.check_and_record(["A", "B"], 2)
    assert ok_g
    ok_dup, reason = guard.check_and_record(["B", "A"], 2)
    assert not ok_dup and reason == "REPEATED_HAND_ENERGY_CYCLE"


def test_invariant_2_trigger_dag_and_boss_integrity():
    ok_bad, code = check_trigger_dag_and_primitives({"trigger": "ON_BURN", "effect": "SPLASH_BURN"})
    assert not ok_bad and "REJECTED_TRIGGER_DAG_CYCLE" in code

    ok_dbl, code2 = check_trigger_dag_and_primitives({"trigger": "ON_HIT", "effect": "DOUBLE_BURN", "exhaust": False})
    assert not ok_dbl and "REJECTED_TRIGGER_DAG_CYCLE" in code2

    ok_good, _ = check_trigger_dag_and_primitives({"trigger": "ON_HIT", "effect": "DOUBLE_BURN", "exhaust": True})
    assert ok_good

    ok_boss_bad, _ = check_boss_integrity(single_turn_burst_p95=250, boss_max_hp=430, boss_ttk_p10=2.0)
    assert not ok_boss_bad
    ok_boss_good, _ = check_boss_integrity(single_turn_burst_p95=150, boss_max_hp=430, boss_ttk_p10=5.0)
    assert ok_boss_good


def test_invariant_3_power_budget_drift():
    base = {"card_id": "C1", "cost": 1, "damage": 7, "shield": 0, "draw": 0}
    prev = {"card_id": "C1", "cost": 1, "damage": 7, "shield": 0, "draw": 0}
    bad_new = {"card_id": "C1", "cost": 1, "damage": 14, "shield": 0, "draw": 0}
    ok_bad, code = check_power_budget_drift(bad_new, prev, base)
    assert not ok_bad and "REJECTED_POWER_BUDGET_DRIFT" in code

    good_new = {"card_id": "C1", "cost": 1, "damage": 8, "shield": 0, "draw": 0}
    ok_good, _ = check_power_budget_drift(good_new, prev, base)
    assert ok_good


def test_invariant_4_meta_inflation_guard():
    ok_bad, _ = check_meta_inflation_guard({"heal": 10, "exhaust": False})
    assert not ok_bad
    ok_good, _ = check_meta_inflation_guard({"heal": 10, "exhaust": True}, net_heal=12, max_hp=80, turns_p95=9)
    assert ok_good


def test_invariant_5_pareto_and_shannon_entropy():
    pool = [{"card_id": "C_BASE", "cost": 1, "element": "FIRE", "damage": 7, "shield": 0, "draw": 0, "apply_burn": 0}]
    dom = {"card_id": "C_DOM", "cost": 1, "element": "FIRE", "damage": 9, "shield": 0, "draw": 0, "apply_burn": 0}
    ok_bad, code = check_pareto_dominance(dom, pool)
    assert not ok_bad and "REJECTED_PARETO_DOMINATED" in code

    h_bal = compute_shannon_entropy_norm({"WOOD": 20, "FIRE": 20, "EARTH": 20, "METAL": 20, "WATER": 20})
    assert h_bal == 1.0
    h_col = compute_shannon_entropy_norm({"WOOD": 100, "FIRE": 0, "EARTH": 0, "METAL": 0, "WATER": 0})
    assert h_col == 0.0
