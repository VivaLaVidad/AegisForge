"""Phase D-1 Modular Package: 10-Layer Map & Economy Tradeoff Rules."""
from __future__ import annotations

from typing import Any


def compute_capped_max_hp(current_max_hp: int, initial_max_hp: int, delta: int, cap_bonus: int = 25) -> int:
    """Enforce strict +25 MaxHP cap to prevent Phase 14 HP inflation regression."""
    if delta <= 0:
        return current_max_hp
    cap = int(initial_max_hp) + int(cap_bonus)
    return min(cap, int(current_max_hp) + int(delta))


def evaluate_event_tradeoff_summary(action_key: str) -> dict[str, Any]:
    """Canonical summary of high-value Liaozhai event risk/reward tradeoffs."""
    table = {
        "RECRUIT_XIAOQIAN": {"hp_cost": 12, "gold_cost": 0, "benefit": "Turn-1 +1 energy & 5 AoE water dmg/turn"},
        "RECRUIT_YINGNING": {"hp_cost": 10, "gold_cost": 0, "benefit": "6 AoE wood dmg + [WOOD] mark/turn"},
        "BLOOD_TEMPER": {"hp_cost": 14, "gold_cost": 0, "benefit": "+1 sword tier & +3 dmg"},
        "FULL_HEAL_MAXHP": {"hp_cost": 0, "gold_cost": 45, "benefit": "+8 capped MaxHP & 50% heal"},
        "SOUL_PILL": {"hp_cost": 0, "gold_cost": 40, "benefit": "+6 capped MaxHP & 20 heal & 1 ore"},
    }
    return table.get(action_key, {"hp_cost": 0, "gold_cost": 0, "benefit": "standard"})
