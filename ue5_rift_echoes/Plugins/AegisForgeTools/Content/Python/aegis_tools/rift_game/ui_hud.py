"""Phase D-1 Modular Package: Zero-C++ UMG HUD, WuXing Compass & Graded Calligraphy Popups."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SONG_STAMP_LABELS: dict[str, str] = {
    "BREAK": "破甲！",
    "BURN_CHAIN": "连灼！",
    "ENERGY_REFUND": "回灵！",
    "THORNS": "反伤！",
    "BOSS_BREAK": "破阵！",
}


@dataclass
class DamagePopupSpec:
    text: str
    scale_peak: float
    is_crit: bool
    stamp: str = ""
    color_rgba: tuple[float, float, float, float] = (0.14, 0.14, 0.16, 1.0)


def build_damage_popup_spec(amount: int, *, reaction_kind: str | None = None, broke_boss: bool = False) -> DamagePopupSpec:
    """Build graded calligraphy damage popup spec (ink normal vs cinnabar crit/break)."""
    if broke_boss:
        return DamagePopupSpec(
            text=f"{amount}!!",
            scale_peak=2.4,
            is_crit=True,
            stamp=SONG_STAMP_LABELS["BOSS_BREAK"],
            color_rgba=(0.89, 0.24, 0.24, 1.0),
        )
    if reaction_kind in {"SHENG", "KE"}:
        return DamagePopupSpec(
            text=f"{amount}!",
            scale_peak=2.1,
            is_crit=True,
            stamp=SONG_STAMP_LABELS["BREAK" if reaction_kind == "KE" else "BURN_CHAIN"],
            color_rgba=(0.92, 0.30, 0.22, 1.0),
        )
    return DamagePopupSpec(text=str(amount), scale_peak=1.15, is_crit=False)


def build_wuxing_compass_state(active_mark: str, card_element: str) -> dict[str, Any]:
    """Compute minimal WuXing compass highlight state for UMG HUD."""
    sheng = {("WOOD", "FIRE"), ("FIRE", "EARTH"), ("EARTH", "METAL"), ("METAL", "WATER"), ("WATER", "WOOD")}
    ke = {("METAL", "WOOD"), ("WOOD", "EARTH"), ("EARTH", "WATER"), ("WATER", "FIRE"), ("FIRE", "METAL")}
    pair = (active_mark, card_element)
    return {
        "active_mark": active_mark,
        "card_element": card_element,
        "highlight_mode": "SHENG" if pair in sheng else ("KE" if (card_element, active_mark) in ke else "NONE"),
    }
