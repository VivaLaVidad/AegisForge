"""Four distinct Roguelike build archetypes for Monte Carlo balance simulation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BuildArchetype:
    code: str
    display_name: str
    base_dps: float
    base_hp: float
    dodge_rate: float
    shop_spend_ratio: float
    preferred_effects: tuple[str, ...]
    preferred_tags: tuple[str, ...]


DEFAULT_ARCHETYPES: tuple[BuildArchetype, ...] = (
    BuildArchetype(
        code="ELECTRO_CLOCKWORK",
        display_name="引雷感电连携流",
        base_dps=26.0,
        base_hp=120.0,
        dodge_rate=0.22,
        shop_spend_ratio=0.72,
        preferred_effects=("APPLY_WET", "CHAIN_SHOCK", "GRAVITY_PULL"),
        preferred_tags=("ELEMENT_WATER", "ELEMENT_ELECTRO", "CROWD_CONTROL"),
    ),
    BuildArchetype(
        code="OVERHEAT_FORGE",
        display_name="铜炉过热狂战流",
        base_dps=31.0,
        base_hp=115.0,
        dodge_rate=0.14,
        shop_spend_ratio=0.76,
        preferred_effects=("SELF_DAMAGE_CRIT", "HEAL_HP"),
        preferred_tags=("SELF_DAMAGE_LOOP_GUARD",),
    ),
    BuildArchetype(
        code="THORNS_BASTION",
        display_name="荆棘青铜反伤流",
        base_dps=21.0,
        base_hp=155.0,
        dodge_rate=0.10,
        shop_spend_ratio=0.68,
        preferred_effects=("GRANT_SHIELD", "HEAL_HP"),
        preferred_tags=("DEFENSE_GUARD",),
    ),
    BuildArchetype(
        code="GAMBLER_PACT",
        display_name="奇遇契约赌狗流",
        base_dps=24.0,
        base_hp=115.0,
        dodge_rate=0.18,
        shop_spend_ratio=0.84,
        preferred_effects=("BONUS_GOLD", "CHAIN_SHOCK", "SELF_DAMAGE_CRIT"),
        preferred_tags=("ECONOMY_GAMBLER", "ELEMENT_ELECTRO"),
    ),
)
