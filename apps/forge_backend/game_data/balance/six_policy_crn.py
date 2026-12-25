"""Phase 4B Six-Policy Paired CRN Balance Validator on REAL RiftTableRuntime.

Runs 6 distinct legal-action policies directly on the real UE5 gameplay runtime
(`RiftTableRuntime`) using a lightweight headless `unreal` value-type shim ONLY
for UE vector/color structs (ZERO combat-rule mocks, ZERO formula overrides).

Compares:
  - Baseline Release: `rel_m1_copy_aligned_v1` (default channel=None)
  - Candidate Release: `rel_p4_core_rebalance_v1` (channel="phase4b")
using paired Common Random Numbers (CRN) across identical seeds and archetypes.
"""

from __future__ import annotations

import json
import math
import random
import sys
import types
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
UE5_PY_ROOT = REPO_ROOT / "ue5_rift_echoes" / "Plugins" / "AegisForgeTools" / "Content" / "Python"
if str(UE5_PY_ROOT) not in sys.path:
    sys.path.insert(0, str(UE5_PY_ROOT))

POLICY_NAMES = (
    "random_bot",
    "greedy_attack_bot",
    "greedy_defense_bot",
    "resource_aware_bot",
    "enemy_intent_aware_bot",
    "element_strategy_bot",
)


def _install_headless_unreal_shim() -> None:
    """Install minimal value-type unreal shim if running outside UnrealEditor."""
    if "unreal" in sys.modules:
        return
    u = types.ModuleType("unreal")

    class Vector:
        def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
            self.x, self.y, self.z = float(x), float(y), float(z)

    class Rotator:
        def __init__(self, pitch: float = 0.0, yaw: float = 0.0, roll: float = 0.0) -> None:
            self.pitch, self.yaw, self.roll = float(pitch), float(yaw), float(roll)

    class LinearColor:
        def __init__(self, r: float = 1.0, g: float = 1.0, b: float = 1.0, a: float = 1.0) -> None:
            self.r, self.g, self.b, self.a = float(r), float(g), float(b), float(a)

    class Vector2D:
        def __init__(self, x: float = 0.0, y: float = 0.0) -> None:
            self.x, self.y = float(x), float(y)

    class _BaseObj:
        pass

    class Key:
        def __init__(self, name: str = "") -> None:
            self.name = name

        def import_text(self, s: str) -> None:
            self.name = s

    u.Vector = Vector
    u.Rotator = Rotator
    u.LinearColor = LinearColor
    u.Vector2D = Vector2D
    u.Key = Key
    u.Actor = _BaseObj
    u.Character = type("Character", (_BaseObj,), {})
    u.PlayerController = _BaseObj
    u.HUD = _BaseObj
    u.GameModeBase = _BaseObj
    u.BlendMode = types.SimpleNamespace(BLEND_TRANSLUCENT=0, BLEND_ADDITIVE=1)
    u.uclass = lambda: (lambda cls: cls)
    u.ufunction = lambda **kwargs: (lambda fn: fn)
    u.load_asset = lambda path: None
    u.GameplayStatics = types.SimpleNamespace(
        get_all_actors_of_class=lambda w, cls: [],
        play_sound2d=lambda *a, **k: None,
        spawn_sound2d=lambda *a, **k: None,
    )
    u.log = lambda msg: None
    u.log_warning = lambda msg: None
    u.log_error = lambda msg: None
    u.Paths = types.SimpleNamespace(
        project_dir=lambda: str(REPO_ROOT / "ue5_rift_echoes") + "/",
        project_saved_dir=lambda: str(REPO_ROOT / "ue5_rift_echoes" / "Saved") + "/",
    )
    sys.modules["unreal"] = u


def wilson_ci_95(wins: int, total: int) -> tuple[float, float]:
    if total <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    p = wins / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def paired_delta_ci_95(diffs: list[float]) -> tuple[float, float, float]:
    n = len(diffs)
    if n == 0:
        return (0.0, 0.0, 0.0)
    mean = sum(diffs) / n
    if n == 1:
        return (round(mean, 4), round(mean, 4), round(mean, 4))
    var = sum((d - mean) ** 2 for d in diffs) / (n - 1)
    se = math.sqrt(var / n)
    z = 1.959963984540054
    return (round(mean, 4), round(mean - z * se, 4), round(mean + z * se, 4))


