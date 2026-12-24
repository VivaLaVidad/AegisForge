"""Phase C / D5 — OpenEvolve-Style Multi-Objective Pareto Heuristic Evolution Sandbox.

Absorbs core engineering patterns from `algorithmicsuperintelligence/openevolve`:
  1. Explicit `# EVOLVE-BLOCK-START` / `# EVOLVE-BLOCK-END` localized block evolution + unified diff audit.
  2. Multi-objective Pareto Archive (non-dominated frontier across Damage, Sword-Forge Synergy,
     OrderGap, and Synergy Spike Ratio `SSR` with explicit anti-SSR-regression penalty).
  3. 1-round AST/runtime Reflexion auto-repair when an LLM candidate fails deterministic validation.

Security:
  - Strict AST whitelist validator blocks `import`, `exec`, `eval`, `open`, dunder attrs, and `while`.
  - Runs strictly in an isolated namespace on deterministic `resolver.py` + `sword_forge.py`.
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import difflib
import hashlib
import json
import os
import re
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.liaozhai_combat_kernel.resolver import resolve_card_on_target
from apps.liaozhai_combat_kernel.sword_forge import SwordForgeState

OUT_DIR = REPO_ROOT / "artifacts" / "phase_c"

EVOLVE_START_MARKER = "# EVOLVE-BLOCK-START"
EVOLVE_END_MARKER = "# EVOLVE-BLOCK-END"

BASELINE_SOURCE = '''def score_card_play(state, card, history):
    # EVOLVE-BLOCK-START
    dmg = float(card.get("damage", 0))
    shd = float(card.get("shield", 0))
    burn = float(card.get("apply_burn", 0))
    cost = max(0.5, float(card.get("cost", 1)))
    return (dmg * 1.2 + shd * 0.8 + burn * 0.5) / cost
    # EVOLVE-BLOCK-END
'''

MOCK_CANDIDATE_GEN1 = '''def score_card_play(state, card, history):
    # EVOLVE-BLOCK-START
    dmg = float(card.get("damage", 0))
    shd = float(card.get("shield", 0))
    burn = float(card.get("apply_burn", 0))
    elem = str(card.get("element", ""))
    mark = str(state.get("enemy_mark", ""))
    status = str(card.get("apply_status", ""))
    locked_req = str(state.get("locked_counter", ""))
    score = dmg * 1.0 + shd * 0.65 + burn * 1.15
    if locked_req and elem == locked_req:
        score += 30.0
    if status == "TEMPER" and not state.get("temper_active", False):
        score += 22.0
    if mark == "WOOD" and elem == "FIRE":
        score += 28.0
    elif mark == "FIRE" and elem == "EARTH":
        score += 15.0
    elif mark == "EARTH" and elem == "METAL":
        score += 20.0
    if elem == "WOOD" and not mark and state.get("energy", 0) >= 2:
        score += 16.0
    if state.get("temper_active", False) and dmg >= 7.0:
        score += 24.0
    return score / max(0.5, float(card.get("cost", 1)))
    # EVOLVE-BLOCK-END
'''

ALLOWED_CALL_NAMES = {"float", "int", "max", "min", "abs", "len", "str", "bool", "sum"}
FORBIDDEN_NODES = (ast.Import, ast.ImportFrom, ast.While, ast.Global, ast.Nonlocal, ast.Lambda, ast.ClassDef)
ALLOWED_NODES = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign,
    ast.AugAssign, ast.If, ast.IfExp, ast.BinOp, ast.UnaryOp, ast.BoolOp,
    ast.Compare, ast.Call, ast.Attribute, ast.Name, ast.Constant, ast.Load,
    ast.Store, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq,
    ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot,
    ast.List, ast.Tuple, ast.Dict, ast.ListComp, ast.comprehension, ast.Subscript,
)
ELEMENT_CYCLE = ("METAL", "WATER", "WOOD", "FIRE", "EARTH")
PARETO_OBJECTIVES = ("total_damage_score", "sword_forge_score", "order_gap", "ssr")


def _d2_combo(previous: str, element: str) -> float:
    return 1.2 if previous in ELEMENT_CYCLE and ELEMENT_CYCLE[(ELEMENT_CYCLE.index(previous) + 1) % 5] == element else 1.0


def load_dotenv_if_present() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def extract_evolve_block(code: str) -> str:
    """Extract code strictly inside `# EVOLVE-BLOCK-START` .. `# EVOLVE-BLOCK-END` (falls back to function body)."""
    lines = code.splitlines()
    start_i = next((i for i, ln in enumerate(lines) if EVOLVE_START_MARKER in ln), -1)
    end_i = next((i for i, ln in enumerate(lines) if EVOLVE_END_MARKER in ln), -1)
    if 0 <= start_i < end_i:
        return "\n".join(lines[start_i + 1 : end_i]).rstrip() + "\n"
    body = [ln for ln in lines if not ln.lstrip().startswith("def score_card_play")]
    return "\n".join(body).rstrip() + "\n"


def ensure_evolve_markers(code: str) -> str:
    """Normalize valid `score_card_play` code so its body is wrapped with EVOLVE-BLOCK markers."""
    if EVOLVE_START_MARKER in code and EVOLVE_END_MARKER in code:
        return code.rstrip() + "\n"
    lines = code.rstrip().splitlines()
    if not lines:
        return code
    head = lines[0]
    body = lines[1:]
    if not head.lstrip().startswith("def score_card_play"):
        return code
    return "\n".join([head, f"    {EVOLVE_START_MARKER}", *body, f"    {EVOLVE_END_MARKER}"]) + "\n"


def validate_ast_safety(code: str) -> tuple[bool, str]:
    """Strict AST security whitelist for LLM-evolved heuristic code."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"SYNTAX_ERROR: {exc.msg}"

    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(tree.body) != 1 or len(funcs) != 1 or funcs[0].name != "score_card_play":
        return False, "MUST_DEFINE_SINGLE_FUNCTION_score_card_play"
    args = funcs[0].args
    if (
        funcs[0].decorator_list or funcs[0].returns or args.defaults or args.kw_defaults
        or args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs
        or [a.arg for a in args.args] != ["state", "card", "history"]
        or any(a.annotation for a in args.args)
    ):
        return False, "FORBIDDEN_FUNCTION_METADATA"
    if len(code) > 12000:
        return False, "CODE_TOO_LARGE"

    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            return False, f"FORBIDDEN_NODE: {type(node).__name__}"
        if isinstance(node, FORBIDDEN_NODES):
            return False, f"FORBIDDEN_NODE: {type(node).__name__}"
        if isinstance(node, ast.comprehension) and (
            not isinstance(node.iter, ast.Name)
            or node.iter.id != "history" or node.ifs or node.is_async
            or not isinstance(node.target, ast.Name)
        ):
            return False, "FORBIDDEN_COMPREHENSION"
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                return False, f"FORBIDDEN_DUNDER_ATTR: {node.attr}"
            if node.attr not in {"get", "lower", "upper"}:
                return False, f"FORBIDDEN_ATTR: {node.attr}"
        if isinstance(node, ast.Call):
            if node.keywords or not isinstance(node.func, (ast.Name, ast.Attribute)):
                return False, "FORBIDDEN_CALL"
            if isinstance(node.func, ast.Name) and node.func.id not in ALLOWED_CALL_NAMES:
                return False, f"FORBIDDEN_CALL: {node.func.id}"
    return True, "OK"


