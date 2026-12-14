"""Deterministic pure-Python combat resolver for 《聊斋志异 · 五行铸剑》.

Zero Unreal Engine dependencies. Eliminates cross-end formula divergence between
`rift_table_game.py` (UE 5.9 PIE) and `balance_auditor.py` (CRN simulation).
"""

from __future__ import annotations

from typing import Any, Callable

# 五行相生：前印记 -> (触发元素, 反应名)
WX_SHENG: dict[str, tuple[str, str]] = {
    "WOOD": ("FIRE", "木生火"),
    "FIRE": ("EARTH", "火生土"),
    "EARTH": ("METAL", "土生金"),
    "METAL": ("WATER", "金生水"),
    "WATER": ("WOOD", "水生木"),
}

# 五行相克：出牌元素 -> (克制印记, 反应名)
WX_KE: dict[str, tuple[str, str]] = {
    "METAL": ("WOOD", "金克木"),
    "WOOD": ("EARTH", "木克土"),
    "EARTH": ("WATER", "土克水"),
    "WATER": ("FIRE", "水克火"),
    "FIRE": ("METAL", "火克金"),
}

# 首击剑意加成（仅每回合首张攻击牌生效）
FIRST_STRIKE_WEAPON_BONUS: list[int] = [0, 5, 10, 16, 22, 30]

_FIVE_ELEMENTS = {"METAL", "WOOD", "WATER", "FIRE", "EARTH"}


def apply_damage_to_enemy(enm: dict[str, Any], amount: int) -> tuple[int, int]:
    """Apply damage to an enemy (shield absorbs first, then HP). Returns (absorbed, hp_loss)."""
    dmg = max(0, int(amount))
    shield = int(enm.get("shield", 0))
    absorbed = min(shield, dmg)
    hp_loss = dmg - absorbed
    enm["shield"] = shield - absorbed
    enm["hp"] = max(0, int(enm.get("hp", 0)) - hp_loss)
    return absorbed, hp_loss


def resolve_burn_tick(enm: dict[str, Any]) -> tuple[int, int, int]:
    """Resolve end-of-turn Burn stack damage (absorbed by shield first, matching UE runtime)
    and decay remaining stacks by 0.7x. Returns (burn_dmg, absorbed, hp_loss).
    """
    burn = int(enm.get("burn_stacks", 0))
    if burn <= 0 or int(enm.get("hp", 0)) <= 0:
        return 0, 0, 0
    absorbed, hp_loss = apply_damage_to_enemy(enm, burn)
    enm["burn_stacks"] = max(0, int(burn * 0.7))
    return burn, absorbed, hp_loss


def select_wave1_guaranteed_cards(draw_pile: list[str]) -> list[str]:
    """Reorder a copy of `draw_pile` so the top of the Wave 1 Turn 1 draw pile guarantees
    1 real defensive shield card (`CARD_ClockShield`) and 1 real archetype offensive card.
    Fixes the legacy bug where non-existent `CARD_BrassBastion` was referenced.
    """
    pile = list(draw_pile)
    shield_candidates = ["CARD_ClockShield", "CARD_JadeRetain", "CARD_BaguaMirror"]
    attack_candidates = [
        "CARD_EmberSlash",
        "CARD_HellfireBrand",
        "CARD_ShieldSlam",
        "CARD_BronzeArc",
        "CARD_SwiftBlade",
    ]
    guaranteed: list[str] = []
    for cid in shield_candidates:
        if cid in pile:
            guaranteed.append(cid)
            break
    for cid in attack_candidates:
        if cid in pile and cid not in guaranteed:
            guaranteed.append(cid)
            break
    for cid in guaranteed:
        pile.remove(cid)
        pile.append(cid)
    return pile


