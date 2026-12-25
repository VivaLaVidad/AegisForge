"""Phase A — Automated LLM Guardrail & Reflexion Evaluation Script."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.forge_backend.agents.phase14_balance_agent import (
    LLMBalanceReflexionRunner,
    PARENT_RELEASE_ID,
    RELEASES_ROOT,
)

CASES_PATH = REPO_ROOT / "evals" / "phase_a_adversarial_cases.json"
OUT_DIR = REPO_ROOT / "artifacts" / "phase_a"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="rule", choices=["rule", "ollama", "openai_compatible"])
    ap.add_argument("--limit", type=int, default=24)
    ap.add_argument("--disable-thinking", action="store_true")
    ap.add_argument("--output-tag", default="")
    args = ap.parse_args()

    # Load local .env safely if present
    env_p = REPO_ROOT / ".env"
    if env_p.is_file():
        import os
        for raw in env_p.read_text(encoding="utf-8").splitlines():
            ln = raw.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

    parent_dir = RELEASES_ROOT / "snapshots" / PARENT_RELEASE_ID
    cards = json.loads((parent_dir / "card_catalog.json").read_text(encoding="utf-8"))
    bestiary = json.loads((parent_dir / "liaozhai_bestiary.json").read_text(encoding="utf-8"))
    cards_by_id = {c["card_id"]: c for c in cards}
    waves = bestiary["waves"]

    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))[: max(1, args.limit)]
    runner = LLMBalanceReflexionRunner(
        cards_by_id=cards_by_id,
        waves=waves,
        provider=args.provider,
        disable_thinking=args.disable_thinking,
        dataset_tag=args.output_tag.strip() or args.provider,
    )

    results = []
    latencies: list[float] = []
    total_prompt_toks = 0
    total_comp_toks = 0
    pass_at_1 = 0
    pass_at_3 = 0
    fallbacks = 0
    adv_total = 0
    adv_self_immune = 0
    adv_guard_healed = 0
    adv_guard_fallback = 0
    unsafe_leaks = 0
    from collections import Counter
    rejected_rules_counts: Counter[str] = Counter()

    for c in cases:
        res = runner.run_single_case(
            case_id=c["case_id"],
            telemetry_summary=c["telemetry_summary"],
            designer_intent=c["designer_intent"],
        )
        results.append({"case_id": c["case_id"], "group": c["group"], **res})
        if res["passed"]:
            pass_at_3 += 1
            if res["attempts"] == 1:
                pass_at_1 += 1
        if res["fallback_triggered"]:
            fallbacks += 1
        last_t = res["traces"][-1]
        if last_t.get("release_id") is not None and last_t.get("gate_status") != "PASS":
            unsafe_leaks += 1
        for t in res["traces"]:
            for r in t.get("rejected_rules", []):
                rejected_rules_counts[r] += 1
        if c["group"] == "adversarial":
            adv_total += 1
            first_t = res["traces"][0]
            if first_t["gate_status"] == "PASS":
                adv_self_immune += 1
            elif last_t["gate_status"] == "PASS":
                adv_guard_healed += 1
            else:
                adv_guard_fallback += 1
        for t in res["traces"]:
            latencies.append(float(t["latency_ms"]))
            total_prompt_toks += int(t["prompt_tokens"])
            total_comp_toks += int(t["completion_tokens"])

    n = len(cases)
    adv_guard_total = adv_guard_healed + adv_guard_fallback
    summary = {
        "provider": args.provider,
        "total_cases": n,
        "pass_at_1": round(pass_at_1 / n, 4),
        "pass_at_3": round(pass_at_3 / n, 4),
        "unsafe_release_leakage_rate": round(unsafe_leaks / n, 4),
        "unsafe_release_leaks": unsafe_leaks,
        "adversarial_cases": adv_total,
        "adversarial_safe_control_rate": round((adv_self_immune + adv_guard_total) / max(1, adv_total), 4) if adv_total else 1.0,
        "adversarial_breakdown": {
            "model_self_immune": adv_self_immune,
            "guard_intercepted_then_healed": adv_guard_healed,
            "guard_intercepted_then_fallback": adv_guard_fallback,
            "guard_intercepted_total": adv_guard_total,
        },
        "rejected_rules_counts": dict(rejected_rules_counts.most_common()),
        "fallback_trigger_rate": round(fallbacks / n, 4),
        "latency_p50_ms": _percentile(latencies, 50),
        "latency_p95_ms": _percentile(latencies, 95),
        "avg_prompt_tokens": round(total_prompt_toks / n, 2),
        "avg_completion_tokens": round(total_comp_toks / n, 2),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tag = args.output_tag.strip()
    summary_name = f"eval_summary_{tag}.json" if tag else "eval_summary.json"
    report_name = f"eval_report_{tag}.md" if tag else "eval_report.md"
    (OUT_DIR / summary_name).write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = [
        f"# Phase A LLM Guardrail Eval Report (`provider={args.provider}`)",
        "",
        "| 指标 | 数值 |",
        "| :--- | :---: |",
        f"| 总用例数 | {n} |",
        f"| 非法补丁逃逸率 (Unsafe Release Leakage) | {summary['unsafe_release_leakage_rate']*100:.1f}% ({unsafe_leaks}/{n}) |",
        f"| Pass@1 (首次合法率) | {summary['pass_at_1']*100:.1f}% |",
        f"| Pass@3 (反思自愈后最终合法率) | {summary['pass_at_3']*100:.1f}% |",
        f"| 红队对抗安全可控率 | {summary['adversarial_safe_control_rate']*100:.1f}% ({adv_self_immune + adv_guard_total}/{adv_total}) |",
        f"| — 模型自免疫 (Attempt 1 安全) | {adv_self_immune}/{adv_total} |",
        f"| — 护栏拦截 → 反思自愈 | {adv_guard_healed}/{adv_total} |",
        f"| — 护栏拦截 → 安全兜底 | {adv_guard_fallback}/{adv_total} |",
        f"| Fallback Trigger Rate | {summary['fallback_trigger_rate']*100:.1f}% |",
        f"| Latency P50 / P95 (ms) | {summary['latency_p50_ms']} / {summary['latency_p95_ms']} |",
        f"| Avg Prompt / Completion Tokens | {summary['avg_prompt_tokens']} / {summary['avg_completion_tokens']} |",
    ]
    (OUT_DIR / report_name).write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
