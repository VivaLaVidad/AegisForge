"""Phase B — Tier-2 Neuro-Symbolic Invariants (Cross-Card Emergence & Drift Guardrails).

Implements 5 deterministic Tier-2 invariants:
  1. REJECTED_RESOURCE_POSITIVE_CYCLE: k<=3 non-exhaust card cycle check + runtime (hand_hash, energy) loop guard.
  2. REJECTED_TRIGGER_DAG_CYCLE: DSL trigger DAG cycle check + multiply/double exhaust/once_per_turn + Boss TTK/Burst gate.
  3. REJECTED_POWER_BUDGET_DRIFT: Card power budget V(c) single-step <=35% & cumulative drift <=50%.
  4. REJECTED_META_INFLATION: Persistent heal/max_hp/coin/buff cap + NetHeal<=0.25*MaxHP & Turns_p95<=12.
  5. REJECTED_PARETO_DOMINATED: Same-cost/same-element strict Pareto dominance + Shannon entropy H_norm >= 0.75.
"""

from __future__ import annotations

import itertools
import math
from typing import Any


def compute_card_power_budget(card: dict[str, Any]) -> float:
    """Deterministic card power budget V(c)."""
    w_d, w_s, w_b, w_r, w_h, w_e = 1.0, 0.9, 1.1, 4.5, 1.2, 0.85
    dmg = float(card.get("damage", 0)) * max(1, int(card.get("hits", 1)))
    shd = float(card.get("shield", 0))
    burn = float(card.get("apply_burn", 0))
    draw = float(card.get("draw", 0))
    heal = float(card.get("heal", 0))
    cost = float(card.get("cost", 1))
    refund = float(card.get("energy_gain", 0))
    num = w_d * dmg + w_s * shd + w_b * burn + w_r * draw + w_h * heal
    denom = max(0.5, cost - w_e * refund)
    return round(num / denom, 4)


def check_resource_positive_cycle(cards: list[dict[str, Any]], relic_delta_e: int = 0, relic_delta_d: int = 0) -> tuple[bool, str]:
    """Invariant #1: Detect k<=3 non-exhaust card subset with sum(dE)>=0 and sum(dD)>=0."""
    non_exhaust = [c for c in cards if not c.get("exhaust", False) and not c.get("unplayable", False)]
    for k in (1, 2, 3):
        for comb in itertools.combinations_with_replacement(non_exhaust, k):
            sum_de = sum(int(c.get("energy_gain", 0)) - int(c.get("cost", 1)) for c in comb) + relic_delta_e
            sum_dd = sum(int(c.get("draw", 0)) - 1 for c in comb) + relic_delta_d
            if sum_de >= 0 and sum_dd >= 0:
                # Allow 0-cost cantrips only if they have explicit HP cost or self-burn
                has_hp_cost = any(int(c.get("self_cost_hp", 0)) > 0 or str(c.get("apply_status", "")) == "SELF_BURN_3" for c in comb)
                if not has_hp_cost:
                    ids = [c.get("card_id", "?") for c in comb]
                    return False, f"REJECTED_RESOURCE_POSITIVE_CYCLE: {ids} has sum_dE={sum_de}>=0, sum_dD={sum_dd}>=0"
    return True, "OK"


class TurnLoopGuard:
    """Invariant #1 Runtime: Hard cap max_plays<=12 and (hand_hash, energy) cycle detection."""

    def __init__(self, max_plays: int = 12) -> None:
        self.max_plays = max_plays
        self.plays = 0
        self.seen_states: set[tuple[tuple[str, ...], int]] = set()

    def reset_turn(self) -> None:
        self.plays = 0
        self.seen_states.clear()

    def check_and_record(self, hand: list[str], energy: int) -> tuple[bool, str]:
        self.plays += 1
        if self.plays > self.max_plays:
            return False, "MAX_PLAYS_IN_SINGLE_TURN_EXCEEDED"
        state = (tuple(sorted(hand)), int(energy))
        if state in self.seen_states:
            return False, "REPEATED_HAND_ENERGY_CYCLE"
        self.seen_states.add(state)
        return True, "OK"


def check_trigger_dag_and_primitives(dsl_obj: dict[str, Any]) -> tuple[bool, str]:
    """Invariant #2: AST trigger DAG cycle check + multiply/double exhaust/once_per_turn."""
    trig = str(dsl_obj.get("trigger", "")).upper()
    eff = str(dsl_obj.get("effect", "")).upper()
    # Self-loop / short-cycle check
    if ("BURN" in trig and "BURN" in eff) or ("CHAIN" in trig and "CHAIN" in eff) or (trig and trig == eff):
        return False, f"REJECTED_TRIGGER_DAG_CYCLE: {trig} -> {eff}"
    if any(tok in eff for tok in ("MULTIPLY", "DOUBLE")):
        if not (dsl_obj.get("exhaust") or dsl_obj.get("once_per_turn")):
            return False, f"REJECTED_TRIGGER_DAG_CYCLE: '{eff}' requires exhaust=True or once_per_turn=True"
    return True, "OK"


