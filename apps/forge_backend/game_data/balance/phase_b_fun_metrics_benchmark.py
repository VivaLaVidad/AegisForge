"""Phase B — Expanded 5-Element (n>=50/element) + 4 Human Fun Proxy Metrics Benchmark."""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.agents.phase_b_tier2_guardrails import compute_shannon_entropy_norm
from apps.forge_backend.game_data.balance.phase14_eight_bot_benchmark import (
    WUXING_ELEMENTS,
    run_single_eight_bot,
)
from apps.forge_backend.game_data.balance.six_policy_crn import wilson_ci_95
from apps.liaozhai_combat_kernel.resolver import resolve_card_on_target

OUT_DIR = REPO_ROOT / "artifacts" / "phase_b"


def compute_order_gap_sample(seed: int = 2026) -> float:
    """Counterfactual WuXing sequence sensitivity OrderGap using deterministic resolver.py.

    Fixes Phase B bug where `res.get('total_damage')` was read instead of `sum(res['hit_damages'])`
    and where `damage_sink=lambda ...` skipped actual damage application.
    """
    rng = random.Random(seed)
    seq_opt = [
        {"card_id": "CARD_AnvilTemper", "element": "WOOD", "damage": 5, "shield": 0, "apply_status": "TEMPER", "target": "SINGLE_ENEMY", "break_power": 1},
        {"card_id": "CARD_EmberSlash", "element": "FIRE", "damage": 7, "shield": 0, "apply_status": "MARK_FIRE", "target": "SINGLE_ENEMY", "break_power": 1},
        {"card_id": "CARD_ClockShield", "element": "EARTH", "damage": 4, "shield": 7, "apply_status": "NONE", "target": "SINGLE_ENEMY", "break_power": 1},
    ]

    def _eval_seq(seq: list[dict[str, Any]]) -> float:
        enm = {
            "name": "Dummy",
            "hp": 120,
            "max_hp": 120,
            "shield": 10,
            "stagger": 3,
            "max_stagger": 3,
            "statuses": [],
            "weakness": "FIRE",
            "burn_stacks": 0,
            "broken": False,
        }
        dmg_tot = 0.0
        combo_mult = 1.0
        temper_mult = 1.0
        for idx, c in enumerate(seq):
            res = resolve_card_on_target(
                c,
                enm,
                combo_mult=combo_mult,
                temper_mult=temper_mult,
                base_dmg=int(c["damage"]),
                weapon_level=1,
                is_first_strike=(idx == 0),
                shift_weak_next=False,
                has_cinnabar_pen=False,
                has_hex_executioner=False,
                crit_roll=0.99,
                crit_chance=0.0,
                damage_sink=None,
            )
            dmg_tot += float(sum(res.get("hit_damages", [])))
            dmg_tot += float(res.get("burn_added", 0)) * 0.8
            if res.get("used_temper"):
                temper_mult = 1.0
            if str(c.get("apply_status", "")) == "TEMPER":
                temper_mult = 1.5
            combo_mult = min(1.5, combo_mult + 0.06)
        return dmg_tot

    v_opt = _eval_seq(seq_opt)
    # Enumerate all non-optimal permutations deterministically
    import itertools
    perm_vals = []
    for perm in itertools.permutations(seq_opt):
        if list(perm) == seq_opt:
            continue
        perm_vals.append(_eval_seq(list(perm)))
    rng.shuffle(perm_vals)
    v_perm = sum(perm_vals) / max(1, len(perm_vals))
    return round(max(0.0, (v_opt - v_perm) / max(1.0, v_opt)), 4)


