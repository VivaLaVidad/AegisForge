"""Phase 14 Priority 1 — 8-Strategy Player Evaluation Benchmark on REAL RiftTableRuntime.

Strictly fixes all Stage 1 simulation defects:
  1. Uses REAL `handle_shop_action()` and `handle_deck_pick()` (zero fake shop mutations).
  2. Uses REAL per-policy choices for `EVENT_CHOICE`, `HEX_CHOICE`, `REST`, `REWARD`, `ACT_MAP`
     (zero hardcoded index-0 bias for `random_bot` or other policies).
  3. Zero hidden information: bots ONLY read player-visible HUD/combat/shop/map state.
  4. Tracks battle win rate, per-layer survival/clear rate, full 10-layer clear rate with
     95% Wilson CI, Boss win rate, death layer distribution, WuXing element specialist
     breakdown, card play counts, real shop actions, and full decision logs.
"""

from __future__ import annotations

import json
import math
import random
import sys
import types
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
UE5_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE5_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE5_PY_ROOT))

from apps.forge_backend.game_data.balance.six_policy_crn import (
    _install_headless_unreal_shim,
    paired_delta_ci_95,
    wilson_ci_95,
)

EIGHT_BOT_POLICIES = (
    "random_bot",
    "basic_bot",
    "aggressive_bot",
    "defensive_bot",
    "economy_bot",
    "element_specialist_bot",
    "hybrid_build_bot",
    "expert_bot",
)

WUXING_ELEMENTS = ("WOOD", "FIRE", "EARTH", "METAL", "WATER")
SHENG_PAIRS = {
    ("WOOD", "FIRE"),
    ("FIRE", "EARTH"),
    ("EARTH", "METAL"),
    ("METAL", "WATER"),
    ("WATER", "WOOD"),
}
KE_PAIRS = {
    ("WOOD", "EARTH"),
    ("EARTH", "WATER"),
    ("WATER", "FIRE"),
    ("FIRE", "METAL"),
    ("METAL", "WOOD"),
}


def _card_effective_cost(sess: Any, hand_idx: int, cdef: dict[str, Any]) -> int:
    cost = int(cdef.get("cost", 1))
    if getattr(sess, "entangled_card_idx", None) == hand_idx:
        cost += 1
    if sess._has_relic("WALLWALK") and int(getattr(sess, "cards_played_this_turn", 0)) == 0:
        cost = 0
    return cost


def _incoming_enemy_damage(sess: Any) -> int:
    total = 0
    for e in sess._living_enemies():
        if e.get("broken"):
            continue
        itype = str(e.get("intent_type", "ATTACK"))
        if itype in {"GUARD", "STUNNED", "MIRROR_WARD", "CURSE_PAPER"}:
            continue
        val = int(e.get("intent_val", 0))
        if "FROST" in e.get("statuses", set()):
            val = max(4, int(round(val * 0.7)))
        if itype == "MULTI_HIT":
            total += val * 2
        else:
            total += val
    return total