def _build_eval_scenarios() -> list[dict[str, Any]]:
    return [
        {
            "name": "wood_fire_burst",
            "energy": 3,
            "sword_slots": {"BLADE": "FIRE", "GUARD": "METAL", "SPINE": "WOOD", "TASSEL": "EARTH"},
            "locked_slot": None,
            "enemy": {"name": "画皮恶鬼", "hp": 120, "max_hp": 120, "shield": 10, "stagger": 3, "max_stagger": 3, "statuses": [], "weakness": "FIRE", "burn_stacks": 0, "broken": False},
            "hand": [
                {"card_id": "CARD_AnvilTemper", "element": "WOOD", "cost": 1, "damage": 5, "shield": 0, "apply_burn": 0, "apply_status": "TEMPER", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_EmberSlash", "element": "FIRE", "cost": 1, "damage": 7, "shield": 0, "apply_burn": 3, "apply_status": "MARK_FIRE", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_ClockShield", "element": "EARTH", "cost": 1, "damage": 4, "shield": 7, "apply_burn": 0, "apply_status": "NONE", "target": "SINGLE_ENEMY", "break_power": 1},
            ],
        },
        {
            "name": "metal_break_window",
            "energy": 3,
            "sword_slots": {"BLADE": "METAL", "GUARD": "WATER", "SPINE": "EARTH", "TASSEL": "METAL"},
            "locked_slot": None,
            "enemy": {"name": "镜妖·照妖镜", "hp": 110, "max_hp": 110, "shield": 18, "stagger": 2, "max_stagger": 2, "statuses": ["EARTH"], "weakness": "METAL", "burn_stacks": 0, "broken": False},
            "hand": [
                {"card_id": "CARD_BronzeArc", "element": "METAL", "cost": 1, "damage": 6, "shield": 0, "apply_burn": 0, "apply_status": "NONE", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_FrostJar", "element": "WATER", "cost": 1, "damage": 4, "shield": 4, "apply_burn": 0, "apply_status": "FROST", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_LavaBurst", "element": "FIRE", "cost": 1, "damage": 9, "shield": 0, "apply_burn": 2, "apply_status": "MARK_FIRE", "target": "SINGLE_ENEMY", "break_power": 1},
            ],
        },
        {
            "name": "fire_burn_amplify",
            "energy": 3,
            "sword_slots": {"BLADE": "FIRE", "GUARD": "FIRE", "SPINE": "FIRE", "TASSEL": "WOOD"},
            "locked_slot": None,
            "enemy": {"name": "黑山老妖 [BOSS]", "hp": 220, "max_hp": 220, "shield": 12, "stagger": 4, "max_stagger": 4, "statuses": ["WOOD"], "weakness": "FIRE", "burn_stacks": 4, "broken": False},
            "hand": [
                {"card_id": "CARD_HellfireBrand", "element": "FIRE", "cost": 1, "damage": 4, "shield": 0, "apply_burn": 5, "apply_status": "MARK_FIRE", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_SwiftBlade", "element": "METAL", "cost": 0, "damage": 4, "shield": 0, "apply_burn": 0, "apply_status": "NONE", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_AnvilTemper", "element": "WOOD", "cost": 1, "damage": 5, "shield": 0, "apply_burn": 0, "apply_status": "TEMPER", "target": "SINGLE_ENEMY", "break_power": 1},
            ],
        },
        {
            "name": "sword_forge_boss_lock",
            "energy": 3,
            "sword_slots": {"BLADE": "FIRE", "GUARD": "EARTH", "SPINE": "FIRE", "TASSEL": "METAL"},
            "locked_slot": ("BLADE", "WOOD"),
            "enemy": {"name": "黑山老妖·锁槽阶段 [BOSS]", "hp": 200, "max_hp": 200, "shield": 10, "stagger": 3, "max_stagger": 3, "statuses": [], "weakness": "WOOD", "burn_stacks": 0, "broken": False},
            "hand": [
                {"card_id": "CARD_AnvilTemper", "element": "WOOD", "cost": 1, "damage": 5, "shield": 0, "apply_burn": 0, "apply_status": "TEMPER", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_EmberSlash", "element": "FIRE", "cost": 1, "damage": 8, "shield": 0, "apply_burn": 3, "apply_status": "MARK_FIRE", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_SwiftBlade", "element": "METAL", "cost": 0, "damage": 4, "shield": 0, "apply_burn": 0, "apply_status": "NONE", "target": "SINGLE_ENEMY", "break_power": 1},
                {"card_id": "CARD_ClockShield", "element": "EARTH", "cost": 1, "damage": 4, "shield": 7, "apply_burn": 0, "apply_status": "NONE", "target": "SINGLE_ENEMY", "break_power": 1},
            ],
        },
    ]


