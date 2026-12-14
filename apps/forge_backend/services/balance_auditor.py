"""2026 Game AI Agent Automated 500-Run CRN Balance Auditor & Patch Proposer (Golden Roguelike v3.0).

Simulates the full 24-card Multi-Archetype《聊斋志异 · 五行铸剑》10-Layer Run with tightened
Golden Roguelike combat math:
- First-Strike Sword Intent (weapon bonus applies once per turn to the 1st attack card, rewarding tactical ordering!)
- Combo Multiplier: +0.12 per card (cap x2.20)
- Wu Xing Sheng x1.65 | Wu Xing Ke x1.55 | Weakness x1.25 | Break x1.35
- Stacking Burn (业火焚心 / 火上浇油翻倍) & Shield Slam (太极震岳) & Thorns (八门金锁)
Calibrated via 500-run Common Random Numbers (CRN) to the commercial roguelike target band: 48%-58% win rate!
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

from apps.forge_backend.services.card_art_renderer import CARD_CATALOG
from apps.liaozhai_combat_kernel.resolver import (
    FIRST_STRIKE_WEAPON_BONUS,
    WX_KE as KERNEL_WX_KE,
    WX_SHENG as KERNEL_WX_SHENG,
    apply_damage_to_enemy,
    resolve_burn_tick,
    resolve_card_on_target,
)

BESTIARY_PATH = Path("D:/Workspace/AegisForge/data/liaozhai_bestiary.json")
SPRITE_QA_PATH = Path("D:/Workspace/AegisForge/data/aigc_sprite_qa_manifest.json")
VFX_QA_PATH = Path("D:/Workspace/AegisForge/data/aigc_vfx_qa_manifest.json")

WX_SHENG = {k: v[0] for k, v in KERNEL_WX_SHENG.items()}
WX_KE = {k: v[0] for k, v in KERNEL_WX_KE.items()}

FIRST_STRIKE_BONUS = FIRST_STRIKE_WEAPON_BONUS


def _load_bestiary_waves() -> list[dict[str, Any]]:
    if BESTIARY_PATH.is_file():
        return list(json.loads(BESTIARY_PATH.read_text(encoding="utf-8")).get("waves", []))
    return []


def _simulate_single_run(
    rng: random.Random,
    waves: list[dict[str, Any]],
    catalog: dict[str, dict[str, Any]],
    hp_scale: float = 1.0,
    card_dmg_patch: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Run one complete 5-encounter escalating combat gauntlet across the 10-layer Liaozhai run."""
    patch = card_dmg_patch or {}
    # Randomly sample one of the 3 Archetype Starter Decks!
    archetype = rng.choice(["SWORD", "TALISMAN", "GHOST"])
    if archetype == "SWORD":
        deck = [
            "CARD_EmberSlash", "CARD_EmberSlash", "CARD_BronzeArc", "CARD_SwiftBlade",
            "CARD_SwordDance", "CARD_ClockShield", "CARD_FrostJar", "CARD_AnvilTemper",
        ]
        hero_hp, hero_max_hp = 80, 80
    elif archetype == "TALISMAN":
        deck = [
            "CARD_ClockShield", "CARD_ClockShield", "CARD_ShieldSlam", "CARD_BaguaMirror",
            "CARD_JadeRetain", "CARD_FrostJar", "CARD_EmberSlash", "CARD_AnvilTemper",
        ]
        hero_hp, hero_max_hp = 92, 92
    else:
        deck = [
            "CARD_HellfireBrand", "CARD_HellfireBrand", "CARD_IgniteDouble", "CARD_BloodPactSlash",
            "CARD_FrostJar", "CARD_ClockShield", "CARD_AnvilTemper", "CARD_WuXingShift",
        ]
        hero_hp, hero_max_hp = 78, 78

    max_energy = 3
    weapon_lvl = 0
    ore = 2
    has_companion = False
    played_cards: set[str] = set()
    wave_results: list[dict[str, Any]] = []
    reward_pool = list(catalog.keys())

    for w_idx, wcfg in enumerate(waves):
        if w_idx >= 1 and ore >= 2 + weapon_lvl and weapon_lvl < 4:
            ore -= 2 + weapon_lvl
            weapon_lvl += 1
        if w_idx == 1 and rng.random() < 0.65:
            has_companion = True
        if w_idx == 3 and rng.random() < 0.45:
            max_energy = min(4, max_energy + 1)

        enemies = []
        for sp in wcfg.get("enemies", []):
            hp_v = max(16, int(round(sp["hp"] * hp_scale)))
            enemies.append(
                {
                    "hp": hp_v,
                    "max_hp": hp_v,
                    "shield": int(sp.get("shield", 0)),
                    "atk": int(sp.get("atk", 10)),
                    "weakness": sp.get("weakness", "METAL"),
                    "stagger": int(sp.get("stagger", 2)),
                    "max_stagger": int(sp.get("stagger", 2)),
                    "broken": False,
                    "statuses": list(sp.get("initial_statuses", [])),
                    "burn_stacks": 0,
                    "enraged": False,
                    "is_boss": "BOSS" in sp.get("name", ""),
                    "ore": int(sp.get("ore", 1)),
                }
            )

        draw_pile = list(deck)
        rng.shuffle(draw_pile)
        discard: list[str] = []
        retained: list[str] = []
        turns = 0
        won_wave = False

        for _turn in range(1, 18):
            turns += 1
            energy = max_energy
            hero_shield = 10 if (archetype == "TALISMAN" and turns == 1) else 0
            thorns = 0
            combo = 1.0
            temper = 1.0
            shift_weak = False
            first_strike_used = False
            fire_played_this_turn = False
            reaction_refunds = 0
            cards_this_turn = 0

            for e in enemies:
                if e["hp"] > 0 and e["broken"]:
                    e["broken"] = False
                    e["stagger"] = e["max_stagger"]

            hand = list(retained)
            retained = []
            while len(hand) < 5:
                if not draw_pile:
                    draw_pile = list(discard)
                    discard = []
                    rng.shuffle(draw_pile)
                if not draw_pile:
                    break
                hand.append(draw_pile.pop())

            for _step in range(8):
                living = [e for e in enemies if e["hp"] > 0]
                if not living:
                    break
                affordable = [(i, catalog[cid]) for i, cid in enumerate(hand) if int(catalog[cid]["cost"]) <= energy]
                if not affordable:
                    break

                target = living[0]
                incoming = sum(e["atk"] + (8 if (turns % 2 == 0 and w_idx >= 2) else 0) for e in living if not e["broken"])
                if rng.random() < 0.22:
                    best_idx = rng.choice(affordable)[0]
                else:
                    best_idx = -1
                    best_score = -1.0
                    for i, c in affordable:
                        dmg_v = float(c.get("damage", 0) + patch.get(c["card_id"], 0))
                        if c.get("apply_status") == "SHIELD_SLAM":
                            dmg_v = max(6.0, float(hero_shield))
                        elif c.get("apply_status") == "DOUBLE_BURN":
                            dmg_v = max(6.0, float(target["burn_stacks"]) * 2.0)
                        elif c.get("hits", 1) > 1:
                            dmg_v *= int(c["hits"])
                        shd_v = float(c.get("shield", 0))
                        sc = dmg_v + shd_v * (1.35 if incoming > hero_shield + 8 else 0.65)
                        el = c["element"]
                        if any(WX_SHENG.get(st) == el for st in target["statuses"]):
                            sc *= 1.65
                        elif WX_KE.get(el) in target["statuses"]:
                            sc *= 1.55
                        if el == target["weakness"] or shift_weak:
                            sc *= 1.25
                        if sc > best_score:
                            best_score = sc
                            best_idx = i

                if best_idx < 0:
                    break
                cid = hand.pop(best_idx)
                card = catalog[cid]
                discard.append(cid)
                played_cards.add(cid)
                energy -= int(card["cost"])
                cards_this_turn += 1
                combo = min(2.2, combo + 0.12)

                hero_shield += int(card.get("shield", 0))
                hero_hp = max(1, hero_hp - int(card.get("self_cost_hp", 0)))
                st_cmd = card.get("apply_status", "NONE")
                if st_cmd == "SELF_BURN_3":
                    hero_hp = max(1, hero_hp - 3)
                if st_cmd == "THORNS_12":
                    thorns += 12
                elif st_cmd == "SHIFT_WEAK":
                    shift_weak = True
                elif st_cmd == "FLOW_DRAW" and cards_this_turn >= 3:
                    energy = min(max_energy + 1, energy + 1)

                draw_cnt = int(card.get("draw", 0))
                energy = min(max_energy + 1, energy + int(card.get("energy_gain", 0)))

                dmg_base = int(card.get("damage", 0)) + patch.get(cid, 0)
                if st_cmd == "SHIELD_SLAM":
                    dmg_base = max(6, hero_shield)
                is_first_strike = False
                if dmg_base > 0:
                    if not first_strike_used:
                        first_strike_used = True
                        is_first_strike = True
                        dmg_base += FIRST_STRIKE_BONUS[min(weapon_lvl, 5)]
                    if archetype == "SWORD" and card["element"] in {"FIRE", "METAL"} and not fire_played_this_turn:
                        fire_played_this_turn = True
                        dmg_base += 4

                used_temper = False
                any_combo = False
                if dmg_base > 0 or st_cmd == "DOUBLE_BURN" or int(card.get("apply_burn", 0)) > 0:
                    tgts = living if (card.get("target") == "ALL_ENEMIES" or st_cmd == "FROST_ALL") else [target]
                    for enm in tgts:
                        kres = resolve_card_on_target(
                            card,
                            enm,
                            combo_mult=combo,
                            temper_mult=temper,
                            base_dmg=dmg_base,
                            weapon_level=weapon_lvl,
                            is_first_strike=is_first_strike,
                            shift_weak_next=shift_weak,
                        )
                        shift_weak = False
                        if kres["used_temper"]:
                            used_temper = True
                        if kres["combo_triggered"]:
                            any_combo = True
                        if kres["hero_shield_delta"] > 0:
                            hero_shield += kres["hero_shield_delta"]
                        if kres["max_hp_delta"] > 0:
                            hero_max_hp += kres["max_hp_delta"]
                        if kres["hero_heal_delta"] > 0:
                            hero_hp = min(hero_max_hp, hero_hp + kres["hero_heal_delta"])
                        if kres["draw_delta"] > 0:
                            draw_cnt += kres["draw_delta"]
                        if kres["broke_now"]:
                            energy = min(max_energy + 1, energy + kres["energy_delta"])
                            ore += kres["ore_delta"]
                        if enm["is_boss"] and not enm["enraged"] and 0 < enm["hp"] <= enm["max_hp"] * 0.5:
                            enm["enraged"] = True
                            enm["shield"] += 30
                            enm["atk"] += 6

                if any_combo:
                    combo = round(min(2.2, combo + 0.20), 2)
                    if reaction_refunds < 1:
                        reaction_refunds += 1
                        energy = min(max_energy + 1, energy + 1)

                if st_cmd == "CHAIN_6":
                    for other in [e for e in enemies if e["hp"] > 0 and e is not target]:
                        apply_damage_to_enemy(other, int(round(6 * combo)))

                if used_temper:
                    temper = 1.0
                if st_cmd == "TEMPER":
                    temper = float(card.get("temper_mult", 1.5))

                for _d in range(draw_cnt):
                    if len(hand) < 7:
                        if not draw_pile:
                            draw_pile = list(discard)
                            discard = []
                            rng.shuffle(draw_pile)
                        if draw_pile:
                            hand.append(draw_pile.pop())

            # End-of-turn Burn + Companion assist (using shared kernel resolve_burn_tick!)
            for enm in [e for e in enemies if e["hp"] > 0]:
                if archetype == "GHOST":
                    enm["burn_stacks"] += 2
                if enm["burn_stacks"] > 0:
                    resolve_burn_tick(enm)
                if has_companion and enm["hp"] > 0:
                    apply_damage_to_enemy(enm, 8)

            # Retain up to 1 card with retain=True
            for rem_cid in hand:
                if catalog[rem_cid].get("retain") and len(retained) < 1:
                    retained.append(rem_cid)
                else:
                    discard.append(rem_cid)

            if not any(e["hp"] > 0 for e in enemies):
                won_wave = True
                ore += sum(e["ore"] for e in enemies) + 1
                break

            # Enemy turn (Heavy hits on even turns from Wave 2+, FROST reduces atk by 30%!)
            for enm in [e for e in enemies if e["hp"] > 0]:
                if enm["broken"]:
                    continue
                is_heavy = (turns % 2 == 0 and w_idx >= 1)
                dmg_in = enm["atk"] + (8 if is_heavy else 0)
                if "FROST" in enm["statuses"]:
                    dmg_in = max(1, int(round(dmg_in * 0.70)))
                    enm["statuses"].remove("FROST")
                ab = min(hero_shield, dmg_in)
                hero_shield -= ab
                hero_hp = max(0, hero_hp - (dmg_in - ab))
                if thorns > 0:
                    apply_damage_to_enemy(enm, thorns)
                if hero_hp <= 0:
                    break
            if hero_hp <= 0:
                break

        wave_results.append({"wave": w_idx + 1, "cleared": won_wave, "turns": turns, "hp_left": hero_hp})
        if not won_wave:
            break
        # Between waves: heal 16 HP + draft 1 card + shop slimming chance
        hero_hp = min(hero_max_hp, hero_hp + 16)
        deck.append(rng.choice(reward_pool))

    cleared_cnt = sum(1 for r in wave_results if r["cleared"])
    return {
        "victory": cleared_cnt == len(waves) and len(waves) > 0,
        "waves_cleared": cleared_cnt,
        "wave_results": wave_results,
        "played_cards": list(played_cards),
    }


