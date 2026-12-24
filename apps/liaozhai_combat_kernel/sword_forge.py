"""Phase D5 — 「剑胚四相」同魄异位铸剑引擎 (Four-Slot Orthogonal Sword Forge Engine).

Pure-Python 100% deterministic combat subsystem shared between:
- UE 5.9 PIE live runtime (`aegis_tools/rift_table_game.py`)
- Offline 8-Bot CRN & designer balance simulation (`scripts/phase_d5_balance_telemetry.py`)

Core Mechanics:
1. 4 Distinct Sword Slots:
   - `BLADE`  (剑锋 · 攻击触发)
   - `GUARD`  (剑格 · 防御反制)
   - `SPINE`  (剑脊 · 法则转化)
   - `TASSEL` (剑穗 · 资源流转)
2. 5 Wu-Xing Sword Spirits (`METAL` / `WOOD` / `WATER` / `FIRE` / `EARTH`),
   forming 5 × 4 = 20 orthogonal same-spirit / different-slot tactical effects.
3. Sword Intent (`0 -> 100%`) charged by Wu-Xing Sheng combos & Weakness Breaks,
   unlocking zero-cost 【五行剑诀】 dynamic ultimate art determined by top slotted elements.
4. Wave 5 Black Mountain Boss 「污秽锁槽」 counterplay: Boss seals a slot with
   yin-earth chains; player purifies & interrupts charge by playing the counter element
   or triggering a Wu-Xing Sheng chain.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from apps.liaozhai_combat_kernel.resolver import WX_KE, WX_SHENG, apply_damage_to_enemy

SWORD_SLOTS: tuple[str, ...] = ("BLADE", "GUARD", "SPINE", "TASSEL")
SWORD_SLOT_ZH: dict[str, str] = {
    "BLADE": "剑锋",
    "GUARD": "剑格",
    "SPINE": "剑脊",
    "TASSEL": "剑穗",
}
SWORD_SLOT_ROLE_ZH: dict[str, str] = {
    "BLADE": "攻击触发",
    "GUARD": "防御反制",
    "SPINE": "法则转化",
    "TASSEL": "资源流转",
}

SPIRIT_ELEMENTS: tuple[str, ...] = ("METAL", "WOOD", "WATER", "FIRE", "EARTH")
SPIRIT_NAME_ZH: dict[str, str] = {
    "METAL": "庚金魄",
    "WOOD": "青木魄",
    "WATER": "玄水魄",
    "FIRE": "离火魄",
    "EARTH": "厚土魄",
}
SPIRIT_SHORT_ZH: dict[str, str] = {
    "METAL": "金",
    "WOOD": "木",
    "WATER": "水",
    "FIRE": "火",
    "EARTH": "土",
}

# 5 × 4 = 20 orthogonal Same-Spirit / Different-Slot tactical definitions!
SWORD_SPIRIT_MATRIX: dict[str, dict[str, dict[str, str]]] = {
    "METAL": {
        "BLADE": {
            "name": "破锋庚金",
            "desc": "每打第 2 张攻击牌触发穿透剑气，对目标追加 4 点无视护盾伤害。",
        },
        "GUARD": {
            "name": "金钟反刃",
            "desc": "受击时若持有护盾，对攻击者反弹 5 点金系剑气伤害。",
        },
        "SPINE": {
            "name": "百炼淬锋",
            "desc": "每回合首张 0 费或金系牌额外 +3 伤害且额外削减 1 点破防韧性。",
        },
        "TASSEL": {
            "name": "鸣金蓄势",
            "desc": "回合结束时，每余留 1 点能量转化为下回合首击 +4 额外伤害。",
        },
    },
    "WOOD": {
        "BLADE": {
            "name": "青藤缠刃",
            "desc": "每打第 2 张攻击牌恢复 2 点生命并给目标挂【木印】，衔接木生火。",
        },
        "GUARD": {
            "name": "生息回春",
            "desc": "受击时触发灵木反哺，立刻恢复 2 点生命并获得 +2 护盾。",
        },
        "SPINE": {
            "name": "木气生发",
            "desc": "每回合首张水牌触发【水生木】共鸣时额外 +1 抽牌且剑意 +8。",
        },
        "TASSEL": {
            "name": "青囊流转",
            "desc": "回合结束若有余留能量，恢复 2 点生命并在下回合多抽 1 张牌。",
        },
    },
    "WATER": {
        "BLADE": {
            "name": "玄渊寒斩",
            "desc": "每打第 2 张牌释放寒潮，对全体敌人施加【寒渊】(-30%攻)并造成 2 伤。",
        },
        "GUARD": {
            "name": "镜水泄力",
            "desc": "受击时令攻击者冻结虚弱，下回合攻击力降低并获得 +3 护盾。",
        },
        "SPINE": {
            "name": "润物化盾",
            "desc": "每回合首张攻击牌自动附加 +3 护盾与【水印】，衔接水生木。",
        },
        "TASSEL": {
            "name": "灵泉蓄能",
            "desc": "回合结束若有余留能量，下回合开局额外获得 +1 灵力并保留 3 护盾。",
        },
    },
    "FIRE": {
        "BLADE": {
            "name": "焚天炎斩",
            "desc": "每打第 3 张牌触发全体业火炎斩，全体敌人受 5 伤并叠加 +3 层灼烧。",
        },
        "GUARD": {
            "name": "离火护体",
            "desc": "受击时引爆业火反制，反弹 4 层灼烧并削弱敌方下回合攻势(-3攻)。",
        },
        "SPINE": {
            "name": "木火通明",
            "desc": "每回合首张木牌自动附燃火劲，触发额外木生火增伤 +4 并挂 2 层灼烧。",
        },
        "TASSEL": {
            "name": "余烬燃魂",
            "desc": "回合结束时，每余留 1 点能量转化为对随机存活敌人施加 4 层灼烧。",
        },
    },
    "EARTH": {
        "BLADE": {
            "name": "崩山震岳",
            "desc": "攻击命中时将自身当前护盾的 20%（上限 +5）转化为额外震荡重伤。",
        },
        "GUARD": {
            "name": "坤元厚土",
            "desc": "受击后自动凝结反震玄石，立刻补充 +4 护盾并对攻击者削 1 韧性。",
        },
        "SPINE": {
            "name": "土生金枢",
            "desc": "每回合首张防御牌自动挂【土印】并使下张金牌伤害 +4。",
        },
        "TASSEL": {
            "name": "镇岳固本",
            "desc": "回合结束时，每余留 1 点能量转化为 +4 固守护盾与 +6 剑意。",
        },
    },
}

# Dynamic 【五行剑诀】 ultimate arts keyed by sorted top-2 slotted elements (tuned for D5.1 strategic burst, not free board-wipe!)
ULTIMATE_ARTS: dict[tuple[str, str], dict[str, Any]] = {
    ("FIRE", "METAL"): {
        "name": "赤霄断岳斩",
        "elements": ("METAL", "FIRE"),
        "damage": 16,
        "burn": 4,
        "shield": 4,
        "heal": 0,
        "break_all": 1,
        "desc": "金火交鸣，全敌 16 伤 + 4 层灼烧 + 削 1 韧 + 获 4 护盾",
    },
    ("WATER", "WOOD"): {
        "name": "沧澜回春诀",
        "elements": ("WATER", "WOOD"),
        "damage": 12,
        "burn": 0,
        "shield": 8,
        "heal": 4,
        "break_all": 1,
        "desc": "水木清华，全敌 12 伤并挂寒渊 + 获 8 护盾 + 回复 4 生命",
    },
    ("METAL", "WATER"): {
        "name": "霜锋破阵斩",
        "elements": ("METAL", "WATER"),
        "damage": 15,
        "burn": 0,
        "shield": 7,
        "heal": 0,
        "break_all": 2,
        "desc": "金生玄水，全敌 15 穿甲伤 + 破 2 韧 + 获 7 护盾",
    },
    ("FIRE", "WOOD"): {
        "name": "焚林青莲剑",
        "elements": ("WOOD", "FIRE"),
        "damage": 14,
        "burn": 6,
        "shield": 0,
        "heal": 3,
        "break_all": 1,
        "desc": "木生离火，全敌 14 伤 + 6 层业火灼烧 + 回复 3 生命",
    },
    ("EARTH", "METAL"): {
        "name": "坤元镇岳斩",
        "elements": ("EARTH", "METAL"),
        "damage": 14,
        "burn": 0,
        "shield": 10,
        "heal": 0,
        "break_all": 1,
        "desc": "土生庚金，全敌 14 伤 + 获 10 玄石护盾 + 削 1 韧",
    },
    ("EARTH", "FIRE"): {
        "name": "熔岩玄穹阵",
        "elements": ("FIRE", "EARTH"),
        "damage": 15,
        "burn": 4,
        "shield": 8,
        "heal": 0,
        "break_all": 1,
        "desc": "火生厚土，全敌 15 伤 + 4 灼烧 + 获 8 护盾",
    },
    ("EARTH", "WATER"): {
        "name": "玄冥镇海诀",
        "elements": ("EARTH", "WATER"),
        "damage": 13,
        "burn": 0,
        "shield": 9,
        "heal": 3,
        "break_all": 1,
        "desc": "水土合德，全敌 13 伤 + 获 9 护盾 + 回复 3 生命",
    },
    ("EARTH", "WOOD"): {
        "name": "太岁灵木剑",
        "elements": ("WOOD", "EARTH"),
        "damage": 12,
        "burn": 0,
        "shield": 8,
        "heal": 4,
        "break_all": 1,
        "desc": "厚土载木，全敌 12 伤 + 获 8 护盾 + 回复 4 生命",
    },
    ("FIRE", "WATER"): {
        "name": "冰火既济斩",
        "elements": ("WATER", "FIRE"),
        "damage": 16,
        "burn": 4,
        "shield": 6,
        "heal": 0,
        "break_all": 1,
        "desc": "水火既济，全敌 16 伤 + 4 灼烧 + 获 6 护盾",
    },
    ("METAL", "WOOD"): {
        "name": "青萍断木诀",
        "elements": ("METAL", "WOOD"),
        "damage": 15,
        "burn": 0,
        "shield": 5,
        "heal": 3,
        "break_all": 1,
        "desc": "金木交锋，全敌 15 伤 + 获 5 护盾 + 回复 3 生命",
    },
}

FOUR_ELEM_ULTIMATE: dict[str, Any] = {
    "name": "混元诛邪剑阵",
    "elements": ("METAL", "WOOD", "WATER", "FIRE"),
    "damage": 28,
    "burn": 5,
    "shield": 14,
    "heal": 8,
    "break_all": 3,
    "desc": "四行齐聚，全敌 28 毁灭剑伤 + 强破 3 韧 + 5 灼烧 + 14 护盾 + 8 回血",
}

DEFAULT_ULTIMATE: dict[str, Any] = {
    "name": "五行归一剑诀",
    "elements": ("METAL", "FIRE"),
    "damage": 14,
    "burn": 3,
    "shield": 6,
    "heal": 0,
    "break_all": 1,
    "desc": "五行剑意爆发，全敌 14 伤 + 3 灼烧 + 6 护盾 + 削 1 韧",
}


def get_slot_effect_info(slot: str, spirit: str | None) -> dict[str, str]:
    if not spirit or spirit not in SWORD_SPIRIT_MATRIX or slot not in SWORD_SLOTS:
        return {
            "name": "空剑槽",
            "desc": f"尚未镶嵌五行剑魄（{SWORD_SLOT_ZH.get(slot, slot)} · {SWORD_SLOT_ROLE_ZH.get(slot, '')}）",
        }
    return SWORD_SPIRIT_MATRIX[spirit][slot]


@dataclass
class SwordForgeState:
    """Deterministic Four-Slot Sword Forge runtime state."""

    slots: dict[str, str | None] = field(
        default_factory=lambda: {"BLADE": None, "GUARD": None, "SPINE": None, "TASSEL": None}
    )
    locked_slots: dict[str, str] = field(default_factory=dict)  # slot -> counter_element required to purify
    sword_intent: int = 0
    cards_played_turn: int = 0
    attacks_played_turn: int = 0
    spine_triggered_turn: bool = False
    carryover_first_strike_bonus: int = 0
    carryover_extra_draw: int = 0
    carryover_extra_energy: int = 0
    carryover_shield: int = 0
    next_metal_bonus: int = 0
    ultimates_cast: int = 0
    slots_locked_total: int = 0
    slots_purified: int = 0

    @classmethod
    def for_archetype(cls, archetype_key: str) -> "SwordForgeState":
        """Give player 1 signature starter spirit (additional spirits unlock progressively across layers!)."""
        st = cls()
        key = str(archetype_key or "").upper()
        if "FIRE" in key or "PYRO" in key or "LANTERN" in key:
            st.slots["BLADE"] = "FIRE"
        elif "WATER" in key or "FROST" in key or "MIRROR" in key:
            st.slots["GUARD"] = "WATER"
        elif "EARTH" in key or "GUARD" in key or "FORT" in key:
            st.slots["GUARD"] = "EARTH"
        else:  # Default Sword / Wu-Xing master
            st.slots["BLADE"] = "METAL"
        return st

    def slot_spirit(self, slot: str, spirit: str) -> bool:
        if slot not in SWORD_SLOTS or spirit not in SPIRIT_ELEMENTS:
            return False
        self.slots[slot] = spirit
        return True

    def swap_slots(self, slot_a: str, slot_b: str) -> bool:
        if slot_a not in SWORD_SLOTS or slot_b not in SWORD_SLOTS or slot_a == slot_b:
            return False
        if slot_a in self.locked_slots or slot_b in self.locked_slots:
            return False
        self.slots[slot_a], self.slots[slot_b] = self.slots[slot_b], self.slots[slot_a]
        return True

    def rotate_slots_clockwise(self) -> bool:
        """Rotate all unlocked slots clockwise so players can re-tune slot triggers in 1 click/key."""
        unlocked = [sl for sl in SWORD_SLOTS if sl not in self.locked_slots]
        if len(unlocked) < 2:
            return False
        vals = [self.slots[sl] for sl in unlocked]
        rotated = [vals[-1]] + vals[:-1]
        for sl, val in zip(unlocked, rotated):
            self.slots[sl] = val
        return True

    def active_spirit(self, slot: str) -> str | None:
        if slot in self.locked_slots:
            return None
        return self.slots.get(slot)

    def add_intent(self, delta: int) -> int:
        self.sword_intent = max(0, min(100, self.sword_intent + int(delta)))
        return self.sword_intent

    def is_ultimate_ready(self) -> bool:
        return self.sword_intent >= 100

    def lock_slot(self, slot: str | None = None, counter_element: str = "WOOD") -> dict[str, Any] | None:
        """Black Mountain Boss 「污秽锁槽」: seal an occupied unlocked slot with yin-earth chains."""
        candidates = [slot] if (slot in SWORD_SLOTS and slot not in self.locked_slots) else []
        if not candidates:
            for pref in ("GUARD", "BLADE", "SPINE", "TASSEL"):
                if self.slots.get(pref) is not None and pref not in self.locked_slots:
                    candidates.append(pref)
                    break
        if not candidates:
            for pref in SWORD_SLOTS:
                if pref not in self.locked_slots:
                    candidates.append(pref)
                    break
        if not candidates:
            return None
        chosen = candidates[0]
        ce = counter_element if counter_element in SPIRIT_ELEMENTS else "WOOD"
        self.locked_slots[chosen] = ce
        self.slots_locked_total += 1
        return {
            "slot": chosen,
            "slot_zh": SWORD_SLOT_ZH[chosen],
            "counter_element": ce,
            "counter_zh": SPIRIT_SHORT_ZH[ce],
            "label": f"污秽锁槽 · 封印【{SWORD_SLOT_ZH[chosen]}】(需{SPIRIT_SHORT_ZH[ce]}牌或相生净化)",
        }

    def try_purify_slot(self, played_element: str, *, is_sheng: bool = False) -> list[dict[str, Any]]:
        """Purify any Boss-sealed slot when player plays its counter element or triggers a Wu-Xing Sheng chain."""
        if not self.locked_slots:
            return []
        elem = str(played_element or "").upper()
        purified: list[dict[str, Any]] = []
        for sl in list(self.locked_slots.keys()):
            req_elem = self.locked_slots[sl]
            if is_sheng or elem == req_elem:
                del self.locked_slots[sl]
                self.slots_purified += 1
                self.add_intent(25)
                purified.append({
                    "slot": sl,
                    "slot_zh": SWORD_SLOT_ZH[sl],
                    "intent_gain": 25,
                    "label": f"净剑破封 · 【{SWORD_SLOT_ZH[sl]}】解封 +25剑意！",
                })
        return purified

    def start_player_turn(self) -> dict[str, int]:
        """Reset per-turn counters and flush carryover resources from TASSEL slot."""
        self.cards_played_turn = 0
        self.attacks_played_turn = 0
        self.spine_triggered_turn = False
        grants = {
            "first_strike_bonus": self.carryover_first_strike_bonus,
            "extra_draw": self.carryover_extra_draw,
            "extra_energy": self.carryover_extra_energy,
            "extra_shield": self.carryover_shield,
        }
        self.carryover_first_strike_bonus = 0
        self.carryover_extra_draw = 0
        self.carryover_extra_energy = 0
        self.carryover_shield = 0
        return grants

    def on_card_played(
        self,
        card: dict[str, Any],
        target_enemy: dict[str, Any] | None,
        living_enemies: list[dict[str, Any]],
        hero_state: dict[str, Any],
        *,
        reaction_kind: str | None = None,
        broke_enemy: bool = False,
    ) -> dict[str, Any]:
        """Execute deterministic BLADE + SPINE slot triggers, Boss lock purification, and Sword Intent charging."""
        self.cards_played_turn += 1
        elem = str(card.get("element", "METAL")).upper()
        is_attack = int(card.get("damage", 0)) > 0
        is_defend = int(card.get("shield", 0)) > 0
        if is_attack:
            self.attacks_played_turn += 1

        events: list[str] = []
        extra_dmg_dealt = 0
        extra_shield = 0
        extra_heal = 0
        extra_draw = 0
        extra_burn = 0
        is_sheng = reaction_kind == "SHENG"

        # 1) Charge Sword Intent (D5.1 Rebalanced: ~2.3-3.5 Ultimates/run for Expert synergy, <1.5 for spam!)
        intent_gain = 3
        if is_sheng:
            intent_gain += 6
        elif reaction_kind == "KE":
            intent_gain += 4
        if broke_enemy:
            intent_gain += 5
        self.add_intent(intent_gain)

        # 2) Purify Boss-sealed slots on Sheng or counter element
        purified = self.try_purify_slot(elem, is_sheng=is_sheng)
        for p in purified:
            events.append(p["label"])

        # 3) BLADE (剑锋) slot triggers
        blade = self.active_spirit("BLADE")
        if blade == "FIRE" and self.cards_played_turn % 3 == 0 and living_enemies:
            for enm in living_enemies:
                if int(enm.get("hp", 0)) > 0:
                    _, hp_loss = apply_damage_to_enemy(enm, 5)
                    enm["burn_stacks"] = int(enm.get("burn_stacks", 0)) + 3
                    extra_dmg_dealt += 5
                    extra_burn += 3
            events.append("剑锋·离火魄 全敌炎斩 5 伤 + 3 灼烧")
        elif blade == "METAL" and is_attack and self.attacks_played_turn % 2 == 0 and target_enemy and int(target_enemy.get("hp", 0)) > 0:
            target_enemy["hp"] = max(0, int(target_enemy["hp"]) - 4)
            extra_dmg_dealt += 4
            events.append("剑锋·庚金魄 穿透剑气 +4 真伤")
        elif blade == "WOOD" and is_attack and target_enemy and int(target_enemy.get("hp", 0)) > 0:
            if self.attacks_played_turn % 2 == 0:
                extra_heal += 2
            statuses = target_enemy.setdefault("statuses", [])
            if "WOOD" not in statuses:
                statuses.append("WOOD")
            events.append("剑锋·青木魄 挂【木印】" + (" +2 回血" if extra_heal > 0 else ""))
        elif blade == "WATER" and self.cards_played_turn % 2 == 0 and living_enemies:
            for enm in living_enemies:
                if int(enm.get("hp", 0)) > 0:
                    apply_damage_to_enemy(enm, 2)
                    statuses = enm.setdefault("statuses", [])
                    if "FROST" not in statuses:
                        statuses.append("FROST")
                    extra_dmg_dealt += 2
            events.append("剑锋·玄水魄 全敌寒潮 2 伤 +【寒渊】")
        elif blade == "EARTH" and is_attack and target_enemy and int(target_enemy.get("hp", 0)) > 0:
            bonus = min(5, int(int(hero_state.get("shield", 0)) * 0.20))
            if bonus > 0:
                apply_damage_to_enemy(target_enemy, bonus)
                extra_dmg_dealt += bonus
                events.append(f"剑锋·厚土魄 盾震重伤 +{bonus}")

        # 4) SPINE (剑脊) slot law-transformation triggers
        spine = self.active_spirit("SPINE")
        if spine and not self.spine_triggered_turn:
            if spine == "FIRE" and elem == "WOOD" and target_enemy and int(target_enemy.get("hp", 0)) > 0:
                self.spine_triggered_turn = True
                apply_damage_to_enemy(target_enemy, 4)
                target_enemy["burn_stacks"] = int(target_enemy.get("burn_stacks", 0)) + 2
                extra_dmg_dealt += 4
                extra_burn += 2
                events.append("剑脊·离火魄 木牌化火 +4 伤 + 2 灼烧")
            elif spine == "METAL" and (int(card.get("cost", 1)) == 0 or elem == "METAL") and target_enemy and int(target_enemy.get("hp", 0)) > 0:
                self.spine_triggered_turn = True
                apply_damage_to_enemy(target_enemy, 3)
                target_enemy["stagger"] = max(0, int(target_enemy.get("stagger", 0)) - 1)
                extra_dmg_dealt += 3
                events.append("剑脊·庚金魄 百炼淬锋 +3 伤 -1 韧")
            elif spine == "WOOD" and is_sheng and elem == "WOOD":
                self.spine_triggered_turn = True
                extra_draw += 1
                self.add_intent(8)
                events.append("剑脊·青木魄 水生木共鸣 +1 抽牌 +8 剑意")
            elif spine == "WATER" and is_attack and target_enemy and int(target_enemy.get("hp", 0)) > 0:
                self.spine_triggered_turn = True
                extra_shield += 3
                statuses = target_enemy.setdefault("statuses", [])
                if "WATER" not in statuses:
                    statuses.append("WATER")
                events.append("剑脊·玄水魄 润物化盾 +3 护盾 +【水印】")
            elif spine == "EARTH" and is_defend:
                self.spine_triggered_turn = True
                self.next_metal_bonus = 4
                if target_enemy and int(target_enemy.get("hp", 0)) > 0:
                    statuses = target_enemy.setdefault("statuses", [])
                    if "EARTH" not in statuses:
                        statuses.append("EARTH")
                events.append("剑脊·厚土魄 土生金枢（下张金牌 +4 伤）")

        if elem == "METAL" and self.next_metal_bonus > 0 and target_enemy and int(target_enemy.get("hp", 0)) > 0:
            apply_damage_to_enemy(target_enemy, self.next_metal_bonus)
            extra_dmg_dealt += self.next_metal_bonus
            events.append(f"土生金枢释放 +{self.next_metal_bonus} 伤")
            self.next_metal_bonus = 0

        # Apply hero shield / heal mutations cleanly
        if extra_shield > 0:
            hero_state["shield"] = int(hero_state.get("shield", 0)) + extra_shield
        if extra_heal > 0:
            max_hp = int(hero_state.get("max_hp", 80))
            hero_state["hp"] = min(max_hp, int(hero_state.get("hp", max_hp)) + extra_heal)

        return {
            "events": events,
            "purified": purified,
            "intent_gain": intent_gain,
            "sword_intent": self.sword_intent,
            "extra_dmg_dealt": extra_dmg_dealt,
            "extra_shield": extra_shield,
            "extra_heal": extra_heal,
            "extra_draw": extra_draw,
            "extra_burn": extra_burn,
        }

    def on_hero_hit(self, attacker: dict[str, Any] | None, dmg_taken: int, hero_state: dict[str, Any]) -> dict[str, Any]:
        """Execute deterministic GUARD (剑格) counter-trigger when an enemy attacks."""
        guard = self.active_spirit("GUARD")
        events: list[str] = []
        counter_dmg = 0
        counter_burn = 0
        extra_shield = 0
        extra_heal = 0

        if not guard or attacker is None or int(attacker.get("hp", 0)) <= 0:
            return {"events": events, "counter_dmg": 0, "counter_burn": 0, "extra_shield": 0, "extra_heal": 0}

        if guard == "FIRE":
            attacker["burn_stacks"] = int(attacker.get("burn_stacks", 0)) + 4
            attacker["atk"] = max(4, int(attacker.get("atk", 10)) - 3)
            counter_burn = 4
            events.append("剑格·离火魄 反弹 4 灼烧并削敌攻 -3")
        elif guard == "METAL":
            if int(hero_state.get("shield", 0)) > 0 or dmg_taken == 0:
                apply_damage_to_enemy(attacker, 5)
                counter_dmg = 5
                events.append("剑格·庚金魄 金钟反刃 5 伤")
        elif guard == "WOOD":
            extra_heal = 2
            extra_shield = 2
            events.append("剑格·青木魄 受击回春 +2 血 +2 盾")
        elif guard == "WATER":
            statuses = attacker.setdefault("statuses", [])
            if "FROST" not in statuses:
                statuses.append("FROST")
            extra_shield = 3
            events.append("剑格·玄水魄 镜水泄力【寒渊】+3 盾")
        elif guard == "EARTH":
            extra_shield = 4
            attacker["stagger"] = max(0, int(attacker.get("stagger", 0)) - 1)
            events.append("剑格·厚土魄 坤元反震 +4 盾 -1 韧")

        if extra_shield > 0:
            hero_state["shield"] = int(hero_state.get("shield", 0)) + extra_shield
        if extra_heal > 0:
            max_hp = int(hero_state.get("max_hp", 80))
            hero_state["hp"] = min(max_hp, int(hero_state.get("hp", max_hp)) + extra_heal)

        return {
            "events": events,
            "counter_dmg": counter_dmg,
            "counter_burn": counter_burn,
            "extra_shield": extra_shield,
            "extra_heal": extra_heal,
        }

    def on_turn_end(
        self,
        remaining_energy: int,
        living_enemies: list[dict[str, Any]],
        hero_state: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute deterministic TASSEL (剑穗) end-of-turn resource conversion."""
        tassel = self.active_spirit("TASSEL")
        rem = max(0, int(remaining_energy))
        events: list[str] = []
        if not tassel or rem <= 0:
            return {"events": events, "remaining_energy_used": 0}

        if tassel == "FIRE" and living_enemies:
            burn_add = rem * 4
            target = living_enemies[0]
            target["burn_stacks"] = int(target.get("burn_stacks", 0)) + burn_add
            events.append(f"剑穗·离火魄 余能化焰 +{burn_add} 灼烧")
        elif tassel == "METAL":
            self.carryover_first_strike_bonus += rem * 4
            events.append(f"剑穗·庚金魄 鸣金蓄势（下回合首击 +{rem * 4} 伤）")
        elif tassel == "WOOD":
            heal = 2
            max_hp = int(hero_state.get("max_hp", 80))
            hero_state["hp"] = min(max_hp, int(hero_state.get("hp", max_hp)) + heal)
            self.carryover_extra_draw += 1
            events.append("剑穗·青木魄 余能回春 +2 血且下回合 +1 抽牌")
        elif tassel == "WATER":
            self.carryover_extra_energy += 1
            self.carryover_shield += 3
            events.append("剑穗·玄水魄 灵泉蓄能（下回合 +1 灵力 +3 护盾）")
        elif tassel == "EARTH":
            sh = rem * 4
            hero_state["shield"] = int(hero_state.get("shield", 0)) + sh
            self.add_intent(6)
            events.append(f"剑穗·厚土魄 镇岳固本 +{sh} 护盾 +6 剑意")

        return {"events": events, "remaining_energy_used": rem}

    def get_ultimate_art(self) -> dict[str, Any]:
        """Resolve dynamic 【五行剑诀】 name and stats from currently slotted elements."""
        present = [el for el in self.slots.values() if el in SPIRIT_ELEMENTS]
        uniq = set(present)
        if len(uniq) >= 4:
            return dict(FOUR_ELEM_ULTIMATE)
        if len(uniq) >= 2:
            top2 = tuple(sorted([el for el, _ in Counter(present).most_common(2)]))
            if top2 in ULTIMATE_ARTS:
                return dict(ULTIMATE_ARTS[top2])
        return dict(DEFAULT_ULTIMATE)

    def cast_sword_ultimate(
        self,
        living_enemies: list[dict[str, Any]],
        hero_state: dict[str, Any],
    ) -> dict[str, Any]:
        """Cast zero-cost 【五行剑诀】 when sword_intent >= 100."""
        if not self.is_ultimate_ready():
            return {"cast": False, "reason": "INSUFFICIENT_SWORD_INTENT"}
        art = self.get_ultimate_art()
        self.sword_intent = 0
        self.ultimates_cast += 1

        # Casting Sword Ultimate also purifies all Boss-locked sword slots!
        purified_slots = list(self.locked_slots.keys())
        self.locked_slots.clear()
        self.slots_purified += len(purified_slots)

        total_dmg = 0
        broken_targets = 0
        for enm in living_enemies:
            if int(enm.get("hp", 0)) <= 0:
                continue
            dmg = int(art["damage"])
            apply_damage_to_enemy(enm, dmg)
            total_dmg += dmg
            if int(art.get("burn", 0)) > 0:
                enm["burn_stacks"] = int(enm.get("burn_stacks", 0)) + int(art["burn"])
            if "WATER" in art.get("elements", ()):
                statuses = enm.setdefault("statuses", [])
                if "FROST" not in statuses:
                    statuses.append("FROST")
            brk = int(art.get("break_all", 2))
            if brk > 0 and not enm.get("broken"):
                enm["stagger"] = max(0, int(enm.get("stagger", 0)) - brk)
                if enm["stagger"] == 0:
                    enm["broken"] = True
                    enm["intent_type"] = "STUNNED"
                    broken_targets += 1

        if int(art.get("shield", 0)) > 0:
            hero_state["shield"] = int(hero_state.get("shield", 0)) + int(art["shield"])
        if int(art.get("heal", 0)) > 0:
            max_hp = int(hero_state.get("max_hp", 80))
            hero_state["hp"] = min(max_hp, int(hero_state.get("hp", max_hp)) + int(art["heal"]))

        return {
            "cast": True,
            "art": art,
            "total_dmg": total_dmg,
            "broken_targets": broken_targets,
            "purified_slots": purified_slots,
        }