def resolve_card_on_target(
    card: dict[str, Any],
    enm: dict[str, Any],
    *,
    combo_mult: float,
    temper_mult: float,
    base_dmg: int,
    weapon_level: int,
    is_first_strike: bool,
    shift_weak_next: bool,
    has_cinnabar_pen: bool = False,
    has_hex_executioner: bool = False,
    crit_roll: float = 1.0,
    crit_chance: float = 0.0,
    damage_sink: Callable[[int, str, int, bool], None] | None = None,
) -> dict[str, Any]:
    """Resolve a single card's impact on a single enemy target deterministically.

    Key guarantees:
    - Uses a local `target_dmg_base = int(base_dmg)` so AoE break bonuses
      (`CINNABAR_PEN` +14 / `HEX_EXECUTIONER` +18) NEVER leak to subsequent AoE targets.
    - Enforces UE runtime parity:
      * Sheng (×1.65) + 5 elemental side effects (WOOD +5 burn, FIRE +8 shield,
        EARTH shatter shield, METAL apply FROST, WATER +6 heal +1 draw).
      * Ke (×1.55) + shatter shield.
      * Weakness (×1.25) is strictly mutually exclusive with Sheng/Ke (`not combo_triggered`).
      * Multi-hit (`hits`) executes outside reaction/stagger resolution so multi-hit cards
        consume reaction once and share the resolved multiplier across hits.
    """
    elem = str(card["element"])
    status_cmd = str(card.get("apply_status", "NONE"))
    hits = max(1, int(card.get("hits", 1)))
    apply_burn = int(card.get("apply_burn", 0))
    target_dmg_base = int(base_dmg)

    enm.setdefault("statuses", [])
    enm.setdefault("shield", 0)
    enm.setdefault("burn_stacks", 0)
    enm.setdefault("stagger", 0)
    enm.setdefault("broken", False)

    res: dict[str, Any] = {
        "hit_damages": [],
        "hit_absorbed": [],
        "hit_hp_loss": [],
        "combo_triggered": False,
        "reaction_kind": None,  # "SHENG" | "KE" | None
        "reaction_mark": None,
        "reaction_name": "",
        "weakness_triggered": False,
        "broke_now": False,
        "is_crit": False,
        "used_temper": False,
        "hero_shield_delta": 0,
        "hero_heal_delta": 0,
        "max_hp_delta": 0,
        "draw_delta": 0,
        "energy_delta": 0,
        "ore_delta": 0,
        "double_burn_dmg": 0,
        "double_burn_absorbed": 0,
        "double_burn_hp_loss": 0,
        "burn_added": 0,
        "first_strike_burn_added": 0,
        "shattered_shield": False,
        "cinnabar_bonus_applied": False,
        "executioner_bonus_applied": False,
        "killed": False,
        "final_mult": 1.0,
    }

    if apply_burn > 0:
        enm["burn_stacks"] = int(enm["burn_stacks"]) + apply_burn
        res["burn_added"] = apply_burn

    if status_cmd == "DOUBLE_BURN":
        doubled = max(4, int(enm["burn_stacks"]) * 2)
        enm["burn_stacks"] = doubled
        if damage_sink is not None:
            prev_shd, prev_hp = int(enm.get("shield", 0)), int(enm.get("hp", 0))
            damage_sink(doubled, "FIRE", -1, True)
            res["double_burn_absorbed"] = max(0, prev_shd - int(enm.get("shield", 0)))
            res["double_burn_hp_loss"] = max(0, prev_hp - int(enm.get("hp", 0)))
        else:
            ab_b, loss_b = apply_damage_to_enemy(enm, doubled)
            res["double_burn_absorbed"] = ab_b
            res["double_burn_hp_loss"] = loss_b
        res["double_burn_dmg"] = doubled

    combo_triggered = False

    if target_dmg_base > 0:
        mult = float(combo_mult) * float(temper_mult)
        if weapon_level >= 5 and is_first_strike:
            mult *= 1.5
        if temper_mult > 1.0:
            res["used_temper"] = True

        # 1) Wu Xing Sheng (相生 x1.65 + 5 elemental side effects)
        sheng_hit: tuple[str, str] | None = None
        for st in list(enm["statuses"]):
            if st in WX_SHENG and (WX_SHENG[st][0] == elem or elem == "PACT_GOLD"):
                sheng_hit = (st, WX_SHENG[st][1])
                break
        if sheng_hit is not None:
            mark_el, sheng_name = sheng_hit
            enm["statuses"].remove(mark_el)
            mult *= 1.65
            combo_triggered = True
            res["combo_triggered"] = True
            res["reaction_kind"] = "SHENG"
            res["reaction_mark"] = mark_el
            res["reaction_name"] = sheng_name
            if mark_el == "WOOD":
                enm["burn_stacks"] = int(enm["burn_stacks"]) + 5
            elif mark_el == "FIRE":
                res["hero_shield_delta"] += 8
            elif mark_el == "EARTH":
                enm["shield"] = 0
                res["shattered_shield"] = True
            elif mark_el == "METAL":
                if "FROST" not in enm["statuses"]:
                    enm["statuses"].append("FROST")
            elif mark_el == "WATER":
                res["hero_heal_delta"] += 6
                res["draw_delta"] += 1
        else:
            # 2) Wu Xing Ke (相克 x1.55 + shatter shield)
            if elem in WX_KE:
                ke_target, ke_name = WX_KE[elem]
                if ke_target in enm["statuses"]:
                    enm["statuses"].remove(ke_target)
                    enm["shield"] = 0
                    mult *= 1.55
                    combo_triggered = True
                    res["combo_triggered"] = True
                    res["reaction_kind"] = "KE"
                    res["reaction_mark"] = ke_target
                    res["reaction_name"] = ke_name
                    res["shattered_shield"] = True

        if status_cmd == "SHATTER_SHIELD":
            enm["shield"] = 0
            res["shattered_shield"] = True

        # 3) Weakness & Stagger Break (weakness x1.25 strictly mutually exclusive with Sheng/Ke)
        fused_elems = set(card.get("fusion_elements", []))
        enm_weak = str(enm.get("weakness", "METAL"))
        hits_weak = (
            elem == enm_weak
            or enm_weak in fused_elems
            or elem == "PACT_GOLD"
            or shift_weak_next
            or combo_triggered
        )
        if (elem == enm_weak or shift_weak_next) and not combo_triggered:
            mult *= 1.25
            res["weakness_triggered"] = True

        break_pow = (
            int(card.get("break_power", 1))
            + (1 if combo_triggered else 0)
            + (1 if (weapon_level >= 3 and is_first_strike) else 0)
        )
        if hits_weak and not enm.get("broken") and int(enm.get("stagger", 0)) > 0:
            enm["stagger"] = max(0, int(enm["stagger"]) - break_pow)
            if enm["stagger"] == 0:
                enm["broken"] = True
                enm["shield"] = 0
                res["broke_now"] = True
                res["energy_delta"] += 1
                res["ore_delta"] += 1
                # Local target_dmg_base only -> zero cross-target AoE pollution!
                if has_cinnabar_pen:
                    target_dmg_base += 14
                    res["cinnabar_bonus_applied"] = True
                if has_hex_executioner:
                    target_dmg_base += 18
                    res["draw_delta"] += 1
                    res["executioner_bonus_applied"] = True

        if enm.get("broken"):
            mult *= 1.35

        is_crit = crit_chance > 0.0 and crit_roll < crit_chance
        if is_crit:
            mult *= 1.50
            res["is_crit"] = True

        res["final_mult"] = mult

        # 4) Execute hits outside reaction/stagger resolution
        for _hi in range(hits):
            if int(enm["hp"]) <= 0:
                break
            final_dmg = max(1, int(round(target_dmg_base * mult)))
            is_big = bool(is_crit or combo_triggered or enm.get("broken") or final_dmg >= 24)
            if damage_sink is not None:
                prev_shd, prev_hp = int(enm.get("shield", 0)), int(enm.get("hp", 0))
                damage_sink(final_dmg, elem, _hi, is_big)
                ab = max(0, prev_shd - int(enm.get("shield", 0)))
                loss = max(0, prev_hp - int(enm.get("hp", 0)))
            else:
                ab, loss = apply_damage_to_enemy(enm, final_dmg)
            res["hit_damages"].append(final_dmg)
            res["hit_absorbed"].append(ab)
            res["hit_hp_loss"].append(loss)
            if status_cmd == "KILL_MAXHP" and int(enm["hp"]) == 0:
                res["max_hp_delta"] += 6
                res["hero_heal_delta"] += 12

        if weapon_level >= 2 and is_first_strike and int(enm["hp"]) > 0:
            enm["burn_stacks"] = int(enm["burn_stacks"]) + 3
            res["first_strike_burn_added"] = 3

    res["killed"] = int(enm["hp"]) <= 0

    # 5) Apply elemental mark / FROST if enemy survived
    if int(enm["hp"]) > 0:
        mark_to_apply = elem if elem in _FIVE_ELEMENTS else None
        if status_cmd in {"MARK_WATER", "MARK_WATER_ALL", "FROST", "FROST_ALL"}:
            mark_to_apply = "WATER"
            if "FROST" not in enm["statuses"]:
                enm["statuses"].append("FROST")
        elif status_cmd in {"MARK_FIRE", "BURNING"}:
            mark_to_apply = "FIRE"
        elif status_cmd == "MARK_WOOD":
            mark_to_apply = "WOOD"
        elif status_cmd == "MARK_EARTH":
            mark_to_apply = "EARTH"
        if mark_to_apply and not combo_triggered:
            enm["statuses"] = [s for s in enm["statuses"] if s not in _FIVE_ELEMENTS]
            enm["statuses"].append(mark_to_apply)

    return res