def _make_sword_state(sc: dict[str, Any]) -> SwordForgeState:
    sf = SwordForgeState(slots=dict(sc.get("sword_slots") or {"BLADE": "METAL", "GUARD": "FIRE", "SPINE": None, "TASSEL": None}))
    lk = sc.get("locked_slot")
    if lk is not None:
        sf.lock_slot(lk[0], counter_element=lk[1])
    return sf


def _evaluate_raw(code: str) -> dict[str, Any]:
    ok, msg = validate_ast_safety(code)
    if not ok:
        return {"safe": False, "error": msg, "fitness": -1.0}

    ns: dict[str, Any] = {
        "__builtins__": {
            "float": float, "int": int, "max": max, "min": min, "abs": abs,
            "len": len, "str": str, "bool": bool, "sum": sum,
        }
    }
    try:
        exec(compile(code, "<evolved_heuristic>", "exec"), ns, ns)
    except Exception as exc:
        return {"safe": False, "error": f"EXEC_ERROR: {exc}", "fitness": -1.0}

    fn = ns["score_card_play"]
    scenarios = _build_eval_scenarios()
    t0 = time.perf_counter()
    total_dmg = 0.0
    total_fire_val = 0.0
    sword_forge_score = 0.0
    order_gaps: list[float] = []
    spike_ratios: list[float] = []

    for sc in scenarios:
        enm = dict(sc["enemy"])
        enm["statuses"] = list(sc["enemy"]["statuses"])
        sf = _make_sword_state(sc)
        hero_st = {"hp": 72, "max_hp": 85, "shield": 6}
        remaining = list(sc["hand"])
        energy = int(sc["energy"])
        previous = ""
        temper_mult = 1.0
        history: list[str] = []
        seq_dmgs: list[float] = []
        played_order: list[dict[str, Any]] = []

        while remaining:
            affordable = [c for c in remaining if int(c["cost"]) <= energy]
            if not affordable:
                break
            mark = next((s for s in enm["statuses"] if s in {"WOOD", "FIRE", "EARTH", "METAL", "WATER"}), "")
            locked_req = next(iter(sf.locked_slots.values()), "")
            state = {
                "energy": energy,
                "enemy_hp": enm["hp"],
                "enemy_shield": enm["shield"],
                "enemy_mark": mark,
                "enemy_weakness": enm["weakness"],
                "burn_stacks": enm["burn_stacks"],
                "temper_active": temper_mult > 1.0,
                "sword_intent": sf.sword_intent,
                "locked_counter": locked_req,
                "blade_spirit": sf.active_spirit("BLADE") or "",
            }
            try:
                best = max(affordable, key=lambda c: float(fn(state, c, history)))
            except Exception as exc:
                return {"safe": False, "error": f"RUNTIME_ERROR: {exc}", "fitness": -1.0}
            remaining.remove(best)
            played_order.append(best)
            energy -= int(best["cost"])
            combo_m = _d2_combo(previous, best["element"])
            res = resolve_card_on_target(
                best,
                enm,
                combo_mult=combo_m,
                temper_mult=temper_mult,
                base_dmg=int(best["damage"]),
                weapon_level=1,
                is_first_strike=(len(history) == 0),
                shift_weak_next=False,
                damage_sink=None,
            )
            rk = "SHENG" if (combo_m > 1.0 or res.get("reaction_type") == "SHENG") else ("KE" if res.get("reaction_type") == "KE" else None)
            sf_res = sf.on_card_played(best, enm, [enm], hero_st, reaction_kind=rk, broke_enemy=bool(res.get("broke_now")))
            step_d = float(sum(res.get("hit_damages", []))) + float(res.get("burn_added", 0)) * 0.8 + float(sf_res["extra_dmg_dealt"]) + float(sf_res["extra_burn"]) * 0.6
            seq_dmgs.append(step_d)
            total_dmg += step_d
            sword_forge_score += (
                float(sf_res["extra_dmg_dealt"]) * 1.4
                + float(sf_res["extra_burn"]) * 0.9
                + float(sf_res["intent_gain"]) * 0.18
                + len(sf_res["purified"]) * 14.0
            )
            if best["element"] == "FIRE":
                total_fire_val += step_d
            if res.get("used_temper"):
                temper_mult = 1.0
            if best.get("apply_status") == "TEMPER":
                temper_mult = 1.5
            previous = best["element"]
            history.append(best["card_id"])

        # Compare chosen order against reversed order (including Four-Slot Sword Forge triggers)
        rev_enm = dict(sc["enemy"])
        rev_enm["statuses"] = list(sc["enemy"]["statuses"])
        rev_sf = _make_sword_state(sc)
        rev_hero = {"hp": 72, "max_hp": 85, "shield": 6}
        rev_tot = 0.0
        previous, tm = "", 1.0
        for idx, c in enumerate(reversed(played_order)):
            cm2 = _d2_combo(previous, c["element"])
            r2 = resolve_card_on_target(
                c, rev_enm, combo_mult=cm2, temper_mult=tm, base_dmg=int(c["damage"]),
                weapon_level=1, is_first_strike=(idx == 0), shift_weak_next=False, damage_sink=None,
            )
            rk2 = "SHENG" if (cm2 > 1.0 or r2.get("reaction_type") == "SHENG") else ("KE" if r2.get("reaction_type") == "KE" else None)
            sf2 = rev_sf.on_card_played(c, rev_enm, [rev_enm], rev_hero, reaction_kind=rk2, broke_enemy=bool(r2.get("broke_now")))
            rev_tot += float(sum(r2.get("hit_damages", []))) + float(r2.get("burn_added", 0)) * 0.8 + float(sf2["extra_dmg_dealt"]) + float(sf2["extra_burn"]) * 0.6
            if r2.get("used_temper"):
                tm = 1.0
            if c.get("apply_status") == "TEMPER":
                tm = 1.5
            previous = c["element"]
        chosen_tot = sum(seq_dmgs)
        order_gaps.append(max(0.0, (chosen_tot - rev_tot) / max(1.0, chosen_tot)))
        if seq_dmgs:
            s_d = sorted(seq_dmgs)
            spike_ratios.append(max(seq_dmgs) / max(1.0, s_d[len(s_d) // 2]))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    avg_og = sum(order_gaps) / max(1, len(order_gaps))
    avg_ssr = sum(spike_ratios) / max(1, len(spike_ratios))
    return {
        "safe": True,
        "error": "",
        "total_damage_score": round(total_dmg, 2),
        "fire_synergy_value": round(total_fire_val, 2),
        "sword_forge_score": round(sword_forge_score, 2),
        "order_gap": round(avg_og, 4),
        "ssr": round(avg_ssr, 4),
        "eval_ms": round(elapsed_ms, 2),
    }


_BASELINE_SSR_CACHE: float | None = None


def evaluate_heuristic(code: str, *, baseline_ssr: float | None = None) -> dict[str, Any]:
    """Evaluate candidate code across 4 deterministic scenarios with anti-SSR-regression penalty."""
    global _BASELINE_SSR_CACHE
    raw = _evaluate_raw(code)
    if not raw.get("safe"):
        return raw
    if baseline_ssr is None:
        if _BASELINE_SSR_CACHE is None:
            b_raw = _evaluate_raw(BASELINE_SOURCE)
            _BASELINE_SSR_CACHE = float(b_raw.get("ssr", 1.5))
        baseline_ssr = _BASELINE_SSR_CACHE

    ssr_drop = max(0.0, float(baseline_ssr) - float(raw["ssr"]))
    ssr_penalty = round(ssr_drop * 38.0, 3)
    fitness = round(
        float(raw["total_damage_score"])
        + float(raw["sword_forge_score"]) * 0.45
        + float(raw["fire_synergy_value"]) * 0.25
        + float(raw["order_gap"]) * 52.0
        + float(raw["ssr"]) * 16.0
        - ssr_penalty,
        3,
    )
    raw["ssr_penalty"] = ssr_penalty
    raw["fitness"] = fitness
    return raw


def _dominates(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True iff metrics `a` Pareto-dominate `b` across all PARETO_OBJECTIVES."""
    ge_all = all(float(a.get(k, 0.0)) >= float(b.get(k, 0.0)) - 1e-9 for k in PARETO_OBJECTIVES)
    gt_any = any(float(a.get(k, 0.0)) > float(b.get(k, 0.0)) + 1e-9 for k in PARETO_OBJECTIVES)
    return ge_all and gt_any


def update_pareto_archive(archive: list[dict[str, Any]], candidate: dict[str, Any]) -> list[dict[str, Any]]:
    """Maintain non-dominated multi-objective Pareto frontier (OpenEvolve style)."""
    cm = candidate.get("metrics") or {}
    if not cm.get("safe"):
        return archive
    # Skip if dominated by any existing archive member or exact duplicate objective vector
    for existing in archive:
        em = existing["metrics"]
        if _dominates(em, cm):
            return archive
        if all(abs(float(em.get(k, 0.0)) - float(cm.get(k, 0.0))) < 1e-6 for k in PARETO_OBJECTIVES):
            return archive
    kept = [ex for ex in archive if not _dominates(cm, ex["metrics"])]
    kept.append({
        "candidate_id": candidate["candidate_id"],
        "generation": candidate["generation"],
        "metrics": cm,
        "evolve_block": extract_evolve_block(candidate["code"]),
    })
    kept.sort(key=lambda x: float(x["metrics"].get("fitness", 0.0)), reverse=True)
    return kept


def _extract_python_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*(def score_card_play.*?)```", text, flags=re.DOTALL)
    if m:
        return ensure_evolve_markers(m.group(1).strip())
    idx = text.find("def score_card_play")
    if idx >= 0:
        return ensure_evolve_markers(text[idx:].strip())
    return text.strip()


SYSTEM_CONTEXT = """你为确定性五行卡牌与「剑胚四相」战斗核编写局部演化评分函数（OpenEvolve EVOLVE-BLOCK 范式）。
仅输出一个完整 Python 函数 score_card_play(state, card, history)，并在函数体内保留 `# EVOLVE-BLOCK-START` 与 `# EVOLVE-BLOCK-END` 标记。
多目标优化要求（四维帕累托前沿）：
  1) 总伤害效率（total_damage_score）
  2) 剑胚四相与锁槽净化连携分（sword_forge_score：当 locked_counter 非空时优先打出对应净化五行牌，再按木→火→土→金→水相生爆发）
  3) 出牌顺序敏感度（order_gap：先铺垫 TEMPER 淬火/木印/弱点铺垫，再打高伤主输出牌）
  4) 单回合爆发峰值比（ssr：切勿让 ssr 低于 baseline，集中把淬火+相生倍率留给高伤收割牌！）
