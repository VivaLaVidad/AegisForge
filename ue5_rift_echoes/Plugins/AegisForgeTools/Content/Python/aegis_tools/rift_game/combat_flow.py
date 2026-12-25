"""Phase D-1 Modular Package: Combat Turn Flow & Boss 3-Turn Cycle Rules."""
from __future__ import annotations

from typing import Any


def resolve_boss_intent_cycle(turn_num: int, base_atk: int, is_phase2: bool) -> dict[str, Any]:
    """Deterministic 3-turn learnable cycle for Black Mountain Boss (rel_p15+)."""
    cycle = int(turn_num) % 3
    if cycle == 2:
        return {
            "intent_type": "HEAVY",
            "intent_val": int(base_atk) + (16 if is_phase2 else 12),
            "boss_charge_window": True,
            "telegraph_stamp": "蓄",
        }
    if cycle == 0 and is_phase2:
        return {
            "intent_type": "MULTI_HIT",
            "intent_val": max(12, int(round(base_atk * 0.55))),
            "boss_charge_window": False,
            "telegraph_stamp": "噬",
        }
    return {
        "intent_type": "ATTACK",
        "intent_val": int(base_atk),
        "boss_charge_window": False,
        "telegraph_stamp": "爪",
    }