def run_fun_metrics_benchmark(
    release_channel: str = "phase15",
    samples_per_element: int = 50,
    expert_runs: int = 30,
    base_seed: int = 2026500,
) -> dict[str, Any]:
    elem_stats: dict[str, Any] = {}
    for el_idx, el in enumerate(WUXING_ELEMENTS):
        wins = 0
        for i in range(samples_per_element):
            out = run_single_eight_bot(
                policy="element_specialist_bot",
                release_channel=release_channel,
                seed=base_seed + el_idx * 1000 + i,
                archetype_idx=i % 3,
                focus_element=el,
            )
            if out.victory:
                wins += 1
        lo, hi = wilson_ci_95(wins, samples_per_element)
        elem_stats[el] = {
            "runs": samples_per_element,
            "wins": wins,
            "win_rate": round(wins / samples_per_element, 4),
            "wilson_ci95": [lo, hi],
        }

    # Expert runs for H_norm, CBR, SSR, Dead-Turn Rate
    exp_wins = 0
    clutch_wins = 0
    elem_counts = {e: 0 for e in WUXING_ELEMENTS}
    turn_dmgs: list[float] = []
    dead_turns = 0
    total_turns = 0

    for i in range(expert_runs):
        out = run_single_eight_bot(
            policy="expert_bot",
            release_channel=release_channel,
            seed=base_seed + 90000 + i,
            archetype_idx=i % 3,
        )
        for e, cnt in out.element_play_counts.items():
            if e in elem_counts:
                elem_counts[e] += cnt
        avg_t_dmg = out.total_dmg_dealt / max(1, out.turns)
        turn_dmgs.append(avg_t_dmg)
        total_turns += out.turns
        if out.total_energy_wasted > out.total_energy_available * 0.5:
            dead_turns += 1
        if out.victory:
            exp_wins += 1
            if (out.hero_hp_remaining / max(1, out.hero_max_hp)) <= 0.35:
                clutch_wins += 1

    h_norm = compute_shannon_entropy_norm(elem_counts)
    cbr = round(clutch_wins / max(1, exp_wins), 4)
    if turn_dmgs:
        s_dmgs = sorted(turn_dmgs)
        med_d = max(1.0, float(s_dmgs[len(s_dmgs) // 2]))
        ssr = round(max(turn_dmgs) / med_d, 4)
    else:
        ssr = 1.0
    order_gap = compute_order_gap_sample(base_seed)
    dead_turn_rate = round(dead_turns / max(1, expert_runs), 4)

    summary = {
        "release_channel": release_channel,
        "samples_per_element": samples_per_element,
        "expert_runs": expert_runs,
        "wuxing_5_element_stats": elem_stats,
        "fun_proxy_metrics": {
            "H_norm_shannon_entropy": h_norm,
            "CBR_clutch_comeback_rate": cbr,
            "OrderGap_wuxing_sequence": order_gap,
            "SSR_synergy_spike_ratio": ssr,
            "dead_turn_rate": dead_turn_rate,
        },
        "expert_clear_rate": round(exp_wins / max(1, expert_runs), 4),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "fun_metrics_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = [
        f"# Phase B Fun Metrics & 5-Element Benchmark (`channel={release_channel}`, `n={samples_per_element}/element`)",
        "",
        "## 一、五大五行专精胜率与 95% Wilson CI",
        "| 五行 | 样本数 | 胜场 | 胜率 | 95% Wilson CI |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for el, st in elem_stats.items():
        md.append(f"| {el} | {st['runs']} | {st['wins']} | {st['win_rate']*100:.1f}% | {st['wilson_ci95']} |")
    md.extend([
        "",
        "## 二、4 项“好玩度”代理指标",
        f"- **归一化五行流派熵 $H_{{norm}}$**：`{h_norm}`（目标 `[0.72, 0.90]`）",
        f"- **丝血翻盘率 $CBR$**：`{cbr}`（目标 `[0.25, 0.55]`）",
        f"- **五行牌序敏感度 $OrderGap$**：`{order_gap}`（目标 `>= 0.18`）",
        f"- **爆发峰值比 $SSR$**：`{ssr}`（目标 `[2.0, 3.8]`），死水回合率：`{dead_turn_rate*100:.1f}%`",
    ])
    (OUT_DIR / "fun_metrics_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="phase15")
    ap.add_argument("--samples-per-element", type=int, default=50)
    ap.add_argument("--expert-runs", type=int, default=30)
    args = ap.parse_args()
    res = run_fun_metrics_benchmark(args.channel, args.samples_per_element, args.expert_runs)
    print(json.dumps(res, ensure_ascii=False, indent=2))