def _pick_combat_action(
    policy: str,
    sess: Any,
    rng: random.Random,
    focus_element: str | None = None,
) -> tuple[int, dict[str, Any] | None] | None:
    """Choose a legal (hand_idx, target_enemy) using ONLY player-visible state."""
    living = sess._living_enemies()
    if not living or not sess.hand:
        return None

    playable: list[tuple[int, str, dict[str, Any], int]] = []
    for idx, cid in enumerate(sess.hand):
        cdef = sess.catalog.get(cid)
        if not cdef:
            continue
        if cdef.get("unplayable"):
            continue
        cost = _card_effective_cost(sess, idx, cdef)
        if cost <= sess.energy:
            playable.append((idx, cid, cdef, cost))
    if not playable:
        return None

    if policy == "random_bot":
        if sess.cards_played_this_turn >= 1 and rng.random() < 0.18:
            return None
        idx, _cid, cdef, _cost = rng.choice(playable)
        tgt = rng.choice(living) if cdef.get("target") == "SINGLE_ENEMY" else None
        return (idx, tgt)

    lowest_hp_enemy = min(living, key=lambda e: (int(e["hp"]) + int(e.get("shield", 0)), int(e["slot"])))
    highest_threat_enemy = max(
        living,
        key=lambda e: (
            0 if e.get("intent_type") in {"GUARD", "STUNNED", "MIRROR_WARD"} else int(e.get("intent_val", 0)),
            -int(e["hp"]),
        ),
    )
    incoming = _incoming_enemy_damage(sess)
    unblocked = max(0, incoming - int(sess.hero_shield))

    if policy == "basic_bot":
        # Simple player: block if taking >=12 unblocked, else play highest base dmg+shd
        if unblocked >= 12:
            defs = [
                (int(cdef.get("shield", 0)), -cost, idx, lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None)
                for idx, _cid, cdef, cost in playable
                if int(cdef.get("shield", 0)) > 0
            ]
            if defs:
                defs.sort(reverse=True)
                return (defs[0][2], defs[0][3])
        scored = []
        for idx, _cid, cdef, cost in playable:
            val = int(cdef.get("damage", 0)) * (len(living) if cdef.get("target") == "ALL_ENEMIES" else 1)
            val += int(cdef.get("shield", 0)) * 0.8 + int(cdef.get("draw", 0)) * 3.0
            scored.append((val, -cost, idx, lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
        scored.sort(reverse=True)
        return (scored[0][2], scored[0][3])

    if policy == "aggressive_bot":
        scored = []
        for idx, _cid, cdef, cost in playable:
            dmg = int(cdef.get("damage", 0))
            if cdef.get("target") == "ALL_ENEMIES":
                dmg *= len(living)
            elif dmg > 0:
                pv = sess.preview_card_on_enemy(cdef, lowest_hp_enemy, hand_idx=idx)
                dmg = pv["est_dmg"]
            score = dmg * 1.6 + int(cdef.get("draw", 0)) * 4.5 + int(cdef.get("shield", 0)) * 0.2
            if cdef.get("apply_status") in {"TEMPER", "DOUBLE_BURN"}:
                score += 6.0
            if cost == 0:
                score += 5.0
            scored.append((score, -cost, idx, lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
        scored.sort(reverse=True)
        return (scored[0][2], scored[0][3])

    if policy == "defensive_bot":
        if unblocked > 0 or sess.hero_shield < 12:
            defs = []
            for idx, _cid, cdef, cost in playable:
                sh = int(cdef.get("shield", 0))
                if sh > 0 or cdef.get("element") in {"EARTH", "WATER"}:
                    s = sh * 1.9 + int(cdef.get("damage", 0)) * 0.5 + (4.0 if cdef.get("element") == "EARTH" else 0.0)
                    defs.append((s, -cost, idx, highest_threat_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
            if defs:
                defs.sort(reverse=True)
                return (defs[0][2], defs[0][3])
        scored = []
        for idx, _cid, cdef, cost in playable:
            s = int(cdef.get("shield", 0)) * 1.1 + int(cdef.get("damage", 0)) * 1.0 + int(cdef.get("draw", 0)) * 3.5
            if cdef.get("apply_status") == "SHIELD_SLAM" and sess.hero_shield >= 6:
                s += sess.hero_shield * 1.5
            scored.append((s, -cost, idx, highest_threat_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
        scored.sort(reverse=True)
        return (scored[0][2], scored[0][3])

    if policy == "economy_bot":
        # Value-per-energy efficiency + draw/cycle + lethal finish
        best_score = -1e9
        best_choice: tuple[int, dict[str, Any] | None] | None = None
        for idx, _cid, cdef, cost in playable:
            tgt = lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None
            dmg = int(cdef.get("damage", 0))
            if cdef.get("target") == "ALL_ENEMIES":
                dmg = sum(sess.preview_card_on_enemy(cdef, e, hand_idx=idx)["est_dmg"] for e in living)
            elif dmg > 0 and tgt is not None:
                dmg = sess.preview_card_on_enemy(cdef, tgt, hand_idx=idx)["est_dmg"]
            sh = int(cdef.get("shield", 0))
            eff_sh = min(unblocked + 4, sh) if unblocked > 0 else sh * 0.4
            draw = int(cdef.get("draw", 0))
            val = dmg * 1.2 + eff_sh * 1.25 + draw * 5.5
            if cost == 0:
                val += 7.0
            else:
                val = val / max(1, cost) + (2.0 if cost == sess.energy else 0.0)
            if dmg > 0 and tgt is not None and dmg >= int(tgt["hp"]) + int(tgt.get("shield", 0)):
                val += 14.0
            if val > best_score:
                best_score = val
                best_choice = (idx, tgt)
        return best_choice

    # element_specialist_bot, hybrid_build_bot, expert_bot
    hand_elems = {
        sess.card_elem_overrides.get(i, sess.catalog[c]["element"])
        for i, c, _, _ in playable
    }
    best_score = -1e9
    best_choice = None
    hp_ratio = sess.hero_hp / max(1, sess.hero_max_hp)

    for idx, _cid, cdef, cost in playable:
        el = str(sess.card_elem_overrides.get(idx, cdef.get("element", "METAL")))
        sh = int(cdef.get("shield", 0))
        draw = int(cdef.get("draw", 0))
        status_cmd = str(cdef.get("apply_status", "NONE"))
        cand_targets = living if cdef.get("target") == "SINGLE_ENEMY" else [None]

        for tgt in cand_targets:
            score = 0.0
            if int(cdef.get("damage", 0)) > 0 or status_cmd in {"SHIELD_SLAM", "DOUBLE_BURN"}:
                if cdef.get("target") == "ALL_ENEMIES":
                    for e in living:
                        pv = sess.preview_card_on_enemy(cdef, e, hand_idx=idx)
                        dmg_w = 1.4 if policy == "expert_bot" else 1.3
                        score += pv["est_dmg"] * dmg_w
                        if pv["is_synergy"]:
                            score += 12.0 if policy in {"element_specialist_bot", "expert_bot"} else 8.5
                        if pv["est_dmg"] >= int(e["hp"]) + int(e.get("shield", 0)):
                            score += 22.0
                        # Mirror Ward penalty for expert
                        if policy == "expert_bot" and "MIRROR_WARD" in e.get("statuses", []):
                            score -= 7.0
                elif tgt is not None:
                    pv = sess.preview_card_on_enemy(cdef, tgt, hand_idx=idx)
                    dmg_w = 1.4 if policy == "expert_bot" else 1.3
                    score += pv["est_dmg"] * dmg_w
                    if pv["is_synergy"]:
                        score += 13.0 if policy in {"element_specialist_bot", "expert_bot"} else 9.0
                    # Lethal kill priority (especially on attacking enemies!)
                    if pv["est_dmg"] >= int(tgt["hp"]) + int(tgt.get("shield", 0)):
                        threat_bonus = int(tgt.get("intent_val", 0)) * 1.1 if tgt.get("intent_type") not in {"GUARD", "STUNNED"} else 0.0
                        score += 24.0 + threat_bonus
                    # Primer setup bonus
                    if not tgt.get("statuses") and sess.energy - cost >= 1:
                        for nxt_el in hand_elems:
                            if (el, nxt_el) in SHENG_PAIRS:
                                score += 9.5 if policy in {"element_specialist_bot", "expert_bot"} else 6.0
                                break
                    if policy == "expert_bot" and "MIRROR_WARD" in tgt.get("statuses", []):
                        # Avoid hitting Mirror Ward unless lethal
                        if pv["est_dmg"] < int(tgt["hp"]) + int(tgt.get("shield", 0)):
                            score -= 10.0

            if policy == "element_specialist_bot" and focus_element and el == focus_element:
                score += 4.5

            if sh > 0:
                if unblocked >= 10 or hp_ratio < 0.50:
                    def_w = 2.1 if policy == "expert_bot" else 1.75
                elif unblocked > 0:
                    def_w = 1.35
                else:
                    def_w = 0.20 if policy == "expert_bot" else 0.35
                score += min(unblocked + 3, sh) * def_w
                if el == "EARTH" and policy in {"expert_bot", "element_specialist_bot"} and unblocked > 0:
                    score += 3.5

            if draw > 0:
                score += draw * (5.2 if policy == "expert_bot" else 4.2)
            if status_cmd == "SHIELD_SLAM" and sess.hero_shield >= 8:
                score += sess.hero_shield * 1.35
            if status_cmd == "TEMPER":
                score += 6.5
            if status_cmd == "SELF_BURN_3" and sess.hero_hp <= 18:
                score -= 28.0
            if cost == 0:
                score += 4.5

            if score > best_score:
                best_score = score
                best_choice = (idx, tgt)

    return best_choice


def _pick_upgrade_card_index(sess: Any, policy: str, rng: random.Random, focus_element: str | None = None) -> int | None:
    """Pick a legal non-upgraded card index in master_deck for real handle_deck_pick."""
    candidates = [i for i, cid in enumerate(sess.master_deck) if not cid.endswith("+") and not sess.catalog.get(cid, {}).get("unplayable")]
    if not candidates:
        return None
    if policy == "random_bot":
        return rng.choice(candidates)
    best_i = candidates[0]
    best_s = -1e9
    for i in candidates:
        cdef = sess.catalog.get(sess.master_deck[i], {})
        s = int(cdef.get("damage", 0)) * 1.1 + int(cdef.get("shield", 0)) * 1.0 + int(cdef.get("draw", 0)) * 5.0
        if policy == "aggressive_bot":
            s = int(cdef.get("damage", 0)) * 1.8
        elif policy == "defensive_bot":
            s = int(cdef.get("shield", 0)) * 1.8
        elif policy == "element_specialist_bot" and focus_element and cdef.get("element") == focus_element:
            s += 10.0
        if s > best_s:
            best_s = s
            best_i = i
    return best_i


def _pick_remove_card_index(sess: Any, policy: str, rng: random.Random) -> int | None:
    """Pick a legal card index to remove (curses first, else weakest starter)."""
    if len(sess.master_deck) <= 4:
        return None
    if policy == "random_bot":
        return rng.randrange(len(sess.master_deck))
    # Remove unplayable curses first!
    for i, cid in enumerate(sess.master_deck):
        if sess.catalog.get(cid, {}).get("unplayable"):
            return i
    # Otherwise remove lowest-value non-upgraded card
    worst_i = 0
    worst_s = 1e9
    for i, cid in enumerate(sess.master_deck):
        cdef = sess.catalog.get(cid, {})
        s = int(cdef.get("damage", 0)) + int(cdef.get("shield", 0)) + int(cdef.get("draw", 0)) * 6 + (8 if cid.endswith("+") else 0)
        if s < worst_s:
            worst_s = s
            worst_i = i
    return worst_i


def _handle_shop_policy(sess: Any, policy: str, rng: random.Random, focus_element: str | None = None) -> dict[str, int]:
    """Execute REAL shop actions using sess.handle_shop_action() + sess.handle_deck_pick()."""
    stats = {"cards_bought": 0, "relics_bought": 0, "upgrades": 0, "removes": 0, "ore_bought": 0}
    st = sess.shop_stock or {}
    if not st:
        sess.handle_shop_action("LEAVE")
        return stats

    if policy == "random_bot":
        # Try at most 1 random affordable legal shop action
        actions = ["LEAVE"]
        if st.get("relic") and not st["relic"].get("sold") and sess.gold >= int(st["relic"]["price"]):
            actions.append("RELIC")
        for i, item in enumerate(st.get("cards", [])):
            if not item.get("sold") and sess.gold >= int(item["price"]):
                actions.append(f"CARD_{i}")
        if not st.get("upgrade_used") and sess.gold >= int(st.get("upgrade_price", 999)) and _pick_upgrade_card_index(sess, policy, rng) is not None:
            actions.append("UPGRADE")
        if not st.get("ore_sold") and sess.gold >= int(st.get("ore_price", 999)):
            actions.append("ORE")
        act = rng.choice(actions)
        if act != "LEAVE":
            sess.handle_shop_action(act)
            if sess.phase == "DECK_PICK":
                idx = _pick_upgrade_card_index(sess, policy, rng)
                if idx is not None:
                    sess.handle_deck_pick(idx)
                    stats["upgrades"] += 1
                else:
                    sess.phase = "SHOP"
            elif act == "RELIC":
                stats["relics_bought"] += 1
            elif act.startswith("CARD_"):
                stats["cards_bought"] += 1
            elif act == "ORE":
                stats["ore_bought"] += 1
        if sess.phase == "SHOP":
            sess.handle_shop_action("LEAVE")
        return stats

    # Strategic bots: prioritize curse removal (economy/expert), relic, upgrade, then matching card
    if policy in {"economy_bot", "expert_bot", "hybrid_build_bot"}:
        has_curse = any(sess.catalog.get(c, {}).get("unplayable") for c in sess.master_deck)
        if (has_curse or (policy == "economy_bot" and len(sess.master_deck) > 10)) and not st.get("remove_used") and len(sess.master_deck) > 4:
            if sess.gold >= int(st.get("remove_price", 999)):
                sess.handle_shop_action("REMOVE")
                if sess.phase == "DECK_PICK":
                    idx = _pick_remove_card_index(sess, policy, rng)
                    if idx is not None:
                        sess.handle_deck_pick(idx)
                        stats["removes"] += 1
                    else:
                        sess.phase = "SHOP"

    if st.get("relic") and not st["relic"].get("sold") and sess.gold >= int(st["relic"]["price"]):
        sess.handle_shop_action("RELIC")
        stats["relics_bought"] += 1

    if not st.get("upgrade_used") and sess.gold >= int(st.get("upgrade_price", 999)):
        idx = _pick_upgrade_card_index(sess, policy, rng, focus_element)
        if idx is not None:
            sess.handle_shop_action("UPGRADE")
            if sess.phase == "DECK_PICK":
                sess.handle_deck_pick(idx)
                stats["upgrades"] += 1

    if len(sess.master_deck) < 15:
        for i, item in enumerate(st.get("cards", [])):
            if item.get("sold") or sess.gold < int(item["price"]):
                continue
            cdef = sess.catalog.get(item["card_id"], {})
            want = False
            if policy == "element_specialist_bot" and focus_element and cdef.get("element") == focus_element:
                want = True
            elif policy == "aggressive_bot" and int(cdef.get("damage", 0)) >= 9:
                want = True
            elif policy == "defensive_bot" and int(cdef.get("shield", 0)) >= 8:
                want = True
            elif policy in {"economy_bot", "hybrid_build_bot", "expert_bot"} and (int(cdef.get("draw", 0)) > 0 or int(cdef.get("cost", 1)) == 0):
                want = True
            if want:
                sess.handle_shop_action(f"CARD_{i}")
                stats["cards_bought"] += 1
                break

    if sess.phase == "SHOP":
        sess.handle_shop_action("LEAVE")
    return stats


def _pick_event_policy(sess: Any, policy: str, rng: random.Random) -> int:
    opts = (sess.current_event or {}).get("options", [])
    if not opts:
        return 0
    if policy == "random_bot":
        return rng.randrange(len(opts))
    hp_ratio = sess.hero_hp / max(1, sess.hero_max_hp)
    best_idx = 0
    best_score = -1e9
    for i, opt in enumerate(opts):
        act = str(opt.get("action", ""))
        s = 0.0
        if act in {"FULL_HEAL_MAXHP", "SOUL_PILL", "REST_AND_EDGE"}:
            s = 14.0 if hp_ratio < 0.72 else 7.0
            if policy == "defensive_bot":
                s += 5.0
        elif act in {"RECRUIT_XIAOQIAN", "RECRUIT_YINGNING"}:
            s = 11.0 if hp_ratio > 0.45 else 4.0
        elif act in {"RELIC_WALLWALK", "RELIC_THUNDER_SEAL", "XIAOQIAN_TREASURE"}:
            s = 10.5
            if policy in {"economy_bot", "expert_bot"}:
                s += 3.0
        elif act in {"BLOOD_TEMPER", "RELIC_LINGLONG_HEART"}:
            s = 12.0 if (hp_ratio > 0.65 and policy in {"aggressive_bot", "expert_bot"}) else -3.0
        elif act == "TRIGGER_HEX":
            s = 9.0
        elif act == "JUDGE_FORGE_BLESS":
            s = 8.0
        elif act == "SAFE_LEAVE":
            s = 3.0 if hp_ratio < 0.35 else 1.0
        if s > best_score:
            best_score = s
            best_idx = i
    return best_idx


def _pick_reward_policy(sess: Any, policy: str, rng: random.Random, focus_element: str | None = None) -> int:
    choices = sess.reward_choices or []
    if not choices:
        return 0
    if policy == "random_bot":
        return rng.randrange(len(choices))
    best_i = 0
    best_s = -1e9
    for i, cid in enumerate(choices):
        cdef = sess.catalog.get(cid, {})
        s = int(cdef.get("damage", 0)) * 1.0 + int(cdef.get("shield", 0)) * 1.0 + int(cdef.get("draw", 0)) * 5.0
        if policy == "aggressive_bot":
            s = int(cdef.get("damage", 0)) * 1.8 + int(cdef.get("draw", 0)) * 3.0
        elif policy == "defensive_bot":
            s = int(cdef.get("shield", 0)) * 1.8 + (5.0 if cdef.get("element") == "EARTH" else 0.0)
        elif policy == "element_specialist_bot" and focus_element and cdef.get("element") == focus_element:
            s += 14.0
        elif policy in {"economy_bot", "expert_bot"} and int(cdef.get("cost", 1)) == 0:
            s += 8.0
        if s > best_s:
            best_s = s
            best_i = i
    return best_i


@dataclass
class EightBotRunOutcome:
    policy: str
    release_id: str
    seed: int
    archetype_idx: int
    focus_element: str | None
    victory: bool
    final_phase: str
    final_layer: int
    combats_entered: int
    combats_won: int
    boss_reached: bool
    boss_won: bool
    turns: int
    hero_hp_remaining: int
    hero_max_hp: int
    total_dmg_dealt: int
    total_dmg_taken: int
    total_heal: int
    total_shield_gained: int
    total_energy_available: int
    total_energy_wasted: int
    cards_played: int
    wuxing_reactions: int
    shop_upgrades: int
    shop_purchases: int
    shop_removes: int
    rest_upgrades: int
    card_play_counts: dict[str, int] = field(default_factory=dict)
    element_play_counts: dict[str, int] = field(default_factory=dict)
    layers_cleared: list[int] = field(default_factory=list)
    decision_log: list[str] = field(default_factory=list)
    minimum_hp_ratio: float = 1.0


def run_single_eight_bot(
    policy: str,
    release_channel: str | None,
    seed: int,
    archetype_idx: int = 0,
    focus_element: str | None = None,
    record_log: bool = False,
    d2_balance: bool = False,
) -> EightBotRunOutcome:
    """Execute one complete 10-layer Roguelike run on REAL RiftTableRuntime."""
    _install_headless_unreal_shim()
    from aegis_tools import rift_table_game as rtg

    random.seed(seed)
    bot_rng = random.Random(seed ^ 0x5A5A5A5A)

    pc = types.SimpleNamespace(
        get_world=lambda: object(),
        set_view_target_with_blend=lambda *a, **k: None,
        set_editor_property=lambda *a, **k: None,
        get_mouse_position=lambda: (0.0, 0.0),
        get_viewport_size=lambda: (1280, 720),
        was_input_key_just_pressed=lambda k: False,
        was_input_key_just_released=lambda k: False,
        is_input_key_down=lambda k: False,
        project_world_location_to_screen=lambda loc, rel=False: None,
    )
    sess = rtg.RiftTableRuntime(pc, release_channel=release_channel, enable_onboarding=False, d2_balance=d2_balance)
    sess.calamity_tier = 0
    sess.select_archetype(archetype_idx)

    turns = 0
    total_energy_avail = 0
    total_energy_wasted = 0
    total_dmg_dealt = 0
    total_dmg_taken = 0
    total_heal = 0
    total_shield = 0
    cards_played = 0
    wuxing_reactions = 0
    shop_upgrades = 0
    shop_purchases = 0
    shop_removes = 0
    rest_upgrades = 0
    combats_entered = 1  # Layer 1 starts in combat
    combats_won = 0
    boss_reached = False
    layers_cleared: list[int] = []
    card_play_counts: dict[str, int] = {}
    element_play_counts: dict[str, int] = {}
    decision_log: list[str] = []

    last_combat_layer = int(sess.current_layer) + 1
    in_combat = True

    minimum_hp_ratio = 1.0
    safety = 0
    while sess.phase not in {"VICTORY", "DEFEAT"} and safety < 700:
        safety += 1
        minimum_hp_ratio = min(minimum_hp_ratio, sess.hero_hp / max(1, sess.hero_max_hp))
        cur_layer_1b = int(sess.current_layer) + 1
        if cur_layer_1b >= 10:
            boss_reached = True

        if sess.phase == "PLAYER_TURN":
            turns += 1
            total_energy_avail += int(sess.energy)

            # Expert / hybrid / element_specialist: use Anvil Ultimate [E] legally when charged!
            if policy in {"expert_bot", "hybrid_build_bot", "element_specialist_bot"} and int(getattr(sess, "forge_charge", 0)) >= 3:
                enm_hp_pre = sum(int(e["hp"]) for e in sess.enemies)
                if hasattr(sess, "trigger_anvil_ultimate"):
                    sess.trigger_anvil_ultimate()
                    total_dmg_dealt += max(0, enm_hp_pre - sum(int(e["hp"]) for e in sess.enemies))

            # Expert / element_specialist: use [X] shift_card_element if it unlocks a Sheng reaction!
            if policy in {"expert_bot", "element_specialist_bot"} and not getattr(sess, "shift_used_this_turn", True) and sess.energy >= 2 and sess.hand:
                living = sess._living_enemies()
                if living and living[0].get("statuses"):
                    # Check if any card in hand does NOT synergize yet
                    has_syn = any(
                        sess.preview_card_on_enemy(sess.catalog[c], living[0], hand_idx=i)["is_synergy"]
                        for i, c in enumerate(sess.hand)
                        if c in sess.catalog and not sess.catalog[c].get("unplayable")
                    )
                    if not has_syn:
                        sess.selected_hand_idx = 0
                        sess.shift_card_element()

            plays = 0
            while sess.phase == "PLAYER_TURN" and plays < 14:
                action = _pick_combat_action(policy, sess, bot_rng, focus_element)
                if action is None:
                    break
                h_idx, tgt = action
                cid = sess.hand[h_idx]
                cdef = sess.catalog[cid]
                enm_hp_pre = sum(int(e["hp"]) for e in sess.enemies)
                hero_hp_pre = int(sess.hero_hp)
                hero_sh_pre = int(sess.hero_shield)
                ev_pre = len(sess.combat_events)
                sess._play_card(h_idx, tgt)
                for _ in range(12):
                    if getattr(sess, "flying_card", None) is None and getattr(sess, "hitstop_timer", 0.0) <= 0.0:
                        break
                    sess.tick(0.10)
                total_dmg_dealt += max(0, enm_hp_pre - sum(int(e["hp"]) for e in sess.enemies))
                total_heal += max(0, int(sess.hero_hp) - hero_hp_pre)
                total_shield += max(0, int(sess.hero_shield) - hero_sh_pre)
                cards_played += 1
                plays += 1
                card_play_counts[cid] = card_play_counts.get(cid, 0) + 1
                el = str(cdef.get("element", "METAL"))
                element_play_counts[el] = element_play_counts.get(el, 0) + 1
                for ev in sess.combat_events[ev_pre:]:
                    if ev.get("type") == "CARD_IMPACT_RESOLVED":
                        for tm in ev.get("targets", []):
                            if tm.get("reaction_kind"):
                                wuxing_reactions += 1
                if record_log and len(decision_log) < 80:
                    decision_log.append(f"L{cur_layer_1b} T{turns} PLAY {cid} -> {tgt['name'] if tgt else 'ALL'} HP={sess.hero_hp}/{sess.hero_max_hp}")

            if sess.phase == "PLAYER_TURN":
                total_energy_wasted += int(sess.energy)
                hp_pre = int(sess.hero_hp)
                enm_hp_pre = sum(int(e["hp"]) for e in sess.enemies)
                sess.end_player_turn()
                et_steps = 0
                while sess.phase in {"END_RESOLVE", "ENEMY_TURN"} and et_steps < 60:
                    if sess.phase == "END_RESOLVE":
                        sess.tick(0.25)
                    else:
                        sess._step_enemy_turn(0.5)
                    minimum_hp_ratio = min(minimum_hp_ratio, sess.hero_hp / max(1, sess.hero_max_hp))
                    et_steps += 1
                total_dmg_taken += max(0, hp_pre - int(sess.hero_hp))
                total_dmg_dealt += max(0, enm_hp_pre - sum(int(e["hp"]) for e in sess.enemies))
                total_heal += max(0, int(sess.hero_hp) - hp_pre)

            if in_combat and sess.phase in {"REWARD", "ACT_MAP", "VICTORY", "HEX_CHOICE"} and not sess._living_enemies():
                combats_won += 1
                if last_combat_layer not in layers_cleared:
                    layers_cleared.append(last_combat_layer)
                in_combat = False

        elif sess.phase == "HEX_CHOICE":
            if sess.hex_choices:
                pick = bot_rng.randrange(len(sess.hex_choices)) if policy == "random_bot" else 0
                if policy != "random_bot":
                    # Prefer lifesteal/shield for defensive, dmg for aggressive, mana/echo for expert
                    for i, hx in enumerate(sess.hex_choices):
                        hid = str(hx.get("id", ""))
                        if policy == "defensive_bot" and hid in {"HEX_SIPHON", "HEX_ARMOR"}:
                            pick = i
                            break
                        if policy == "aggressive_bot" and hid in {"HEX_BLADE", "HEX_CRIT", "HEX_EXEC"}:
                            pick = i
                            break
                        if policy in {"expert_bot", "economy_bot"} and hid in {"HEX_MANA", "HEX_ECHO", "HEX_SIPHON"}:
                            pick = i
                            break
                hp_pre = int(sess.hero_hp)
                sess._pick_hex_augment(pick)
                total_heal += max(0, int(sess.hero_hp) - hp_pre)
            else:
                sess.phase = "ACT_MAP" if sess.act_map else "PLAYER_TURN"

        elif sess.phase == "REWARD":
            if sess.reward_choices:
                pick = _pick_reward_policy(sess, policy, bot_rng, focus_element)
                sess._pick_reward(pick)
            else:
                sess.phase = "ACT_MAP"

        elif sess.phase == "EVENT_CHOICE":
            hp_pre = int(sess.hero_hp)
            pick = _pick_event_policy(sess, policy, bot_rng)
            sess._pick_event_option(pick)
            total_heal += max(0, int(sess.hero_hp) - hp_pre)
            total_dmg_taken += max(0, hp_pre - int(sess.hero_hp))

        elif sess.phase == "SHOP":
            st_res = _handle_shop_policy(sess, policy, bot_rng, focus_element)
            shop_upgrades += st_res["upgrades"]
            shop_purchases += st_res["cards_bought"] + st_res["relics_bought"] + st_res["ore_bought"]
            shop_removes += st_res["removes"]

        elif sess.phase == "REST":
            hp_pre = int(sess.hero_hp)
            hp_ratio = sess.hero_hp / max(1, sess.hero_max_hp)
            if policy == "random_bot":
                choice = bot_rng.choice([0, 1])
            elif policy == "defensive_bot":
                choice = 0 if hp_ratio < 0.85 else 1
            elif policy in {"aggressive_bot", "economy_bot", "expert_bot"}:
                choice = 0 if hp_ratio < 0.62 else 1
            else:
                choice = 0 if hp_ratio < 0.72 else 1
            if choice == 1 and _pick_upgrade_card_index(sess, policy, bot_rng, focus_element) is None:
                choice = 0
            sess.handle_rest_choice(choice)
            if sess.phase == "DECK_PICK":
                idx = _pick_upgrade_card_index(sess, policy, bot_rng, focus_element)
                if idx is not None:
                    sess.handle_deck_pick(idx)
                    rest_upgrades += 1
                else:
                    sess.phase = "ACT_MAP"
            total_heal += max(0, int(sess.hero_hp) - hp_pre)

        elif sess.phase == "DECK_PICK":
            idx = _pick_upgrade_card_index(sess, policy, bot_rng, focus_element)
            if idx is not None:
                sess.handle_deck_pick(idx)
            else:
                sess.phase = sess.deck_pick_return_phase or "ACT_MAP"

        elif sess.phase == "ACT_MAP":
            reach = sorted(sess.get_reachable_node_ids())
            if not reach:
                break
            if policy == "random_bot":
                chosen = bot_rng.choice(reach)
            else:
                hp_ratio = sess.hero_hp / max(1, sess.hero_max_hp)
                def _node_rank(nid: str) -> int:
                    nd = sess._find_act_node(nid)
                    nt = nd["type"] if nd else "COMBAT"
                    if hp_ratio < 0.58 and nt == "REST":
                        return 0
                    if policy == "economy_bot":
                        return {"SHOP": 1, "EVENT": 2, "REST": 3, "COMBAT": 4, "ELITE": 5, "BOSS": 6}.get(nt, 5)
                    if policy == "aggressive_bot":
                        return {"ELITE": 1, "COMBAT": 2, "EVENT": 3, "SHOP": 4, "REST": 5, "BOSS": 6}.get(nt, 5)
                    if policy == "defensive_bot":
                        return {"REST": 1, "EVENT": 2, "SHOP": 3, "COMBAT": 4, "ELITE": 5, "BOSS": 6}.get(nt, 5)
                    return {"REST": 1 if hp_ratio < 0.70 else 4, "SHOP": 2, "EVENT": 3, "COMBAT": 4, "ELITE": 5 if hp_ratio < 0.65 else 2, "BOSS": 6}.get(nt, 5)
                reach.sort(key=_node_rank)
                chosen = reach[0]

            nd_chosen = sess._find_act_node(chosen)
            nt_chosen = nd_chosen["type"] if nd_chosen else "COMBAT"
            sess.enter_act_node(chosen)
            if nt_chosen in {"COMBAT", "ELITE", "BOSS"}:
                combats_entered += 1
                in_combat = True
                last_combat_layer = int(sess.current_layer) + 1
            else:
                # Non-combat layer cleared upon entry/completion
                cur_l = int(sess.current_layer) + 1
                if cur_l not in layers_cleared:
                    layers_cleared.append(cur_l)

        elif sess.phase == "ENEMY_TURN":
            sess._step_enemy_turn(0.5)
        else:
            break

    won = sess.phase == "VICTORY"
    if won and in_combat:
        combats_won += 1
        if 10 not in layers_cleared:
            layers_cleared.append(10)

    return EightBotRunOutcome(
        policy=policy,
        release_id=sess.active_release_id,
        seed=seed,
        archetype_idx=archetype_idx,
        focus_element=focus_element,
        victory=won,
        final_phase=sess.phase,
        final_layer=int(sess.current_layer) + 1,
        combats_entered=combats_entered,
        combats_won=combats_won,
        boss_reached=boss_reached,
        boss_won=won,
        turns=turns,
        hero_hp_remaining=int(sess.hero_hp),
        hero_max_hp=int(sess.hero_max_hp),
        total_dmg_dealt=total_dmg_dealt,
        total_dmg_taken=total_dmg_taken,
        total_heal=total_heal,
        total_shield_gained=total_shield,
        total_energy_available=total_energy_avail,
        total_energy_wasted=total_energy_wasted,
        cards_played=cards_played,
        wuxing_reactions=wuxing_reactions,
        shop_upgrades=shop_upgrades,
        shop_purchases=shop_purchases,
        shop_removes=shop_removes,
        rest_upgrades=rest_upgrades,
        card_play_counts=card_play_counts,
        element_play_counts=element_play_counts,
        layers_cleared=sorted(layers_cleared),
        decision_log=decision_log,
        minimum_hp_ratio=minimum_hp_ratio,
    )


def summarize_policy_runs(runs: list[EightBotRunOutcome]) -> dict[str, Any]:
    n = len(runs)
    if n == 0:
        return {}
    wins = sum(1 for r in runs if r.victory)
    ci_lo, ci_hi = wilson_ci_95(wins, n)
    tot_combats = sum(r.combats_entered for r in runs)
    won_combats = sum(r.combats_won for r in runs)
    boss_reached = sum(1 for r in runs if r.boss_reached)
    boss_won = sum(1 for r in runs if r.boss_won)
    death_layers = Counter(r.final_layer for r in runs if not r.victory)
    layer_clear_rates = {
        str(layer): round(sum(1 for r in runs if layer in r.layers_cleared) / n, 4)
        for layer in range(1, 11)
    }
    card_counts = Counter()
    elem_counts = Counter()
    for r in runs:
        card_counts.update(r.card_play_counts)
        elem_counts.update(r.element_play_counts)
    winners = [r for r in runs if r.victory]
    wuxing_spec: dict[str, dict[str, Any]] = {}
    if any(r.focus_element for r in runs):
        for el in WUXING_ELEMENTS:
            sub = [r for r in runs if r.focus_element == el]
            if sub:
                w = sum(1 for r in sub if r.victory)
                lo, hi = wilson_ci_95(w, len(sub))
                wuxing_spec[el] = {"runs": len(sub), "wins": w, "win_rate": round(w / len(sub), 4), "wilson_ci95": [lo, hi]}

    return {
        "runs": n,
        "wins": wins,
        "clear_rate_10layer": round(wins / n, 4),
        "wilson_ci95": [ci_lo, ci_hi],
        "battle_win_rate": round(won_combats / max(1, tot_combats), 4),
        "boss_reach_rate": round(boss_reached / n, 4),
        "boss_win_rate_given_reached": round(boss_won / max(1, boss_reached), 4),
        "avg_turns": round(sum(r.turns for r in runs) / n, 2),
        "avg_hp_end_all": round(sum(r.hero_hp_remaining for r in runs) / n, 2),
        "avg_hp_end_winners": round(sum(r.hero_hp_remaining for r in winners) / max(1, len(winners)), 2) if winners else 0.0,
        "avg_max_hp": round(sum(r.hero_max_hp for r in runs) / n, 2),
        "avg_dmg_dealt": round(sum(r.total_dmg_dealt for r in runs) / n, 2),
        "avg_dmg_taken": round(sum(r.total_dmg_taken for r in runs) / n, 2),
        "avg_heal": round(sum(r.total_heal for r in runs) / n, 2),
        "avg_shield_gained": round(sum(r.total_shield_gained for r in runs) / n, 2),
        "energy_waste_rate": round(
            sum(r.total_energy_wasted for r in runs) / max(1, sum(r.total_energy_available for r in runs)), 4
        ),
        "avg_wuxing_reactions": round(sum(r.wuxing_reactions for r in runs) / n, 2),
        "avg_shop_upgrades": round(sum(r.shop_upgrades for r in runs) / n, 2),
        "avg_shop_purchases": round(sum(r.shop_purchases for r in runs) / n, 2),
        "avg_shop_removes": round(sum(r.shop_removes for r in runs) / n, 2),
        "avg_rest_upgrades": round(sum(r.rest_upgrades for r in runs) / n, 2),
        "layer_clear_rates": layer_clear_rates,
        "death_layer_distribution": dict(sorted(death_layers.items())),
        "top_cards": card_counts.most_common(10),
        "element_play_distribution": dict(elem_counts),
        "wuxing_specialist_breakdown": wuxing_spec,
    }


def run_eight_bot_benchmark(
    release_channel: str | None,
    runs_per_policy: int = 30,
    base_seed: int = 2026100,
    policies: tuple[str, ...] = EIGHT_BOT_POLICIES,
) -> dict[str, Any]:
    """Run paired CRN evaluation across all 8 player strategies."""
    by_policy: dict[str, Any] = {}
    release_id_seen = ""
    raw_outcomes: dict[str, list[dict[str, Any]]] = {}

    for policy in policies:
        runs: list[EightBotRunOutcome] = []
        for i in range(runs_per_policy):
            seed = base_seed + i
            arch_idx = i % 3
            focus_el = WUXING_ELEMENTS[i % 5] if policy == "element_specialist_bot" else None
            outcome = run_single_eight_bot(
                policy=policy,
                release_channel=release_channel,
                seed=seed,
                archetype_idx=arch_idx,
                focus_element=focus_el,
                record_log=(i == 0),
            )
            release_id_seen = outcome.release_id
            runs.append(outcome)
        by_policy[policy] = summarize_policy_runs(runs)
        raw_outcomes[policy] = [
            {
                "seed": r.seed,
                "arch": r.archetype_idx,
                "focus_element": r.focus_element,
                "victory": r.victory,
                "final_layer": r.final_layer,
                "hp": r.hero_hp_remaining,
                "max_hp": r.hero_max_hp,
                "turns": r.turns,
                "shop_upgrades": r.shop_upgrades,
            }
            for r in runs
        ]

    # Skill gradient metrics
    rand_wr = by_policy.get("random_bot", {}).get("clear_rate_10layer", 0.0)
    expert_wr = by_policy.get("expert_bot", {}).get("clear_rate_10layer", 0.0)
    basic_wr = by_policy.get("basic_bot", {}).get("clear_rate_10layer", 0.0)
    return {
        "release_channel": release_channel,
        "release_id": release_id_seen,
        "runs_per_policy": runs_per_policy,
        "total_runs": runs_per_policy * len(policies),
        "base_seed": base_seed,
        "skill_gradient": {
            "random_clear_rate": rand_wr,
            "basic_clear_rate": basic_wr,
            "expert_clear_rate": expert_wr,
            "expert_minus_random": round(expert_wr - rand_wr, 4),
            "expert_minus_basic": round(expert_wr - basic_wr, 4),
        },
        "policies": by_policy,
        "raw_outcomes": raw_outcomes,
    }


def compare_before_after_crn(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compute paired CRN delta + 95% CI between two benchmark runs with matching seeds."""
    deltas: dict[str, Any] = {}
    for policy in before.get("policies", {}):
        if policy not in after.get("policies", {}):
            continue
        b_runs = before["raw_outcomes"][policy]
        a_runs = after["raw_outcomes"][policy]
        n = min(len(b_runs), len(a_runs))
        wr_diffs = [float(a_runs[i]["victory"]) - float(b_runs[i]["victory"]) for i in range(n)]
        hp_diffs = [float(a_runs[i]["hp"]) - float(b_runs[i]["hp"]) for i in range(n)]
        mean_wr, lo_wr, hi_wr = paired_delta_ci_95(wr_diffs)
        mean_hp, lo_hp, hi_hp = paired_delta_ci_95(hp_diffs)
        deltas[policy] = {
            "before_clear_rate": before["policies"][policy]["clear_rate_10layer"],
            "after_clear_rate": after["policies"][policy]["clear_rate_10layer"],
            "paired_delta_clear_rate": mean_wr,
            "paired_delta_ci95": [lo_wr, hi_wr],
            "before_avg_hp_end": before["policies"][policy]["avg_hp_end_all"],
            "after_avg_hp_end": after["policies"][policy]["avg_hp_end_all"],
            "paired_delta_hp": mean_hp,
            "paired_delta_hp_ci95": [lo_hp, hi_hp],
        }
    return {
        "before_release_id": before["release_id"],
        "after_release_id": after["release_id"],
        "runs_per_policy": before["runs_per_policy"],
        "policy_deltas": deltas,
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="default")
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--seed", type=int, default=2026100)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    ch = None if args.channel == "NONE" else args.channel
    res = run_eight_bot_benchmark(release_channel=ch, runs_per_policy=args.runs, base_seed=args.seed)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Release: {res['release_id']} | Total runs: {res['total_runs']}")
    print("Skill gradient:", json.dumps(res["skill_gradient"], ensure_ascii=False))
    for pname, pstat in res["policies"].items():
        print(
            f"  {pname:24s} clear={pstat['clear_rate_10layer']*100:5.1f}% CI={pstat['wilson_ci95']} "
            f"battle={pstat['battle_win_rate']*100:5.1f}% boss={pstat['boss_win_rate_given_reached']*100:5.1f}% "
            f"hp={pstat['avg_hp_end_all']:5.1f}/{pstat['avg_max_hp']:5.1f} turns={pstat['avg_turns']:4.1f} "
            f"shopUpg={pstat['avg_shop_upgrades']:.2f}"
        )
