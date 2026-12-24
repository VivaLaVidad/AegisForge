"""Measure D2 and legacy combat policies using matching seeds."""
from pathlib import Path
import itertools
import json
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark import (
    EIGHT_BOT_POLICIES, run_single_eight_bot,
)
from apps.forge_backend.game_data.balance.six_policy_crn import wilson_ci_95
from apps.liaozhai_combat_kernel.resolver import resolve_card_on_target, apply_damage_to_enemy
from aegis_tools.rift_game.presentation import next_element


def order_gap():
    cards = [{"element": e, "damage": 8, "target": "SINGLE_ENEMY", "break_power": 1}
             for e in ("METAL", "WATER", "WOOD", "FIRE")]

    def score(seq):
        enemy = dict(hp=500, max_hp=500, shield=0, stagger=3, max_stagger=3,
                     weakness="FIRE", statuses=[], burn_stacks=0)
        prev = ""
        for card in seq:
            def sink(dmg, *_):
                apply_damage_to_enemy(enemy, dmg)
            resolve_card_on_target(card, enemy, combo_mult=1.2 if next_element(prev) == card["element"] else 1,
                                   temper_mult=1, base_dmg=8, weapon_level=0,
                                   is_first_strike=False, shift_weak_next=False, damage_sink=sink)
            prev = card["element"]
        return 500 - enemy["hp"]
    ordered = score(cards)
    others = [score(seq) for seq in itertools.permutations(cards) if tuple(cards) != seq]
    return round((ordered - statistics.mean(others)) / max(1, ordered), 4)


def main():
    out = {"channel": "phase15", "runs_per_policy": 30, "seed": 2026100,
           "order_gap": order_gap(), "policies": {}}
    for d2 in (False, True):
        rows = {}
        for policy in EIGHT_BOT_POLICIES:
            runs = [run_single_eight_bot(policy, "phase15", 2026100+i, i%3,
                    ("WOOD","FIRE","EARTH","METAL","WATER")[i%5] if policy == "element_specialist_bot" else None,
                    d2_balance=d2) for i in range(30)]
            wins = [r for r in runs if r.victory]
            dpt = [r.total_dmg_dealt / max(1,r.turns) for r in runs]
            rows[policy] = {
                "wins": len(wins), "win_rate": round(len(wins)/len(runs), 4),
                "wilson95": wilson_ci_95(len(wins),len(runs)),
                "cbr": round(sum(r.minimum_hp_ratio <= .35 for r in wins)/max(1,len(wins)),4),
                "winning_hp_ratio": round(statistics.mean(r.hero_hp_remaining/max(1,r.hero_max_hp) for r in wins),4) if wins else None,
                "ssr_proxy": round(max(dpt)/max(1,statistics.median(dpt)),4),
                "average_turns": round(statistics.mean(r.turns for r in runs),2),
            }
        out["d2" if d2 else "legacy"] = rows
    dest = ROOT / "artifacts/phase_d2/crn_comparison.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(dest)


if __name__ == "__main__":
    main()
