"""Bounded Roguelike AI Director (DDA) clamped strictly inside [0.80, 1.25]."""

from __future__ import annotations

from dataclasses import dataclass

from apps.forge_backend.schemas.datatables import DataTableBundle

MIN_DIRECTOR_SCALE = 0.80
MAX_DIRECTOR_SCALE = 1.25


@dataclass(frozen=True)
class FloorBranchChoice:
    branch_id: str
    room_type: str
    reward_tier: str
    director_scale: float
    affix_id: str | None
    rationale: str


@dataclass(frozen=True)
class DirectorDecision:
    raw_stress: float
    director_scale: float
    detected_build_skew: str
    next_floor: int
    branches: list[FloorBranchChoice]

    def to_dict(self) -> dict[str, object]:
        return {
            "raw_stress": round(self.raw_stress, 4),
            "director_scale": round(self.director_scale, 4),
            "detected_build_skew": self.detected_build_skew,
            "next_floor": self.next_floor,
            "branches": [
                {
                    "branch_id": b.branch_id,
                    "room_type": b.room_type,
                    "reward_tier": b.reward_tier,
                    "director_scale": round(b.director_scale, 4),
                    "affix_id": b.affix_id,
                    "rationale": b.rationale,
                }
                for b in self.branches
            ],
        }


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


class RoguelikeAIDirector:
    """Computes bounded flow difficulty [0.80, 1.25] & counter-affix branch choices."""

    @classmethod
    def plan_next_floor(
        cls,
        *,
        current_floor: int,
        damage_taken_ratio: float,
        actual_clear_sec: float,
        expected_clear_sec: float,
        relic_power_excess: float,
        dominant_build_tag: str,
        bundle: DataTableBundle,
    ) -> DirectorDecision:
        ttk_ratio = actual_clear_sec / max(expected_clear_sec, 1.0)
        raw_stress = (
            0.45 * _clamp(damage_taken_ratio, 0.0, 1.5)
            + 0.35 * _clamp(ttk_ratio - 0.5, 0.0, 1.5)
            - 0.20 * _clamp(relic_power_excess, -0.5, 1.5)
        )
        scale = _clamp(1.0 + 0.35 * (0.55 - raw_stress), MIN_DIRECTOR_SCALE, MAX_DIRECTOR_SCALE)

        # Pick an elite counter affix matching the player's build skew if player is stomping
        affixes = [e for e in bundle.enemies_and_affixes if e.entity_kind == "ELITE_AFFIX"]
        matched_affix = next(
            (a.row_name for a in affixes if dominant_build_tag in a.counter_build_tag),
            affixes[0].row_name if affixes else None,
        )

        next_floor = min(10, current_floor + 1)
        branches = [
            FloorBranchChoice(
                branch_id=f"F{next_floor}_HIGH_RISK_COUNTER",
                room_type="COMBAT",
                reward_tier="RARE_RELIC_DRAFT",
                director_scale=scale,
                affix_id=matched_affix if scale >= 1.02 else None,
                rationale=(
                    f"高收益博弈门：针对 {dominant_build_tag} 挂载克制词缀 {matched_affix}"
                    if scale >= 1.02
                    else "标准战斗门：保持当前心流节奏"
                ),
            ),
            FloorBranchChoice(
                branch_id=f"F{next_floor}_MYSTERY_OR_SUPPLY",
                room_type="MYSTERY_EVENT" if next_floor % 2 == 0 else "BLACK_MARKET",
                reward_tier="SAFE_RECOVERY_OR_GAMBLE",
                director_scale=max(MIN_DIRECTOR_SCALE, round(scale * 0.92, 4)),
                affix_id=None,
                rationale="低压力休整/奇遇博弈门：供玩家恢复血量或通过话术博弈翻盘",
            ),
        ]
        return DirectorDecision(
            raw_stress=raw_stress,
            director_scale=scale,
            detected_build_skew=dominant_build_tag,
            next_floor=next_floor,
            branches=branches,
        )
