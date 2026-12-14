"""Shared pure-Python combat kernel (Single Source of Truth) for 《聊斋志异 · 五行铸剑》.

Consumed identically by:
- UE 5.9 PIE runtime (`rift_table_game.py`)
- 500-run CRN balance auditor (`balance_auditor.py`)
- Automated pytest characterization & regression tests
"""

from apps.liaozhai_combat_kernel.resolver import (
    FIRST_STRIKE_WEAPON_BONUS,
    WX_KE,
    WX_SHENG,
    apply_damage_to_enemy,
    resolve_burn_tick,
    resolve_card_on_target,
    select_wave1_guaranteed_cards,
)

__all__ = [
    "FIRST_STRIKE_WEAPON_BONUS",
    "WX_KE",
    "WX_SHENG",
    "apply_damage_to_enemy",
    "resolve_burn_tick",
    "resolve_card_on_target",
    "select_wave1_guaranteed_cards",
]