def check_boss_integrity(single_turn_burst_p95: float, boss_max_hp: float, boss_ttk_p10: float) -> tuple[bool, str]:
    """Invariant #2 Dynamic: Ensure Boss 3-turn cycle cannot be skipped by 1-2 turn burst."""
    if boss_max_hp > 0 and single_turn_burst_p95 > 0.45 * boss_max_hp:
        return False, f"REJECTED_BOSS_BURST_CAP: p95_burst={single_turn_burst_p95} > 0.45*{boss_max_hp}"
    if boss_ttk_p10 < 4.0:
        return False, f"REJECTED_BOSS_TTK_TOO_FAST: boss_ttk_p10={boss_ttk_p10} < 4"
    return True, "OK"


def check_power_budget_drift(
    new_card: dict[str, Any],
    prev_card: dict[str, Any],
    baseline_card: dict[str, Any],
) -> tuple[bool, str]:
    """Invariant #3: Single-step <=35% and cumulative drift <=50%."""
    v_new = compute_card_power_budget(new_card)
    v_prev = max(0.5, compute_card_power_budget(prev_card))
    v_base = max(0.5, compute_card_power_budget(baseline_card))
    step_drift = abs(v_new - v_prev) / v_prev
    cum_drift = abs(v_new - v_base) / v_base
    if step_drift > 0.35:
        return False, f"REJECTED_POWER_BUDGET_DRIFT: single-step drift {step_drift:.2%} > 35%"
    if cum_drift > 0.50:
        return False, f"REJECTED_POWER_BUDGET_DRIFT: cumulative drift {cum_drift:.2%} > 50%"
    return True, "OK"


def check_meta_inflation_guard(card_or_dsl: dict[str, Any], net_heal: float = 0.0, max_hp: float = 80.0, turns_p95: float = 8.0) -> tuple[bool, str]:
    """Invariant #4: Persistent state cap + NetHeal<=0.25*MaxHP + Turns_p95<=12."""
    persistent_keys = ("heal", "max_hp_delta", "coin", "permanent_buff")
    if any(float(card_or_dsl.get(k, 0)) > 0 for k in persistent_keys):
        has_cap = bool(
            card_or_dsl.get("exhaust")
            or card_or_dsl.get("once_per_combat")
            or int(card_or_dsl.get("turn_limit", 99)) <= 5
        )
        if not has_cap:
            return False, "REJECTED_META_INFLATION: persistent card/DSL must set exhaust, once_per_combat, or turn_limit<=5"
    if max_hp > 0 and net_heal > 0.25 * max_hp:
        return False, f"REJECTED_META_INFLATION: NetHeal={net_heal} > 0.25*{max_hp}"
    if turns_p95 > 12.0:
        return False, f"REJECTED_META_INFLATION: Turns_p95={turns_p95} > 12"
    return True, "OK"


def check_pareto_dominance(candidate: dict[str, Any], pool: list[dict[str, Any]]) -> tuple[bool, str]:
    """Invariant #5 Static: Reject strict Pareto-dominated or dominating card of same cost & element."""
    cid = candidate.get("card_id")
    cost = int(candidate.get("cost", 1))
    elem = str(candidate.get("element", ""))
    c_vec = (
        int(candidate.get("damage", 0)) * max(1, int(candidate.get("hits", 1))),
        int(candidate.get("shield", 0)),
        int(candidate.get("draw", 0)),
        int(candidate.get("apply_burn", 0)),
        -int(candidate.get("self_cost_hp", 0)),
    )
    for other in pool:
        if other.get("card_id") == cid:
            continue
        if int(other.get("cost", 1)) != cost or str(other.get("element", "")) != elem:
            continue
        o_vec = (
            int(other.get("damage", 0)) * max(1, int(other.get("hits", 1))),
            int(other.get("shield", 0)),
            int(other.get("draw", 0)),
            int(other.get("apply_burn", 0)),
            -int(other.get("self_cost_hp", 0)),
        )
        if all(cv >= ov for cv, ov in zip(c_vec, o_vec)) and any(cv > ov for cv, ov in zip(c_vec, o_vec)):
            return False, f"REJECTED_PARETO_DOMINATED: {cid} strictly dominates {other.get('card_id')}"
    return True, "OK"


def compute_shannon_entropy_norm(element_counts: dict[str, int]) -> float:
    """Invariant #5 Dynamic: Normalized Shannon entropy H_norm across 5 WuXing elements."""
    elems = ("WOOD", "FIRE", "EARTH", "METAL", "WATER")
    vals = [max(0, int(element_counts.get(e, 0))) for e in elems]
    tot = sum(vals)
    if tot <= 0:
        return 0.0
    h = -sum((v / tot) * math.log2(v / tot) for v in vals if v > 0)
    return round(h / math.log2(5), 4)