类型契约 state: dict[str, int|float|str|bool]，card: dict[str, int|str]，history: list[str]。
state 白名单 energy, enemy_hp, enemy_shield, enemy_mark, enemy_weakness, burn_stacks, temper_active, sword_intent, locked_counter, blade_spirit。
card 白名单 card_id, element, cost, damage, shield, apply_burn, apply_status, target, break_power。
element、enemy_mark、enemy_weakness、locked_counter、blade_spirit 都是字符串，值为 METAL/WATER/WOOD/FIRE/EARTH 或空串。
history 中每项为 card_id 字符串，不能调用 .get()。只允许字典 .get() 和字符串 .lower()/.upper()。
禁止 import、循环、下标以外的容器方法、.count()、属性访问、双下划线、类型注解。可用 float/int/max/min/abs/len/str/bool/sum。
只可对 history 做无条件列表推导。函数必须返回有限数值。
合法示例
def score_card_play(state, card, history):
    # EVOLVE-BLOCK-START
    score = float(card.get("damage", 0)) + 0.65 * float(card.get("shield", 0))
    if state.get("locked_counter", "") and card.get("element", "") == state.get("locked_counter", ""):
        score += 32.0
    if card.get("apply_status", "") == "TEMPER" and not state.get("temper_active", False):
        score += 22.0
    return score / max(0.5, float(card.get("cost", 1)))
    # EVOLVE-BLOCK-END