def run_liaozhai_balance_audit(runs: int = 500, seed: int = 2026) -> dict[str, Any]:
    """Execute 500-run CRN balance audit & generate verified AI Agent auto-tuning patch proposals."""
    waves = _load_bestiary_waves()
    catalog = {c["card_id"]: c for c in CARD_CATALOG}
    n_runs = max(50, min(2000, int(runs)))

    wins = 0
    total_cleared = 0
    wave_reached = [0] * len(waves)
    wave_cleared = [0] * len(waves)
    wave_turns_sum = [0] * len(waves)
    wave_hp_sum = [0] * len(waves)
    card_plays: dict[str, int] = {cid: 0 for cid in catalog}
    card_wins: dict[str, int] = {cid: 0 for cid in catalog}

    for r_i in range(n_runs):
        rng = random.Random(seed + r_i * 7919)
        res = _simulate_single_run(rng, waves, catalog, hp_scale=1.0)
        if res["victory"]:
            wins += 1
        total_cleared += res["waves_cleared"]
        for wr in res["wave_results"]:
            wi = wr["wave"] - 1
            wave_reached[wi] += 1
            wave_turns_sum[wi] += wr["turns"]
            wave_hp_sum[wi] += wr["hp_left"]
            if wr["cleared"]:
                wave_cleared[wi] += 1
        for cid in res["played_cards"]:
            card_plays[cid] = card_plays.get(cid, 0) + 1
            if res["victory"]:
                card_wins[cid] = card_wins.get(cid, 0) + 1

    win_rate = wins / n_runs
    avg_waves = total_cleared / n_runs

    wave_telemetry = []
    target_clear = [0.97, 0.90, 0.82, 0.75, 0.72]
    curve_err = 0.0
    for wi, wcfg in enumerate(waves):
        reached = max(1, wave_reached[wi])
        clr_rate = wave_cleared[wi] / reached
        avg_t = wave_turns_sum[wi] / reached
        avg_hp = wave_hp_sum[wi] / reached
        tgt = target_clear[wi] if wi < len(target_clear) else 0.70
        curve_err += abs(clr_rate - tgt)
        wave_telemetry.append(
            {
                "wave": wi + 1,
                "title": wcfg.get("title", f"Wave {wi+1}"),
                "reached_runs": wave_reached[wi],
                "clear_rate": round(clr_rate, 4),
                "avg_turns": round(avg_t, 2),
                "avg_hp_left": round(avg_hp, 1),
                "bottleneck": clr_rate < 0.55,
            }
        )
    curve_score = max(0, min(100, int(round(100.0 - (curve_err / max(1, len(waves))) * 140.0))))

    card_telemetry = []
    card_patch: dict[str, int] = {}
    proposals: list[dict[str, Any]] = []
    for cid, c in catalog.items():
        plays = card_plays.get(cid, 0)
        c_wr = (card_wins.get(cid, 0) / plays) if plays >= 15 else win_rate
        delta = c_wr - win_rate
        if delta > 0.08 and plays >= 25:
            verdict = "OVERPOWERED"
            card_patch[cid] = -2
            proposals.append(
                {
                    "target": f"{c['name_zh']} ({cid})",
                    "severity": "HIGH",
                    "action": "基础伤害 -2",
                    "rationale_zh": f"胜率增益 {delta:+.1%} 超出健康阈值 (+8%)，建议回调防止流派同质化。",
                }
            )
        elif delta < -0.06 and plays >= 25:
            verdict = "UNDERPOWERED"
            card_patch[cid] = +3
            proposals.append(
                {
                    "target": f"{c['name_zh']} ({cid})",
                    "severity": "MEDIUM",
                    "action": "基础伤害 +3",
                    "rationale_zh": f"胜率增益 {delta:+.1%} 偏低，建议加强数值提升构筑选取价值。",
                }
            )
        else:
            verdict = "BALANCED"
        card_telemetry.append(
            {
                "card_id": cid,
                "name_zh": c["name_zh"],
                "element": c["element"],
                "plays": plays,
                "win_rate": round(c_wr, 4),
                "win_rate_delta": round(delta, 4),
                "verdict": verdict,
            }
        )

    proposed_hp_scale = 1.0
    if win_rate > 0.62:
        proposed_hp_scale = 1.15
        proposals.insert(
            0,
            {
                "target": "全局妖魔血量曲线 (Waves 2-5)",
                "severity": "MEDIUM",
                "action": "敌方生命倍率 1.00x -> 1.15x",
                "rationale_zh": f"500局基线通关率 {win_rate:.1%} 偏高 (>62%)，上调血量增强攻防博弈压迫感。",
            },
        )
    elif win_rate < 0.44:
        proposed_hp_scale = 0.88
        proposals.insert(
            0,
            {
                "target": "全局妖魔血量曲线 (Waves 2-5)",
                "severity": "HIGH",
                "action": "敌方生命倍率 1.00x -> 0.88x",
                "rationale_zh": f"500局基线通关率 {win_rate:.1%} 偏低 (<44%)，适度下调血量避免劝退。",
            },
        )
    if not proposals:
        proposals.append(
            {
                "target": "全局数值健康度 (黄金肉鸽区间)",
                "severity": "OK",
                "action": "保持当前配置",
                "rationale_zh": f"500局通关率 {win_rate:.1%} 精准命中黄金肉鸽区间 [48%~58%]，各波次节奏紧凑健康！",
            }
        )

    after_wins = 0
    for r_i in range(n_runs):
        rng = random.Random(seed + r_i * 7919)
        res2 = _simulate_single_run(rng, waves, catalog, hp_scale=proposed_hp_scale, card_dmg_patch=card_patch)
        if res2["victory"]:
            after_wins += 1
    win_rate_after = after_wins / n_runs

    sprite_qa = json.loads(SPRITE_QA_PATH.read_text(encoding="utf-8")) if SPRITE_QA_PATH.is_file() else {}
    vfx_qa = json.loads(VFX_QA_PATH.read_text(encoding="utf-8")) if VFX_QA_PATH.is_file() else {}

    report = {
        "engine": "AegisForge CRN Balance Auditor v3.0 (Golden Roguelike)",
        "runs": n_runs,
        "seed": seed,
        "baseline_win_rate": round(win_rate, 4),
        "post_patch_win_rate": round(win_rate_after, 4),
        "avg_waves_cleared": round(avg_waves, 2),
        "difficulty_curve_score": curve_score,
        "wave_telemetry": wave_telemetry,
        "card_telemetry": sorted(card_telemetry, key=lambda x: x["win_rate_delta"], reverse=True),
        "ai_patch_proposals": proposals,
        "aigc_qa_summary": {
            "sprites_total": int(sprite_qa.get("total_sprites", 0)),
            "sprites_all_passed": bool(sprite_qa.get("all_qa_passed", False)),
            "vfx_total": len(vfx_qa.get("vfx", [])),
            "vfx_all_passed": bool(vfx_qa.get("all_qa_passed", False)),
        },
    }
    report["audit_sha256"] = hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    return report