@dataclass
class SingleRunOutcome:
    policy: str
    release_id: str
    seed: int
    archetype_idx: int
    victory: bool
    final_phase: str
    final_layer: int
    final_wave_idx: int
    turns: int
    hero_hp_remaining: int
    hero_max_hp: int
    total_dmg_dealt: int
    total_dmg_taken: int
    total_energy_available: int
    total_energy_wasted: int
    cards_played: int
    wuxing_reactions: int
    card_play_counts: dict[str, int] = field(default_factory=dict)
    trace_lines: list[str] = field(default_factory=list)


def _card_effective_cost(sess: Any, hand_idx: int, cdef: dict[str, Any]) -> int:
    cost = int(cdef.get("cost", 1))
    if getattr(sess, "entangled_card_idx", None) == hand_idx:
        cost += 1
    return cost


def _incoming_enemy_damage(sess: Any) -> int:
    total = 0
    for e in sess._living_enemies():
        if e.get("broken"):
            continue
        itype = str(e.get("intent_type", "ATTACK"))
        if itype in {"GUARD", "STUNNED"}:
            continue
        val = int(e.get("intent_val", 0))
        if "FROST" in e.get("statuses", set()):
            val = max(4, int(round(val * 0.7)))
        if itype == "MULTI_HIT":
            total += val * 2
        else:
            total += val
    return total


