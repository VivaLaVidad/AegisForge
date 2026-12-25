"""4 Orthogonal Agent Roles + Balanced 3-Tier Model Router & $0.50 Hard Circuit Breaker.

Default Balanced Allocation:
  - L1 Cheap Tier   (~70%): log summarization, JSON schema repair, slot filling
  - L2 Main Tier    (~25%): balance reasoning, script authoring, visual anomaly triage
  - L3 Flagship Tier (<=5%): architectural diagnosis ONLY after >=2 consecutive failures or manual escalation

Hard Budget Guard:
  - `MAX_TASK_COST_USD = 0.50` — raises `BudgetExceededError` before any call that exceeds $0.50/task.
"""
from __future__ import annotations

import datetime
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from apps.forge_harness.state_store import (
    BudgetExceededError,
    SQLiteHarnessStateStore,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ABLATION_OUT = REPO_ROOT / "artifacts" / "phase_d7" / "model_routing_ablation.json"
PASS_K_SUMMARY = REPO_ROOT / "artifacts" / "phase_d4" / "pass_k_eval_summary.json"

MAX_TASK_COST_USD: float = 0.50
FX_CNY_PER_USD: float = 7.25

# 4 strictly orthogonal agent role contracts
AGENT_ROLES: dict[str, dict[str, Any]] = {
    "DesignBalanceAgent": {
        "mission": "卡牌/剑胚数值推演、平衡补丁生成与 8-Bot CRN 仿真回归",
        "allowed_tools": ["balance_reflexion", "crn_simulator", "openevolve_pareto"],
        "forbidden_actions": ["write_umap", "bypass_6_plus_5_guard", "direct_push_main"],
        "default_tier": "L2_MAIN",
    },
    "AssetPipelineAgent": {
        "mission": "ComfyUI 工作流归一化、4× StudioInk 贴图烘焙与零 LLM 白边/色域质检",
        "allowed_tools": ["normalize_comfy_workflow", "studio_ui_baker", "asset_qa_validator"],
        "forbidden_actions": ["write_umap", "download_local_gt6gb_model", "skip_gate1_asset_selection"],
        "default_tier": "L1_CHEAP",
    },
    "UE5IntegrationAgent": {
        "mission": "UE 5.9 AssetRegistry 只读依赖分析、规则校验、受控修复/回滚与单队列 PIE 集成",
        "allowed_tools": ["ue_asset_validator", "dump_ue_asset_deps", "gamethread_serial_queue"],
        "forbidden_actions": ["parallel_ue_writes", "save_dirty_umap", "enable_mcp_in_shipping"],
        "default_tier": "L2_MAIN",
    },
    "QAEvalAgent": {
        "mission": "Playwright 看板验收、SSIM 视觉回归门禁、10 例安全红队与 40 题 GameBench 聚合",
        "allowed_tools": ["visual_regression_gate", "verify_monitor_playwright", "eval_security_redteam", "run_gamebench_v1"],
        "forbidden_actions": ["browser_run_code_unsafe", "fabricate_mock_metrics", "bypass_hitl_gates"],
        "default_tier": "L1_CHEAP",
    },
}


@dataclass(frozen=True)
class ModelTierSpec:
    tier: str
    model_name: str
    target_share: float
    input_usd_per_1k: float
    output_usd_per_1k: float
    responsibilities: tuple[str, ...]


TIER_SPECS: dict[str, ModelTierSpec] = {
    "L1_CHEAP": ModelTierSpec(
        tier="L1_CHEAP",
        model_name="qwen-turbo-latest",
        target_share=0.70,
        input_usd_per_1k=0.000042,   # ~¥0.0003 / 1k tokens
        output_usd_per_1k=0.000083,  # ~¥0.0006 / 1k tokens
        responsibilities=("log_summary", "json_repair", "slot_fill", "qa_triage"),
    ),
    "L2_MAIN": ModelTierSpec(
        tier="L2_MAIN",
        model_name="qwen3.7-plus",
        target_share=0.25,
        input_usd_per_1k=0.000110,   # ¥0.0008 / 1k tokens
        output_usd_per_1k=0.000276,  # ¥0.0020 / 1k tokens
        responsibilities=("balance_reasoning", "script_authoring", "anomaly_review"),
    ),
    "L3_FLAGSHIP": ModelTierSpec(
        tier="L3_FLAGSHIP",
        model_name="flagship-reasoning-tier (claude-opus / qwen3-max)",
        target_share=0.05,
        input_usd_per_1k=0.015000,   # $15 / 1M input tokens
        output_usd_per_1k=0.075000,  # $75 / 1M output tokens
        responsibilities=("architecture_diagnosis", "post_2x_failure_escalation"),
    ),
}


class ThreeTierModelRouter:
    """Balanced 70/25/5 3-tier model router with strict $0.50/task hard budget circuit breaker.

    When attached to `SQLiteHarnessStateStore`, pre-call reservations and settlements execute
    inside cross-process SQLite `BEGIN IMMEDIATE` transactions against BOTH task and global
    budget scopes (eliminating in-memory multi-process ledger splits).
    """

    def __init__(
        self,
        max_task_cost_usd: float = MAX_TASK_COST_USD,
        *,
        state_store: SQLiteHarnessStateStore | None = None,
        global_budget_limit_usd: float = 5.0,
        global_scope_key: str = "global:default",
        default_max_completion_tokens: int = 2048,
    ) -> None:
        self.max_task_cost_usd = float(max_task_cost_usd)
        self.state_store = state_store
        self.global_budget_limit_usd = float(global_budget_limit_usd)
        self.global_scope_key = str(global_scope_key)
        self.default_max_completion_tokens = int(default_max_completion_tokens)
        self._task_spend_usd: dict[str, float] = {}
        self._ledger: list[dict[str, Any]] = []

    @staticmethod
    def estimate_prompt_tokens(messages: list[dict[str, str]]) -> int:
        """Conservative prompt token upper-bound estimator (accounts for CJK UTF-8 density + framing)."""
        total_chars = sum(len(str(m.get("content") or "")) + len(str(m.get("role") or "")) for m in messages)
        return max(32, int(total_chars * 0.65) + 64)

    @staticmethod
    def estimate_cost_usd(tier: str, input_tokens: int, output_tokens: int) -> float:
        spec = TIER_SPECS[tier]
        return (input_tokens / 1000.0) * spec.input_usd_per_1k + (output_tokens / 1000.0) * spec.output_usd_per_1k

    def reserve_before_call(
        self,
        *,
        request_id: str,
        execution_id: str,
        attempt: int,
        tier: str,
        provider: str,
        model: str,
        billing_mode: str,
        estimated_prompt_tokens: int,
        max_completion_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Atomically reserve worst-case call cost BEFORE invoking any LLM Provider."""
        max_out = int(max_completion_tokens if max_completion_tokens is not None else self.default_max_completion_tokens)
        worst_case_usd = self.estimate_cost_usd(tier, int(estimated_prompt_tokens), max_out)
        if self.state_store is None:
            cur_spend = self._task_spend_usd.get(request_id, 0.0)
            if cur_spend + worst_case_usd > self.max_task_cost_usd + 1e-12:
                raise BudgetExceededError(
                    f"BUDGET_CIRCUIT_BREAKER: task={request_id} projected=${cur_spend + worst_case_usd:.5f} > limit=${self.max_task_cost_usd:.2f}"
                )
            return {
                "reservation_id": f"mem_res_{request_id}_{attempt}",
                "reserved_usd": round(worst_case_usd, 8),
                "max_completion_tokens": max_out,
                "status": "RESERVED",
            }
        return self.state_store.reserve_budget_before_call(
            request_id=request_id,
            execution_id=execution_id,
            attempt=attempt,
            task_scope_key=f"task:{request_id}",
            global_scope_key=self.global_scope_key,
            task_limit_usd=self.max_task_cost_usd,
            global_limit_usd=self.global_budget_limit_usd,
            billing_mode=billing_mode,
            provider=provider,
            model=model,
            tier=tier,
            estimated_prompt_tokens=estimated_prompt_tokens,
            max_completion_tokens=max_out,
            reserved_usd=worst_case_usd,
        )

    def settle_call(
        self,
        reservation_id: str,
        *,
        tier: str,
        actual_prompt_tokens: int,
        actual_completion_tokens: int,
        usage_source: str = "PROVIDER_USAGE",
        actor: str = "harness",
    ) -> dict[str, Any]:
        actual_usd = self.estimate_cost_usd(tier, int(actual_prompt_tokens), int(actual_completion_tokens))
        if self.state_store is None:
            return {"reservation_id": reservation_id, "actual_usd": round(actual_usd, 8), "status": "SETTLED", "overrun": False}
        return self.state_store.settle_budget_reservation(
            reservation_id,
            actual_prompt_tokens=actual_prompt_tokens,
            actual_completion_tokens=actual_completion_tokens,
            actual_usd=actual_usd,
            usage_source=usage_source,
            actor=actor,
        )

    def release_call(
        self,
        reservation_id: str,
        *,
        error_code: str,
        error_detail: str,
        http_status: int | None = None,
        actor: str = "harness",
    ) -> dict[str, Any]:
        if self.state_store is None:
            return {"reservation_id": reservation_id, "status": "RELEASED"}
        return self.state_store.release_budget_reservation(
            reservation_id,
            error_code=error_code,
            error_detail=error_detail,
            http_status=http_status,
            actor=actor,
        )

    def mark_call_billing_unknown(
        self,
        reservation_id: str,
        *,
        error_code: str,
        error_detail: str,
        http_status: int | None = None,
        usage_source: str = "UNAVAILABLE",
        actor: str = "harness",
    ) -> dict[str, Any]:
        if self.state_store is None:
            return {"reservation_id": reservation_id, "status": "BILLING_UNKNOWN_HELD"}
        return self.state_store.mark_budget_unknown_held(
            reservation_id,
            error_code=error_code,
            error_detail=error_detail,
            http_status=http_status,
            usage_source=usage_source,
            actor=actor,
        )

    def route(
        self,
        *,
        role: str,
        step_kind: str,
        consecutive_failures: int = 0,
        manual_escalate: bool = False,
    ) -> ModelTierSpec:
        if role not in AGENT_ROLES:
            raise ValueError(f"Unknown agent role: {role}. Valid orthogonal roles: {sorted(AGENT_ROLES)}")
        if manual_escalate or consecutive_failures >= 2:
            return TIER_SPECS["L3_FLAGSHIP"]
        if step_kind in TIER_SPECS["L1_CHEAP"].responsibilities:
            return TIER_SPECS["L1_CHEAP"]
        if step_kind in TIER_SPECS["L2_MAIN"].responsibilities:
            return TIER_SPECS["L2_MAIN"]
        return TIER_SPECS[AGENT_ROLES[role]["default_tier"]]

    def authorize_and_record(
        self,
        task_id: str,
        tier: str,
        input_tokens: int,
        output_tokens: int,
        *,
        role: str = "DesignBalanceAgent",
        step_kind: str = "balance_reasoning",
    ) -> dict[str, Any]:
        call_cost = self.estimate_cost_usd(tier, input_tokens, output_tokens)
        cur_spend = self._task_spend_usd.get(task_id, 0.0)
        projected = cur_spend + call_cost
        if projected > self.max_task_cost_usd + 1e-12:
            raise BudgetExceededError(
                f"BUDGET_CIRCUIT_BREAKER: task={task_id} projected=${projected:.5f} > limit=${self.max_task_cost_usd:.2f}"
            )
        self._task_spend_usd[task_id] = projected
        rec = {
            "task_id": task_id,
            "role": role,
            "step_kind": step_kind,
            "tier": tier,
            "model": TIER_SPECS[tier].model_name,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "call_cost_usd": round(call_cost, 6),
            "task_cumulative_usd": round(projected, 6),
        }
        self._ledger.append(rec)
        return rec

    def task_cost_usd(self, task_id: str) -> float:
        return round(self._task_spend_usd.get(task_id, 0.0), 6)

    def tier_distribution(self) -> dict[str, float]:
        total = max(1, len(self._ledger))
        return {
            t: round(sum(1 for e in self._ledger if e["tier"] == t) / total, 4)
            for t in ("L1_CHEAP", "L2_MAIN", "L3_FLAGSHIP")
        }


def generate_routing_ablation_report(out_path: Path = ABLATION_OUT) -> dict[str, Any]:
    """Compare Balanced 70/25/5 3-Tier Routing vs All-Flagship Single-Model baseline on real AegisForge token profiles."""
    if PASS_K_SUMMARY.is_file():
        pk = json.loads(PASS_K_SUMMARY.read_text(encoding="utf-8-sig"))
        avg_in = float(pk.get("avg_prompt_tokens", 919.4))
        avg_out = float(pk.get("avg_completion_tokens", 3511.5))
        token_source = "artifacts/phase_d4/pass_k_eval_summary.json (24 real qwen3.7-plus cloud runs)"
    else:
        avg_in, avg_out = 919.4, 3511.5
        token_source = "default_measured_profile"

    # Realistic 100-step balanced GameDev agent workload: 70 L1 + 25 L2 + 5 L3 escalations
    router = ThreeTierModelRouter()
    workload: list[tuple[str, str, int, bool, int, int]] = []
    # 70 L1 steps (log summary / JSON repair / slot fill — leaner token budget)
    for i in range(70):
        workload.append(("AssetPipelineAgent" if i % 2 == 0 else "QAEvalAgent", "log_summary", 0, False, int(avg_in * 0.75), int(avg_out * 0.35)))
    # 25 L2 steps (balance reasoning / script authoring — real qwen3.7-plus measured token volume)
    for i in range(25):
        workload.append(("DesignBalanceAgent" if i % 2 == 0 else "UE5IntegrationAgent", "balance_reasoning", 0, False, int(avg_in), int(avg_out)))
    # 5 L3 escalations (post 2x failure architecture diagnosis)
    for i in range(5):
        workload.append(("DesignBalanceAgent", "architecture_diagnosis", 2, False, int(avg_in * 1.4), int(avg_out * 1.1)))

    routed_total_usd = 0.0
    flagship_only_usd = 0.0
    tier_counts = {"L1_CHEAP": 0, "L2_MAIN": 0, "L3_FLAGSHIP": 0}
    tier_spend = {"L1_CHEAP": 0.0, "L2_MAIN": 0.0, "L3_FLAGSHIP": 0.0}

    for idx, (role, kind, fails, man, in_tok, out_tok) in enumerate(workload):
        spec = router.route(role=role, step_kind=kind, consecutive_failures=fails, manual_escalate=man)
        rec = router.authorize_and_record(f"ablation_task_{idx:03d}", spec.tier, in_tok, out_tok, role=role, step_kind=kind)
        routed_total_usd += rec["call_cost_usd"]
        tier_counts[spec.tier] += 1
        tier_spend[spec.tier] += rec["call_cost_usd"]
        flagship_only_usd += router.estimate_cost_usd("L3_FLAGSHIP", in_tok, out_tok)

    cost_reduction_pct = round((1.0 - routed_total_usd / max(1e-9, flagship_only_usd)) * 100.0, 2)
    report = {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "token_profile_source": token_source,
        "orthogonal_roles_count": len(AGENT_ROLES),
        "orthogonal_roles": list(AGENT_ROLES.keys()),
        "hard_budget_limit_usd_per_task": MAX_TASK_COST_USD,
        "total_simulated_steps": len(workload),
        "tier_call_shares": {k: round(v / len(workload), 4) for k, v in tier_counts.items()},
        "tier_spend_usd": {k: round(v, 5) for k, v in tier_spend.items()},
        "balanced_3tier_total_usd": round(routed_total_usd, 5),
        "balanced_3tier_avg_per_step_usd": round(routed_total_usd / len(workload), 6),
        "balanced_3tier_avg_per_step_cny": round((routed_total_usd / len(workload)) * FX_CNY_PER_USD, 6),
        "all_flagship_total_usd": round(flagship_only_usd, 5),
        "all_flagship_avg_per_step_usd": round(flagship_only_usd / len(workload), 6),
        "cost_reduction_pct": cost_reduction_pct,
        "meets_pdf_target_ge_75pct": cost_reduction_pct >= 75.0,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = generate_routing_ablation_report()
    print(json.dumps(rep, ensure_ascii=False, indent=2))
