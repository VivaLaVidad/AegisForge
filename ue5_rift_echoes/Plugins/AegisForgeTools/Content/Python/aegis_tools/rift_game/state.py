"""Phase D-1 Modular Package: Game State Contracts & Constants."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

WUXING_ELEMENTS: tuple[str, ...] = ("WOOD", "FIRE", "EARTH", "METAL", "WATER")
ELEM_ZH_MAP: dict[str, str] = {
    "WOOD": "木",
    "FIRE": "火",
    "EARTH": "土",
    "METAL": "金",
    "WATER": "水",
    "PACT_GOLD": "金",
}


@dataclass
class RunTelemetrySnapshot:
    """Structured snapshot of a single combat/run state for HUD and Eval consumers."""

    release_id: str = "rel_p15_product_quality_candidate_v1"
    layer: int = 1
    turn_num: int = 1
    hero_hp: int = 80
    hero_max_hp: int = 80
    hero_shield: int = 0
    energy: int = 3
    phase: str = "PLAYER_TURN"
    active_elements: list[str] = field(default_factory=list)
    boss_charge_window: bool = False