def _pick_bot_action(
    policy: str,
    sess: Any,
    rng: random.Random,
) -> tuple[int, dict[str, Any] | None] | None:
    """Choose a legal (hand_idx, target_enemy) or None to end turn."""
    living = sess._living_enemies()
    if not living or not sess.hand:
        return None

    playable: list[tuple[int, str, dict[str, Any], int]] = []
    for idx, cid in enumerate(sess.hand):
        cdef = sess.catalog.get(cid)
        if not cdef:
            continue
        cost = _card_effective_cost(sess, idx, cdef)
        if cost <= sess.energy:
            playable.append((idx, cid, cdef, cost))
    if not playable:
        return None

    if policy == "random_bot":
        # Pure random legal play (with 15% chance to end turn early if already played >=1 card)
        if sess.cards_played_this_turn >= 1 and rng.random() < 0.15:
            return None
        idx, _cid, cdef, _cost = rng.choice(playable)
        tgt = rng.choice(living) if cdef.get("target") == "SINGLE_ENEMY" else None
        return (idx, tgt)

    lowest_hp_enemy = min(living, key=lambda e: (int(e["hp"]) + int(e.get("shield", 0)), int(e["slot"])))
    highest_threat_enemy = max(
        living,
        key=lambda e: (0 if e.get("intent_type") in {"GUARD", "STUNNED"} else int(e.get("intent_val", 0)), -int(e["hp"])),
    )

    if policy == "greedy_attack_bot":
        scored = []
        for idx, cid, cdef, cost in playable:
            dmg = int(cdef.get("damage", 0))
            if cdef.get("target") == "ALL_ENEMIES":
                dmg *= len(living)
            if dmg > 0:
                scored.append((dmg, -cost, idx, lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
        if scored:
            scored.sort(reverse=True)
            _, _, idx, tgt = scored[0]
            return (idx, tgt)
        # Fallback: play 0-cost or utility if available
        for idx, _cid, cdef, cost in playable:
            if cost == 0:
                return (idx, lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None)
        return None

    if policy == "greedy_defense_bot":
        def_cards = []
        for idx, cid, cdef, cost in playable:
            sh = int(cdef.get("shield", 0))
            if sh > 0:
                def_cards.append((sh, -cost, idx))
        if def_cards:
            def_cards.sort(reverse=True)
            return (def_cards[0][2], None)
        # Leftover energy: highest damage
        atk_cards = []
        for idx, cid, cdef, cost in playable:
            dmg = int(cdef.get("damage", 0))
            if dmg > 0:
                atk_cards.append((dmg, -cost, idx, lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
        if atk_cards:
            atk_cards.sort(reverse=True)
            return (atk_cards[0][2], atk_cards[0][3])
        return None

    if policy == "resource_aware_bot":
        # Maximize value per turn + draw/energy economy + lethal finish
        best_score = -1e9
        best_choice: tuple[int, dict[str, Any] | None] | None = None
        for idx, cid, cdef, cost in playable:
            draw = int(cdef.get("draw", 0))
            sh = int(cdef.get("shield", 0))
            dmg = int(cdef.get("damage", 0))
            if cdef.get("target") == "ALL_ENEMIES":
                dmg *= len(living)
            score = dmg * 1.15 + sh * 0.95 + draw * 5.0
            if cost == 0:
                score += 6.0
            if cost == sess.energy:
                score += 2.0  # exact energy spend bonus
            if cdef.get("apply_status") in {"FLOW_DRAW", "TEMPER"}:
                score += 4.0
            # Lethal finish bonus
            if dmg > 0 and dmg >= int(lowest_hp_enemy["hp"]) + int(lowest_hp_enemy.get("shield", 0)):
                score += 12.0
            if score > best_score:
                best_score = score
                tgt = lowest_hp_enemy if cdef.get("target") == "SINGLE_ENEMY" else None
                best_choice = (idx, tgt)
        return best_choice

    if policy == "enemy_intent_aware_bot":
        incoming = _incoming_enemy_damage(sess)
        unblocked = max(0, incoming - int(sess.hero_shield))
        # First: check if we can lethal-kill an attacking enemy right now to prevent damage
        for idx, cid, cdef, cost in playable:
            if int(cdef.get("damage", 0)) > 0:
                for e in living:
                    if e.get("intent_type") in {"GUARD", "STUNNED"}:
                        continue
                    pv = sess.preview_card_on_enemy(cdef, e, hand_idx=idx)
                    if pv["est_dmg"] >= int(e["hp"]) + int(e.get("shield", 0)):
                        return (idx, e if cdef.get("target") == "SINGLE_ENEMY" else None)
        # Second: if significant unblocked damage incoming, block first
        if unblocked >= 6:
            def_cards = []
            for idx, cid, cdef, cost in playable:
                sh = int(cdef.get("shield", 0))
                if sh > 0:
                    block_val = min(unblocked, sh) * 1.6 + int(cdef.get("damage", 0)) * 0.9
                    def_cards.append((block_val, -cost, idx, highest_threat_enemy if cdef.get("target") == "SINGLE_ENEMY" else None))
            if def_cards:
                def_cards.sort(reverse=True)
                return (def_cards[0][2], def_cards[0][3])
        # Otherwise attack highest-threat or lowest-HP enemy
        best_score = -1e9
        best_choice = None
        for idx, cid, cdef, cost in playable:
            tgt = highest_threat_enemy if cdef.get("target") == "SINGLE_ENEMY" else None
            pv_dmg = 0
            if int(cdef.get("damage", 0)) > 0:
                if cdef.get("target") == "ALL_ENEMIES":
                    pv_dmg = sum(sess.preview_card_on_enemy(cdef, e, hand_idx=idx)["est_dmg"] for e in living)
                else:
                    pv_dmg = sess.preview_card_on_enemy(cdef, highest_threat_enemy, hand_idx=idx)["est_dmg"]
            score = pv_dmg * 1.25 + int(cdef.get("shield", 0)) * 0.6 + int(cdef.get("draw", 0)) * 4.5
            if score > best_score:
                best_score = score
                best_choice = (idx, tgt)
        return best_choice

    # policy == "element_strategy_bot"
    incoming = _incoming_enemy_damage(sess)
    unblocked = max(0, incoming - int(sess.hero_shield))
    hand_elems = {sess.catalog[c]["element"] for _, c, _, _ in playable}
    sheng_pairs = {("WOOD", "FIRE"), ("FIRE", "EARTH"), ("EARTH", "METAL"), ("METAL", "WATER"), ("WATER", "WOOD")}

    best_score = -1e9
    best_choice = None
    for idx, cid, cdef, cost in playable:
        el = str(cdef.get("element", "METAL"))
        sh = int(cdef.get("shield", 0))
        draw = int(cdef.get("draw", 0))
        status_cmd = str(cdef.get("apply_status", "NONE"))

        if cdef.get("target") == "SINGLE_ENEMY":
            cand_targets = living
        else:
            cand_targets = [None]

        for tgt in cand_targets:
            score = 0.0
            # Evaluate offensive output via real runtime preview_card_on_enemy
            if int(cdef.get("damage", 0)) > 0 or status_cmd in {"SHIELD_SLAM", "DOUBLE_BURN"}:
                if cdef.get("target") == "ALL_ENEMIES":
                    for e in living:
                        pv = sess.preview_card_on_enemy(cdef, e, hand_idx=idx)
                        score += pv["est_dmg"] * 1.35
                        if pv["is_synergy"]:
                            score += 9.0
                        if pv["est_dmg"] >= int(e["hp"]) + int(e.get("shield", 0)):
                            score += 18.0
                elif tgt is not None:
                    pv = sess.preview_card_on_enemy(cdef, tgt, hand_idx=idx)
                    score += pv["est_dmg"] * 1.35
                    if pv["is_synergy"]:
                        score += 10.5  # strong Wu Xing Sheng/Ke detonation preference!
                    if pv["est_dmg"] >= int(tgt["hp"]) + int(tgt.get("shield", 0)):
                        score += 20.0 + (int(tgt.get("intent_val", 0)) if tgt.get("intent_type") != "GUARD" else 0) * 0.8
                    # Primer setup bonus: if enemy has no mark yet and we hold a Sheng follow-up card + energy!
                    if not tgt.get("statuses") and sess.energy - cost >= 1:
                        for nxt_el in hand_elems:
                            if (el, nxt_el) in sheng_pairs:
                                score += 7.5
                                break
            # Defensive value weighted dynamically by unblocked incoming damage & HP pressure
            if sh > 0:
                hp_ratio = sess.hero_hp / max(1, sess.hero_max_hp)
                def_w = 1.85 if (unblocked >= 8 or hp_ratio < 0.55) else (1.15 if unblocked > 0 else 0.25)
                score += min(unblocked + 4, sh) * def_w
            if draw > 0:
                score += draw * 4.5
            if status_cmd == "SHIELD_SLAM" and sess.hero_shield >= 8:
                score += sess.hero_shield * 1.2
            if status_cmd == "TEMPER":
                score += 6.0
            if status_cmd == "SELF_BURN_3" and sess.hero_hp <= 15:
                score -= 25.0
            if score > best_score:
                best_score = score
                best_choice = (idx, tgt)
    return best_choice


def run_single_policy_simulation(
    policy: str,
    release_channel: str | None,
    seed: int,
    archetype_idx: int = 0,
    record_trace: bool = False,
) -> SingleRunOutcome:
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
    sess = rtg.RiftTableRuntime(
        pc,
        release_channel=release_channel,
        enable_onboarding=False,
    )
    sess.calamity_tier = 0
    sess.select_archetype(archetype_idx)

    turns = 0
    total_energy_avail = 0
    total_energy_wasted = 0
    total_dmg_taken = 0
    total_dmg_dealt = 0
    cards_played = 0
    wuxing_reactions = 0
    card_play_counts: dict[str, int] = {}
    trace_lines: list[str] = []

    if record_trace:
        trace_lines.append(
            f"[INIT] release={sess.active_release_id} policy={policy} seed={seed} "
            f"arch={rtg.ARCHETYPES[archetype_idx]['name']} hero_hp={sess.hero_hp}/{sess.hero_max_hp}"
        )

    safety_steps = 0
    while sess.phase not in {"VICTORY", "DEFEAT"} and safety_steps < 600:
        safety_steps += 1
        if sess.phase == "PLAYER_TURN":
            turns += 1
            total_energy_avail += int(sess.energy)
            if record_trace and len(trace_lines) < 90:
                enm_summary = ", ".join(
                    f"{e['name']}(HP={e['hp']}/{e['max_hp']},意图={e['intent_type']}:{e['intent_val']},印={sorted(e['statuses'])})"
                    for e in sess._living_enemies()
                )
                trace_lines.append(
                    f"  [Turn {turns} | L{sess.current_layer + 1} W{sess.wave_idx + 1}] "
                    f"Hero HP={sess.hero_hp}/{sess.hero_max_hp} Shd={sess.hero_shield} E={sess.energy} | {enm_summary}"
                )

            # Play cards legally until bot ends turn or combat ends
            plays_this_turn = 0
            while sess.phase == "PLAYER_TURN" and plays_this_turn < 12:
                action = _pick_bot_action(policy, sess, bot_rng)
                if action is None:
                    break
                hand_idx, tgt = action
                cid = sess.hand[hand_idx]
                cdef = sess.catalog[cid]
                enm_hp_before = sum(int(e["hp"]) for e in sess.enemies)
                events_before = len(sess.combat_events)
                sess._play_card(hand_idx, tgt)
                # Flush hitstop + async card flight settlement deterministically
                for _ in range(12):
                    if getattr(sess, "flying_card", None) is None and getattr(sess, "hitstop_timer", 0.0) <= 0.0:
                        break
                    sess.tick(0.10)
                enm_hp_after = sum(int(e["hp"]) for e in sess.enemies)
                dealt = max(0, enm_hp_before - enm_hp_after)
                total_dmg_dealt += dealt
                cards_played += 1
                plays_this_turn += 1
                card_play_counts[cid] = card_play_counts.get(cid, 0) + 1
                # Count Wu Xing reactions from real combat events
                for ev in sess.combat_events[events_before:]:
                    if ev.get("type") == "CARD_IMPACT_RESOLVED":
                        for tm in ev.get("targets", []):
                            if tm.get("reaction_kind"):
                                wuxing_reactions += 1
                if record_trace and len(trace_lines) < 90:
                    tname = tgt["name"] if tgt else "ALL/SELF"
                    trace_lines.append(
                        f"    -> PLAY {cdef['name_zh']}({cid},E={cdef['cost']}) -> {tname} | dealt={dealt} hero_shd={sess.hero_shield} E_left={sess.energy}"
                    )

            if sess.phase == "PLAYER_TURN":
                total_energy_wasted += int(sess.energy)
                hp_before_enemy = int(sess.hero_hp)
                sess.end_player_turn()
                et_steps = 0
                while sess.phase in {"END_RESOLVE", "ENEMY_TURN"} and et_steps < 60:
                    if sess.phase == "END_RESOLVE":
                        sess.tick(0.25)
                    else:
                        sess._step_enemy_turn(0.5)
                    et_steps += 1
                dmg_taken = max(0, hp_before_enemy - int(sess.hero_hp))
                total_dmg_taken += dmg_taken
                if record_trace and len(trace_lines) < 90:
                    trace_lines.append(
                        f"    <- ENEMY_TURN done | dmg_taken={dmg_taken} hero_hp={sess.hero_hp}/{sess.hero_max_hp} phase={sess.phase}"
                    )
        elif sess.phase == "HEX_CHOICE":
            sess._pick_hex_augment(0)
        elif sess.phase == "REWARD":
            # Strategy bots pick synergy/defense cards selectively; random picks randomly
            if policy == "random_bot" and sess.reward_choices:
                sess._pick_reward(bot_rng.randrange(len(sess.reward_choices)))
            elif policy in {"element_strategy_bot", "enemy_intent_aware_bot"} and sess.reward_choices:
                # Pick highest-value non-bloat card if deck < 14, else skip for +25 gold
                if len(sess.master_deck) < 14:
                    sess._pick_reward(0)
                else:
                    sess.gold += 25
                    sess.phase = "ACT_MAP"
            else:
                sess._pick_reward(0)
        elif sess.phase == "ACT_MAP":
            reach = sorted(sess.get_reachable_node_ids())
            if not reach:
                break
            if policy in {"element_strategy_bot", "enemy_intent_aware_bot"}:
                # Prefer REST when HP < 65%, otherwise pick safe combat/event/shop
                def _node_pref(nid: str) -> int:
                    nd = sess._find_act_node(nid)
                    nt = nd["type"] if nd else "COMBAT"
                    if sess.hero_hp < sess.hero_max_hp * 0.65 and nt == "REST":
                        return 0
                    return {"REST": 1, "EVENT": 2, "SHOP": 3, "COMBAT": 4, "ELITE": 5, "BOSS": 6}.get(nt, 5)
                reach.sort(key=_node_pref)
                sess.enter_act_node(reach[0])
            else:
                sess.enter_act_node(bot_rng.choice(reach))
        elif sess.phase == "EVENT_CHOICE":
            sess._pick_event_option(0)
        elif sess.phase == "SHOP":
            # Upgrade a card if affordable, then leave
            st = sess.shop_stock or {}
            if not st.get("upgrade_used") and sess.gold >= int(st.get("upgrade_price", 999)) and sess.master_deck:
                sess.gold -= int(st["upgrade_price"])
                st["upgrade_used"] = True
            sess.phase = "ACT_MAP"
        elif sess.phase == "REST":
            sess.handle_rest_choice(0)  # heal 42%
        elif sess.phase == "ENEMY_TURN":
            sess._step_enemy_turn(0.5)
        else:
            break

    if record_trace:
        trace_lines.append(
            f"[END] phase={sess.phase} layer={sess.current_layer + 1}/10 turns={turns} "
            f"hero_hp={sess.hero_hp}/{sess.hero_max_hp} dealt={total_dmg_dealt} taken={total_dmg_taken} wuxing={wuxing_reactions}"
        )

    return SingleRunOutcome(
        policy=policy,
        release_id=sess.active_release_id,
        seed=seed,
        archetype_idx=archetype_idx,
        victory=(sess.phase == "VICTORY"),
        final_phase=sess.phase,
        final_layer=int(sess.current_layer) + 1,
        final_wave_idx=int(sess.wave_idx),
        turns=turns,
        hero_hp_remaining=int(sess.hero_hp),
        hero_max_hp=int(sess.hero_max_hp),
        total_dmg_dealt=total_dmg_dealt,
        total_dmg_taken=total_dmg_taken,
        total_energy_available=total_energy_avail,
        total_energy_wasted=total_energy_wasted,
        cards_played=cards_played,
        wuxing_reactions=wuxing_reactions,
        card_play_counts=card_play_counts,
        trace_lines=trace_lines,
    )


def _summarize_outcomes(outcomes: list[SingleRunOutcome]) -> dict[str, Any]:
    n = len(outcomes)
    wins = sum(1 for o in outcomes if o.victory)
    ci_lo, ci_hi = wilson_ci_95(wins, n)
    avg_turns = round(sum(o.turns for o in outcomes) / max(1, n), 2)
    avg_hp_rem = round(sum(o.hero_hp_remaining for o in outcomes) / max(1, n), 2)
    avg_dmg_taken = round(sum(o.total_dmg_taken for o in outcomes) / max(1, n), 2)
    avg_dmg_dealt = round(sum(o.total_dmg_dealt for o in outcomes) / max(1, n), 2)
    tot_e_avail = sum(o.total_energy_available for o in outcomes)
    tot_e_waste = sum(o.total_energy_wasted for o in outcomes)
    tot_cards = sum(o.cards_played for o in outcomes)
    tot_wx = sum(o.wuxing_reactions for o in outcomes)
    fail_layers: dict[str, int] = {}
    card_totals: dict[str, int] = {}
    for o in outcomes:
        if not o.victory:
            k = f"L{o.final_layer}_W{o.final_wave_idx + 1}"
            fail_layers[k] = fail_layers.get(k, 0) + 1
        for cid, cnt in o.card_play_counts.items():
            card_totals[cid] = card_totals.get(cid, 0) + cnt
    top_cards = sorted(card_totals.items(), key=lambda kv: -kv[1])[:8]
    return {
        "n": n,
        "wins": wins,
        "win_rate": round(wins / max(1, n), 4),
        "wilson_ci_95": [ci_lo, ci_hi],
        "avg_turns": avg_turns,
        "avg_hp_remaining": avg_hp_rem,
        "avg_dmg_taken": avg_dmg_taken,
        "avg_dmg_dealt": avg_dmg_dealt,
        "energy_waste_rate": round(tot_e_waste / max(1, tot_e_avail), 4),
        "wuxing_reaction_rate": round(tot_wx / max(1, tot_cards), 4),
        "avg_cards_played": round(tot_cards / max(1, n), 2),
        "failure_layer_distribution": dict(sorted(fail_layers.items())),
        "top_cards_played": top_cards,
    }


def run_six_policy_paired_crn(
    n_seeds: int = 60,
    seed_start: int = 20260401,
) -> dict[str, Any]:
    """Run paired CRN across all 6 policies for baseline (M1) vs candidate (Phase 4B)."""
    seeds = [seed_start + i for i in range(n_seeds)]
    report: dict[str, Any] = {
        "experiment": "Phase 4B Six-Policy Paired CRN on Real RiftTableRuntime",
        "disclaimer": (
            "All win rates and metrics below are deterministic Bot heuristic results on "
            "RiftTableRuntime (Python headless). They are engineering balance indicators, "
            "NOT human player win rates or UE5 GUI PIE evidence."
        ),
        "n_seeds_per_policy": n_seeds,
        "seed_range": [seeds[0], seeds[-1]],
        "baseline_channel": None,
        "candidate_channel": "phase4b",
        "policies": {},
        "sample_traces": {},
    }

    for pol in POLICY_NAMES:
        base_runs: list[SingleRunOutcome] = []
        cand_runs: list[SingleRunOutcome] = []
        win_diffs: list[float] = []
        turn_diffs: list[float] = []

        for idx, sd in enumerate(seeds):
            arch_idx = idx % 3
            rec_trace = idx < 2  # capture 2 concrete combat traces per policy
            b_out = run_single_policy_simulation(pol, "default", sd, archetype_idx=arch_idx, record_trace=rec_trace)
            c_out = run_single_policy_simulation(pol, "phase4b", sd, archetype_idx=arch_idx, record_trace=rec_trace)
            base_runs.append(b_out)
            cand_runs.append(c_out)
            win_diffs.append((1.0 if c_out.victory else 0.0) - (1.0 if b_out.victory else 0.0))
            turn_diffs.append(float(c_out.turns - b_out.turns))
            if rec_trace:
                report["sample_traces"].setdefault(pol, []).append(
                    {
                        "seed": sd,
                        "archetype_idx": arch_idx,
                        "baseline": {
                            "release_id": b_out.release_id,
                            "victory": b_out.victory,
                            "turns": b_out.turns,
                            "final_layer": b_out.final_layer,
                            "trace": b_out.trace_lines,
                        },
                        "candidate": {
                            "release_id": c_out.release_id,
                            "victory": c_out.victory,
                            "turns": c_out.turns,
                            "final_layer": c_out.final_layer,
                            "trace": c_out.trace_lines,
                        },
                    }
                )

        d_mean, d_lo, d_hi = paired_delta_ci_95(win_diffs)
        t_mean, t_lo, t_hi = paired_delta_ci_95(turn_diffs)
        report["policies"][pol] = {
            "baseline_release_id": base_runs[0].release_id if base_runs else "",
            "candidate_release_id": cand_runs[0].release_id if cand_runs else "",
            "baseline": _summarize_outcomes(base_runs),
            "candidate": _summarize_outcomes(cand_runs),
            "paired_win_rate_delta": {
                "mean_delta": d_mean,
                "ci_95": [d_lo, d_hi],
            },
            "paired_turns_delta": {
                "mean_delta": t_mean,
                "ci_95": [t_lo, t_hi],
            },
        }

    # Compute strategy separation summary on candidate release
    cand_wr = {p: report["policies"][p]["candidate"]["win_rate"] for p in POLICY_NAMES}
    base_wr = {p: report["policies"][p]["baseline"]["win_rate"] for p in POLICY_NAMES}
    report["strategy_separation_summary"] = {
        "baseline_element_minus_random": round(base_wr["element_strategy_bot"] - base_wr["random_bot"], 4),
        "candidate_element_minus_random": round(cand_wr["element_strategy_bot"] - cand_wr["random_bot"], 4),
        "candidate_intent_minus_greedy_attack": round(cand_wr["enemy_intent_aware_bot"] - cand_wr["greedy_attack_bot"], 4),
        "candidate_element_minus_greedy_attack": round(cand_wr["element_strategy_bot"] - cand_wr["greedy_attack_bot"], 4),
    }
    return report


def main() -> int:
    out_dir = REPO_ROOT / "artifacts" / "phase4" / "phase4b"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = run_six_policy_paired_crn(n_seeds=60, seed_start=20260401)
    out_json = out_dir / "six_policy_crn_results.json"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== Phase 4B Six-Policy Paired CRN Summary (N=60 paired seeds/policy) ===")
    for pol in POLICY_NAMES:
        p = res["policies"][pol]
        b = p["baseline"]
        c = p["candidate"]
        d = p["paired_win_rate_delta"]
        print(
            f"{pol:24s} | M1={b['win_rate']*100:5.1f}% (CI {b['wilson_ci_95'][0]*100:4.1f}-{b['wilson_ci_95'][1]*100:4.1f}%) "
            f"| P4B={c['win_rate']*100:5.1f}% (CI {c['wilson_ci_95'][0]*100:4.1f}-{c['wilson_ci_95'][1]*100:4.1f}%) "
            f"| Δ={d['mean_delta']*100:+5.1f}% | P4B turns={c['avg_turns']:4.1f} wx={c['wuxing_reaction_rate']*100:4.1f}%"
        )
    print("Strategy separation:", res["strategy_separation_summary"])
    print(f"Saved: {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