"""


def _propose_candidate_llm(
    best_code: str,
    best_metrics: dict[str, Any],
    pareto_summary: list[dict[str, Any]],
    gen: int,
    cand_idx: int,
    feedback: str = "",
    rejected_code: str = "",
) -> str:
    base = os.getenv("AEGISFORGE_LLM_BASE_URL", os.getenv("AEGIS_OPENAI_BASE_URL", "")).rstrip("/")
    api_key = os.getenv("AEGISFORGE_LLM_API_KEY", os.getenv("AEGIS_OPENAI_API_KEY", ""))
    model = os.getenv("AEGISFORGE_LLM_MODEL", os.getenv("AEGIS_OPENAI_MODEL", "qwen3.7-plus"))
    if not base or not api_key:
        raise RuntimeError("LLM credentials not configured in .env")
    prompt = (
        f"第 {gen} 代候选 {cand_idx}。请改进 `# EVOLVE-BLOCK-START` 与 `# EVOLVE-BLOCK-END` 之间的评分逻辑，"
        f"同时推进 4 维帕累托前沿（total_damage_score, sword_forge_score, order_gap, ssr），禁止让 ssr 回落。\n"
        f"当前最优指标: {json.dumps(best_metrics, ensure_ascii=False)}\n"
        f"当前帕累托前沿摘要 ({len(pareto_summary)} 解): {json.dumps(pareto_summary[:3], ensure_ascii=False)}\n"
        f"当前最优代码:\n{best_code}"
    )
    if feedback:
        prompt += f"\n上一候选安全/沙盒验证失败: {feedback}。请修正并只输出完整合法函数。\n{rejected_code}"
    last_exc: Exception | None = None
    for retry_idx in range(3):
        try:
            with httpx.Client(http2=False, timeout=120.0, trust_env=False) as client:
                resp = client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": SYSTEM_CONTEXT},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": min(0.95, 0.35 + cand_idx * 0.16 + (gen - 1) * 0.06),
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            break
        except (httpx.TransportError, ssl.SSLError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if retry_idx < 2:
                time.sleep(2.5 * (2 ** retry_idx))
    else:
        raise last_exc if last_exc is not None else RuntimeError("Transport retry exhausted")
    content = str((data.get("choices") or [{}])[0].get("message", {}).get("content", ""))
    return _extract_python_code(content)


def run_evolution(
    provider: str = "mock",
    generations: int = 2,
    candidates: int = 2,
    output_dir: Path | None = None,
    rescore_history: Path | None = None,
) -> dict[str, Any]:
    load_dotenv_if_present()
    base_raw = _evaluate_raw(BASELINE_SOURCE)
    baseline_ssr = float(base_raw["ssr"])
    base_metrics = evaluate_heuristic(BASELINE_SOURCE, baseline_ssr=baseline_ssr)
    best_code = BASELINE_SOURCE
    best_metrics = base_metrics
    history: list[dict[str, Any]] = [
        {"generation": 0, "candidate_id": "baseline_gen0", "accepted": True, "code": BASELINE_SOURCE, "metrics": base_metrics}
    ]
    pareto_archive = update_pareto_archive([], history[0])
    reflexion_intercepted = 0
    reflexion_healed = 0

    replay: dict[str, str] = {}
    if rescore_history:
        recorded = json.loads(rescore_history.read_text(encoding="utf-8"))
        if recorded.get("is_mock") or recorded.get("provider") != provider:
            raise ValueError("Only recorded real provider responses can be rescored")
        replay = {h["candidate_id"]: h["code"] for h in recorded["history"][1:]}

    for g in range(1, generations + 1):
        pareto_brief = [
            {
                "id": p["candidate_id"],
                "fitness": p["metrics"]["fitness"],
                "dmg": p["metrics"]["total_damage_score"],
                "sword": p["metrics"]["sword_forge_score"],
                "og": p["metrics"]["order_gap"],
                "ssr": p["metrics"]["ssr"],
            }
            for p in pareto_archive
        ]
        gen_best_code = best_code
        gen_best_metrics = dict(best_metrics)

        def _eval_one(ci: int) -> dict[str, Any]:
            cid = f"gen{g}_cand{ci}"
            try:
                if rescore_history:
                    cand_code = ensure_evolve_markers(replay[cid])
                elif provider == "mock":
                    cand_code = MOCK_CANDIDATE_GEN1 if (g == 1 and ci == 1) else BASELINE_SOURCE
                else:
                    cand_code = _propose_candidate_llm(gen_best_code, gen_best_metrics, pareto_brief, g, ci)
            except Exception as exc:
                print(f"[EVO] {cid} LLM_ERROR={type(exc).__name__}", flush=True)
                return {
                    "generation": g, "candidate_id": cid, "accepted": False, "code": "",
                    "metrics": {"safe": False, "error": f"LLM_ERROR: {type(exc).__name__}", "fitness": -1.0},
                    "raw_rejected": None, "reflexion_recovered": False, "_intercepted": 0, "_healed": 0,
                }

            m = evaluate_heuristic(cand_code, baseline_ssr=baseline_ssr)
            raw_rejected = None
            recovered = False
            inc_int = 0
            inc_heal = 0
            if not m["safe"] and provider != "mock" and not rescore_history:
                inc_int = 1
                raw_rejected = {"code": cand_code, "error": m.get("error", "")}
                try:
                    repaired = _propose_candidate_llm(
                        gen_best_code, gen_best_metrics, pareto_brief, g, ci,
                        str(m.get("error", "")), cand_code,
                    )
                    repaired_metrics = evaluate_heuristic(repaired, baseline_ssr=baseline_ssr)
                    cand_code, m = repaired, repaired_metrics
                    recovered = bool(m["safe"])
                    if recovered:
                        inc_heal = 1
                except Exception as exc:
                    raw_rejected["retry_error"] = type(exc).__name__
            if provider != "mock":
                print(
                    f"[EVO] {cid} safe={m.get('safe')} fit={m.get('fitness')} dmg={m.get('total_damage_score')} "
                    f"sword={m.get('sword_forge_score')} og={m.get('order_gap')} ssr={m.get('ssr')} err={m.get('error','')}",
                    flush=True,
                )
            return {
                "generation": g, "candidate_id": cid, "accepted": False, "code": cand_code,
                "metrics": m, "raw_rejected": raw_rejected, "reflexion_recovered": recovered,
                "_intercepted": inc_int, "_healed": inc_heal,
            }

        if provider != "mock" and not rescore_history and candidates > 1:
            with ThreadPoolExecutor(max_workers=min(3, candidates)) as pool:
                gen_recs = list(pool.map(_eval_one, range(1, candidates + 1)))
        else:
            gen_recs = [_eval_one(ci) for ci in range(1, candidates + 1)]

        for rec in gen_recs:
            reflexion_intercepted += rec.pop("_intercepted", 0)
            reflexion_healed += rec.pop("_healed", 0)
            m = rec["metrics"]
            accepted = bool(m.get("safe")) and float(m["fitness"]) > float(best_metrics["fitness"])
            rec["accepted"] = accepted
            history.append(rec)
            pareto_archive = update_pareto_archive(pareto_archive, rec)
            if accepted:
                best_code = rec["code"]
                best_metrics = m

    diff_text = "\n".join(
        difflib.unified_diff(
            BASELINE_SOURCE.splitlines(),
            best_code.splitlines(),
            fromfile="baseline_gen0.py",
            tofile="best_evolved.py",
            lineterm="",
        )
    )
    evolve_block_diff = "\n".join(
        difflib.unified_diff(
            extract_evolve_block(BASELINE_SOURCE).splitlines(),
            extract_evolve_block(best_code).splitlines(),
            fromfile="EVOLVE-BLOCK@baseline",
            tofile="EVOLVE-BLOCK@best",
            lineterm="",
        )
    )
    gen_trend = []
    for g in range(0, generations + 1):
        g_rows = [h for h in history if h["generation"] == g and h["metrics"].get("safe")]
        if g_rows:
            best_g = max(g_rows, key=lambda x: float(x["metrics"]["fitness"]))
            gen_trend.append({
                "generation": g,
                "best_candidate_id": best_g["candidate_id"],
                "fitness": best_g["metrics"]["fitness"],
                "total_damage_score": best_g["metrics"]["total_damage_score"],
                "sword_forge_score": best_g["metrics"]["sword_forge_score"],
                "order_gap": best_g["metrics"]["order_gap"],
                "ssr": best_g["metrics"]["ssr"],
            })

    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "model": os.getenv("AEGISFORGE_LLM_MODEL", os.getenv("AEGIS_OPENAI_MODEL", "qwen3.7-plus")) if provider != "mock" else "mock-heuristic",
        "is_mock": (provider == "mock"),
        "framework": "OpenEvolve-Style EVOLVE-BLOCK + Multi-Objective Pareto Archive",
        "evaluation_mode": "recorded_cloud_candidates_rescored_d5" if rescore_history else "live_openevolve_pareto",
        "valid_candidates": sum(bool(h["metrics"].get("safe")) for h in history[1:]),
        "total_candidates": max(0, len(history) - 1),
        "reflexion_stats": {
            "intercepted": reflexion_intercepted,
            "healed": reflexion_healed,
        },
        "generations": generations,
        "candidates_per_gen": candidates,
        "baseline_metrics": base_metrics,
        "best_metrics": best_metrics,
        "fitness_gain": round(float(best_metrics["fitness"]) - float(base_metrics["fitness"]), 3),
        "pareto_objectives": list(PARETO_OBJECTIVES),
        "pareto_archive": pareto_archive,
        "generation_trend": gen_trend,
        "best_code": best_code,
        "unified_diff": diff_text,
        "evolve_block_diff": evolve_block_diff,
        "history": history,
    }
    if provider != "mock" and not any(h["code"] for h in history[1:]):
        raise RuntimeError("云端未返回任何候选，保留现有演化文件。请检查连接与凭据配置。")
    dest = output_dir or OUT_DIR
    dest.mkdir(parents=True, exist_ok=True)
    history_path = dest / "evolution_history.json"
    if provider != "mock" and history_path.is_file():
        old = history_path.read_bytes()
        if json.loads(old).get("is_mock"):
            archive = dest / "archive_mock_evolution_history.json"
            if not archive.exists():
                archive.write_bytes(old)
            elif archive.read_bytes() != old:
                (dest / ("archive_mock_" + hashlib.sha256(old).hexdigest()[:12] + ".json")).write_bytes(old)
    history_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md = [
        f"# Phase D5 OpenEvolve 风格多目标帕累托代码演化报告 (`provider={provider}`, `model={payload['model']}`)",
        "",
        f"- 生成时间: `{payload['timestamp_utc']}`",
        f"- 演化规格: `{generations}` 代 × `{candidates}` 候选 = `{payload['total_candidates']}` 组（有效候选 `{payload['valid_candidates']}/{payload['total_candidates']}`，AST Reflexion 拦截 `{reflexion_intercepted}` / 自愈 `{reflexion_healed}`）",
        f"- 帕累托前沿解数量: **`{len(pareto_archive)}`**（目标维度：`total_damage_score`, `sword_forge_score`, `order_gap`, `ssr`）",
        "",
        "## Baseline vs Best Evolved 对比",
        "",
        "| 指标 | Baseline (Gen 0) | Best Evolved | 变化 |",
        "| :--- | :---: | :---: | :---: |",
        f"| 复合目标分 (Fitness) | {base_metrics['fitness']} | **{best_metrics['fitness']}** | **{payload['fitness_gain']:+.3f}** |",
        f"| 总伤害效率 | {base_metrics['total_damage_score']} | **{best_metrics['total_damage_score']}** | {best_metrics['total_damage_score'] - base_metrics['total_damage_score']:+.2f} |",
        f"| 四槽剑胚连携分 | {base_metrics['sword_forge_score']} | **{best_metrics['sword_forge_score']}** | {best_metrics['sword_forge_score'] - base_metrics['sword_forge_score']:+.2f} |",
        f"| 火系连携价值 | {base_metrics['fire_synergy_value']} | {best_metrics['fire_synergy_value']} | {best_metrics['fire_synergy_value'] - base_metrics['fire_synergy_value']:+.2f} |",
        f"| 牌序敏感度 (OrderGap) | {base_metrics['order_gap']} | **{best_metrics['order_gap']}** | **{best_metrics['order_gap'] - base_metrics['order_gap']:+.4f}** |",
        f"| 爆发峰值比 (SSR) | {base_metrics['ssr']} | **{best_metrics['ssr']}** | **{best_metrics['ssr'] - base_metrics['ssr']:+.4f}** |",
        f"| 防 SSR 退化惩罚 | {base_metrics['ssr_penalty']} | {best_metrics['ssr_penalty']} | {best_metrics['ssr_penalty'] - base_metrics['ssr_penalty']:+.3f} |",
        "",
        "## 多目标帕累托前沿存档 (Pareto Archive)",
        "",
        "| 候选 ID | 代次 | Fitness | 总伤害 | 剑胚连携 | OrderGap | SSR |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for p in pareto_archive:
        pm = p["metrics"]
        md.append(
            f"| `{p['candidate_id']}` | Gen {p['generation']} | {pm['fitness']} | {pm['total_damage_score']} | {pm['sword_forge_score']} | {pm['order_gap']} | {pm['ssr']} |"
        )
    md.extend([
        "",
        "## `# EVOLVE-BLOCK` 局部定点代码 Diff",
        "```diff",
        evolve_block_diff or "# No improvement over baseline",
        "```",
    ])
    (dest / "evolution_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return payload


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="mock", choices=["mock", "openai_compatible"])
    ap.add_argument("--generations", type=int, default=2)
    ap.add_argument("--candidates", type=int, default=2)
    ap.add_argument("--rescore-history", type=Path)
    args = ap.parse_args()
    res = run_evolution(args.provider, args.generations, args.candidates, rescore_history=args.rescore_history)
    print(json.dumps({k: v for k, v in res.items() if k not in {"history", "best_code", "pareto_archive"}}, ensure_ascii=False, indent=2))
