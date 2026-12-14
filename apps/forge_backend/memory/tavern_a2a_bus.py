"""Copper-Kettle Tavern 3-Faction A2A Rumor Event Bus & Butterfly Effect Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

TavernEventCode = Literal[
    "ROBBED_BLACK_MARKET_CARAVAN",
    "BRIBED_BARTENDER_FALSE_RUMOR",
    "PROTECTED_SMITH_SUPPLY",
]


@dataclass
class TavernFactionEcosystem:
    """Three-faction social web: Blacksmith Buck (Order), Herb Witch (Black Market), Bartender (Neutral)."""

    black_market_price_multiplier: float = 1.0
    bounty_ambush_floor: int | None = None
    smith_discount_bonus: float = 0.0
    rumor_log: list[dict[str, str]] = field(default_factory=list)

    def publish_a2a_event(
        self,
        *,
        event_code: TavernEventCode,
        witness_npc: str,
        player_gold: int = 100,
    ) -> dict[str, object]:
        """Propagate structured A2A rumors across tavern NPCs with deterministic world consequences."""
        delivered_to: list[str] = []
        gold_cost = 0

        if event_code == "ROBBED_BLACK_MARKET_CARAVAN":
            delivered_to = ["NPC_Tavern_OneEyeBartender", "NPC_Tavern_HerbWitch"]
            self.black_market_price_multiplier = 1.35
            self.bounty_ambush_floor = 4
            self.rumor_log.append(
                {
                    "from": witness_npc,
                    "to": ",".join(delivered_to),
                    "event": event_code,
                    "effect": "黑市女巫全店涨价 35% (1.35x)，下一轮第 4 房派赏金刺客乱入截杀",
                }
            )
        elif event_code == "BRIBED_BARTENDER_FALSE_RUMOR":
            if player_gold < 50:
                return {
                    "accepted": False,
                    "reason": "Insufficient gold: bribing One-Eye Bartender requires 50 gold.",
                    "black_market_price_multiplier": self.black_market_price_multiplier,
                    "bounty_ambush_floor": self.bounty_ambush_floor,
                }
            gold_cost = 50
            delivered_to = ["NPC_Tavern_HerbWitch"]
            self.black_market_price_multiplier = 1.0
            self.bounty_ambush_floor = None
            self.rumor_log.append(
                {
                    "from": "NPC_Tavern_OneEyeBartender",
                    "to": "NPC_Tavern_HerbWitch",
                    "event": event_code,
                    "effect": "酒保散播假消息平息仇恨，黑市价格恢复 1.0x 且撤销赏金截杀",
                }
            )
        elif event_code == "PROTECTED_SMITH_SUPPLY":
            delivered_to = ["NPC_Tavern_BlacksmithBuck"]
            self.smith_discount_bonus = 0.10
            self.rumor_log.append(
                {
                    "from": witness_npc,
                    "to": "NPC_Tavern_BlacksmithBuck",
                    "event": event_code,
                    "effect": "铁匠老巴克感激护送补给，强化费用额外减免 10%",
                }
            )

        return {
            "accepted": True,
            "event_code": event_code,
            "delivered_to": delivered_to,
            "gold_cost": gold_cost,
            "black_market_price_multiplier": self.black_market_price_multiplier,
            "bounty_ambush_floor": self.bounty_ambush_floor,
            "smith_discount_bonus": self.smith_discount_bonus,
            "total_rumors": len(self.rumor_log),
        }
