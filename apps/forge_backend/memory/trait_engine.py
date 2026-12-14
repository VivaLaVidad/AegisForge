"""Deterministic Partner Quirk/Trait State Machine (Clockwork Squire Shu)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PartnerEventType = Literal[
    "BLOOD_ALTAR_SACRIFICE",
    "PROMISE_MADE_BUY_SHIELD",
    "PROMISE_KEPT",
    "PROMISE_BROKEN",
    "HEROIC_RESCUE",
    "LOOT_SHARED",
]


@dataclass
class PartnerSocialState:
    player_profile_id: str
    npc_id: str = "NPC_Partner_ClockworkShu"
    trust_score: int = 10
    consecutive_sacrifices: int = 0
    broken_promises_count: int = 0
    pending_promise: str | None = None
    active_traits: set[str] = field(default_factory=set)
    refuse_combo_ultimate: bool = False
    death_save_available: bool = False

    def apply_event(self, event: PartnerEventType) -> dict[str, object]:
        """Deterministically evolve trust & quirks (never directly mutated by LLM hallucinations)."""
        prev_traits = set(self.active_traits)
        narrative_cue = ""

        if event == "BLOOD_ALTAR_SACRIFICE":
            self.consecutive_sacrifices += 1
            self.trust_score -= 22
            if self.consecutive_sacrifices >= 2:
                self.active_traits.add("TRAIT_ALTAR_PTSD")
                self.active_traits.discard("TRAIT_RIDE_OR_DIE")
                self.death_save_available = False
                narrative_cue = (
                    "阿枢触发【血祭应激】：挡在血祭坛前，要求你立下“下房优先给它买护盾遗物”的契约！"
                )
            else:
                narrative_cue = "阿枢发条发出低沉摩擦声，对你献祭它的行为记在心里。"
        elif event == "PROMISE_MADE_BUY_SHIELD":
            self.pending_promise = "BUY_SHIELD_NEXT_CHAMBER"
            narrative_cue = "阿枢将你的口头承诺刻入结构化守信账本。"
        elif event == "PROMISE_KEPT":
            self.pending_promise = None
            self.consecutive_sacrifices = 0
            self.trust_score += 30
            self.active_traits.discard("TRAIT_ALTAR_PTSD")
            narrative_cue = "阿枢确认你兑现了护盾承诺，发条运转重新变得轻快，阴影消散。"
        elif event == "PROMISE_BROKEN":
            self.pending_promise = None
            self.broken_promises_count += 1
            self.trust_score -= 35
            narrative_cue = "阿枢记下你的违约行为，眼神变得冷漠。"
        elif event == "HEROIC_RESCUE":
            self.consecutive_sacrifices = 0
            self.trust_score += 40
            self.active_traits.discard("TRAIT_ALTAR_PTSD")
            narrative_cue = "阿枢铭记你绝境回援的恩情。"
        elif event == "LOOT_SHARED":
            self.trust_score += 15
            narrative_cue = "阿枢收下你分给它的遗物部件，默契度提升。"

        # Clamp trust and evaluate deterministic threshold transitions
        self.trust_score = max(-100, min(100, self.trust_score))
        if self.trust_score >= 75:
            self.active_traits.discard("TRAIT_ALTAR_PTSD")
            self.active_traits.add("TRAIT_RIDE_OR_DIE")
            self.death_save_available = True
            self.refuse_combo_ultimate = False
        elif self.trust_score <= -30:
            self.active_traits.discard("TRAIT_RIDE_OR_DIE")
            self.death_save_available = False
            self.refuse_combo_ultimate = True
        else:
            self.refuse_combo_ultimate = False

        return {
            "event": event,
            "trust_score": self.trust_score,
            "active_traits": sorted(self.active_traits),
            "traits_added": sorted(self.active_traits - prev_traits),
            "traits_removed": sorted(prev_traits - self.active_traits),
            "refuse_combo_ultimate": self.refuse_combo_ultimate,
            "death_save_available": self.death_save_available,
            "pending_promise": self.pending_promise,
            "narrative_cue": narrative_cue,
        }
